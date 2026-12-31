"""Explicit local download of the three pinned upstream research models."""

import argparse
import os
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from eon_ers.cues import SPECS, url


def verified_source(location):
    parts = urlsplit(location)
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.port not in (None, 443)
        or not parts.hostname
        or not (
            parts.hostname in {"media.githubusercontent.com", "huggingface.co"}
            or parts.hostname.endswith((".hf.co", ".huggingface.co"))
        )
    ):
        raise ValueError("Unapproved model source")
    return location


class ModelRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(
            req, fp, code, msg, headers, verified_source(newurl)
        )


def install(key, folder):
    spec = SPECS[key]
    folder.mkdir(exist_ok=True, parents=True)
    destination = folder / spec["file"]
    if destination.exists() or destination.is_symlink():
        if (
            destination.is_symlink()
            or destination.stat().st_size != spec["size"]
            or sha256(destination.read_bytes()).hexdigest() != spec["pin"]
        ):
            raise ValueError(
                "Existing artifact rejected. Review it before reinstalling."
            )
        return
    with NamedTemporaryFile(dir=folder, delete=False) as output:
        path = Path(output.name)
        try:
            digest = sha256()
            client = build_opener(ModelRedirect)
            with client.open(verified_source(url(key)), timeout=120) as response:
                if not response.url.startswith("https://"):
                    raise ValueError("Insecure redirect")
                while chunk := response.read(1024 * 1024):
                    if output.tell() + len(chunk) > spec["size"]:
                        raise ValueError("Too large")
                    digest.update(chunk)
                    output.write(chunk)
            if digest.hexdigest() != spec["pin"]:
                raise ValueError("Checksum mismatch")
            output.close()
            os.link(path, destination)
        finally:
            output.close()
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--models-dir", type=Path, default=Path("build/ers-models"))
    p.add_argument("--only", choices=list(SPECS))
    args = p.parse_args()
    for name in [args.only] if args.only else SPECS:
        install(name, args.models_dir)
        print(name, "verified", SPECS[name]["pin"])
