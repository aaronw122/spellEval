"""Find spans of an issue that noise must never touch.

Protected: fenced/indented code blocks, inline code, tracebacks and REPL lines,
URLs, and code-like tokens (identifiers, paths, numbers). Words that appear inside
any code span are protected everywhere in the prose too, so `Table` in a code block
keeps prose mentions of "Table" intact.
"""

import re

# Fences only count at line start; a mid-line "(```)" inside prose is not a code block.
FENCE = re.compile(r"^[ \t]*```.*?(?:^[ \t]*```[^\n]*$|\Z)", re.S | re.M)
INLINE = re.compile(r"`[^`\n]+`")
URL = re.compile(r"https?://\S+")
# Whole lines that are code even without fences: indented blocks, REPL, tracebacks.
CODE_LINE = re.compile(
    r"^(?:(?: {4}|\t).*|>>> .*|\.\.\. .*|\$ .*|Traceback .*|\s*File \".*|\w+(?:Error|Exception|Warning)\b.*)$",
    re.M,
)
# A token is code-like if it has anything other than letters/apostrophes, or
# internal capitals (camelCase, ALLCAPS): identifiers, paths, numbers, versions.
CODE_TOKEN = re.compile(r"\S*(?:[_./\\()\[\]{}=<>:#@*0-9]|[a-z][A-Z]|[A-Z]{2,})\S*")
WORD = re.compile(r"[A-Za-z]+")


def protected_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    for pat in (FENCE, INLINE, URL, CODE_LINE, CODE_TOKEN):
        spans += [m.span() for m in pat.finditer(text)]
    code_words = {w for s, e in spans for w in WORD.findall(text[s:e]) if len(w) > 2}
    spans += [m.span() for m in WORD.finditer(text) if m.group() in code_words]
    return merge(spans)


def merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[list[int]] = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(s, e) for s, e in out]


def is_free(spans: list[tuple[int, int]], s: int, e: int) -> bool:
    return not any(ps < e and s < pe for ps, pe in spans)


def code_chunks(text: str) -> list[str]:
    """Verbatim code every variant must still contain (fences, inline code, code lines)."""
    chunks = [m.group() for pat in (FENCE, INLINE) for m in pat.finditer(text)]
    outside = FENCE.sub("", text)
    chunks += [m.group().strip() for m in CODE_LINE.finditer(outside) if m.group().strip()]
    return chunks
