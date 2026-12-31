"""Explicit host process. Supports supervised rotation of local bearer files."""

import logging
import os
import ssl
from pathlib import Path
from threading import Event, Thread

from ..memory import MemoryEngine, Policy
from ..storage import SQLiteStore, StorageError
from ..storage.ports import require
from ..validation import strict_json
from .auth import Directory
from .credentials import refresh, resolve
from .server import Server
from .service import Service


def launch(path: Path) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        with path.open("rb") as f:
            data = f.read(131073)
        require(len(data) <= 131072, "INVALID_CONFIG")
        cfg = strict_json(data)
        require(
            cfg.pop("version") == "1"
            and set(cfg)
            <= {
                "database",
                "port",
                "create",
                "ttl",
                "development",
                "cert",
                "key_file",
                "principals",
                "allow_uncertain",
                "rpm",
                "timeout_s",
            },
            "INVALID_CONFIG",
        )
        require(
            type(cfg.get("port", 8785)) is int
            and 0 <= cfg.get("port", 8785) <= 65535
            and type(cfg.get("timeout_s", 10)) is int
            and 1 <= cfg.get("timeout_s", 10) <= 60
            and type(cfg.get("development", False)) is bool
            and type(cfg["principals"]) is list
            and len(cfg["principals"]) <= 128,
            "INVALID_CONFIG",
        )
        key = bytes.fromhex(os.environ["EMS_STORAGE_KEY"])
        principals = resolve(cfg["principals"], key)
        directory = Directory(principals, cfg.get("rpm", 300))
        tls = None
        if "cert" in cfg or "key_file" in cfg:
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.minimum_version = ssl.TLSVersion.TLSv1_2
            tls.load_cert_chain(cfg["cert"], cfg["key_file"])
        dev = cfg.get("development", False)
        require(tls is not None or dev is True, "INVALID_CONFIG")
        policy = Policy(allow_uncertain=cfg.get("allow_uncertain", False))
        db = SQLiteStore(
            Path(cfg["database"]),
            key,
            create=cfg.get("create", False),
            ttl=cfg["ttl"],
        )
        try:
            service = Service(MemoryEngine(db, policy))
            with Server(
                service,
                directory,
                cfg.get("port", 8785),
                tls=tls,
                development=dev,
                timeout_s=cfg.get("timeout_s", 10),
            ) as server:
                require(db.health() == "AVAILABLE", "STORAGE_UNAVAILABLE")
                stop = Event()

                def maintain() -> None:
                    failures = 0
                    try:
                        while not stop.wait(1):
                            refresh(directory, cfg["principals"], key)
                            try:
                                db.maintain()
                                service.feed.trim()
                            except StorageError as exc:
                                failures += 1
                                if (
                                    exc.code
                                    not in {"STORAGE_BUSY", "STORAGE_UNAVAILABLE"}
                                    or failures >= 3
                                ):
                                    raise
                                server.admission.maintenance(False)
                                logging.warning("EMS temporarily unavailable")
                                continue
                            failures = 0
                            server.admission.maintenance(True)
                    except Exception:
                        server.admission.maintenance(False)
                        directory.revoke_all()
                        logging.error("EMS maintenance unavailable")
                        server.shutdown()

                server.admission.maintenance(True)

                th = Thread(target=maintain)
                th.start()
                try:
                    print(
                        f"EMS {'https' if tls else 'http'}://127.0.0.1:{server.server_port}/api/v1/ems/",
                        flush=True,
                    )
                    server.serve_forever(poll_interval=0.1)
                    return 1
                except KeyboardInterrupt:
                    return 0
                finally:
                    stop.set()
                    th.join()
        finally:
            db.close()
    except StorageError as exc:
        logging.error("EMS startup failed %s", exc.code)
        return 2
