# Release notes

## v0.13.23

This distribution includes the Python runner, package validation, scoring, results workspace, synthetic examples, and interactive NOHARM tutorial. It omits the authoring application, generation modules and authoring skills. Use a fresh environment to avoid loading modules left over from earlier installs.

For existing SCT and CPC packages, import the scorer classes from `arisekit.evaluation.specialty`. Image scoring and packaged FHIR evaluation remain available. Install the Python package directly from the checkout. The optional tutorial has separate Node.js dependencies.

Pass your own `prompt_template` to `LLMJudge` and `MultiJudgePanel` with the placeholders `{case}`, `{expected}`, `{response}`, and `{dimensions}`. For `TrajectoryJudge`, use `{case}`, `{trajectory}`, `{answer}`, and `{criteria}`. The previous grounding scorer is unavailable in this distribution.
