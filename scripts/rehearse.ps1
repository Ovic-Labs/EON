# Run in a fresh private checkout on a controlled Windows x64 build host.
# Requires PowerShell 7.4+, CPython 3.11, uv, LLVM-MinGW, Ninja, CMake, Node, npm,
# pip-audit, Gitleaks and a trusted Python 3.12 installation.
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$env:SOURCE_DATE_EPOCH = git log -1 --format=%ct
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:PROBE_DIR = 'build/p7cpp/sdks/cpp'
if (Test-Path build/p7dist) { throw 'Use a fresh checkout' }
if (git status --porcelain) { throw 'Expected a clean source tree' }
$version = python scripts/version_gate.py
New-Item -ItemType Directory -Force build/p7dist | Out-Null
Get-Date -AsUTC -Format o > build/p7timestamp.txt
uv venv --python 3.11 build/release311
uv venv --python 3.12 build/release312
$client = 'build/release311/Scripts/python.exe'
$probe = 'build/release312/Scripts/python.exe'
New-Item -ItemType Directory -Force release/sbom | Out-Null
Copy-Item -LiteralPath deployment/python311.txt,deployment/python312.txt -Destination release/sbom
uv pip install --python $client -r release/sbom/python311.txt
uv pip install --python $probe -r release/sbom/python312.txt
& $client scripts/contracts.py --check
& $client scripts/verify.py
# Preserve previous evidence outside the newly generated manifest.
if (Test-Path -LiteralPath release/verification) {
    Move-Item -LiteralPath release/verification -Destination build/prior-verification
}
& $probe scripts/prepare_test_models.py
New-Item -ItemType Directory release/verification | Out-Null
& $client -m build --no-isolation --outdir build/p7dist sdks/python
& $client -m pip download --require-hashes --only-binary=:all: -r deployment/offline311.txt -d build/p7wheels
cmake -S . -B build/p7cpp -G Ninja -DCMAKE_CXX_COMPILER=clang++.exe -DCMAKE_BUILD_TYPE=Release -DERS_EXAMPLES=ON
cmake --build build/p7cpp
ctest --test-dir build/p7cpp --output-on-failure
cmake --install build/p7cpp --prefix build/p7install
npm.cmd ci --ignore-scripts
npm.cmd run lint
npm.cmd run build
npm.cmd test
npm.cmd pack -w @ovic-labs/eon-ers --pack-destination build/p7dist
npm.cmd audit --json > release/verification/npm.json
node node_modules/typescript/bin/tsc --strict --target es2022 --module nodenext --outDir build/p7js examples/release/demo.mts
foreach ($id in '311','312') {
    $py = "build/release$id/Scripts/python.exe"
    uv pip install --python $py --no-deps "build/p7dist/eon_ers_python-$version-py3-none-any.whl"
    uv pip check --python $py
    & $py -m pytest -q tests -W error
    pip-audit --no-deps --disable-pip -r "release/sbom/python$id.txt" -f json -o "release/verification/audit$id.json"
    & $py scripts/inventory.py "release/sbom/python$id.json" build/p7dist
}
& $client scripts/bundle.py
npm.cmd publish --dry-run --ignore-scripts --offline "./release/typescript/ovic-labs-eon-ers-$version.tgz"
uvx --from twine twine check --strict "release/python/*"
& $client scripts/external.py
gitleaks dir release --redact
& $client scripts/seal.py --source HEAD
$pin = (Get-FileHash release/release-manifest.json).Hash.ToLowerInvariant()
& $client scripts/seal.py --verify $pin
