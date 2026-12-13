"""Small wording helpers for messages people read."""


def plural(n: int, word: str, many: str | None = None) -> str:
    """plural(1, 'question') -> '1 question'; plural(3, 'entry', 'entries') -> '3 entries'."""
    return f"{n} {word if n == 1 else (many or word + 's')}"
