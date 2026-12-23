# ARISEKit

[![CI](https://github.com/ARISENetwork/arisekit/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ARISENetwork/arisekit/actions/workflows/ci.yml)
[![Rubric tutorial site](https://github.com/ARISENetwork/arisekit/actions/workflows/tutorial-site.yml/badge.svg?branch=main)](https://github.com/ARISENetwork/arisekit/actions/workflows/tutorial-site.yml)

ARISEKit is a toolkit for designing and building medical AI benchmarks grounded in clinical frameworks and principles. Start with the [kit guide](docs/kits.md) to choose a workflow.

See interactive rubric designs and interfaces [here](https://arisenetwork.github.io/arisekit/).

![ARISEKit benchmark workflow](toolkits/noharmkit/docs/media/arisekit-trailer.gif)

- **NOHARMKit** includes a browser walkthrough with a prepared case, a project editor, and a grading pipeline.
- **Guided authoring** uses the [repository skills](skills/README.md) in your coding agent. The guide identifies the starting point and available evaluation support for each benchmark family.
- **Python** provides dataset loading, inference, checkpoints, scoring, and reporting. The [offline example](examples/p0-golden-path/README.md) builds and scores a two-case benchmark with a reference stub.

## Run locally

From the repository root, with Node.js 22+, Python 3.11+ and uv installed:

```sh
uv sync --project scripts/dev --locked
source scripts/dev/.venv/bin/activate
npm run bootstrap
npm run dev
```

Open the [local kit chooser](http://localhost:5190/kits). The NOHARMKit walkthrough runs without a model key. Model-backed workflows use the provider you configure.

[Getting started](docs/getting-started.md) · [Contributor checks](CONTRIBUTING.md) · [License](LICENSE)
