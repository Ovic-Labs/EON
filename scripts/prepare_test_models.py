"""Rebuild the two local synthetic test assets without distributing weights."""

import hashlib
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    # Set these before NumPy initializes the BLAS runtime.
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["OMP_NUM_THREADS"] = "1"
    sys.path.insert(0, str(ROOT / "sdks/python/src"))
    from eon_ers.catalog import FIXTURES
    from train_fixtures import train

    registry = ROOT / "tests/models/registry"
    with TemporaryDirectory() as tmp:
        pending = []
        for ref in FIXTURES:
            relative = Path(ref.model_id) / ref.version
            folder = registry / relative
            manifest = folder / "manifest.json"
            if hashlib.sha256(manifest.read_bytes()).hexdigest() != ref.manifest_pin:
                raise SystemExit(f"Unexpected manifest for {ref.model_id}")
            dst = folder / "weights.eon"
            if dst.is_symlink() or folder.resolve() != folder:
                raise SystemExit("Use a checkout without linked test assets")
            if dst.exists():
                if hashlib.sha256(dst.read_bytes()).hexdigest() != ref.pin:
                    raise SystemExit(
                        f"Refusing to replace {dst.name} for {ref.model_id}"
                    )
                continue
            train(Path(tmp), ref.modality)
            data = (Path(tmp) / "registry" / relative / dst.name).read_bytes()
            if hashlib.sha256(data).hexdigest() != ref.pin:
                raise SystemExit(
                    f"{ref.model_id} differs from its pin. Check the Python, "
                    "NumPy and CPU environment. Do not change the trust pins."
                )
            pending.append((dst, data))
        for path, data in pending:
            with path.open("xb") as out:
                out.write(data)
    print(f"Verified {len(FIXTURES)} synthetic test models")


if __name__ == "__main__":
    main()
