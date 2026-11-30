"""Arguments of the live checks come untyped from the UI, the assistant and MCP clients. Anything
unusable must end as a DiagnosticError (HTTP 400, or an error text for the model), never as a 500,
and before a command or a connection is started."""
import asyncio
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from app import auth, diagnostics, main, tools
from app.routes import diagnostics as route

LAN = '"192.168.1.1"'
TEXT_ARGS = [("ping", "host"), ("check_port", "host"), ("traceroute", "host"), ("dns_lookup", "name"), ("http_check", "url")]
NUMBER_ARGS = [("ping", "count"), ("check_port", "port"), ("traceroute", "maxHops")]
UNENCODABLE = ["a..b", "a" * 64]  # pass the host pattern, but have an empty / too long DNS label


@pytest.fixture()
def no_network(monkeypatch):
    """Records every attempt to start a command or reach the network, and lets none through."""
    started = []

    def blocked(name):
        def call(*args, **_kwargs):
            started.append((name, args))
            raise OSError("blocked")
        return call

    async def run(args, timeout):
        started.append(("run", args))
        return 0, "0% packet loss"

    async def connect(*args, **_kwargs):
        blocked("connect")(*args)

    def getaddrinfo(host, *_args, **_kwargs):
        name = host.decode() if isinstance(host, bytes) else host
        name.encode("idna")  # the real one does this first and raises UnicodeError
        blocked("getaddrinfo")(name)

    monkeypatch.setattr(diagnostics, "_run", run)
    monkeypatch.setattr(asyncio, "open_connection", connect)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(socket, "gethostbyaddr", blocked("gethostbyaddr"))
    return started


@pytest.fixture()
def client(temp_db, monkeypatch):
    member = {"id": "m", "role": auth.ROLE_MEMBER, "username": "mia", "totpEnabled": 1}
    monkeypatch.setattr(main.app, "dependency_overrides", {main.current_user: lambda: member})
    monkeypatch.setattr(route, "_TRACEROUTE_LIMITER", route.SlidingWindowLimiter(1000, 60))
    return TestClient(main.app, raise_server_exceptions=False)


def _post(client, tool: str, **args: str):
    """`args` are raw JSON, because httpx cannot send NaN or Infinity."""
    raw = ", ".join(f'"{key}": {value}' for key, value in args.items())
    return client.post("/api/diagnostics", content='{"tool": "%s", "args": {%s}}' % (tool, raw),
                       headers={"content-type": "application/json"})


def _assert_400(resp, started):
    assert resp.status_code == 400
    assert isinstance(resp.json()["detail"], str)
    assert started == []


@pytest.mark.parametrize("tool, arg", TEXT_ARGS)
@pytest.mark.parametrize("value", ["1", "1.5", "true", '["a"]', '{"a": 1}', "NaN", "Infinity", "0", "false", "null", "[]", "{}"])
def test_text_argument_that_is_not_text_is_400(client, no_network, tool, arg, value):
    _assert_400(_post(client, tool, **{arg: value}), no_network)


@pytest.mark.parametrize("tool, arg", NUMBER_ARGS)
@pytest.mark.parametrize("value", ["Infinity", "-Infinity", "1e999", "NaN"])
def test_non_finite_number_is_400(client, no_network, tool, arg, value):
    _assert_400(_post(client, tool, **{"host": LAN, arg: value}), no_network)


@pytest.mark.parametrize("name", UNENCODABLE)
@pytest.mark.parametrize("tool", ["ping", "check_port", "traceroute", "dns_lookup", "http_check"])
def test_name_that_dns_cannot_encode_is_400(client, no_network, tool, name):
    args = {"dns_lookup": {"name": f'"{name}"'}, "http_check": {"url": f'"http://{name}/"'},
            "check_port": {"host": f'"{name}"', "port": "80"}}.get(tool, {"host": f'"{name}"'})
    _assert_400(_post(client, tool, **args), no_network)


@pytest.mark.parametrize("name", UNENCODABLE)
def test_dns_check_with_unencodable_name_is_400(client, no_network, name):
    _assert_400(client.post("/api/diagnostics/dns", json={"names": [name]}), no_network)


@pytest.mark.parametrize("port", ["65536", "99999"])
def test_url_port_out_of_range_is_400(client, no_network, port):
    _assert_400(_post(client, "http_check", url=f'"http://192.168.1.1:{port}/"'), no_network)


@pytest.mark.parametrize("tool, args", [
    ("ping_host", {"host": 5}), ("ping_host", {"host": "192.168.1.1", "count": float("inf")}),
    ("check_port", {"host": "192.168.1.1", "port": float("inf")}), ("reverse_dns", {"ip": 5}),
    ("http_check", {"url": 5}), ("dns_lookup", {"name": "a..b"}), ("traceroute", {"host": ["x"]}),
])
def test_assistant_gets_a_readable_error_instead_of_a_python_one(temp_db, no_network, tool, args):
    result = json.loads(asyncio.run(tools.dispatch(tool, args)))
    assert set(result) == {"error"} and "ist fehlgeschlagen" not in result["error"]
    assert no_network == []


@pytest.mark.parametrize("tool, args, started", [
    ("ping", {"host": LAN, "count": '"2"'}, ("run", ["ping", "-c", "2", "-W", "2", "-n", "192.168.1.1"])),
    ("ping", {"host": LAN, "count": "1.5"}, ("run", ["ping", "-c", "1", "-W", "2", "-n", "192.168.1.1"])),
    ("ping", {"host": '" my_nas-1.lan "', "count": "null"}, ("run", ["ping", "-c", "3", "-W", "2", "-n", "my_nas-1.lan"])),
    ("check_port", {"host": '"fd00::1"', "port": '"443"'}, ("connect", ("fd00::1", 443))),
    ("dns_lookup", {"name": '"%s.lan"' % ("a" * 63)}, ("getaddrinfo", ("a" * 63 + ".lan",))),
    ("http_check", {"url": '"http://bücher.example:65535/"'}, ("getaddrinfo", ("bücher.example",))),
])
def test_usable_arguments_still_reach_the_check(client, no_network, tool, args, started):
    assert _post(client, tool, **args).status_code == 200
    assert no_network[0] == started


# --- what a checked page answers (real local server, no other target is reachable) ------------------

class _Page(BaseHTTPRequestHandler):
    location = ""
    charset = "utf-8"

    def do_GET(self):  # noqa: N802 -- http.server API
        body = b"" if self.location else b"<title>Router</title>"
        self.send_response(302 if self.location else 200)
        if self.location:
            self.send_header("Location", self.location)
        self.send_header("Content-Type", f"text/html; charset={self.charset}")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture()
def page_url(monkeypatch):
    for name in ("HTTP_PROXY", "ALL_PROXY", "http_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(diagnostics, "_is_forbidden_address", lambda address: address != "127.0.0.1")
    server = HTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("location", ["http://a..b/", "http://xn--a/", "http://127.0.0.1:99999/"])
def test_redirect_to_unusable_address_is_a_diagnostic_error(page_url, monkeypatch, location):
    monkeypatch.setattr(_Page, "location", location)
    with pytest.raises(diagnostics.DiagnosticError):
        asyncio.run(diagnostics.http_check(page_url))


@pytest.mark.parametrize("charset", ["base64", "idna", "unknown"])
def test_page_with_unusable_charset_is_read_as_utf8(page_url, monkeypatch, charset):
    monkeypatch.setattr(_Page, "charset", charset)
    result = asyncio.run(diagnostics.http_check(page_url))
    assert (result["status"], result["title"]) == (200, "Router")
