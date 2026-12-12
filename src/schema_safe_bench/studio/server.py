"""Serve one trusted local suite on a short-lived loopback URL."""

import json
import secrets
import sqlite3
import webbrowser
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from schema_safe_bench.check import CheckError, _load_suite, _predictions, check_suite
from schema_safe_bench.evaluation import file_sha256

_MAX_BODY = 4 * 1024 * 1024
_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src data:; font-src data:; connect-src 'self'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)


def _page() -> bytes:
    return files(__package__).joinpath("index.html").read_bytes()


def _unique(pairs: list) -> dict:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate key")
    return data


class _InputsChanged(Exception):
    """The browser and checker no longer share the same inputs."""


def build_state(suite: Path, baseline: Path, candidate: Path, *, demo: bool) -> dict:
    """Prepare the comparison and editable input maps without binding a socket."""
    spec, _ = _load_suite(suite)
    questions = {task.task_id: task.question for task in spec.tasks}
    return {
        "demo": demo,
        "questions": questions,
        "baseline": _predictions(baseline, set(questions), "baseline"),
        "candidate": _predictions(candidate, set(questions), "candidate"),
        "report": check_suite(suite, baseline, candidate),
    }


class StudioServer(ThreadingHTTPServer):
    # Browser preconnections must not block other requests. Wait for checks
    # to finish on shutdown before deleting the temporary shop directory.
    daemon_threads = False

    def __init__(self, suite: Path, baseline: Path, candidate: Path, *, demo: bool):
        self.suite = suite
        self.baseline = baseline
        self.page = _page()
        self._lock = Lock()
        self.prefix = f"/{secrets.token_urlsafe(32)}/"
        self._original = self._input_hashes()
        original_candidate = file_sha256(candidate)
        self.state = build_state(suite, baseline, candidate, demo=demo)
        if self._original != self._input_hashes() or original_candidate != file_sha256(candidate):
            raise CheckError("Inputs changed during startup. Restart Studio.")
        super().__init__(("127.0.0.1", 0), _Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"

    def handle_error(self, request, client_address) -> None:
        # The standard handler prints tracebacks for aborted connections or
        # uncaught driver errors, which can disclose private inputs.
        print("Studio could not complete a local request.", flush=True)

    def _input_hashes(self) -> tuple[str, str]:
        return file_sha256(self.suite), file_sha256(self.baseline)

    def check(self, candidate: dict) -> dict:
        # Only candidate text is editable. Paths come exclusively from the CLI.
        with self._lock, TemporaryDirectory() as directory:
            if self._original != self._input_hashes():
                raise _InputsChanged
            path = Path(directory) / "candidate.json"
            path.write_text(json.dumps(candidate), encoding="utf-8")
            report = check_suite(self.suite, self.baseline, path)
            # The checker fingerprints the normalized suite and database,
            # and verifies that the snapshot stayed static during execution.
            if (
                report["suite_sha256"] != self.state["report"]["suite_sha256"]
                or self._original != self._input_hashes()
            ):
                raise _InputsChanged
            return report


class _Handler(BaseHTTPRequestHandler):
    server: StudioServer
    timeout = 5

    def log_message(self, *args) -> None:
        # Default HTTP logs include the private session URL.
        pass

    def _send(self, status: int, payload: dict | bytes) -> None:
        if isinstance(payload, dict):
            body = json.dumps(payload).encode()
            media_type = "application/json"
        else:
            body = payload
            media_type = "text/html; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", _POLICY)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        origin = self.server.origin
        origins = self.headers.get_all("Origin")
        if self.headers.get_all("Host") != [origin.removeprefix("http://")] or (
            (self.command == "POST" or origins is not None) and origins != [origin]
        ):
            self._send(403, {"error": "Use the local Studio URL."})
            return False
        return True

    def do_GET(self) -> None:
        if not self._authorized():
            return
        if self.path == self.server.prefix:
            self._send(200, self.server.page)
        elif self.path == self.server.prefix + "state":
            self._send(200, self.server.state)
        else:
            self._send(404, {"error": "Unknown Studio path."})

    def do_POST(self) -> None:
        if not self._authorized():
            return
        if self.path != self.server.prefix + "check":
            self._send(404, {"error": "Unknown Studio path."})
            return
        if self.headers.get_content_type() != "application/json":
            self._send(415, {"error": "Expected JSON."})
            return
        lengths = self.headers.get_all("Content-Length", [])
        if (
            "Transfer-Encoding" in self.headers
            or len(lengths) != 1
            or len(lengths[0]) > 10
            or not lengths[0].isdecimal()
        ):
            self._send(400, {"error": "Expected one request length."})
            return
        size = int(lengths[0])
        if size > _MAX_BODY:
            self._send(413, {"error": "Studio accepts up to 4 MiB of JSON per check."})
            return
        try:
            raw = self.rfile.read(size)
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
            if len(raw) != size or not isinstance(data, dict) or set(data) != {"candidate"}:
                raise ValueError
            if not isinstance(data["candidate"], dict):
                raise ValueError
            report = self.server.check(data["candidate"])
        except _InputsChanged:
            self._send(409, {"error": "The fixture, suite or baseline changed. Restart Studio."})
        except CheckError as exc:
            self._send(400, {"error": str(exc)})
        except (ValueError, RecursionError):
            self._send(400, {"error": "Invalid candidate data."})
        except (OSError, sqlite3.Error):
            self._send(500, {"error": "Could not check the local fixture. Restart Studio."})
        else:
            self._send(200, {"report": report})


def serve(suite: Path, baseline: Path, candidate: Path, *, demo: bool, open_browser: bool) -> None:
    with StudioServer(suite, baseline, candidate, demo=demo) as server:
        url = server.origin + server.prefix
        print("Studio shows local questions and SQL. Keep this link private. Ctrl+C to stop.")
        print(url, flush=True)
        if open_browser:
            webbrowser.open(url)
        with suppress(KeyboardInterrupt):
            server.serve_forever()
