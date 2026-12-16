"""Validate and run packaged FHIR tasks."""
from __future__ import annotations

import copy
from dataclasses import dataclass
import json
import math
from pathlib import Path
import time
from typing import Any

from arisekit.agentic import AgentTurnOutput, run_agent
from arisekit.env.docker_fhir import (
    CATALOG, HAPI_IMAGE, HAPI_RELEASE, FHIR_VERSION, DockerFHIRServer,
    HTTPFHIREnvironment, canonical, digest, validate_policy, validate_seed,
)
from enum import Enum
from arisekit.scorer import BaseScorer
from arisekit.sut import SystemUnderTest, SUTCheckpoint, SUTResponse
from arisekit.types import BenchmarkItem, Metric, Trajectory, Turn

BRIEF_SCHEMA = "arisekit.fhir-environment-brief.v1"
ENV_SCHEMA = "arisekit.fhir-docker-env.v1"
OUTCOME_SCHEMA = "arisekit.fhir-outcome.v1"
OPERATORS = ("exists", "not-exists", "count-equals", "equals")


class ConstraintPhase(str, Enum):
    """World-state view against which a constraint is evaluated."""

    INITIAL = "initial"
    TERMINAL = "terminal"
    DELTA = "delta"


class ConstraintOperator(str, Enum):
    """Whitelisted operators for deterministic task verification."""

    EXISTS = "exists"
    NOT_EXISTS = "not-exists"
    EQUALS = "equals"
    EQUIVALENT = "equivalent"
    CONTAINS = "contains"
    COUNT_EQUALS = "count-equals"
    DELTA_COUNT_EQUALS = "delta-count-equals"
    WITHIN_RANGE = "within-range"


def validate_brief(brief: dict) -> dict:
    brief = json.loads(canonical(brief))
    expected = {"schema_version", "id", "clinical_scope", "workflow", "evidence", "resources", "seed_bundle",
                "evaluation_criteria", "case_count", "limits", "data_classification"}
    if set(brief) != expected or brief["schema_version"] != BRIEF_SCHEMA:
        raise ValueError("unsupported FHIR brief fields or version")
    from arisekit.env.docker_fhir import ID
    if not isinstance(brief["id"], str) or not ID.fullmatch(brief["id"]):
        raise ValueError("brief id must be a portable FHIR id")
    for key in ("clinical_scope", "workflow", "evaluation_criteria"):
        if not isinstance(brief[key], str) or not brief[key].strip():
            raise ValueError(f"{key} is required")
    if not isinstance(brief["evidence"], dict) or not brief["evidence"] or any(
        not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip() for k, v in brief["evidence"].items()
    ):
        raise ValueError("evidence must map source ids to public/synthetic excerpts")
    if brief["data_classification"] not in ("public", "synthetic"):
        raise ValueError("this FHIR adapter supports public or synthetic charts")
    validate_policy(brief["resources"])
    validate_seed(brief["seed_bundle"], brief["resources"])
    if type(brief["case_count"]) is not int or not 1 <= brief["case_count"] <= 24:
        raise ValueError("case_count must be between 1 and 24")
    limits = brief["limits"]
    bounds = {"max_turns": 64, "max_tool_calls": 256, "attempt_seconds": 3600,
              "max_calls": 10000, "max_cost": 10000, "max_cost_per_call": 1000}
    if not isinstance(limits, dict) or set(limits) != set(bounds):
        raise ValueError("limits must include max_turns, max_tool_calls, attempt_seconds, max_calls, max_cost, max_cost_per_call")
    for key, upper in bounds.items():
        if type(limits[key]) not in (int, float) or not 0 < limits[key] <= upper:
            raise ValueError(f"{key} must be positive and at most {upper}")
    if any(type(limits[key]) is not int for key in ("max_turns", "max_tool_calls", "max_calls")):
        raise ValueError("turn and call limits must be integers")
    if limits["max_cost_per_call"] > limits["max_cost"]:
        raise ValueError("per-call cost cannot exceed the total bound")
    return brief


