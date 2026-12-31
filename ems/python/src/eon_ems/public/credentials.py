"""Local credential references. Host ACLs protect provisioned paths and parent directories."""

import os
import re
from pathlib import Path

from ..storage.ports import require
from .auth import Directory, Principal
from .contract import Data


def resolve(rows: list[Data], storage_key: bytes) -> list[Principal]:
    people = []
    for spec in rows:
        require(
            type(spec) is dict
            and set(spec)
            <= {
                "token_env",
                "token_file",
                "identity",
                "role",
                "session",
                "interaction",
                "expires",
                "consent",
                "review",
                "diagnostics",
                "delete",
            }
            and ("token_env" in spec) != ("token_file" in spec),
            "INVALID_CONFIG",
        )
        row = spec.copy()
        if "token_env" in row:
            name = row.pop("token_env")
            require(
                type(name) is str
                and re.fullmatch("[A-Za-z_][A-Za-z0-9_]{0,127}", name)
                and name.upper() != "EMS_STORAGE_KEY",
                "INVALID_CONFIG",
            )
            token = os.environ[name]
        else:
            path = Path(row.pop("token_file"))
            require(
                path.is_absolute()
                and not str(path).startswith(("//", chr(92) * 2))
                and not path.is_symlink()
                and path.is_file(),
                "INVALID_CONFIG",
            )
            with path.open("rb") as f:
                raw = f.read(131)
            require(len(raw) <= 130, "INVALID_CONFIG")
            token = raw.decode("ascii").removesuffix("\n").removesuffix("\r")
        require(token.lower() != storage_key.hex(), "INVALID_CONFIG")
        people.append(Principal.issue(token=token, **row))
    return people


def refresh(directory: Directory, rows: list[Data], key: bytes) -> None:
    try:
        new = resolve(rows, key)
        if tuple(new) != directory.entries:
            directory.replace(new)
    except Exception:
        directory.revoke_all()
        raise
