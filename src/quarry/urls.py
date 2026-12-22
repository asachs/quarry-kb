"""What a link points at, whatever form it was shared in.

One Instagram post is reachable as ``/p/<code>``, ``/reel/<code>``, ``/reels/<code>`` and
``/<user>/reel/<code>``, and every share adds a query key that changes from month to month.
Listing those keys one by one never kept up: the post's code is its identity.
"""

from __future__ import annotations

import re

# `/share/…` carries a share token, not a post code, and `/reels/audio/<id>` is a sound.
_INSTAGRAM = re.compile(
    r"instagram\.com/(?:(?!share/)[\w.]+/)?(?:p|tv|reels?(?!/audio/))/([\w-]+)", re.I
)
_YOUTUBE = re.compile(
    r"(?:youtu\.be/|youtube(?:-nocookie)?\.com/"
    r"(?:watch\?(?:[^#\s]*&)?v=|shorts/|live/|embed/))([\w-]{11})(?![\w-])",
    re.I,
)


def instagram_code(url: str) -> str | None:
    """The post code in an Instagram post, reel or IGTV link; None for any other link."""
    m = _INSTAGRAM.search(url)
    return m.group(1) if m else None


def youtube_id(url: str) -> str | None:
    """The video id in any of YouTube's link forms; None for any other link."""
    m = _YOUTUBE.search(url)
    return m.group(1) if m else None