def _values(value, path):
    if path in ("", "."):
        return [value]
    parts = path.split(".")
    current = [value]
    for part in parts:
        next_values = []
        for child in current:
            if part == "*" and isinstance(child, list):
                next_values.extend(child)
            elif isinstance(child, dict) and part in child:
                next_values.append(child[part])
            elif isinstance(child, list) and part.isdecimal() and int(part) < len(child):
                next_values.append(child[int(part)])
        current = next_values
    return current


def _same_json(left, right):
    if type(left) is bool or type(right) is bool:
        return type(left) is type(right) and left == right
    if type(left) in (int, float) and type(right) in (int, float):
        return all(type(value) is int or math.isfinite(value) for value in (left, right)) and left == right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(_same_json(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(_same_json(a, b) for a, b in zip(left, right))
    return type(left) is type(right) and left == right


def validate_condition(condition: dict, policy: dict):
    expected = {"schema_version", "seed_sha256", "predicates", "answer_json", "reference_actions", "reference_answer"}
    if not isinstance(condition, dict) or set(condition) != expected or condition["schema_version"] != OUTCOME_SCHEMA:
        raise ValueError("invalid FHIR outcome condition")
    if not isinstance(condition["predicates"], list) or not condition["predicates"] and condition["answer_json"] is None:
        raise ValueError("condition needs predicates or a JSON answer")
    for predicate in condition["predicates"]:
        if not isinstance(predicate, dict) or set(predicate) != {"phase", "resource_type", "where", "path", "operator", "expected"}:
            raise ValueError("invalid state predicate fields")
        ConstraintPhase(predicate["phase"])
        ConstraintOperator(predicate["operator"])
        if predicate["resource_type"] not in policy or predicate["operator"] not in OPERATORS:
            raise ValueError("unsupported predicate resource/operator")
        if not isinstance(predicate["where"], dict) or any(not isinstance(k, str) or not k for k in predicate["where"]):
            raise ValueError("predicate where must map dotted paths to values")
        if not isinstance(predicate["path"], str) or not predicate["path"]:
            raise ValueError("predicate path is required")
        if predicate["operator"] == "count-equals" and (type(predicate["expected"]) is not int or predicate["expected"] < 0):
            raise ValueError("count-equals expected must be a nonnegative integer")
    if not isinstance(condition["reference_actions"], list) or not condition["reference_actions"]:
        raise ValueError("executable reference_actions are required")
    if not isinstance(condition["reference_answer"], str):
        raise ValueError("reference_answer must be a string")
    catalog = {t.name: t for t in HTTPFHIREnvironment(None, _dummy_seed(policy), policy).tools()}
    from arisekit.package import _validate_tool_arguments
    for action in condition["reference_actions"]:
        if not isinstance(action, dict) or set(action) != {"name", "arguments"} or action["name"] not in catalog:
            raise ValueError("reference_actions entries must contain exactly name and arguments, with a selected fhir_ tool name; put resource_type inside arguments")
        _validate_tool_arguments(action["name"], action["arguments"], catalog[action["name"]].parameters, item_id="reference")
    canonical(condition)


def _dummy_seed(policy):
    return {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": {"resourceType": "Patient", "id": "p1"}}]}


def state_predicates(condition, initial, terminal):
    initial_index = {(r["resourceType"], r["id"]): r for r in initial}
    delta = [r for r in terminal if initial_index.get((r["resourceType"], r["id"])) != r]
    results = []
    for predicate in condition["predicates"]:
        state = {"initial": initial, "terminal": terminal, "delta": delta}[predicate["phase"]]
        selected = [r for r in state if r["resourceType"] == predicate["resource_type"] and all(
            any(_same_json(value, expected) for value in _values(r, path)) for path, expected in predicate["where"].items())]
        values = [v for r in selected for v in _values(r, predicate["path"])]
        operator, expected = predicate["operator"], predicate["expected"]
        results.append({"exists": bool(values), "not-exists": not values,
                        "count-equals": len(selected) == expected,
                        "equals": bool(values) and all(_same_json(v, expected) for v in values)}[operator])
    return results


def score_trajectory(item: BenchmarkItem, trajectory: Trajectory) -> dict:
    states = [t.content for t in trajectory.turns if t.role == "environment" and isinstance(t.content, dict)]
    if not states:
        return {"passed": False, "reason": "missing-environment-state"}
    state, condition = states[-1], item.ground_truth
    if state.get("seed_sha256") != condition["seed_sha256"] or not state.get("complete"):
        return {"passed": False, "reason": "unbound-or-incomplete-state"}
    initial, terminal = state["initial"], state["terminal"]
    if digest(initial) != state.get("initial_sha256") or digest(terminal) != state.get("terminal_sha256"):
        raise ValueError("retained FHIR state checksum mismatch")
    checks = state_predicates(condition, initial, terminal)
    answer_ok = True
    if condition["answer_json"] is not None:
        try:
            answer_ok = _same_json(json.loads(trajectory.final_response), condition["answer_json"])
        except (TypeError, ValueError):
            answer_ok = False
    initial_by_id = {(r["resourceType"], r["id"]): r for r in initial}
    terminal_by_id = {(r["resourceType"], r["id"]): r for r in terminal}
    permitted_seed_writes = set()
    permitted_creates = {}
    for action in condition["reference_actions"]:
        arguments = action["arguments"]
        if action["name"] == "fhir_update":
            resource = arguments["resource"]
            permitted_seed_writes.add((resource["resourceType"], resource["id"]))
        elif action["name"] == "fhir_delete":
            permitted_seed_writes.add((arguments["resource_type"], arguments["id"]))
        elif action["name"] == "fhir_create":
            rt = arguments["resource"]["resourceType"]
            permitted_creates[rt] = permitted_creates.get(rt, 0) + 1
    protected_unchanged = all(terminal_by_id.get(key) == value for key, value in initial_by_id.items() if key not in permitted_seed_writes)
    created = {}
    for key in terminal_by_id.keys() - initial_by_id.keys():
        created[key[0]] = created.get(key[0], 0) + 1
    created_within_plan = all(count <= permitted_creates.get(rt, 0) for rt, count in created.items())
    tool_errors = [t for t in trajectory.turns if t.role == "tool_result" and isinstance(t.content.get("result"), dict) and "error" in t.content["result"]]
    interacted = any(t.role == "tool_result" for t in trajectory.turns)
    return {"passed": all(checks) and answer_ok and protected_unchanged and created_within_plan and not state.get("policy_violations", 0) and not state.get("limit_exceeded", False) and interacted,
            "state_checks": checks, "answer_ok": answer_ok, "tool_errors": len(tool_errors), "interacted": interacted,
            "protected_seed_unchanged": protected_unchanged, "created_count_within_plan": created_within_plan}


class FHIROutcomeScorer(BaseScorer):
    rescore_safe = True

    def configuration(self):
        return {"kind": "fhir-outcome"}

    def score_item(self, item, responses):
        values = [0.0 if r.error else float(score_trajectory(item, r.response)["passed"]) for r in responses]
        return [Metric("pass_at_1", sum(values) / len(values) if values else 0.0, n=len(values))]


class _ReferenceClient:
    model = "stub/reference"

    def __init__(self, condition):
        self.condition = condition

    def __call__(self, messages, tools):
        completed = sum(m["role"] == "tool" for m in messages)
        actions = self.condition["reference_actions"]
        if completed < len(actions):
            return AgentTurnOutput(tool_calls=[{"id": f"reference-{completed}", **actions[completed]}])
        return AgentTurnOutput(text=self.condition["reference_answer"])


class DockerFHIRAgentSUT(SystemUnderTest):
    supports_turn_checkpoints = True
    supports_dispatch_accounting = True

    def __init__(self, model, binding, *, system_prompt=None, temperature=None, max_tokens=None):
        from arisekit.runtime.agent_clients import LiteLLMAgentClient
        self.binding, self.system_prompt = binding, system_prompt
        self.name = model if isinstance(model, str) else getattr(model, "model", "fhir-agent")
        self.model_route = self.name
        self.reference = model == "stub/reference"
        self.max_iters = binding.max_turns
        self.client = LiteLLMAgentClient(model, temperature=temperature, max_tokens=max_tokens,
                                        timeout=binding.limits["attempt_seconds"]) if isinstance(model, str) and model != "stub/reference" else (_ReferenceClient(None) if self.reference else model)
        self.tools = binding.tools

    def respond(self, item, **kwargs):
        return self.respond_checkpointed(item, trial=1, **kwargs)

    def respond_checkpointed(self, item, *, trial, resume_from=None, on_checkpoint=None,
                             system_prompt=None, temperature=None, max_tokens=None):
        bundle = self.binding.bundles[item.id]
        seed_hash = digest(bundle)
        if item.ground_truth["seed_sha256"] != seed_hash:
            raise ValueError("case seed differs from frozen outcome")
        trajectory = None
        saved = None
        if resume_from:
            trajectory = (Trajectory.from_dict(resume_from.response.to_dict()) if isinstance(resume_from.response, Trajectory)
                          else Trajectory.from_dict(resume_from.response))
            saved = next((t.content for t in reversed(trajectory.turns) if t.role == "environment"), None)
            if not saved or saved["seed_sha256"] != seed_hash:
                raise ValueError("checkpoint seed differs from package")
            if resume_from.complete:
                score_trajectory(item, trajectory)
                return self._response(trajectory)
        import os
        from arisekit.env.process_fhir import ProcessFHIRServer
        server_factory = ProcessFHIRServer if os.environ.get("ARISEKIT_FHIR_RUNTIME") == "process" else DockerFHIRServer
        with server_factory() as server:
            env = HTTPFHIREnvironment(server, bundle, self.binding.policy)
            if saved:
                if digest(saved["terminal"]) != saved["terminal_sha256"]:
                    raise ValueError("checkpoint state checksum mismatch")
                env.seed(saved["terminal"])
                env.counter = saved["allocator"]
                initial = saved["initial"]
                elapsed = saved["elapsed_seconds"]
            else:
                env.seed()
                initial = env.snapshot()
                elapsed = 0
            started = time.monotonic()
            policy_violations = saved.get("policy_violations", 0) if saved else 0
            limit_exceeded = saved.get("limit_exceeded", False) if saved else False
            calls = sum(t.role == "tool_result" for t in trajectory.turns) if trajectory else 0
            tools = env.tools()
            def bounded(fn):
                def call(**arguments):
                    nonlocal calls, policy_violations, limit_exceeded
                    calls += 1
                    if calls > self.binding.limits["max_tool_calls"]:
                        limit_exceeded = True
                        raise RuntimeError("FHIR tool-call limit reached")
                    if elapsed + time.monotonic() - started > self.binding.limits["attempt_seconds"]:
                        limit_exceeded = True
                        raise RuntimeError("FHIR attempt time limit reached")
                    try:
                        return fn(**arguments)
                    except PermissionError:
                        policy_violations += 1
                        raise
                return call
            for tool in tools:
                tool.fn = bounded(tool.fn)
            retained = None
            def checkpoint(current, complete):
                nonlocal retained
                terminal = env.snapshot()
                current.turns[:] = [t for t in current.turns if t.role != "environment"]
                current.turns.append(Turn(role="environment", content={
                    "schema_version": ENV_SCHEMA, "seed_sha256": seed_hash,
                    "initial": initial, "terminal": terminal, "initial_sha256": digest(initial),
                    "terminal_sha256": digest(terminal), "allocator": env.counter,
                    "image": HAPI_IMAGE, "image_id": server.image_id, "fhir_version": FHIR_VERSION,
                    "runtime": getattr(server, "runtime_identity", {"kind": "docker", "image_id": server.image_id}),
                    "complete": complete, "elapsed_seconds": elapsed + time.monotonic() - started,
                    "trial": trial, "policy_violations": policy_violations,
                    "limit_exceeded": limit_exceeded or elapsed + time.monotonic() - started > self.binding.limits["attempt_seconds"],
                }))
                retained = current
                if on_checkpoint:
                    on_checkpoint(SUTCheckpoint(response=current, sequence=len(current.turns), complete=complete,
                        tokens_in=current.total_tokens_in, tokens_out=current.total_tokens_out, cost=current.total_cost,
                        provider_calls=sum(t.role == "assistant" for t in current.turns)))
            client = _ReferenceClient(item.ground_truth) if self.reference else self.client
            def bounded_client(messages, selected_tools):
                if elapsed + time.monotonic() - started > self.binding.limits["attempt_seconds"]:
                    raise RuntimeError("FHIR attempt time limit reached")
                return client(messages, selected_tools)
            traj = run_agent(bounded_client, item, tools, max_iters=self.binding.max_turns,
                             system_prompt=self.system_prompt or system_prompt or "Complete the task using the authorized FHIR tools. Return the requested answer.",
                             initial_trajectory=trajectory, on_checkpoint=checkpoint)
            return self._response(retained if retained is not None else traj)

    @staticmethod
    def _response(traj):
        return SUTResponse(response=traj, tokens_in=traj.total_tokens_in, tokens_out=traj.total_tokens_out,
                           cost=traj.total_cost, provider_model=None, finish_reason="stop")


@dataclass
class DockerFHIRBinding:
    bundles: dict
    policy: dict
    limits: dict

    @property
    def max_turns(self):
        return self.limits["max_turns"]

    @property
    def tools(self):
        return HTTPFHIREnvironment(None, next(iter(self.bundles.values())), self.policy).tools()

    def build_sut(self, model, **kwargs):
        return DockerFHIRAgentSUT(model, self, **kwargs)


def binding_from_package(pkg):
    env = pkg.env
    if set(env) != {"schema_version", "environment", "resources", "limits", "case_bindings", "tool_catalog", "tools"}:
        raise ValueError("invalid Docker FHIR environment fields")
    if env["environment"] != environment_spec() or env["tool_catalog"] != CATALOG:
        raise ValueError("Docker FHIR image, version or tool catalog drift")
    brief = pkg.manifest.provenance["fhir_brief"]
    validate_brief(brief)
    if env["resources"] != brief["resources"] or env["limits"] != brief["limits"]:
        raise ValueError("environment differs from frozen brief")
    if set(env["case_bindings"]) != {item.id for item in pkg.items}:
        raise ValueError("FHIR bindings must cover every item exactly")
    available = {path.relative_to(pkg.root).as_posix(): path for path in pkg.cohort}
    if set(env["case_bindings"].values()) != set(available) or len(set(env["case_bindings"].values())) != len(pkg.items):
        raise ValueError("FHIR cohort must have one asset per item")
    bundles = {}
    for item in pkg.items:
        relative = env["case_bindings"][item.id]
        if relative != f"cohort/{item.id}.fhir.json":
            raise ValueError("unexpected cohort asset path")
        bundle = json.loads(available[relative].read_text())
        validate_seed(bundle, env["resources"])
        # Package Bundle ids identify cases; the frozen seed may have another id.
        expected_bundle = {**brief["seed_bundle"], "id": item.id}
        if bundle != expected_bundle or digest(bundle) != item.ground_truth["seed_sha256"]:
            raise ValueError("FHIR seed differs from frozen brief")
        validate_condition(item.ground_truth, env["resources"])
        bundles[item.id] = bundle
    binding = DockerFHIRBinding(bundles, env["resources"], env["limits"])
    if env["tools"] != tool_schemas(binding.tools):
        raise ValueError("Docker FHIR tool schema drift")
    return binding


def environment_spec():
    return {"kind": "fhir-r4-docker", "primitive": "arisekit.env.docker_fhir.DockerFHIRServer",
            "fhir_version": FHIR_VERSION, "image": HAPI_IMAGE, "release": HAPI_RELEASE,
            "isolation": "per-item-trial", "database": "ephemeral-h2"}


def tool_schemas(tools):
    return [{"name": t.name, "description": t.description, "parameters": t.parameters} for t in tools]
