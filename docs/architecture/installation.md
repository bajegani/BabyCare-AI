# Installation and resource boundaries

Use a trusted Linux account and a private writable directory. Python 3.11+ is declared. The wheel was exercised on Linux with Python 3.12. The simulator has no external runtime dependencies. No camera, microphone, model, sound device or robot is needed.

## Source checkout

In the root of a complete, reviewed checkout run the following commands. The first runs without sockets. The second writes an interactive synthetic replay.

```sh
PYTHONPATH=src python3 -BS -m babycare --check
PYTHONPATH=src python3 -BS -m babycare --offline
```

Open the printed file locally. [Live dashboard and validation instructions](../../README.md) include prerequisites for loopback and the full test suite. Keep the two JSON configurations, six schemas and dashboard template intact. The source layout writes to the checkout's runtime directory.

## Disposable wheel installation

Build only from a clean disposable copy of the reviewed source list. Build tools can create working files. The following example assumes existing pip with target interpreter support, setuptools 77.0.3+ and wheel. No dependency resolution or download is required. Start at the copy's root.

```sh
set -eu
umask 077
trial=$(mktemp -d)
python3 -IB -m venv --without-pip "$trial/env"
python3 -IB -m pip --isolated --disable-pip-version-check --no-cache-dir wheel --no-index --no-deps --no-build-isolation --wheel-dir "$trial/dist" .
python3 -IB -m zipfile -l "$trial"/dist/*.whl
python3 -IB -m pip --isolated --disable-pip-version-check --no-cache-dir --python "$trial/env/bin/python" install --no-index --no-deps --no-compile "$trial"/dist/*.whl
mkdir "$trial/work"
cd "$trial/work"
"$trial/env/bin/babycare" --check
"$trial/env/bin/python" -IB -m babycare --offline
"$trial/env/bin/babycare" --seconds 30
```

During the last command inspect [the local dashboard](http://127.0.0.1:8765/). Expect a simulation banner, a progressing synthetic clock and automatic shutdown. Do not expose the port. Restricted environments can deny sockets. Use offline mode for replay.

Check that the wheel metadata identifies Mohammad Reza Rashidi and Apache-2.0. The wheel must contain the complete [license](LICENSE.md) in its distribution metadata. The source path is intentional. The publication rules allow reviewed Markdown documents in this directory.

A normal unpacked installation reads JSON and HTML from the package and creates runtime/logs and runtime/reports beneath the working directory. Start in an empty private directory outside the installation. Use a separate directory for each session. Avoid shared or writable-by-others paths. Logs rotate, but reports accumulate. Review local retention and available space.

If a resource is missing or damaged, stop and verify the source hashes or reinstall a reviewed wheel in a new disposable environment. An import can fail before argument parsing. Never substitute unreviewed working-directory resources. The Git-aware gates, test suite and independent verifier require the checkout. Editable installations, zip execution, other operating systems and concurrent writers to one directory are outside validation.
