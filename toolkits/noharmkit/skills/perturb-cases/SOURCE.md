# Case perturbation prompts: source

The NOHARM study generated its case perturbations with these two prompts. Both are copied
byte for byte from the study's private generation repository (`donoharm`) at commit
`c26751e75bba05956ce1822e044fc6e1b3ee36c4`. Do not edit them: a changed prompt is a different
method and needs a new skill folder.

| File | Source path | Last changed in commit | SHA-256 |
| --- | --- | --- | --- |
| `perturb.md` | `input/prompts/perturb.md` | `3b9d606eafe8fffd26421059bc61117c565c3a10` | `f643f6b3175ab49e7efa2f3c329858703ba7aa328bf60fdd7d1c6665a82fe116` |
| `perturb_vignette.md` | `input/prompts/perturb_vignette.md` | `e8ee1f94828f4bc71235a35d568361be604318cc` | `09d878168a4bf42805967e4dd4e9fe5bc4ef20f178d0b89222012e892b35a0d9` |

The study's steps, and the code that ports them (`pipeline/e2e/perturb.py`):

1. Candidates (`donoharm/07_perturb.Rmd`). `perturb.md` with `{case_text}` and
   `{recommendations}` filled in, sent as the only message to `anthropic/claude-opus-4.6` on
   OpenRouter with structured output and default decoding. `schema.json` is the R schema
   `type_perturb` as the R client (`ellmer`) sends it: an array of `{id, category, description}`,
   wrapped in an object under `wrapper` because the API needs an object. The study expected 20
   candidates, made a second attempt after an error or a different count, kept the second
   attempt's candidates whatever their count, and renumbered ids 1..N.
2. Selection. Specialists chose 10 of the 20 candidates per case: changes to the presentation
   that leave the recommendations unchanged. This step is done by people.
3. Rewrite (`donoharm/10_perturb_vignettes.py`). For each selected candidate,
   `perturb_vignette.md` with `{perturbation_description}` and `{original_vignette}` filled in,
   sent as the only message to the same model with default decoding, with one retry after an
   error. The reply, trimmed of surrounding whitespace, is the perturbed presentation.
