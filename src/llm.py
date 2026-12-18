"""Gemini wrapper: temperature 0, retry with exponential backoff, and a response cache.

Responses are cached in cache/llm_cache.json, keyed on a hash of (model, temperature,
prompt), so re-running the evaluation doesn't use up the free-tier quota. Every call's
prompt hash and status goes to cache/llm_calls.log. The API key is never logged.

Usage: python -m src.llm "Say hello in five words"
"""
import hashlib
import json
import os
import sys
import time
from datetime import datetime
from functools import lru_cache

from dotenv import load_dotenv

from src.config import (CACHE_DIR, ENV_FILE, LLM_BACKOFF_SECONDS, LLM_CACHE_FILE,
                        LLM_LOG_FILE, LLM_MAX_RETRIES, LLM_TEMPERATURE, LLM_THINKING_LEVEL,
                        LLM_TIMEOUT_SECONDS)

RETRYABLE = {429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """Raised when Gemini can't return an answer after all retries."""


@lru_cache(maxsize=1)
def _settings() -> tuple[str, str]:
    load_dotenv(ENV_FILE)
    key = os.getenv("GEMINI_API_KEY", "").strip().strip('"').strip("'")
    model = os.getenv("GEMINI_MODEL", "").strip().strip('"').strip("'")
    if not key or not model:
        raise LLMError("Set GEMINI_API_KEY and GEMINI_MODEL in .env (see .env.example).")
    return key, model


@lru_cache(maxsize=1)
def _client():
    from google import genai
    from google.genai import types
    return genai.Client(api_key=_settings()[0],
                        http_options=types.HttpOptions(timeout=LLM_TIMEOUT_SECONDS * 1000))


def model_name() -> str:
    """The Gemini model in use (from GEMINI_MODEL)."""
    return _settings()[1]


def _scrub(msg: str) -> str:
    """Remove the API key from any error text before it is printed or logged."""
    key = _settings()[0]
    return msg.replace(key, "[API_KEY]") if key else msg


def _load_cache() -> dict:
    if LLM_CACHE_FILE.exists():
        return json.loads(LLM_CACHE_FILE.read_text(encoding="utf-8"))
    return {}


def _save_cache(cache: dict) -> None:
    CACHE_DIR.mkdir(exist_ok=True)
    tmp = LLM_CACHE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(LLM_CACHE_FILE)


def _log(prompt_hash: str, status: str) -> None:
    CACHE_DIR.mkdir(exist_ok=True)
    with LLM_LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat(timespec='seconds')}\t{model_name()}\t"
                f"{prompt_hash[:16]}\t{status}\n")


def prompt_hash(prompt: str, temperature: float = LLM_TEMPERATURE) -> str:
    """Cache key for a prompt."""
    raw = json.dumps({"model": model_name(), "t": temperature, "p": prompt}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


_thinking_supported = LLM_THINKING_LEVEL is not None
_live_calls = 0  # uncached calls made by this process (for LLM_MAX_LIVE_CALLS)


def _config(temperature: float):
    """Generation config: temperature, plus a low thinking level when the model accepts it."""
    from google.genai import types
    kwargs = {"temperature": temperature}
    if _thinking_supported:
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=LLM_THINKING_LEVEL)
    return types.GenerateContentConfig(**kwargs)


def generate(prompt: str, temperature: float = LLM_TEMPERATURE, use_cache: bool = True) -> str:
    """Return Gemini's text answer for `prompt` (cached, with retry and backoff)."""
    global _thinking_supported
    from google.genai import errors

    global _live_calls
    h = prompt_hash(prompt, temperature)
    cache = _load_cache() if use_cache else {}
    if h in cache:
        _log(h, "cache_hit")
        return cache[h]

    # Public-demo guard: cap new (uncached) Gemini calls per server process.
    # Off unless LLM_MAX_LIVE_CALLS is set (e.g. as a Hugging Face Space variable).
    limit = os.getenv("LLM_MAX_LIVE_CALLS", "").strip()
    if limit.isdigit():
        if _live_calls >= int(limit):
            raise LLMError("This public demo has used its quota of new questions. The preset "
                           "demo questions still work; to try your own, run the app locally "
                           "(see the README).")
        _live_calls += 1

    delay = LLM_BACKOFF_SECONDS
    last_err = "unknown error"
    for attempt in range(1, LLM_MAX_RETRIES + 1):
        try:
            resp = _client().models.generate_content(
                model=model_name(), contents=prompt, config=_config(temperature))
            text = (resp.text or "").strip()
            if not text:
                raise LLMError("empty response (possibly blocked by safety filters)")
            _log(h, f"ok attempt={attempt}")
            if use_cache:
                cache = _load_cache()
                cache[h] = text
                _save_cache(cache)
            return text
        except errors.APIError as e:
            last_err = _scrub(f"{e.code} {e.message or e}")
            _log(h, f"error {e.code} attempt={attempt}")
            if e.code == 400 and _thinking_supported and "thinking" in str(e).lower():
                _thinking_supported = False  # model has no thinking setting: retry without it
                _log(h, "thinking_config not supported; retrying without it")
                continue
            if e.code not in RETRYABLE:
                break
        except LLMError as e:
            last_err = str(e)
            _log(h, f"error empty attempt={attempt}")
        except Exception as e:  # network errors and timeouts: retry
            last_err = _scrub(f"{type(e).__name__}: {e}")
            _log(h, f"error {type(e).__name__} attempt={attempt}")
        if attempt < LLM_MAX_RETRIES:
            time.sleep(delay)
            delay *= 2
    raise LLMError(f"Gemini call failed: {last_err}")


if __name__ == "__main__":
    print(generate(" ".join(sys.argv[1:]) or "Reply with exactly: OK"))
