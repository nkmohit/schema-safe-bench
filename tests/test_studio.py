"""End-to-end tests on an ephemeral loopback port and synthetic shop data."""

import json
import sqlite3
from contextlib import closing
from http.client import HTTPConnection
from threading import Thread

import pytest
from typer.testing import CliRunner

from schema_safe_bench.check import check_suite
from schema_safe_bench.cli import app
from schema_safe_bench.shop import create_shop
from schema_safe_bench.studio import server


@pytest.fixture
def shop(tmp_path):
    root = tmp_path / "shop"
    create_shop(root)
    return root


def inputs(root):
    return root / "suite.yaml", root / "baseline.json", root / "candidate.json"


@pytest.fixture
def live(shop):
    with server.StudioServer(*inputs(shop), demo=False) as httpd:
        worker = Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01})
        worker.start()
        try:
            yield httpd
        finally:
            httpd.shutdown()
            worker.join()


def request(httpd, route="state", *, body=None, headers=None, method=None):
    method = method or ("GET" if body is None else "POST")
    defaults = {"Content-Type": "application/json"}
    if method == "POST":
        defaults["Origin"] = httpd.origin
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    with closing(HTTPConnection(*httpd.server_address, timeout=5)) as conn:
        path = route if route.startswith("/") else httpd.prefix + route
        conn.request(method, path, body, defaults | (headers or {}))
        response = conn.getresponse()
        assert response.getheader("Cache-Control") == "no-store"
        assert response.getheader("Access-Control-Allow-Origin") is None
        assert response.getheader("Referrer-Policy") == "no-referrer"
        data = response.read()
        if route != "":
            data = json.loads(data)
        return response.status, data


def test_local_session_exposes_only_editable_inputs_and_report(shop, live, capsys):
    assert live.server_address[0] == "127.0.0.1"
    assert live.prefix.startswith("/") and live.prefix.endswith("/") and len(live.prefix) >= 32
    page_status, html = request(live, "")
    assert page_status == 200 and b"SchemaSafeBench Studio" in html
    assert b"SELECT MAX(amount)" not in html and b"Asha" not in html
    status, state = request(live)
    assert status == 200
    assert state.keys() == {"demo", "questions", "baseline", "candidate", "report"}
    assert state["demo"] is False
    assert state["questions"]["paid"] == "How much revenue came from paid orders?"
    assert state["report"] == check_suite(*inputs(shop))
    assert "SELECT MAX(amount)" not in json.dumps(state)
    assert "Asha" not in json.dumps(state)
    files = {p: p.read_bytes() for p in shop.iterdir()}
    fixed = state["candidate"] | {"paid": state["baseline"]["paid"]}
    status, payload = request(live, "check", body={"candidate": fixed})
    assert status == 200
    assert payload.keys() == {"report"}
    assert payload["report"]["regressions"] == []
    assert payload["report"]["candidate_correct"] == 4
    assert payload["report"]["suite_sha256"] == state["report"]["suite_sha256"]
    assert "SELECT" not in json.dumps(payload)
    assert request(live)[1] == state
    assert files == {p: p.read_bytes() for p in shop.iterdir()}
    assert live.prefix not in capsys.readouterr().err


@pytest.mark.parametrize("changed", ["suite.yaml", "baseline.json", "shop.sqlite"])
def test_drift_requires_restart(live, shop, changed):
    candidate = request(live)[1]["candidate"]
    if changed == "shop.sqlite":
        with closing(sqlite3.connect(shop / changed)) as db, db:
            db.execute("INSERT INTO orders VALUES (4,'D','paid',10)")
    else:
        path = shop / changed
        path.write_text(path.read_text() + "\n")
    status, response = request(live, "check", body={"candidate": candidate})
    assert status == 409 and "restart" in response["error"].lower()


