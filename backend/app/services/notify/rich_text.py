"""The few kinds of formatting an announcement can have, written the way the editor's buttons write them:

    ## A heading        **bold**        - a bullet        1. a numbered line        [words](https://...)

Turned into HTML for emails, or taken out for the plain version. Everything else is shown exactly as typed,
and nothing in the text can add HTML of its own. src/components/FormattedText.jsx does the same in the app."""

import re
from html import escape

_LINK = r"\[([^\]\n]+)\]\((https?://[^\s)]+|mailto:[^\s)]+)\)"
_BARE = r"https?://[^\s<>\"]+"
_FORMATTED = re.compile(rf"\*\*(?P<bold>[^\n]+?)\*\*|(?P<link>{_LINK})|(?P<bare>{_BARE})")
_PLAIN = re.compile(rf"(?P<bare>{_BARE})")
_LINES = (
    ("h", re.compile(r"##\s+(.+)")),
    ("ul", re.compile(r"[-\u2022]\s+(.+)")),
    ("ol", re.compile(r"\d{1,3}[.)]\s+(.+)")),
)

LINK_STYLE = "color:#3f5292;text-decoration:underline"
_STYLES = {
    "h": "margin:22px 0 8px;font-size:18px;line-height:1.35;font-weight:bold;color:#1a2445",
    "p": "margin:0 0 16px",
    "ul": "margin:0 0 16px;padding:0 0 0 22px",
    "ol": "margin:0 0 16px;padding:0 0 0 24px",
}


def _anchor(url: str, label: str) -> str:
    return f'<a href="{escape(url)}" style="{LINK_STYLE}">{label}</a>'


def _inline(text: str, formatted: bool) -> str:
    out, at = [], 0
    for m in (_FORMATTED if formatted else _PLAIN).finditer(text):
        out.append(escape(text[at : m.start()]))
        at = m.end()
        if bare := m["bare"]:
            url = bare.rstrip(".,;:!?)'")  # the end of a sentence isn't part of the address
            out.append(_anchor(url, escape(url)) + escape(bare[len(url) :]))
        elif m["bold"]:
            out.append(f"<strong>{_inline(m['bold'], formatted)}</strong>")
        else:
            words, url = re.fullmatch(_LINK, m["link"]).groups()
            out.append(_anchor(url, escape(words)))
    return "".join(out) + escape(text[at:])


def _blocks(text: str, formatted: bool) -> list[tuple[str, list[str]]]:
    """(kind, lines): consecutive lines of one kind belong together, and an empty line ends a paragraph."""
    blocks: list[tuple[str, list[str]]] = []
    fresh = True
    for line in text.replace("\r\n", "\n").split("\n"):
        if not line.strip():
            fresh = True
            continue
        kind, content = "p", line
        for name, pattern in _LINES:
            if (formatted or name == "ul") and (m := pattern.fullmatch(line.strip())):
                kind, content = name, m[1]
        if blocks and blocks[-1][0] == kind and kind != "h" and not (kind == "p" and fresh):
            blocks[-1][1].append(content)
        else:
            blocks.append((kind, [content]))
        fresh = False
    return blocks


def to_html(text: str, *, formatted: bool = False) -> str:
    """`formatted`: the text comes from the announcement editor. Otherwise only bullets and web addresses
    are recognized."""
    out = []
    for kind, lines in _blocks(text, formatted):
        parts = [_inline(line, formatted) for line in lines]
        style = _STYLES[kind]
        if kind == "h":
            out.append(f'<h2 dir="auto" style="{style}">{parts[0]}</h2>')
        elif kind == "p":
            out.append(f'<p dir="auto" style="{style}">{"<br>".join(parts)}</p>')
        else:
            items = "".join(f'<li dir="auto" style="margin:0 0 6px">{p}</li>' for p in parts)
            out.append(f'<{kind} style="{style}">{items}</{kind}>')
    return "".join(out)


def to_plain(text: str) -> str:
    """The same words without the marks, for emails read as plain text."""

    def words(m: re.Match) -> str:
        if m["bare"]:
            return m["bare"]
        if m["bold"]:
            return _FORMATTED.sub(words, m["bold"])
        label, url = re.fullmatch(_LINK, m["link"]).groups()
        return label if label == url else f"{label} ({url.removeprefix('mailto:')})"

    lines = (re.sub(r"^\s*##\s+", "", line) for line in text.split("\n"))
    return _FORMATTED.sub(words, "\n".join(lines))
