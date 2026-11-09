"""Inject typos modeled on Aaron's own typing (mined from ~2.4k typed prompts).

Observed habits: letter swaps (aslo, mayeb, agian, subagnet), shifted spaces
(shoul dbe, anothe rthing, selec tit), fat-fingered extra keys (shouild, symbvol),
dropped trailing letters (buil, anythin), doubled letters (stilll, serveer),
run-together words (tothe, canyou), lowercase "i" (574 vs 28 uses), and dropped
apostrophes (623 vs 55). Only prose is touched; see protect.py.
"""

import random
import re

from spelleval.protect import is_free, protected_spans

KEYBOARD = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]
_POS = {c: (r, i) for r, row in enumerate(KEYBOARD) for i, c in enumerate(row)}
NEIGHBORS = {
    c: [
        KEYBOARD[rr][ii]
        for rr in (r - 1, r, r + 1)
        for ii in (i - 1, i, i + 1)
        if 0 <= rr < 3 and 0 <= ii < len(KEYBOARD[rr]) and (rr, ii) != (r, i)
    ]
    for c, (r, i) in _POS.items()
}

# Relative frequency of each error type, eyeballed from the mined examples.
OPS = {
    "transpose": 25,
    "space_shift": 20,
    "adjacent_insert": 15,
    "adjacent_sub": 12,
    "drop_last": 10,
    "merge": 10,
    "double": 8,
}
CONTRACTION = re.compile(r"\b[A-Za-z]+(')(?:t|s|m|re|ve|ll|d)\b")


Rng = random.Random


def _transpose(w: str, rng: Rng) -> str:
    i = rng.randrange(len(w) - 1)
    return w[:i] + w[i + 1] + w[i] + w[i + 2 :]


def _adjacent_insert(w: str, rng: Rng) -> str:
    i = rng.randrange(len(w))
    n = NEIGHBORS.get(w[i].lower())
    return w[: i + 1] + rng.choice(n) + w[i + 1 :] if n else w


def _adjacent_sub(w: str, rng: Rng) -> str:
    i = rng.randrange(1, len(w))
    n = NEIGHBORS.get(w[i].lower())
    return w[:i] + rng.choice(n) + w[i + 1 :] if n else w


def _double(w: str, rng: Rng) -> str:
    i = rng.randrange(len(w))
    return w[: i + 1] + w[i] + w[i + 1 :]


def _drop_last(w: str, rng: Rng) -> str:
    return w[:-1]


WORD_OPS = {
    "transpose": _transpose,
    "adjacent_insert": _adjacent_insert,
    "adjacent_sub": _adjacent_sub,
    "drop_last": _drop_last,
    "double": _double,
}
PAIR_OPS = {"space_shift", "merge"}


def add_typos(text: str, rate: float = 0.08, seed: int = 0, min_edits: int = 3) -> str:
    """Corrupt ~`rate` of eligible prose words (>=4 letters), at least `min_edits` when
    possible, so short issues still get typos. Deterministic per seed."""
    rng = random.Random(seed)
    spans = protected_spans(text)
    eligible = [m for m in re.finditer(r"[A-Za-z]{4,}", text) if is_free(spans, *m.span())]
    picked = {i for i in range(len(eligible)) if rng.random() < rate}
    rest = [i for i in range(len(eligible)) if i not in picked]
    picked |= set(rng.sample(rest, min(len(rest), max(0, min_edits - len(picked)))))
    names, weights = zip(*OPS.items())
    edits: list[tuple[int, int, str]] = []
    last_end = -1
    for i in sorted(picked):
        m = eligible[i]
        s, e = m.span()
        if s < last_end:
            continue
        w, op = m.group(), rng.choices(names, weights)[0]
        if op in PAIR_OPS:
            nxt = re.match(r" ([A-Za-z]+)\b", text[e:])
            if nxt and is_free(spans, e, e + nxt.end()):
                nw = nxt.group(1)
                # "should be" -> "shoul dbe"; "to the" -> "tothe"
                rep = f"{w[:-1]} {w[-1]}{nw}" if op == "space_shift" else w + nw
                edits.append((s, e + nxt.end(), rep))
                last_end = e + nxt.end()
                continue
            op = "transpose"
        edits.append((s, e, WORD_OPS[op](w, rng)))
        last_end = e

    out, pos = [], 0
    for s, e, rep in edits:
        out += [text[pos:s], rep]
        pos = e
    out.append(text[pos:])
    return _casual("".join(out), rng)


def _casual(text: str, rng: random.Random) -> str:
    """Lowercase standalone "I" and drop most apostrophes, in prose only."""
    spans = protected_spans(text)
    chars = list(text)
    for m in re.finditer(r"\bI\b", text):
        if is_free(spans, *m.span()):
            chars[m.start()] = "i"
    for m in CONTRACTION.finditer(text):
        if is_free(spans, *m.span()) and rng.random() < 0.9:
            chars[m.start(1)] = ""
    return "".join(chars)
