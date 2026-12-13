"""Gemini wrapper with an offline fallback.

Online (GEMINI_API_KEY set): Gemini embeddings and Gemini answers.
Offline (no key, or Gemini unavailable): local hashed embeddings and extractive answers,
so the system still runs during a demo if the free tier hits its rate limit.
"""
import hashlib
import json
import logging
import re
import time
from collections import OrderedDict

import numpy as np

from .config import settings

log = logging.getLogger("edugreet.llm")

LOCAL_EMBED_MODEL = "local-hash-768-v3"
EMBED_DIM = 768

_clients: dict[str, object] = {}
_resting: dict[tuple[str, str], float] = {}  # (key, model) -> when it may be used again


def online() -> bool:
    return bool(settings.gemini_keys)


def _get_client(key: str):
    if key not in _clients:
        from google import genai
        from google.genai import types

        _clients[key] = genai.Client(api_key=key, http_options=types.HttpOptions(
            timeout=settings.gemini_timeout_seconds * 1000))
    return _clients[key]


def embed_model_name() -> str:
    return settings.gemini_embed_model if online() else LOCAL_EMBED_MODEL


# ---------- Embeddings ----------

_TOKEN = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")


def stem(w: str) -> str:
    """Light suffix stripping so 'inventories'/'inventory' and 'teaches'/'teach' match."""
    if len(w) <= 3 or any(ch.isdigit() for ch in w):
        return w
    for suf, rep in (("ies", "y"), ("sses", "ss"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if w.endswith(suf) and not (suf == "s" and w.endswith("ss")) and len(w) - len(suf) >= 3:
            w = w[: len(w) - len(suf)] + rep
            break
    if w.endswith("e") and len(w) > 4:
        w = w[:-1]
    return w


_STANDARD = re.compile(r"\b(ias|ifrs|isa|isqm|isre|isae)\s*-?\s*(\d+)\b", re.I)


def tokenize(text: str) -> list[str]:
    # "IAS 2" becomes one term "ias2", so it is not confused with IAS 20 or a stray "2"
    text = _STANDARD.sub(lambda m: f"{m.group(1)}{m.group(2)}", text.lower())
    return [stem(t) for t in _TOKEN.findall(text)]


def _local_embed(text: str) -> list[float]:
    """Hashed bag of words and word pairs. Crude, but deterministic and free."""
    vec = np.zeros(EMBED_DIM, dtype=np.float32)
    toks = tokenize(text)
    feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
    for f in feats:
        h = int(hashlib.md5(f.encode()).hexdigest(), 16)
        vec[h % EMBED_DIM] += 1.0 if (h >> 1) % 2 else -1.0
    n = np.linalg.norm(vec)
    return (vec / n).tolist() if n else vec.tolist()


def _is_quota(msg: str) -> bool:
    return "429" in msg or "RESOURCE_EXHAUSTED" in msg


def _is_bad_key(msg: str) -> bool:
    return any(s in msg for s in ("API_KEY_INVALID", "API key not valid", "API key expired", "PERMISSION_DENIED",
                                  "UNAUTHENTICATED"))


def _is_busy(msg: str) -> bool:
    return any(s in msg for s in ("503", "UNAVAILABLE", "500", "INTERNAL"))


def _rest_seconds(msg: str) -> float:
    """How long to leave a key alone after an error. A used-up daily allowance rests for an hour."""
    if _is_bad_key(msg) or "PerDay" in msg:
        return 3600.0
    suggested = re.search(r"retry in ([\d.]+)s", msg)
    return float(suggested.group(1)) + 1 if suggested else 30.0


def _call(model: str, fn, rounds: int = 2, max_wait: float = 8.0):
    """Runs fn(client) on the first key that works.

    A key that hits its limit (or is invalid) is put to rest and the next key is tried at once, so the user
    does not wait. Only when every key is resting does it wait, up to max_wait seconds; longer waits are for
    background jobs such as indexing.
    """
    last: Exception | None = None
    for r in range(rounds):
        for n, key in enumerate(settings.gemini_keys, 1):
            if _resting.get((key, model), 0) > time.monotonic():
                continue
            try:
                return fn(_get_client(key))
            except Exception as e:
                msg, last = str(e), e
                if _is_quota(msg) or _is_bad_key(msg):
                    _resting[key, model] = time.monotonic() + _rest_seconds(msg)
                    log.warning("Gemini key %d is %s for %s, switching to the next key", n,
                                "out of quota" if _is_quota(msg) else "not valid", model)
                elif _is_busy(msg):
                    log.warning("Gemini %s is busy on key %d", model, n)
                else:
                    raise  # a real error (bad request, timeout): another key would not help
        if r < rounds - 1:
            waits = [_resting.get((k, model), 0) - time.monotonic() for k in settings.gemini_keys]
            wait = max(min(waits), 1.0)
            if wait > max_wait:
                break
            time.sleep(wait)
    raise last or RuntimeError(f"All Gemini keys are resting for {model}")


_query_cache: "OrderedDict[str, list[float]]" = OrderedDict()  # question text -> vector, saves quota on repeats
QUERY_CACHE_SIZE = 5000


def embed(texts: list[str], is_query: bool = False, background: bool = False) -> tuple[list[list[float]], str]:
    """Returns (vectors, model_name). Vectors are L2-normalised.
    background=True (indexing) waits out free-tier rate limits; live requests fail fast instead.
    A question asked before (tests, demos) reuses its vector instead of calling Gemini again."""
    if not online():
        return [_local_embed(t) for t in texts], LOCAL_EMBED_MODEL
    if is_query and len(texts) == 1:
        key = f"{settings.gemini_embed_model}|{texts[0].strip().lower()}"
        if key in _query_cache:
            _query_cache.move_to_end(key)
            return [_query_cache[key]], settings.gemini_embed_model
        vecs, model = _embed_remote(texts, True, background)
        _query_cache[key] = vecs[0]
        if len(_query_cache) > QUERY_CACHE_SIZE:
            _query_cache.popitem(last=False)
        return vecs, model
    return _embed_remote(texts, is_query, background)


def _embed_remote(texts: list[str], is_query: bool, background: bool) -> tuple[list[list[float]], str]:
    from google.genai import types

    out: list[list[float]] = []
    # The free tier counts every text in a batch as one request (100 per minute).
    size = 25
    for i in range(0, len(texts), size):
        batch = texts[i:i + size]
        resp = _call(settings.gemini_embed_model, lambda client: client.models.embed_content(
            model=settings.gemini_embed_model,
            contents=batch,
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_QUERY" if is_query else "RETRIEVAL_DOCUMENT",
                output_dimensionality=EMBED_DIM,
            ),
        ), rounds=8 if background else 2, max_wait=70.0 if background else 8.0)
        for e in resp.embeddings:
            v = np.array(e.values, dtype=np.float32)
            n = np.linalg.norm(v)
            out.append((v / n).tolist() if n else v.tolist())
    return out, settings.gemini_embed_model


# ---------- Generation ----------

class LLMUnavailable(Exception):
    pass


def generate_json(prompt: str, temperature: float = 0.2) -> dict:
    """Ask Gemini for a JSON object. Raises LLMUnavailable when offline or failing."""
    if not online():
        raise LLMUnavailable("offline mode")
    from google.genai import types

    config = types.GenerateContentConfig(temperature=temperature, response_mime_type="application/json")
    last_error = None
    models = [m for m in (settings.gemini_chat_model, settings.gemini_fallback_model) if m]
    for model in models:
        try:
            # The main model gets one try per key, then the backup model takes over without waiting.
            resp = _call(model, lambda client: client.models.generate_content(model=model, contents=prompt, config=config),
                         rounds=2 if model == models[-1] else 1)
            text = (resp.text or "").strip()
            text = re.sub(r"^```(?:json)?|```$", "", text).strip()
            return json.loads(text)
        except Exception as e:
            last_error = e
            log.warning("Gemini model %s failed: %s", model, str(e)[:160])
    raise LLMUnavailable(str(last_error))


def generate_stream(prompt: str, on_text, temperature: float = 0.2) -> str:
    """Plain-text answer, reported while it is written: on_text(text so far). Returns the whole text."""
    if not online():
        raise LLMUnavailable("offline mode")
    from google.genai import types

    config = types.GenerateContentConfig(temperature=temperature)
    models = [m for m in (settings.gemini_chat_model, settings.gemini_fallback_model) if m]
    last_error = None
    for model in models:
        def run(client):
            full = ""
            for part in client.models.generate_content_stream(model=model, contents=prompt, config=config):
                if part.text:
                    full += part.text
                    on_text(full)
            if not full.strip():
                raise RuntimeError("503 empty answer")
            return full

        try:
            return _call(model, run, rounds=2 if model == models[-1] else 1)
        except Exception as e:
            last_error = e
            log.warning("Gemini model %s failed: %s", model, str(e)[:160])
    raise LLMUnavailable(str(last_error))
