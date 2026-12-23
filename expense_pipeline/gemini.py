import hashlib
import json
import random
import time
from pathlib import Path
from typing import Callable, Optional, TypeVar

import requests

T = TypeVar("T")

MAX_ATTEMPTS = 6
MAX_SERVER_DELAY = 120
TIMEOUT_SECONDS = 90


class AiUnavailableError(Exception):
    """No usable answer for one request. The run continues and the claim goes to manual review."""


class AiConfigurationError(Exception):
    """Every request would fail the same way, for example because of a wrong API key. The run stops."""


class GeminiClient:
    """
    Keeps to the requests-per-minute limit and retries temporary failures.
    Temporary failures are HTTP 429 and 5xx, network errors, timeouts and unusable answers.
    """

    def __init__(
        self,
        api_key: str,
        model: str,
        requests_per_minute: int,
        cache_dir: Optional[Path],
        api_url: str = "https://generativelanguage.googleapis.com",
        sleep: Callable[[float], None] = time.sleep,
        log: Callable[[str], None] = print,
    ):
        self._url = f"{api_url.rstrip('/')}/v1beta/models/{model}:generateContent"
        self._headers = {"x-goog-api-key": api_key}
        self._model = model
        self._interval = 60 / requests_per_minute
        self._cache_dir = cache_dir
        self._sleep = sleep
        self._log = log
        self._next_slot = 0.0
        self._daily_quota_used_up = False

    def generate(self, request: dict, parse: Callable[[str], T]) -> T:
        cache_file = self._cache_file(request)
        if cache_file and cache_file.exists():
            try:
                return parse(cache_file.read_text(encoding="utf-8"))
            except ValueError:
                self._log("  a saved answer is damaged, asking again")

        problem = ""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            if self._daily_quota_used_up:
                raise AiUnavailableError("the daily request quota of the AI service is used up")

            server_delay = None
            self._wait_for_slot()
            try:
                response = requests.post(self._url, json=request, headers=self._headers, timeout=TIMEOUT_SECONDS)
                if response.ok:
                    answer = _read_answer(response)
                    result = parse(answer)
                    self._save(cache_file, answer)
                    return result

                self._check_status(response)
                problem = f"HTTP {response.status_code}"
                server_delay = _server_delay(response)
            except requests.RequestException as error:
                problem = f"network error ({type(error).__name__})"
            except ValueError as error:
                problem = f"unusable answer ({type(error).__name__})"

            if attempt < MAX_ATTEMPTS and not self._daily_quota_used_up:
                delay = server_delay or 2**attempt + random.random()
                self._log(f"  {problem}, attempt {attempt}/{MAX_ATTEMPTS}, trying again in {delay:.0f} s")
                self._sleep(delay)

        raise AiUnavailableError(
            f"the AI service gave no usable answer after {MAX_ATTEMPTS} attempts, last problem: {problem}"
        )

    def _wait_for_slot(self) -> None:
        wait = self._next_slot - time.monotonic()
        if wait > 0:
            self._sleep(wait)
        self._next_slot = time.monotonic() + self._interval

    def _check_status(self, response: requests.Response) -> None:
        status = response.status_code
        if status not in (408, 429) and status < 500:
            message = _error(response).get("message", "no details")
            raise AiConfigurationError(f"Gemini refused the request (HTTP {status}): {message}")
        if status == 429 and "perday" in response.text.lower():
            self._daily_quota_used_up = True

    def _cache_file(self, request: dict) -> Optional[Path]:
        if self._cache_dir is None:
            return None
        key = hashlib.sha256(f"{self._model}\n{json.dumps(request, sort_keys=True)}".encode()).hexdigest()
        return self._cache_dir / f"{key}.json"

    @staticmethod
    def _save(cache_file: Optional[Path], answer: str) -> None:
        if cache_file:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(answer, encoding="utf-8")


def _read_answer(response: requests.Response) -> str:
    try:
        parts = response.json()["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError("the answer has no content") from error
    return "".join(part.get("text", "") for part in parts if not part.get("thought"))


def _server_delay(response: requests.Response) -> Optional[float]:
    requested = response.headers.get("Retry-After") or next(
        (detail["retryDelay"] for detail in _error(response).get("details", []) if "retryDelay" in detail), None
    )
    try:
        return min(float(str(requested).rstrip("s")) + 1, MAX_SERVER_DELAY)
    except ValueError:
        return None


def _error(response: requests.Response) -> dict:
    try:
        return response.json()["error"]
    except (ValueError, KeyError, TypeError):
        return {}  # Proxies can answer with an HTML page.
