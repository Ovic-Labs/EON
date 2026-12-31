# Start from this source checkout. A clean environment can use python -m preview.
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
$oldPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = "$PWD\sdks\python\src"
    if ((Test-Path 'build/p7clean312/Scripts/python.exe') -and (Test-Path 'build/remdeps/cv2')) {
        $env:PYTHONPATH += ";$PWD\build\remdeps;$PWD\build\ersdeps"
        & .\build\p7clean312\Scripts\python.exe -m preview @args
    } else {
        python -m preview @args
    }
    if ($LASTEXITCODE -ne 0) {
        throw "ERS preview failed (exit $LASTEXITCODE). Check startup output above and verify preview dependencies."
    }
} finally {
    $env:PYTHONPATH = $oldPath
    Pop-Location
}
