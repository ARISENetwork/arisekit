# Architecture

There are two systems in this repository:

- The Python library (`arisekit/`) packages a benchmark, runs it against a model, and scores the responses. You use it through the `arisekit` command or Python.
- NOHARMKit (`toolkits/noharmkit/`) builds rubrics for open-ended clinical cases and grades responses against them. You use it through a web app or its own command.

They have separate pipelines, command lines, and data formats. NOHARMKit's code imports only the library's shared helpers in `arisekit/common/`.

```text
        Python library                         NOHARMKit
        arisekit/                              toolkits/noharmkit/

  arisekit CLI     results viewer        web app          noharm CLI
  (cli.py)         (workspace.py)        (app/)           (tools/noharm.py)
       |                |                   |                  |
       +-------+--------+                   +--------+---------+
               |                                     |
     package, run, score                 generate, rate, judge, grade
               |                         (pipeline/)
               |                                     |
               +-----------------+-------------------+
                                 |
                         arisekit/common/
             model calls, hashing, JSON, schemas, logging
```

The top-level `skills/` folder belongs to neither runtime. It holds instructions a coding agent follows to plan a benchmark. A supported plan ends in a build specification that the Python library can read.

## How a Python library benchmark runs

1. `arisekit new-benchmark` reads a build specification and writes a benchmark folder (`scaffold.py`, `package.py`). Its `package/` holds the cases (`cases.jsonl`) and the manifest (`benchmark.json`), which names the scorer.
2. `arisekit eval` loads the benchmark (`benchmark.py`) and sends each case to the model (`runner.py`, `client.py`). Agents and external endpoints go through `sut.py`. Each response is saved as it arrives, so an interrupted run can resume.
3. A scorer turns the saved responses into metrics (`scorer.py`, or `judges/` when a model does the grading).

Results are written under the results directory:

| Folder | Contents |
| --- | --- |
| `raw/` | Model responses and the run manifest |
| `scores/` | Metrics as CSV |
| `run-results/` | Readable report and its JSON version |

The [text example](../examples/p0-golden-path/README.md) runs all three steps offline, without a model key.

## How a NOHARMKit project runs

A project is a folder in `toolkits/noharmkit/projects/`. The web app and the command line read and write the same project format.

1. Generate a rubric from a case and its accepted solution.
2. Rate how appropriate and how harmful each rubric item is, using models or clinicians.
3. Collect each model's responses to the cases.
4. Judge each response against the rubric.
5. Grade and score the responses. Two automated reviews of each response set the final score, and scoring writes `results/report.md`.

The stages live in `pipeline/e2e/`. The web app starts them by running `tools/web_pipeline.py` in a Python process, so a grading change belongs in Python, not in the app. The app can compute scores, but the two reviews are sent only from the command line (`noharm.py grade`). The [runbook](../toolkits/noharmkit/docs/runbook-e2e-mvp.md) has the commands, and the [pipeline guide](../toolkits/noharmkit/pipeline/README.md) lists the modules.

## Where to make a change

Paths in the NOHARMKit rows are relative to `toolkits/noharmkit/`.

| To change | Start in |
| --- | --- |
| **Python library** | |
| A command or its options | `arisekit/cli.py` |
| How responses are scored | `arisekit/scorer.py`. A new scorer type must also be registered in `arisekit/scaffold.py` and `scorer_from_manifest` in `arisekit/package.py` |
| How models are called | `arisekit/client.py` |
| FHIR, image, or generated benchmarks | `arisekit/fhir/`, `arisekit/images/`, `arisekit/generation/` |
| The results viewer | `apps/workspace/` for the interface, `arisekit/workspace.py` for its server |
| **NOHARMKit** | |
| A page or API route | `app/app/`, with shared code in `app/components/` and `app/lib/` |
| Generation, rating, judging, or grading | `pipeline/e2e/` |
| A model prompt | `skills/` for generation and rating, `pipeline/e2e/two_stage_prompt.md` for the reviews. The judge prompt for current projects is pinned in `vendor/`, so editing `skills/judge-answer-table` only changes the older format |
| Which models and providers are used | `pipeline/backends.py`. The default raters, judge and reviewer for current projects are in `pipeline/e2e/pipeline_v2_defaults.json` |
| Coding-agent instructions | `.claude/skills/` |
| **Everything else** | |
| Benchmark planning instructions | `skills/` at the repository root |
| A benchmark kept in this repository | `benchmarks/` |
| Styles and navigation used by the NOHARMKit app | `apps/web/shared/` |

The [library reference](../arisekit/README.md) describes every Python subpackage.

## Before you edit

- `arisekit/workspace_ui/` is build output. Edit `apps/workspace/`, run `npm run build`, and commit both. CI fails if they differ.
- `toolkits/noharmkit/app/harmreview/` is a synced copy of the rubric editor. Change the editor in its source repository first, then sync it. See the [editor source guide](../toolkits/noharmkit/app/upstream/README.md).
- `toolkits/noharmkit/vendor/` is pinned upstream code. Don't edit it.
- Some Python files are hashed into a run's identity. If you move or edit one, earlier runs that used it won't resume. See the [library reference](../arisekit/README.md#top-level-modules).
- Both systems use `arisekit/common/`, so run both Python test suites after changing it.

Library tests are in `tests/`. NOHARMKit has Python tests in `toolkits/noharmkit/tests/` and app tests in `toolkits/noharmkit/app/tests/`. [Contributing](../CONTRIBUTING.md) has the commands.
