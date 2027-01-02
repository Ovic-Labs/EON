"""Local service. Authenticated JSON only, no CORS, redirects or proxies."""

import io
import logging
import re
import socketserver
import ssl
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore, Lock
from time import perf_counter
from typing import Any
from uuid import uuid4

from ..storage import StorageError
from ..storage.ports import require
from ..storage.vault import canonical
from ..validation import EMSException, strict_json, utc
from .auth import Directory
from .contract import ARGS, GET, MAX, PREFIX, VERSION, Data, response_validator, valid
from .operations import Admission, Input
from .service import Service


def translate(code: str, op: str) -> tuple[int, str]:
    if code == "NOT_FOUND":
        kind = (
            "EPISODE"
            if "episode" in op
            else "CONTEXT"
            if op == "get_context"
            else "MEMORY"
        )
        return 404, "EMS_" + kind + "_NOT_FOUND"
    if code in (
        "STORAGE_BUSY",
        "INTEGRITY_ERROR",
        "STORAGE_UNAVAILABLE",
        "DELETION_PENDING",
    ):
        return 503, "EMS_STORAGE_UNAVAILABLE"
    if code in (
        "VERSION_CONFLICT",
        "SOURCE_CONFLICT",
        "DUPLICATE_INSIGHT",
        "STALE_EVIDENCE",
        "INVALID_TRANSITION",
        "ERASED",
    ):
        return 409, "EMS_CONFLICT_DETECTED"
    if code == "QUERY_TIMEOUT":
        return 408, "EMS_REQUEST_TIMEOUT"
    if code in ("EMS_ERS_SCHEMA_MISMATCH", "EMS_SCHEMA_VERSION_UNSUPPORTED"):
        return 400, "EMS_SCHEMA_VERSION_UNSUPPORTED"
    if code == "EMS_AUTHENTICATION_FAILED":
        return 401, code
    if code == "EMS_PERMISSION_DENIED":
        return 403, code
    if code == "EMS_RATE_LIMIT_EXCEEDED":
        return 429, code
    if code == "EMS_CURSOR_EXPIRED":
        return 410, code
    if code == "REQUEST_TOO_LARGE":
        return 413, "EMS_REQUEST_TOO_LARGE"
    if code == "EMS_INTERNAL_ERROR":
        return 500, code
    if code == "EMS_SERVICE_UNAVAILABLE":
        return 503, code
    if op == "create_memory" and code != "INVALID_REQUEST":
        return 422, "EMS_EVENT_REJECTED"
    return 400, "EMS_INVALID_REQUEST"


