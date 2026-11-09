"""Rewrite an issue as a rambling voice-dictated brain dump, keeping all facts and code.

An LLM does the rewrite; code-level content is then checked verbatim and the rewrite
is retried with the missing items listed if anything was lost or altered.
"""

import os
import re
from pathlib import Path

import anthropic
from anthropic.types import MessageParam

from spelleval.protect import CODE_TOKEN, FENCE, code_chunks

MODEL = "claude-sonnet-5-5"

# Aaron's own dictated prompts from software projects, lightly trimmed.
STYLE_EXAMPLES = """\
I think something more like so we can give one thread like authoritative state authoritative control over the state. So if a client is saying hey change change this, we are able to deny it if it's incorrect.

Okay, and instead in our scenario we are just Why are we only taking the focused windows subtree? Because the implication is that that's the only one that changes or what? like it seems like we could just take the full accessibility tree still and then parse it from there. And in storage, just store less. I I don't know. What do you think?

Okay, yeah, that doesn't make sense. I mean, obviously there are other things that we would want to check, like are we checking the song former cache? Because clearly we don't want to be re-downloading if the song former cache is available as well, like the analysis.

Okay, so can you cleanly break down like what percent what everything in the pie chart of the 10 gigabytes is storage, what all takes up for a minute. Like, is it majority the AX layer? I mean, 50 megabytes a day is a lot, but the last 14 days that's like seven hundred and fifty megabytes total. That still doesn't get us to the full, you know, ten gigs that we're using right now.

Okay, I'm also realizing that we might not want to limit it to just the tree because if you're sticking something on the tree and then if it's slightly off for another client it won't look right. I'm a little worried that that might happen since we do have that you know 10 centimeter error rate more or less. What do you think?

Should we just start with cloning the tool like for like, and then once we finish that, remove video. Or actually, I imagine removing video makes it much simpler, so maybe just clone yeah, just clone all other aspects of it other than video for now.
"""

SYSTEM = f"""\
You rewrite GitHub issue reports as if a developer dictated them out loud to a coding \
agent with voice-to-text, thinking while talking.

Voice style to imitate (real dictated prompts from this developer):
<examples>
{STYLE_EXAMPLES}</examples>

Speech habits, dense and spread through the whole text (a filler in nearly every \
sentence, several restarts per paragraph):
- fillers: "uh", "um", "ah", "like", "you know", "I mean", "so yeah"
- pauses and trailing off: "...", "hmm", "wait"
- restarts and repeated words: "it it", "we just Why are we", "so I can adjust cir adjust"
- hedges and thinking aloud: "I think", "I guess", "I don't know", "or something"
- run-on sentences, loose punctuation
- talking directly to the agent ("can you", "what do you think")

It is speech, so: never read markdown aloud (no "### Description", no "the title is"); \
no headings or bullet lists; do not add backticks or other formatting that the original \
prose did not have. Weave the title's content into the opening naturally.

Hard rules:
1. Keep EVERY fact from the issue: what is wrong, steps to reproduce, expected vs actual \
behavior, versions, any proposed fix or constraint. Do not add facts, interpretations of \
output, guesses about the cause, or solutions that are not in the original.
2. Code is pasted, not spoken. Copy every fenced code block, every `inline code` span, every \
traceback/REPL/indented code line, and every identifier, path, version number and URL \
EXACTLY, character for character. Fenced blocks stay fenced. Introduce pasted code with \
something spoken like "here's what I ran:" or "uh, this is the traceback I get".
3. Do not change what is being asked. If the original names a desired change, keep it as \
stated; if it only reports a problem, close with a generic ask like "can you take a look \
and fix this". Never spell out a solution the original did not state. You may add "what do \
you think" alongside the ask.
4. Output only the rewritten message, nothing else."""


def _client() -> anthropic.Anthropic:
    key = os.environ.get("MINT_API") or _env_file_key()
    return anthropic.Anthropic(base_url="https://api.tokenparty.net", api_key=key)


def _env_file_key() -> str:
    for line in (Path.home() / ".env").read_text().splitlines():
        if line.startswith("MINT_API="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise RuntimeError("MINT_API not set and not found in ~/.env")


def required_items(text: str) -> list[str]:
    """Strings that must survive verbatim: code chunks plus code-like prose tokens."""
    text = speakable(text)
    items = code_chunks(text)
    prose = FENCE.sub("", text)
    items += [t.strip(".,;:!?\"'()") for t in CODE_TOKEN.findall(prose)]
    return sorted({i for i in items if len(i) > 1})


def _norm(s: str) -> str:
    """Ignore CRLF vs LF and runs/trailing spaces when comparing verbatim content."""
    s = s.replace("\r\n", "\n")
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"[ \t]+", " ", s))


def missing_items(original: str, rewrite: str) -> list[str]:
    flat = _norm(rewrite)
    return [i for i in required_items(original) if _norm(i) not in flat]


FILLER = re.compile(r"\b(?:uh+|um+|ah+|hmm+|like|you know|I mean)\b|\.\.\.", re.I)
HEADING = re.compile(r"^[ \t]*#+ +|#{2,} *", re.M)
HTML_COMMENT = re.compile(r"<!--.*?-->\n?", re.S)
MIN_FILLERS_PER_100_WORDS = 4
MAX_LENGTH_RATIO = 2.5  # rewrite prose words / original prose words


def _prose_words(text: str) -> int:
    return len(FENCE.sub("", text).split())


def problems(original: str, rewrite: str) -> list[str]:
    """Feedback for the rewriter; empty means the rewrite is acceptable."""
    out = [
        f"Missing or altered (must appear verbatim): <item>{m}</item>"
        for m in missing_items(original, rewrite)
    ]
    words = _prose_words(rewrite)
    if words > MAX_LENGTH_RATIO * max(_prose_words(speakable(original)), 40):
        out.append("Far too long: speak it once in your own words; never paste the report verbatim.")
    if words and len(FILLER.findall(FENCE.sub("", rewrite))) * 100 / words < MIN_FILLERS_PER_100_WORDS:
        out.append("Too few fillers/pauses; add more uh/um/ah/like/... throughout.")
    return out


def speakable(text: str) -> str:
    """Drop issue-template HTML comments and markdown heading markers outside code fences."""
    text = text.replace("\r\n", "\n")
    out, pos = [], 0
    for m in FENCE.finditer(text):
        out += [HEADING.sub("", HTML_COMMENT.sub("", text[pos : m.start()])), m.group()]
        pos = m.end()
    out.append(HEADING.sub("", HTML_COMMENT.sub("", text[pos:])))
    return "".join(out)


def brain_dump(issue: str, attempts: int = 4) -> tuple[str, list[str]]:
    """Return (rewrite, unresolved_problems); on failure, the attempt with fewest problems."""
    client = _client()
    messages: list[MessageParam] = [
        {"role": "user", "content": f"<issue>\n{speakable(issue)}\n</issue>"}
    ]
    best: tuple[str, list[str]] | None = None
    for _ in range(attempts):
        resp = client.messages.create(
            model=MODEL, max_tokens=8000, system=SYSTEM, messages=messages
        )
        text = speakable("".join(b.text for b in resp.content if b.type == "text").strip())
        found = problems(issue, text)
        if best is None or len(found) < len(best[1]):
            best = (text, found)
        if not found:
            break
        feedback = "\n".join(found)
        messages += [
            {"role": "assistant", "content": text},
            {"role": "user", "content": f"Fix these and rewrite the whole message again:\n{feedback}"},
        ]
    assert best is not None
    return best
