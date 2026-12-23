import json

import pytest
import requests

from expense_pipeline.gemini import AiConfigurationError, AiUnavailableError, GeminiClient


def response(status, body):
    result = requests.Response()
    result.status_code = status
    result._content = (body if isinstance(body, str) else json.dumps(body)).encode()
    return result


def answer(text):
    return response(200, {"candidates": [{"content": {"parts": [{"text": text}]}}]})


@pytest.fixture
def server(monkeypatch):

    class Server:
        queue = []
        calls = 0
        waits = []

        def post(self, *args, **kwargs):
            self.calls += 1
            item = self.queue[min(self.calls, len(self.queue)) - 1]
            if isinstance(item, Exception):
                raise item
            return item

        def ask(self, cache_dir=None):
            client = GeminiClient("key", "model", 1_000_000, cache_dir, sleep=self.waits.append, log=lambda text: None)
            return client.generate({"question": 1}, int)

    fake = Server()
    fake.waits = []
    monkeypatch.setattr(requests, "post", fake.post)
    return fake


def test_retries_temporary_errors_and_unusable_answers(server):
    server.queue = [response(503, "<html>busy</html>"), requests.ConnectionError(), answer("no number"), answer("42")]

    assert server.ask() == 42
    assert server.calls == 4


def test_waits_as_long_as_the_server_asks(server):
    server.queue = [response(429, {"error": {"details": [{"retryDelay": "30s"}]}}), answer("42")]

    server.ask()

    assert 31 in server.waits


def test_gives_up_on_one_request_after_repeated_errors(server):
    server.queue = [response(503, {})]

    with pytest.raises(AiUnavailableError):
        server.ask()
    assert server.calls == 6


def test_does_not_retry_when_the_daily_quota_is_used_up(server):
    server.queue = [response(429, {"error": {"details": [{"quotaId": "GenerateRequestsPerDayPerProject"}]}})]

    with pytest.raises(AiUnavailableError, match="daily"):
        server.ask()
    assert server.calls == 1


def test_stops_the_run_when_the_key_is_wrong(server):
    server.queue = [response(400, {"error": {"message": "API key not valid."}})]

    with pytest.raises(AiConfigurationError, match="API key not valid"):
        server.ask()
    assert server.calls == 1


def test_uses_the_saved_answer_the_second_time(server, tmp_path):
    server.queue = [answer("42")]

    assert server.ask(tmp_path) == server.ask(tmp_path) == 42
    assert server.calls == 1
