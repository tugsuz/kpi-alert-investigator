"""The API client against a small stand-in server on this machine. No request leaves the computer."""
import http.server
import json
import threading

import pytest

from investigator import model

ANSWER = {"content": [{"type": "text", "text": "hi"}], "stop_reason": "end_turn", "usage": {"input_tokens": 3, "output_tokens": 1}}


@pytest.fixture
def api(monkeypatch):
    """Returns (script, seen, sleeps). Each request takes the next (status, headers, body) from the script."""
    script, seen, sleeps = [], [], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append(({k.lower(): v for k, v in self.headers.items()}, body))
            status, headers, payload = script.pop(0)
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(model, "URL", f"http://127.0.0.1:{server.server_port}/v1/messages")
    monkeypatch.setattr(model.time, "sleep", sleeps.append)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1,localhost")
    yield script, seen, sleeps
    server.shutdown()


def ask(client):
    return client(model.HAIKU, "system text", [{"role": "user", "content": "hello"}], [{"name": "t", "description": "d", "input_schema": {"type": "object"}}])


def test_request_has_the_expected_shape(api):
    script, seen, _ = api
    script.append((200, {}, ANSWER))
    assert ask(model.ApiModel("test-key", effort="medium")) == ANSWER
    headers, body = seen[0]
    assert headers["x-api-key"] == "test-key" and headers["anthropic-version"] == "2023-06-01"
    assert body["model"] == "claude-haiku-5-5" and body["system"] == "system text" and body["max_tokens"] == 8000
    assert body["messages"] == [{"role": "user", "content": "hello"}] and body["tools"][0]["name"] == "t"
    assert body["output_config"] == {"effort": "medium"} and body["cache_control"] == {"type": "ephemeral"}


def test_an_optional_field_that_the_api_refuses_is_dropped_for_good(api):
    script, seen, _ = api
    script += [(400, {}, {"error": {"message": "cache_control: Extra inputs are not permitted"}}), (200, {}, ANSWER), (200, {}, ANSWER)]
    client = model.ApiModel("test-key")
    assert ask(client) == ANSWER and ask(client) == ANSWER
    assert ["cache_control" in body for _, body in seen] == [True, False, False]
    assert all("output_config" in body for _, body in seen)


def test_busy_answers_are_tried_again(api):
    script, seen, sleeps = api
    script += [(429, {"retry-after": "7"}, {}), (529, {}, {}), (200, {}, ANSWER)]
    assert ask(model.ApiModel("test-key")) == ANSWER
    assert len(seen) == 3 and sleeps == [7.0, 10]


def test_a_refused_key_stops_at_once_and_is_not_repeated_in_the_error(api):
    script, seen, sleeps = api
    script.append((401, {}, {"error": {"type": "authentication_error", "message": "invalid x-api-key"}}))
    with pytest.raises(model.Fatal) as caught:
        ask(model.ApiModel("test-key"))
    assert "401" in str(caught.value) and "test-key" not in str(caught.value) and len(seen) == 1 and sleeps == []


def test_budget():
    budget = model.Budget(0.5)
    budget.add(0.2)
    budget.check()
    budget.add(0.3)
    with pytest.raises(model.BudgetReached):
        budget.check()
