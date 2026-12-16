# ARISEKit

ARISEKit runs medical AI benchmarks from prepared cases. Use the Python library or CLI to load a dataset, evaluate responses, resume interrupted runs, and export scores. The [NOHARM rubric tutorial](https://arisenetwork.github.io/arisekit/rubric-editor/) shows how to explore an example rubric in the browser.

## Try an offline evaluation

From the repository root, use Python 3.11 or newer in a virtual environment.

```sh
python -m pip install -e .
arisekit eval demo --model stub/reference
arisekit compile
```

The reference stub returns the five expected trivia answers without a network request. Run the evaluation again to see the runner reuse completed items. Look in `results/` for the checkpoint, manifest, and scores. This example checks the software, not model performance.

## Run prepared cases

Use a Python benchmark such as [the demo](benchmarks/demo/build.py), or start with the synthetic [text](examples/p0-golden-path/authoring/benchmark-build-spec.json), [FHIR](examples/agentic-fhir-golden-path/authoring/benchmark-build-spec.json), or [image](examples/multimodal-golden-path/authoring/benchmark-build-spec.json) examples. Run `arisekit --help` for package checks, cost previews, scoring, and comparison commands. Only send data to a provider when authorized.

## Local development

Install the test dependencies with `python -m pip install -e '.[dev]'` and run `python -m pytest`. To try the tutorial locally, use Node.js 22 or newer, run `npm run bootstrap`, then `npm run dev`. Open [localhost:5190](http://127.0.0.1:5190/). The tutorial uses a fixed example and requires no model key.

This release focuses on evaluation. Older imports for case generation and the full authoring application are unavailable here. Keep an existing checkout separate when migrating saved work. See the [release notes](CHANGELOG.md) and [license](LICENSE).
