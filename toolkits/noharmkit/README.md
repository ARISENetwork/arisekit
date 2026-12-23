# NOHARMKit

Build benchmarks for open-ended clinical queries and cases, with severity-based scoring and clinician review.

## First launch

Follow [Getting started](../../docs/getting-started.md) to run ARISEKit locally. The app includes a guided walkthrough and project workflow instructions.

## How responses are graded

1. At least three raters, model or clinician, rate every rubric item.
2. A judge matches each response to the rubric. This gives a first worst error
   and F1, taken as the median over the raters.
3. Two automated reviews read the whole response. They set the final worst error
   and can raise recall.

A score stays provisional until all three steps are done and each harmful item
the response matched is labeled as a missing step or not. The app shows
provisional scores, but the reviews are sent from the command line:

```bash
.venv/bin/python tools/noharm.py grade projects/PROJECT        # preview, no model calls
.venv/bin/python tools/noharm.py grade projects/PROJECT --yes  # two model calls per response
```

New projects use this grading. Older projects keep their earlier scores, labeled
as the previous pipeline, until you [upgrade them](docs/runbook-e2e-mvp.md#pipeline-grading).

[The grader](docs/runbook-e2e-mvp.md#how-the-grade-is-made) is uncalibrated
outside the study it came from. Validate severity and F1 on independent examples
from your own benchmark before using either to compare models.

## Technical references

- [API execution and scoring](docs/api-execution.md): model setup, runtime requirements, checkpoints, and recovery.
- [Dataset format](docs/agent-skills.md#dataset-format): case inputs and supported fields.
- [Case perturbations](docs/runbook-e2e-mvp.md#case-perturbations): how the NOHARM study generated its case variants, and the commands that reproduce it.
- [Rubric authoring rules](docs/contracts/rubric-authoring-rules.md): rubric structure and rating rules. Its scoring section (S2) covers only projects on the previous pipeline.
- [Upstream provenance](INTEGRATION.md): source versions and compatibility boundaries.

## Data privacy

Use synthetic data unless your institution approves the data, environment,
coding agent, and provider routes. Model calls can transmit case content;
project files, logs, and backups can contain protected health information (PHI).
Protect viewer access and never commit PHI. You are responsible for data handling;
the toolkit does not verify approval or provide a compliant environment. Authors
and maintainers are not responsible for unauthorized or inappropriate PHI use.

## Terminology

| Term | Meaning |
| --- | --- |
| Case | One task, acceptable solutions, optional errors, and evaluation records |
| Task | Input supplied to the evaluated model |
| Solution | Acceptable answer used to build the rubric, excluded from model inputs |
| Errors | Possible errors and their severity |
| Model response | Output from the evaluated model |

Multiple solutions are alternatives, not cumulative requirements. Bundled
prompts and harm policies are clinical; other domains need their own policies.
Legacy storage keys and flags remain supported; see
[Dataset format](docs/agent-skills.md#dataset-format).

## License

[MIT](LICENSE).
