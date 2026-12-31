from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest

import subimage
from subimage import _deprecation


@dataclass
class Request:
    method: str
    path: str
    query: list[tuple[str, str]]
    headers: dict[str, str]
    body: Any


@dataclass
class Answer:
    status: int = 200
    body: Any = None
    headers: dict[str, str] = field(default_factory=dict)
    content_type: str = "application/json"
    hang_up: bool = False
    stalls: bool = False
    """Whether the server sends only half of the body, and then nothing."""
    is_silent: bool = False
    """Whether the server sends nothing at all."""


class FakeSubimage:
    """A local server that signs clients in and gives the answers that a test queues.

    The last answer in the queue repeats.
    """

    def __init__(self) -> None:
        self.requests: list[Request] = []
        self.sign_ins: list[dict[str, str]] = []
        self.answers: list[Answer] = []
        self.sign_in_answers = [
            Answer(body={"access_token": "token-1", "expires_in": 3600})
        ]
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def handle_request(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length).decode()
                url = urlsplit(self.path)
                if url.path == "/oauth2/token":
                    fake.sign_ins.append(dict(parse_qsl(raw)))
                    answer = _next(fake.sign_in_answers)
                else:
                    fake.requests.append(
                        Request(
                            self.command,
                            url.path,
                            parse_qsl(url.query, keep_blank_values=True),
                            dict(self.headers),
                            json.loads(raw) if raw else None,
                        )
                    )
                    answer = _next(fake.answers)
                if answer.hang_up:
                    self.close_connection = True
                    return
                if answer.is_silent:
                    self.wait_for_the_client()
                    return
                body = answer.body
                payload = body if isinstance(body, str) else json.dumps(body)
                self.send_response(answer.status)
                self.send_header("Content-Type", answer.content_type)
                self.send_header("Content-Length", str(len(payload.encode())))
                for name, value in answer.headers.items():
                    self.send_header(name, value)
                self.end_headers()
                if answer.stalls:
                    self.wfile.write(payload.encode()[: len(payload) // 2])
                    self.wait_for_the_client()
                    return
                self.wfile.write(payload.encode())

            def wait_for_the_client(self) -> None:
                """Return when the client gives up and closes the connection."""
                self.connection.recv(1)
                self.close_connection = True

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = handle_request

            def log_message(self, *_: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}"

    def client(self, *, max_retries: int = 3) -> subimage.Client:
        return subimage.Client(
            self.endpoint,
            "client-id",
            "client-secret",
            token_url=f"{self.endpoint}/oauth2/token",
            max_retries=max_retries,
        )


def _next(answers: list[Answer]) -> Answer:
    return answers.pop(0) if len(answers) > 1 else answers[0]


def refusal(status: int, code: str, message: str = "No.", **details: Any) -> Answer:
    return Answer(
        status,
        {
            "success": False,
            "error": code,
            "message": message,
            "details": details or None,
        },
    )


@pytest.fixture
def api() -> Iterator[FakeSubimage]:
    fake = FakeSubimage()
    thread = threading.Thread(target=fake.server.serve_forever, args=(0.01,))
    thread.start()
    yield fake
    fake.server.shutdown()
    thread.join()
    fake.server.server_close()


@pytest.fixture
def client(api: FakeSubimage) -> Iterator[subimage.Client]:
    with api.client() as client:
        yield client


@pytest.fixture(autouse=True)
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The waits between tries, which pass at once."""
    seen: list[float] = []
    monkeypatch.setattr("subimage._transport.time.sleep", seen.append)
    return seen


@pytest.fixture(autouse=True)
def forget_warnings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_deprecation, "_warned", set())
    for name in ("ENDPOINT", "CLIENT_ID", "CLIENT_SECRET", "TOKEN_URL"):
        monkeypatch.delenv(f"SUBIMAGE_{name}", raising=False)
