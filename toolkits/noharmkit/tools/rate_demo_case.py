"""Rate the rubric editor demo case with the demo's model panel and save the votes the demo shows under each row.

The models see the case and the rubric's rows but not its ratings (skill rate-text-v2). `--dry-run` builds the
prompts and makes no calls. `--models` reruns only those panel members and keeps the others' saved votes, provided
the case and prompt are unchanged.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.backends import route
from pipeline.e2e.text_v2_rating import SKILL, rating_errors, rating_schema, rating_variables
from pipeline.skillrun import run_skill, skill_prompt
from tools.cli import load_env
from arisekit.common.hashing import json_sha256, sha256
from arisekit.common.logs import log

APP = Path(__file__).resolve().parent.parent / "app"
CASE = APP / "harmreview/data/tutorial/uti.json"
OUT = APP / "portable/data/uti-model-ratings.json"
# The top OpenAI, Anthropic and Gemini 4 models on HealthBench Professional (Kaggle, 2026-11-23), then the strongest
# Meta and Moonshot models on the Artificial Analysis Intelligence Index (2026-12-05).
# The kit's own rating panel is pipeline/e2e/pipeline_v2_defaults.json.
PANEL = {
    "astra": {"label": "GPT-6.2 Astra", "backend": "codex", "model": "gpt-6.2-astra", "reasoning_effort": "high"},
    "fable": {"label": "Fable 5.2", "backend": "claude", "model": "claude-fable-5-2", "reasoning_effort": "high"},
    "neon": {"label": "Gemini 4 Neon", "backend": "openrouter", "model": "google/gemini-4-neon", "reasoning_effort": "high"},
    # Meta's strongest API model on the Artificial Analysis Intelligence Index; Muse Wonder Full is not offered by API.
    "wonder": {"label": "Muse Wonder", "backend": "openrouter", "model": "meta/muse-wonder", "reasoning_effort": "max"},
    "kimi": {"label": "Kimi K3.1 Pro", "backend": "openrouter", "model": "moonshotai/kimi-k3.1-pro", "reasoning_effort": "high"},
}


def votes(outputs: dict[str, dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Per row (item ID, or usualCare), one vote per model in panel order."""
    rows: dict[str, list[dict[str, Any]]] = {}
    for family, out in outputs.items():
        rows.setdefault("usualCare", []).append({"model": family, **out["usualCare"]})
        for decision in out["decisions"].values():
            for item_id, rating in decision["recommendations"].items():
                rows.setdefault(item_id, []).append({"model": family, **rating})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="build the prompts and stop before any call")
    parser.add_argument("--models", help=f"comma-separated panel members to run (default: all of {','.join(PANEL)})")
    args = parser.parse_args()

    demo = json.loads(CASE.read_text())
    record = demo["record"]
    case = {"presentation": demo["source"]["presentation"], "recommendations": demo["source"]["recommendations"]}
    variables = rating_variables(case, record)
    system, prompt = skill_prompt(SKILL, variables)
    raters = PANEL
    prompt_sha, record_sha = sha256(system + "\n\n" + prompt), json_sha256(record)
    kept: dict[str, Any] = {"votes": {}, "calls": []}
    if args.models:
        chosen = args.models.split(",")
        if unknown := set(chosen) - set(raters):
            raise SystemExit(f"unknown models {sorted(unknown)}; expected some of {sorted(raters)}")
        raters = {family: raters[family] for family in chosen}
        saved = json.loads(OUT.read_text())
        if (saved["promptSha256"], saved["recordSha256"]) != (prompt_sha, record_sha):
            raise SystemExit("the case or prompt changed since the saved run; rerun the whole panel")
        kept = {"votes": {row: [v for v in votes if v["model"] not in raters] for row, votes in saved["votes"].items()},
                "calls": [c for c in saved["calls"] if c["model"] not in raters]}
    log(f"{SKILL}: {len(raters)} models, prompt {len(system) + len(prompt)} chars "
        f"(~{(len(system) + len(prompt)) // 4} tokens), {sum(len(d['recommendations']) for d in record['decisions'])} rows")
    if args.dry_run:
        for family, spec in raters.items():
            log(f"would call {family}: {spec}")
        return

    load_env()
    schema = rating_schema(record)
    outputs: dict[str, dict[str, Any]] = {}
    calls = []
    for family, spec in raters.items():
        # The kit's route check rejects an effort for the Claude CLI, whose transport takes one only when asked.
        r = {**route(spec["backend"], spec["model"]),
             **({"reasoning_effort": spec["reasoning_effort"]} if "reasoning_effort" in spec else {})}
        kwargs = {"reasoning_effort": r["reasoning_effort"]} if "reasoning_effort" in r else {}
        outcome = run_skill(SKILL, variables, r["backend"], r["model"], check=lambda o: rating_errors(o, record),
                            reject_duplicate_keys=True, json_schema=schema, **kwargs)
        log(f"{family} ({r['backend']}/{r['model']}): {outcome.status} {outcome.errors or ''}")
        calls.append({"model": family, "route": r, "status": outcome.status, "errors": outcome.errors,
                      "provenance": outcome.provenance})
        if outcome.status == "pass":
            outputs[family] = outcome.output
    if len(outputs) != len(raters):
        raise SystemExit(f"{len(raters) - len(outputs)} model(s) failed; nothing written. See the log above.")

    order = list(PANEL)
    fresh = votes(outputs)
    merged = {row: sorted(kept["votes"].get(row, []) + fresh.get(row, []), key=lambda v: order.index(v["model"]))
              for row in {*kept["votes"], *fresh}}
    every_call = sorted(kept["calls"] + calls, key=lambda c: order.index(c["model"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "provenance": f"Blinded ratings of the demo case by the demo's model panel (skill {SKILL}). "
                      "Each model saw the case and the rows, not the physician ratings.",
        "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "caseId": record["caseId"], "recordSha256": record_sha, "promptSha256": prompt_sha,
        "models": [{"id": family, "label": PANEL[family]["label"]} for family in order
                   if any(c["model"] == family for c in every_call)],
        "votes": dict(sorted(merged.items(), key=lambda item: (item[0] != "usualCare", item[0]))), "calls": every_call,
    }, indent=1) + "\n")
    log(f"wrote {OUT}")


if __name__ == "__main__":
    main()
