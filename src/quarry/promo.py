"""Does a post ask for a comment in return for something ("Comment GUIDE and I'll send it")?

That sentence is how a post turns readers into leads, and it is worded so regularly that a
pattern finds it. An article compiled from one should say so. In the wiki this was written
for, 75 articles rested on such a post and 32 carried no warning.
"""

from __future__ import annotations

import re

_Q = r"[\"'*«»]*"
_BAIT = re.compile(
    r"\bcomment\b(?! or dm\b)(?:\s+(?:the\s+word|with\s+the\s+word|(?:down\s+)?below|with))?"
    rf"\s*[:\-]?\s*{_Q}[\w ]{{1,30}}?{_Q}[^.\n]{{0,40}}?"
    r"(?:\b(?:i'?ll|we'?ll|i\s+will|we\s+will|to\s+(?:get|receive|grab)|and\s+get"
    r"|for\s+(?:the|a|my|our|free|access)|get\s+(?:the|a|my|access)|send|dm)\b)",
    re.I,
)
# Only the creator's own words: a page that discusses the trick, or a reader's comment, is
# not a promotion.
_SECTION = re.compile(r"^## (?:Caption|Audio transcript)[ \t]*\n(.*?)(?=^## |\Z)", re.S | re.M)
_CURLY = str.maketrans("’‘“”", "''\"\"")


def comment_bait(raw_text: str) -> str | None:
    """The asking phrase in a capture's caption or speech, or None."""
    for section in _SECTION.findall(raw_text):
        m = _BAIT.search(section.translate(_CURLY))
        if m:
            return " ".join(m.group(0).split())
    return None