class Handler(BaseHTTPRequestHandler):
    server: "Server"

    def log_message(self, format: str, *args: Any) -> None:
        # Never serialize arbitrary request lines or headers to stderr.
        return

    def invoke(self) -> None:
        start = perf_counter()
        rid = uuid4().hex
        user = None
        op = ""
        http = 200
        error = None
        data = None
        self.close_connection = True
        try:
            h = self.headers
            require(
                not any(
                    len(h.get_all(k, [])) > 1
                    for k in (
                        "Host",
                        "Authorization",
                        "X-Request-ID",
                        "Content-Length",
                        "Content-Type",
                        "X-EMS-Schema",
                    )
                )
            )
            require(
                h.get("Host") == f"127.0.0.1:{self.server.server_port}"
                and "Origin" not in h
                and "Transfer-Encoding" not in h
                and "Content-Encoding" not in h
            )
            request_id = h.get("X-Request-ID", rid)
            require(re.fullmatch("[a-f0-9]{32}", request_id))
            # Rebuild the header from a number, preserving leading zeros.
            rid = f"{int(request_id, 16):032x}"
            require(
                self.path.startswith(PREFIX)
                and h.get("X-EMS-Schema", VERSION) == VERSION,
                "EMS_SCHEMA_VERSION_UNSUPPORTED",
            )
            op = self.path[len(PREFIX) :]
            require(op in ARGS and (self.command == "GET") == (op in GET))
            length = h.get("Content-Length", "0")
            require(re.fullmatch("[0-9]{1,10}", length))
            n = int(length)
            require(n <= (MAX if op == "create_memory" else 32768), "REQUEST_TOO_LARGE")
            # Consume the bounded body before rejecting a credential. Closing a socket
            # with an unread POST can reset the connection and lose the error reply.
            credentials = h.get("Authorization", "")
            if n > 32768:
                # Do not buffer large ERS envelopes for untrusted clients.
                preliminary = self.server.directory.authenticate(
                    credentials, charge=False
                )
                require(op in preliminary.permissions(), "EMS_PERMISSION_DENIED")
            raw = self.rfile.read(n)
            require(len(raw) == n)
            require(self.server.admission.finish(self.connection), "QUERY_TIMEOUT")
            self.connection.settimeout(self.server.timeout_s)
            user = self.server.directory.authenticate(credentials)
            require(op in user.permissions(), "EMS_PERMISSION_DENIED")
            q: Data = {}
            if self.command == "POST":
                require(h.get_content_type() == "application/json" and n > 0)
                q = strict_json(raw)
                if op == "create_memory" and "protocol" in q:
                    require(
                        q["protocol"] == "preview-v1", "EMS_SCHEMA_VERSION_UNSUPPORTED"
                    )
                require(valid(op, q))
            else:
                require(n == 0)
            require(
                perf_counter() - self.request_started < self.server.timeout_s,
                "QUERY_TIMEOUT",
            )
            if op != "health/live":
                require(self.server.admission.healthy, "EMS_SERVICE_UNAVAILABLE")
            require(
                user == self.server.directory.authenticate(credentials, charge=False),
                "EMS_AUTHENTICATION_FAILED",
            )
            data = self.server.service.dispatch(user, op, q, rid)
            if op == "diagnostics":
                data["runtime"] = dict(
                    self.server.admission.metrics(),
                    active=self.server.active,
                    peak=self.server.peak,
                )
        except StorageError as exc:
            http, error = translate(exc.code, op)
        except TimeoutError:
            http, error = 408, "EMS_REQUEST_TIMEOUT"
        except (
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
            OverflowError,
            EMSException,
        ):
            http, error = 400, "EMS_INVALID_REQUEST"
        except Exception:
            http, error = 500, "EMS_INTERNAL_ERROR"
        result: Data = dict(
            success=error is None,
            status="OK" if not error else "ERROR",
            data=data,
            error=error,
            request_id=rid,
            timestamp=utc(datetime.now(UTC)),
            schema_version=VERSION,
            elapsed_ms=round((perf_counter() - start) * 1000, 4),
        )
        if not valid("reply", result) or (
            data is not None and not response_validator(op).is_valid(data)
        ):
            http = 500
            result.update(
                success=False, status="ERROR", data=None, error="EMS_INTERNAL_ERROR"
            )
        body = canonical(result)
        if len(body) > 16 * 1024**2:
            http = 413
            result.update(
                success=False, status="ERROR", data=None, error="EMS_RESPONSE_TOO_LARGE"
            )
            body = canonical(result)
        self.server.admission.response(http, result["elapsed_ms"])
        logging.getLogger("eon_ems.audit").info(
            "EMS request %s %s %s %d",
            rid,
            user.identity if user else "anonymous",
            op if op in ARGS else "unknown",
            http,
        )
        self.send_response(http)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Request-ID", rid)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_error(
        self, code: int, message: str | None = None, explain: str | None = None
    ) -> None:
        # The stdlib HTML error page echoes malformed client request lines.
        self.close_connection = True
        if not getattr(self, "request_version", None):
            return
        body = canonical(
            dict(
                success=False,
                status="ERROR",
                data=None,
                error="EMS_INVALID_REQUEST",
                request_id=uuid4().hex,
                timestamp=utc(datetime.now(UTC)),
                schema_version=VERSION,
                elapsed_ms=round((perf_counter() - self.request_started) * 1000, 4),
            )
        )
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if getattr(self, "command", None) != "HEAD":
            self.wfile.write(body)

    def setup(self) -> None:
        super().setup()
        self.rfile.close()
        self.rfile = io.BufferedReader(Input(self.connection, self.server.admission))

    def handle_one_request(self) -> None:
        self.request_started = perf_counter()
        super().handle_one_request()

    do_GET = invoke
    do_POST = invoke


class Server(ThreadingHTTPServer):
    request_queue_size = 32
    daemon_threads = False
    allow_reuse_address = False

    def __init__(
        self,
        service: Service,
        directory: Directory,
        port: int = 0,
        *,
        tls: ssl.SSLContext | None = None,
        development: bool = False,
        timeout_s: int = 10,
    ):
        require(
            (tls is not None or development is True)
            and type(port) is int
            and 0 <= port <= 65535
            and type(timeout_s) is int
            and 1 <= timeout_s <= 60,
            "INVALID_CONFIG",
        )
        self.admission = Admission(timeout_s)
        self.service = service
        self.directory = directory
        self.tls = tls
        self.timeout_s = timeout_s
        self.slots = BoundedSemaphore(16)
        self.lock = Lock()
        self.active = self.peak = 0
        super().__init__(("127.0.0.1", port), Handler)

    def server_bind(self) -> None:
        # No host lookup for the sole permitted numeric loopback address.
        socketserver.TCPServer.server_bind(self)
        self.server_name = "127.0.0.1"
        self.server_port = int(self.socket.getsockname()[1])

    def service_actions(self) -> None:
        self.admission.sweep()

    def server_close(self) -> None:
        self.admission.sweep(drain=True)
        super().server_close()

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self.slots.acquire(False):
            self.admission.count("overload")
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        with self.lock:
            self.active += 1
            self.peak = max(self.active, self.peak)
        try:
            request.settimeout(self.timeout_s)
            if self.tls:
                request = self.tls.wrap_socket(
                    request, server_side=True, do_handshake_on_connect=False
                )
            if not self.admission.track(request):
                request.close()
                return
            if self.tls:
                while True:
                    request.settimeout(self.admission.remaining(request))
                    try:
                        request.do_handshake()
                        break
                    except TimeoutError:
                        continue
            super().process_request_thread(request, client_address)
        except OSError:
            self.admission.count("transport_errors")
            request.close()
            logging.getLogger("eon_ems.audit").warning("EMS transport interrupted")
        finally:
            self.admission.finish(request)
            with self.lock:
                self.active -= 1
            self.slots.release()

    def handle_error(self, request: Any, client_address: Any) -> None:
        self.admission.count("connection_errors")
        logging.getLogger("eon_ems.audit").warning("EMS connection failed")
