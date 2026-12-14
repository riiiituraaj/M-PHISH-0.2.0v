import socket
import time

import pytest

from backend.app.collector import Target, collect, fetch
from backend.app.core.network import TargetRejected, parse_target, resolve_public


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1",
        "http://localhost",
        "http://m-phish.local",
        "http://169.254.169.254",
        "http://[::1]",
        "http://[::ffff:127.0.0.1]",
        "http://224.0.0.1",
        "http://0.0.0.0",
        "https://user:pass@example.com",
        "https://example.com:8443",
        "file:///etc/passwd",
        "http://example.com\\@127.0.0.1",
    ],
)
def test_private_and_ambiguous_targets(url):
    with pytest.raises(TargetRejected):
        parse_target(url)


def test_mixed_dns_answers_blocked(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *a, **kw: [
            (2, 1, 6, "", ("93.184.216.34", 443)),
            (2, 1, 6, "", ("10.0.0.2", 443)),
        ],
    )
    with pytest.raises(TargetRejected):
        resolve_public("https://example.com")


def test_redirect_to_private_is_blocked_before_second_fetch(monkeypatch):
    from backend.app import collector

    calls = []

    def redirect(url, deadline):
        calls.append(url)
        return None, "http://127.0.0.1/secret", {}

    monkeypatch.setattr(collector, "fetch", redirect)
    result = collect(Target(url="https://example.com"))
    assert result["availability"] == "unavailable"
    assert len(calls) == 1


def test_connection_peer_mismatch_and_numeric_pin(monkeypatch):
    from backend.app import collector

    monkeypatch.setattr(
        collector,
        "resolve_public",
        lambda _: (
            parse_target("https://example.com")[0],
            "example.com",
            ["93.184.216.34"],
        ),
    )

    class Socket:
        def getpeername(self):
            return ("127.0.0.1", 443)

        def close(self):
            pass

    destinations = []

    def connect(destination, **kw):
        destinations.append(destination)
        return Socket()

    monkeypatch.setattr(socket, "create_connection", connect)
    with pytest.raises(TargetRejected):
        fetch("https://example.com", time.monotonic() + 10)
    assert destinations == [("93.184.216.34", 443)]


def test_fetch_stops_reading_when_response_closes_socket(monkeypatch):
    from backend.app import collector

    parsed = parse_target("https://example.com")[0]
    monkeypatch.setattr(
        collector,
        "resolve_public",
        lambda _: (parsed, "example.com", ["93.184.216.34"]),
    )

    class Socket:
        closed = False

        def getpeername(self):
            return ("93.184.216.34", 443)

        def getpeercert(self):
            return {"notAfter": "Jan 01 00:00:00 2030 GMT", "issuer": ()}

        def settimeout(self, _):
            if self.closed:
                raise OSError("Socket is closed.")

        def close(self):
            self.closed = True

    sock = Socket()

    class Response:
        status = 200
        closed = False

        def getheader(self, name, default=None):
            return {
                "Content-Type": "text/html",
                "Content-Length": "16",
                "Content-Encoding": "identity",
            }.get(name, default)

        def isclosed(self):
            return self.closed

        def read(self, _):
            self.closed = True
            sock.close()
            return b"<title>x</title>"

    response = Response()

    class Connection:
        def __init__(self, *_args, **_kwargs):
            self.sock = None

        def request(self, *_args, **_kwargs):
            pass

        def getresponse(self):
            return response

        def close(self):
            sock.close()

    class TLSContext:
        def wrap_socket(self, _sock, server_hostname):
            assert server_hostname == "example.com"
            return sock

    monkeypatch.setattr(collector.socket, "create_connection", lambda *_a, **_kw: sock)
    monkeypatch.setattr(collector.http.client, "HTTPConnection", Connection)
    monkeypatch.setattr(collector.ssl, "create_default_context", TLSContext)

    html, location, metadata = collector.fetch("https://example.com/", time.monotonic() + 10)

    assert html == "<title>x</title>"
    assert location is None
    assert metadata["tls"]["available"] is True


def test_oversized_request(signed):
    response = signed.post(
        "/api/v1/investigations",
        content=b"x" * 40000,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
