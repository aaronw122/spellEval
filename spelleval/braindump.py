"""Rewrite an issue as a rambling voice-dictated brain dump, keeping all facts and code.

An LLM does the rewrite; code-level content is then checked verbatim and the rewrite
is retried with the missing items listed if anything was lost or altered.
"""

import re

import anthropic
from anthropic.types import MessageParam

from spelleval.llm import endpoint_env
from spelleval.protect import CODE_TOKEN, FENCE, code_chunks

MODEL = "claude-sonnet-5-5"

# A real dictated prompt from a software project, used as the style example.
STYLE_EXAMPLES = """\
I think something more like so we can give one thread like authoritative state authoritative control over the state. So if a client is saying hey change change this, we are able to deny it if it's incorrect.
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
    env = endpoint_env()
    return anthropic.Anthropic(
        base_url=env.get("ANTHROPIC_BASE_URL"),
        api_key=env.get("ANTHROPIC_API_KEY"),
        auth_token=env.get("ANTHROPIC_AUTH_TOKEN"),
    )


def required_items(text: str) -> list[str]:
    """Strings that must survive verbatim: code chunks plus code-like prose tokens."""
    text = speakable(text)
    items = code_chunks(text)
    prose = FENCE.sub("", text)
    items += [t.strip(".,;:!?\"'()") for t in CODE_TOKEN.findall(prose)]
    # Markdown emphasis like "**Expected" is formatting, not code; speech drops it.
    items = [i for i in items if not i.strip("*_").isalpha()]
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