def test_only_same_origin_token_routes_and_bounded_json(live):
    for path in ["/", "/state", "../studio/server.py", "index.html"]:
        assert request(live, path)[0] == 404
    assert request(live, headers={"Host": "other.invalid"})[0] == 403
    for origin in ("null", "https://other.invalid", ""):
        headers = {"Origin": origin}
        assert request(live, headers=headers)[0] == 403
        assert request(live, "check", body={}, headers=headers)[0] == 403
    assert request(live, "other", body={})[0] == 404
    assert request(live, "check", body={}, headers={"Content-Type": "text/plain"})[0] == 415
    assert request(live, "check", body={}, headers={"Content-Length": "5000000"})[0] == 413
    assert request(live, "check", body={}, headers={"Content-Length": "-1"})[0] == 400
    assert request(live, "check", body={}, headers={"Transfer-Encoding": "chunked"})[0] == 400


def test_post_requires_explicit_origin(live):
    with closing(HTTPConnection(*live.server_address, timeout=5)) as conn:
        conn.request("POST", live.prefix + "check", b"{}", {"Content-Type": "application/json"})
        assert conn.getresponse().status == 403


def test_bad_input_does_not_leak_sql_or_bind_new_paths(live, shop, capsys, caplog):
    candidate = request(live)[1]["candidate"]
    for data in [
        b"not-json",
        b"[" * 5000 + b'"SELECT private_marker"' + b"]" * 5000,
        b'{"private_marker": ' + b"9" * 5000 + b"}",
        b'{"candidate": null}',
        b'{"candidate": {"paid": "\xff"}}',
        b'{"candidate": {}, "candidate": {}}',
        b"[]",
        {"candidate": {"secret": "SELECT private_marker"}},
        {"candidate": candidate | {"paid": ""}},
        {"candidate": candidate, "suite": str(shop)},
    ]:
        status, response = request(live, "check", body=data)
        assert status == 400 and response.keys() == {"error"}
        assert "private_marker" not in response["error"] and str(shop) not in response["error"]
    assert request(live, "check", body={"candidate": candidate})[0] == 200
    output = capsys.readouterr()
    for marker in ("private_marker", "Traceback", live.prefix):
        assert marker not in output.out + output.err + caplog.text


def test_cli_demo_and_all_paths(shop, monkeypatch):
    runner = CliRunner()
    opened, served = [], []
    monkeypatch.setattr(server.webbrowser, "open", opened.append)
    monkeypatch.setattr(server, "_page", lambda: b"Studio")
    monkeypatch.setattr(server.StudioServer, "serve_forever", lambda httpd: served.append(httpd))
    result = runner.invoke(app, ["studio"])
    assert result.exit_code == 0
    assert served[0].state["demo"] is True
    assert opened == [served[0].origin + served[0].prefix] and opened[0] in result.stdout
    suite, baseline, candidate = map(str, inputs(shop))
    args = ["studio", "--no-open", "--suite", suite]
    assert runner.invoke(app, args).exit_code == 2
    result = runner.invoke(app, [*args, "--baseline", baseline, "--candidate", candidate])
    assert result.exit_code == 0
    assert served[-1].state["demo"] is False
    assert served[-1].prefix != served[0].prefix and len(opened) == 1


def test_standalone_preview_contains_only_recorded_shop_examples(tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts/build_studio_preview.py"
    destination = tmp_path / "studio.html"
    command = [sys.executable, str(script), str(destination)]
    subprocess.run(command, cwd=tmp_path, check=True)
    page = destination.read_text(encoding="utf-8")
    assert "connect-src 'none'" in page and "127.0.0.1" not in page
    samples = json.loads(page.split('id="samples">', 1)[1].split("</script>", 1)[0])
    assert samples["original"]["report"]["regressions"] == ["paid"]
    assert samples["fixed"]["regressions"] == []
    assert samples["fixed"]["candidate_correct"] == 4
    assert samples["original"]["report"]["suite_sha256"] == samples["fixed"]["suite_sha256"]
    assert subprocess.run(command, cwd=tmp_path, capture_output=True).returncode != 0
    assert destination.read_text(encoding="utf-8") == page
