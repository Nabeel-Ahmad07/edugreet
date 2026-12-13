"""Checks every Gemini key in backend/.env: can it chat, and can it make embeddings?

Run from the backend folder:  .venv\\Scripts\\python scripts\\check_gemini_keys.py
Each key makes 2 tiny calls. Keys are shown by their last 4 characters only.
Free-tier limits are per Google Cloud project, so keys from the same project share one allowance.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402


def short(err: Exception) -> str:
    msg = str(err)
    if "PerDay" in msg:
        return "daily allowance used up (resets at midnight Pacific time, 1 PM in Pakistan)"
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
        return "busy: per-minute limit reached, try again in a minute"
    if "free tier is not available" in msg:
        return "this key's project has no free tier: make the key in a new project"
    if "API_KEY_INVALID" in msg or "API key not valid" in msg:
        return "key not valid"
    if "PERMISSION_DENIED" in msg:
        return "permission denied"
    return msg[:120]


def main() -> None:
    from google import genai
    from google.genai import types

    names = ["GEMINI_API_KEY"] + [f"GEMINI_API_KEY_{n}" for n in range(2, 10)]
    values = [getattr(settings, n.lower()).strip() for n in names]
    seen, ok = set(), 0
    for name, key in zip(names, values):
        if not key:
            continue
        if key in seen:
            print(f"{name:18} ...{key[-4:]}  same key as an earlier one, skipped")
            continue
        seen.add(key)
        client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=30000))
        results = []
        for what, call in (
            ("chat", lambda: client.models.generate_content(model=settings.gemini_chat_model, contents="Reply with OK")),
            ("embeddings", lambda: client.models.embed_content(model=settings.gemini_embed_model, contents=["test"],
                                                               config=types.EmbedContentConfig(output_dimensionality=8))),
        ):
            try:
                call()
                results.append(f"{what} OK" if what == "chat" else "embeddings OK (some allowance left)")
            except Exception as e:  # noqa: BLE001
                results.append(f"{what} FAILED: {short(e)}")
        good = not any("FAILED" in r for r in results)
        ok += good
        print(f"{name:18} ...{key[-4:]}  " + " | ".join(results))
    print(f"\n{ok} of {len(seen)} key(s) fully working.")


if __name__ == "__main__":
    main()
