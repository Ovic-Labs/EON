"""Bundle already verified local files for private offline testing only."""

import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from seal import root, sha, verify, version

(pin,) = sys.argv[1:]
verify(pin)
target = Path("build") / f"ERS-{version}-internal-windows-x64.zip"
with ZipFile(target, "w") as archive:
    for file in sorted(root.rglob("*")):
        if file.is_file():
            archive.writestr(ZipInfo(file.as_posix()), file.read_bytes())
with ZipFile(target) as archive:
    if archive.testzip() is not None:
        raise ValueError("Corrupt offline bundle")
    for file in archive.namelist():
        if archive.read(file) != Path(file).read_bytes():
            raise ValueError(file)
print(sha(target), target)
