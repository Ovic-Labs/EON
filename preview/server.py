"""Loopback-only same-origin REST transport for ERS preview."""

import argparse
import io
import json
import logging
import os
import re
import socket
from collections import deque
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore, Event, Lock, Thread
from time import perf_counter
from uuid import uuid4

from eon_ers import __version__
from eon_ers.errors import InvalidInputError
from eon_ers.wire import parse

from .engine import KINDS, MAX_BYTES, Engine, Problem
from .transport import RequestInput, Streams

STATIC = Path(__file__).with_name("web")
FILES = {
    "/": ("index.html", "text/html"),
    "/stream.js": ("stream.js", "text/javascript"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/recorder.js": ("recorder.js", "text/javascript"),
}


class Server(ThreadingHTTPServer):
    daemon_threads = False
    # HTTPServer enables SO_REUSEADDR by default. On Windows that can allow two
    # live listeners on the same address and route requests to the wrong one.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, port, engine, *, memory=None):
        self.memory = memory
        self.instance = uuid4().hex
        self.engine = engine
        self.slots = BoundedSemaphore(12)
        self.upload = BoundedSemaphore(1)
        self.rate_lock = Lock()
        self.calls = deque()
        self.streams = Streams()
        self.stopping = Event()
        self.receiving = None
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"

    def process_request(self, request, address):
        if not self.slots.acquire(False):
            self.shutdown_request(request)
            return
        request.settimeout(6)
        try:
            super().process_request(request, address)
        except Exception:
            self.slots.release()
            raise

    def service_actions(self):
        with self.rate_lock:
            self.streams.prune()
        if self.memory:
            self.memory.prune()

    def server_close(self):
        self.stopping.set()
        with self.rate_lock:
            self.receiving = None
            self.streams.sessions.clear()
            if self.engine:
                with self.engine.lock:
                    if self.engine.job:
                        self.engine.job["ctx"].cancel.set()
        super().server_close()
        if self.memory:
            self.memory.close()

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def handle_error(self, *args):
        logging.getLogger("ers.preview").warning("Connection interrupted")


class Handler(BaseHTTPRequestHandler):
    server_version = "ERS"
    sys_version = ""

    def setup(self):
        super().setup()
        self.rfile.close()
        self.rfile = io.BufferedReader(
            RequestInput(self.connection, self.server.stopping)
        )

    def log_message(self, *args):
        pass

    def send_error(self, code, *args):
        self.reply(code, dict(error="BAD_REQUEST"))

    def reply(self, status, value, kind="application/json"):
        self.connection.settimeout(6)
        started = perf_counter()
        if type(value) is dict and "error" in value and status >= 400:
            key = getattr(self, "request_id", None)
            value.update(
                id=key,
                status="INVALID_AUDIO"
                if value.get("error") == "INVALID_AUDIO"
                else {
                    408: "TIMEOUT",
                    409: "CANCELLED" if value["error"] == "CANCELLED" else "CONFLICT",
                    415: "UNSUPPORTED_MEDIA",
                    422: "INVALID_INPUT",
                    503: "EMS_UNAVAILABLE"
                    if value["error"] == "EMS_UNAVAILABLE"
                    else "MODEL_UNAVAILABLE",
                }.get(status, "PROCESSING_ERROR" if status >= 500 else "INVALID_INPUT"),
            )
        raw = (
            value
            if type(value) is bytes
            else json.dumps(value, allow_nan=False, separators=(",", ":")).encode()
        )
        serialization = 1000 * (perf_counter() - started)
        self.send_response(status)
        if (
            status == 200
            and self.command == "POST"
            and self.server.memory
            and self.path in ("/api/infer", "/api/stream/infer")
            and value.get("mode") == "EXPERIMENTAL_CUES"
            and value["estimate"]["status"] == "SUCCESS"
        ):
            ticket = self.server.memory.issue(raw)
            if ticket:
                self.send_header("X-ERS-Observation", ticket)
        if hasattr(self, "received"):
            total = 1000 * (perf_counter() - self.received)
            self.send_header(
                "Server-Timing",
                f"serialize;dur={serialization:.4f}, handler;dur={total:.4f}",
            )
            if getattr(self, "request_id", None):
                self.send_header("X-Request-ID", self.request_id)
                logging.getLogger("ers.preview").info(
                    json.dumps(dict(id=self.request_id, http=status, handler_ms=total))
                )
        for k, v in {
            "Content-Type": kind + "; charset=utf-8",
            "Content-Length": str(len(raw)),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(self), microphone=(self)",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
            "Cross-Origin-Resource-Policy": "same-origin",
        }.items():
            self.send_header(k, v)
        if self.command == "HEAD" and status == 200:
            self.send_header("Allow", "HEAD, POST")
            self.send_header("X-ERS-Instance", self.server.instance)
            self.send_header("X-ERS-Audio", "wav,flac")
        self.end_headers()
        if self.command == "HEAD":
            return
        self.wfile.write(raw)
        if status >= 400 and getattr(self, "command", None) == "POST":
            # Avoid a TCP reset on Windows when rejecting a header before reading its body.
            try:
                self.connection.shutdown(socket.SHUT_WR)
                # The buffered input uses its own upload deadline. Drain only
                # unread kernel bytes here, bounded by both time and body size.
                end = perf_counter() + 0.2
                remaining = MAX_BYTES
                while remaining > 0:
                    timeout = end - perf_counter()
                    if timeout <= 0:
                        break
                    self.connection.settimeout(timeout)
                    chunk = self.connection.recv(min(65536, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            except OSError:
                pass

    def do_GET(self):
        self.received = perf_counter()
        try:
            srv = self.server
            if (
                self.headers.get_all("Host") != [srv.host]
                or self.headers.get("Origin", "http://" + srv.host)
                != "http://" + srv.host
                or self.headers.get("Sec-Fetch-Site")
                not in (None, "none", "same-origin")
            ):
                raise Problem(403, "ORIGIN")
            if any(
                len(self.headers.get_all(h, [])) > 1
                for h in (
                    "Origin",
                    "X-ERS",
                    "X-Request-ID",
                    "X-Parts",
                    "X-ERS-Stream",
                    "X-ERS-Observation",
                    "X-ERS-Pair",
                    "Sec-Fetch-Site",
                    "Content-Length",
                    "X-Time-Us",
                    "Content-Type",
                )
            ):
                raise Problem(400, "BAD_REQUEST")
            if (
                "Transfer-Encoding" in self.headers
                or "Content-Encoding" in self.headers
                or (
                    self.command != "POST"
                    and self.headers.get("Content-Length", "0") != "0"
                )
            ):
                raise Problem(400, "BAD_REQUEST")
            if self.command == "GET" and self.path in FILES:
                name, kind = FILES[self.path]
                self.reply(200, (STATIC / name).read_bytes(), kind)
                return
            if self.headers.get("X-ERS") != "preview-v1":
                raise Problem(403, "ORIGIN")
            if self.command == "HEAD":
                if self.path != "/api/infer" or "audio" not in srv.engine.models:
                    raise Problem(404, "NOT_FOUND")
                self.reply(200, b"")
                return
            key = self.headers.get("X-Request-ID", "")
            if self.command == "GET":
                if self.path == "/api/health":
                    data = dict(
                        srv.engine.health(key),
                        protocol="preview-v1",
                        instance=srv.instance,
                    )
                elif self.path == "/api/diagnostics":
                    data = srv.engine.diagnostics
                else:
                    raise Problem(404, "NOT_FOUND")
            else:
                if self.headers.get("Origin") != "http://" + srv.host:
                    raise Problem(403, "ORIGIN")
                if not re.fullmatch("[a-f0-9]{32}", key):
                    raise Problem(400, "INVALID_ID")
                # Rebuild the header from a number, preserving leading zeros.
                self.request_id = f"{int(key, 16):032x}"
                self.stream = self.headers.get("X-ERS-Stream")
                if self.path == "/api/memory":
                    if not srv.memory:
                        raise Problem(404, "NOT_FOUND")
                    if (
                        self.stream is not None
                        or self.headers.get("Content-Length", "0") != "0"
                    ):
                        raise Problem(400, "BAD_REQUEST")
                    data = srv.memory.save(
                        self.headers.get("X-ERS-Pair", ""),
                        self.headers.get("X-ERS-Observation", ""),
                        __version__,
                    )
                elif self.path in ("/api/stream/start", "/api/stream/stop"):
                    if self.headers.get("Content-Length", "0") != "0":
                        raise Problem(400, "BAD_REQUEST")
                    with srv.rate_lock:
                        if self.path.endswith("/start"):
                            if self.stream is not None:
                                raise Problem(400, "BAD_REQUEST")
                            data = srv.streams.start()
                        else:
                            srv.streams.check(self.stream)
                            del srv.streams.sessions[self.stream]
                            if srv.streams.owner == self.stream:
                                if srv.receiving:
                                    srv.receiving = None
                                else:
                                    try:
                                        srv.engine.control(
                                            srv.streams.request, "cancel"
                                        )
                                    except Problem as exc:
                                        if exc.code != "NO_JOB":
                                            raise
                            data = {"ok": True}
                elif self.path in ("/api/pause", "/api/resume", "/api/cancel"):
                    if self.headers.get_all("Content-Length", ["0"]) != [
                        "0"
                    ] or self.headers.get("Transfer-Encoding"):
                        raise Problem(400, "BAD_REQUEST")
                    with srv.rate_lock:
                        if self.stream != srv.streams.owner:
                            raise Problem(403, "STREAM_EXPIRED")
                        if self.path == "/api/cancel" and srv.receiving == key:
                            srv.receiving = None
                        else:
                            srv.engine.control(key, self.path[5:])
                    data = {"ok": True}
                elif self.path in ("/api/infer", "/api/stream/infer"):
                    if self.path == "/api/stream/infer" and not self.stream:
                        raise Problem(403, "STREAM_EXPIRED")
                    if self.path == "/api/infer" and self.stream is not None:
                        raise Problem(400, "BAD_REQUEST")
                    data = self.infer(key)
                else:
                    raise Problem(404, "NOT_FOUND")
            self.reply(200, data)
        except Problem as exc:
            self.reply(exc.status, dict(error=exc.code))
        except (ValueError, InvalidInputError):
            self.reply(400, dict(error="BAD_REQUEST"))
        except TimeoutError:
            self.reply(408, dict(error="TIMEOUT"))
        except OSError:
            pass
        except Exception as exc:
            logging.getLogger("ers.preview").error(
                "handler failure id=%s type=%s",
                getattr(self, "request_id", None),
                type(exc).__name__,
            )
            self.reply(500, dict(error="INTERNAL"))

    do_HEAD = do_GET
    do_POST = do_GET

    def infer(self, key):
        srv = self.server
        lengths = self.headers.get_all("Content-Length", [])
        if (
            len(lengths) != 1
            or not re.fullmatch(r"[0-9]{1,10}", lengths[0])
            or self.headers.get("Transfer-Encoding")
            or self.headers.get("Content-Type") != "application/octet-stream"
        ):
            raise Problem(400, "BAD_REQUEST")
        size = int(lengths[0])
        if size == 0 and parse(self.headers.get("X-Parts", "{}")) == {"audio": 0}:
            raise Problem(422, "INVALID_AUDIO")
        if not 0 < size <= MAX_BYTES:
            raise Problem(413, "SIZE")
        parts = parse(self.headers.get("X-Parts", ""))
        raw_stamp = self.headers.get("X-Time-Us", "0")
        if not re.fullmatch("[0-9]{1,16}", raw_stamp):
            raise Problem(400, "BAD_REQUEST")
        stamp = int(raw_stamp)
        if (
            not 0 <= stamp <= 2**53 - 1 - (4_000_000 if "audio" in parts else 0)
            or not parts
            or not set(parts) <= set(KINDS)
            or any(type(n) is not int or n <= 0 for n in parts.values())
            or sum(parts.values()) != size
        ):
            raise Problem(400, "BAD_REQUEST")
        with srv.rate_lock:
            now = perf_counter()
            while srv.calls and srv.calls[0] < now - 1:
                srv.calls.popleft()
            if self.stream:
                if set(parts) != {"audio"} or "X-Time-Us" not in self.headers:
                    raise Problem(400, "BAD_REQUEST")
                srv.streams.check(self.stream)
            if len(srv.calls) >= 8 or not srv.upload.acquire(False):
                raise Problem(429, "BUSY")
            if self.stream:
                try:
                    srv.streams.claim(self.stream, stamp)
                except Problem:
                    srv.upload.release()
                    raise
                srv.streams.owner = self.stream
                srv.streams.request = key
            srv.calls.append(now)
            srv.receiving = key
        try:
            start = perf_counter()
            payload = {}
            for k, n in parts.items():
                buf = bytearray()
                while len(buf) < n:
                    with srv.rate_lock:
                        if srv.receiving is None:
                            raise Problem(409, "CANCELLED")
                    if perf_counter() - start > 6:
                        raise Problem(408, "TIMEOUT")
                    chunk = self.rfile.read1(min(65536, n - len(buf)))
                    if not chunk:
                        raise Problem(400, "TRUNCATED")
                    buf.extend(chunk)
                payload[k] = bytes(buf)
            with srv.rate_lock:
                if srv.receiving is None:
                    raise Problem(409, "CANCELLED")
                srv.receiving = None
                ctx = srv.engine.begin(key, payload)
            received = perf_counter()
            result = srv.engine.run(key, payload, stamp, ctx, live=bool(self.stream))
            result["transport"] = dict(
                validation_ms=(start - self.received) * 1000,
                upload_ms=(received - start) * 1000,
            )
            return result
        finally:
            with srv.rate_lock:
                srv.receiving = None
                srv.streams.release()
                srv.upload.release()


def verify_startup(server):
    """Verify our own bound service over loopback, including static web and audio."""
    for method, route in [("GET", "/api/health"), ("HEAD", "/api/infer"), ("GET", "/")]:
        c = HTTPConnection(server.host, timeout=4)
        try:
            c.request(method, route, headers={"X-ERS": "preview-v1"})
            r = c.getresponse()
            body = r.read()
            if r.status != 200:
                raise RuntimeError("HTTP readiness failure")
            if route == "/api/health":
                health = json.loads(body)
                if (
                    health["instance"] != server.instance
                    or health["protocol"] != "preview-v1"
                ):
                    raise RuntimeError("Stale preview")
            elif method == "HEAD":
                if (
                    r.getheader("X-ERS-Instance") != server.instance
                    or r.getheader("X-ERS-Audio") != "wav,flac"
                ):
                    raise RuntimeError("Missing audio handler")
            elif b"/app.js" not in body:
                raise RuntimeError("Missing dashboard")
        finally:
            c.close()
    return health


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ems-url", help="Opt in to scoped EMS saves over loopback HTTPS")
    p.add_argument("--ems-ca")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument(
        "--threads", type=int, choices=range(1, 9), default=min(4, os.cpu_count() or 1)
    )
    p.add_argument("--background", type=int, nargs=3, default=(255, 255, 255))
    p.add_argument(
        "--experimental",
        action="store_true",
        help="Deprecated. Runs signal analysis without fixture inference.",
    )
    p.add_argument("--models-dir", default="build/ers-models")
    p.add_argument("--measure-only", action="store_true")
    p.add_argument("--score", type=float, default=0.75)
    p.add_argument("--nms", type=float, default=0.35)
    p.add_argument("--minimum", type=float, default=0.5)
    p.add_argument("--margin", type=float, default=0.1)
    p.add_argument("--interval-ms", type=int, default=200)
    p.add_argument("--log-metrics", action="store_true")
    args = p.parse_args()
    if args.log_metrics:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not all(0 <= c <= 255 for c in args.background):
        p.error("RGB background must use bytes")
    if not 200 <= args.interval_ms <= 5000:
        p.error("Interval must be 200 to 5000 ms")
    if not 0 <= args.port <= 65535:
        p.error("Port must be between 0 and 65535")
    try:
        srv = Server(args.port, None)
    except OSError:
        p.error(
            f"Cannot bind 127.0.0.1:{args.port}. Check the listener or choose --port. No existing service was reused."
        )
    with srv:
        engine = Engine(
            threads=args.threads,
            background=tuple(args.background),
            models_dir=None if args.measure_only else args.models_dir,
            threshold=args.score,
            nms=args.nms,
            minimum=args.minimum,
            margin=args.margin,
            interval_ms=args.interval_ms,
        )
        srv.engine = engine
        if args.ems_ca and not args.ems_url:
            engine.close()
            p.error("--ems-ca requires --ems-url")
        if args.ems_url:
            try:
                from .memory import configured

                srv.memory = configured(args.ems_url, args.ems_ca)
            except Exception as exc:
                engine.close()
                p.error(
                    f"EMS startup failed ({type(exc).__name__}). Check SDK, TLS, scoped ERS token and pairing key."
                )
        thread = Thread(target=srv.serve_forever, name="ers-loopback")
        try:
            thread.start()
            try:
                health = verify_startup(srv)
            except (OSError, ValueError, RuntimeError, KeyError) as exc:
                p.error(
                    f"Preview HTTP readiness failed ({type(exc).__name__}). Check local networking and web files."
                )
            print(f"ERS Live Preview http://{srv.host}/", flush=True)
            print(
                f"Health http://{srv.host}/api/health [{health['state']}] | audio POST http://{srv.host}/api/infer",
                flush=True,
            )
            print("Audio model", health["models"]["audio"]["stage"], flush=True)
            while thread.is_alive():
                thread.join(0.5)
            p.error("Preview listener stopped unexpectedly.")
        except KeyboardInterrupt:
            pass
        finally:
            if thread.is_alive():
                srv.shutdown()
                thread.join()
            srv.server_close()
            engine.close()
