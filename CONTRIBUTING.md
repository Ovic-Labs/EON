# Contributing to OVIC EON

Keep code changes focused and include a regression test for behavior changes. Check the [license](LICENSE) before reusing or redistributing materials. Follow the [code of conduct](CODE_OF_CONDUCT.md). Use generated examples only. Never upload personal data, reports, credentials, models or recordings.

## Developer setup

Branch from main, keep schema changes synchronized with consumers and run the checks below. Never attach private media. Use the [security process](SECURITY.md) for confidential findings.

From the repository root use Python 3.11 or 3.12, Node 22 or 24 with npm, CMake ≥3.22, Ninja and a C++20 toolchain. Use a clean shell with no ERS_ variables. No GPU, credentials, server or model is needed.

For processing outside the developer setup, install the media extra with python -m pip install './sdks/python[media]'. The base package remains usable on its own.

Create a virtual environment with python -m venv .venv. Activate with .venv\Scripts\Activate.ps1 in PowerShell or source .venv/bin/activate in Bash.

```sh
python -m pip install -r requirements-dev.txt -r requirements-media.txt
python scripts/prepare_test_models.py
python -m build sdks/python
python -m pip install sdks/python/dist/eon_ers_python-0.6.1-py3-none-any.whl
npm ci --ignore-scripts
npm run build
cmake -S sdks/cpp -B build/cpp -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/cpp
cmake --install build/cpp --prefix build/install
```

For LLVM-MinGW put its bin on PATH for both compilation and execution and add -DCMAKE_CXX_COMPILER=clang++ at configuration. Use a new build directory when changing compilers. Set PROBE_DIR to that build directory if different from build/cpp. Use the single-configuration Ninja generator for the compatibility tests.

C++ consumers can point CMAKE_PREFIX_PATH at the install prefix, call find_package(EonERS CONFIG REQUIRED) and link eon::eon_ers. Node consumers can install the tarball produced by npm pack -w @ovic-labs/eon-ers.

```sh
ruff check sdks/python/src tests scripts
ruff format --check sdks/python/src tests scripts
mypy --strict sdks/python/src
npm run lint
npm test
ctest --test-dir build/cpp --output-on-failure
python -m pytest -q tests
python scripts/verify.py
git diff --check
```

The fixture command trains two synthetic test models locally and checks their exact hashes against the SDK pins. Use the pinned dependencies on a compatible CPU. If generation differs, check the numerical environment and keep the trust pins unchanged. Generated weights are ignored by Git. The optional preview uses separate models.

For memory service setup and tests, see the [EMS guide](ems/README.md). The offline release rehearsal and previous-build replay scripts require private build inputs and are separate from the public checks.

## Optional source preview tests on Windows

Use a fresh environment for the preview. OpenCV 5 places the measurement-only cascade detector in the headless contrib distribution. Install only the selected OpenCV wheel, as multiple distributions sharing the cv2 module can overwrite one another.

Install the [preview extras and approved models](README.md) first. Use generated engineering media only. The speech regression depends on the local SAPI voice. Run from the repository root.

```powershell
New-Item -ItemType Directory -Force build | Out-Null
Invoke-WebRequest 'https://raw.githubusercontent.com/scikit-image/scikit-image/v0.20.0/skimage/data/astronaut.png' -OutFile build/ers-nasa.png
$voice = New-Object -ComObject SAPI.SpVoice
$out = New-Object -ComObject SAPI.SpFileStream
$out.Open("$PWD\build\ers-speech.wav",3,$false)
try {
    $voice.AudioOutputStream = $out
    $voice.Speak('This is a local engineering test of audio signals.')
} finally { $out.Close() }
python -m preview.fixtures build
python -m preview.evaluate_cues
python -m preview.pressure
$env:PROBE_DIR='build/ers-full-cpp/sdks/cpp'
cmake -S . -B build/ers-full-cpp -DERS_EXAMPLES=ON -DERS_NETWORK=ON -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=clang++
cmake --build build/ers-full-cpp --parallel 4
ctest --test-dir build/ers-full-cpp --output-on-failure
cmake --install build/ers-full-cpp --prefix build/ers-full-install
cmake -S tests/integration -B build/ers-full-consumer -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=clang++ -DCMAKE_PREFIX_PATH="$PWD/build/ers-full-install"
cmake --build build/ers-full-consumer
ctest --test-dir build/ers-full-consumer --output-on-failure
npm.cmd run build
python -m pytest tests preview -q
python -m preview.benchmark_audio --threads 4 --count 100
node --test preview/stream.test.mjs
npm.cmd run lint
npm.cmd test
clang++ -std=c++20 preview/consumer.cpp -o build/consumer.exe -lwinhttp
node node_modules/typescript/bin/tsc --noEmit --module nodenext --target es2022 --types node --strict preview/consumer.mts
```

The reference digest is verified before generating the derived media. SAPI voices vary. The agreement and disagreement regression expects the test inputs to exercise those paths. Recheck evidence if using another voice. Run the following with the service on 8765, Playwright and Chromium installed. Run serially to avoid contention for the single worker. Use only generated engineering inputs.

```powershell
python -m preview.consumer_check
python -m preview.browser_check build --cues
python -m preview.browser_errors (Get-Command python).Source
python -m preview.browser_audio (Get-Command python).Source
python -m preview.browser_stream (Get-Command python).Source
```

## Example commands

Use generated fixtures only. From the repository root, set PYTHONPATH to include scripts, benchmarks and examples/python. Run `python examples/python/audio_analysis/main.py` or substitute another Python example folder. For Node 22 or 24 run `node examples/typescript/quickstart/main.mjs` after the workspace build. C++ examples run through CTest with ERS_EXAMPLES enabled.
