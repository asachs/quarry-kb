"""Web adapter — readable-content extraction via trafilatura.

The HTTP download lives in ``_open`` / ``_download`` so tests can override them and run
the extraction hermetically against fixture HTML. Requires the ``[web]`` extra at fetch
time.

A URL is routed here when no more specific adapter claims it, and the PDF adapter claims
only URLs that end in ``.pdf``. Plenty of PDFs are served from URLs that do not
(``arxiv.org/pdf/1706.03762``, download endpoints, DOIs): the page arrives, it is not HTML,
and extraction fails with nothing to say why. So the response is checked: if it is a PDF,
by its first bytes or its content type, it is handed to the PDF adapter.

How the page is asked for matters as much as how it is read. Python's own client announces
itself in its TLS handshake, and plenty of sites refuse it before looking at anything else.
With curl_cffi installed the request carries a browser's fingerprint instead (``[web]
impersonate``, Safari by default). When a site still refuses the page, ``[web]
preview_agents`` asks again as the Slack and iMessage link previews, which sites let
through so that shared links unfurl. The ``page fetched`` stage records how the page was
got, and every refusal on the way, so a canary shows when a site starts turning requests
away. (Both ideas come from sharp-search, https://github.com/Belluxx/sharp-search, MIT.)
"""

from __future__ import annotations

import datetime as _dt
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from quarry import capture
from quarry.adapters.base import Adapter, FetchResult
from quarry.config import WebConfig
from quarry.errors import QuarryError

TIMEOUT = 20

# Statuses that mean the site turned the request away, not that the page is missing.
# 202 and 405 are what AWS WAF answers with its challenge and its CAPTCHA.
REFUSALS = frozenset({202, 401, 403, 405, 429})
# Bot checks that answer 200: Anubis, and Akamai's.
BOT_CHECKS = (b'id="anubis_version"', b'id="sec-if-cpt-container"')
# The link previews of Slack and iMessage, as (name for the record, user agent).
PREVIEW_AGENTS = (
    ("Slack link preview", "Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)"),
    (
        "iMessage link preview",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_11_1) AppleWebKit/601.2.4 (KHTML, like Gecko) "
        "Version/9.0.1 Safari/601.2.4 facebookexternalhit/1.1 Facebot Twitterbot/1.0",
    ),
)


@dataclass
class Response:
    status: int
    body: bytes
    content_type: str
    charset: str


def refusal(response: Response) -> str | None:
    """Why the site turned the request away, or None if it answered."""
    if response.status in REFUSALS:
        return f"HTTP {response.status}"
    if response.status < 400 and any(mark in response.body[:65536] for mark in BOT_CHECKS):
        return "a bot check page"
    return None


def _curl_cffi():
    try:
        from curl_cffi import requests
    except ImportError:
        return None
    return requests


class _PdfResponse(Exception):
    """The URL served a PDF; carries its bytes to ``fetch``."""

    def __init__(self, data: bytes, content_type: str):
        super().__init__("the URL served a PDF")
        self.data = data
        self.content_type = content_type


class WebAdapter(Adapter):
    name = "web"
    _via = ""

    def matches(self, url: str) -> bool:
        return url.startswith(("http://", "https://"))

    def _settings(self) -> WebConfig:
        return getattr(self.cfg, "web", None) or WebConfig()

    # --- overridable network method --------------------------------------
    def _request(
        self, url: str, impersonate: str = "", agent: str = ""
    ) -> Response:  # pragma: no cover - network
        """One GET. ``impersonate`` names a browser for curl_cffi; ``agent`` sets the user
        agent instead; with neither, or without curl_cffi, Python's own client asks.
        Statuses of 400 and up come back as a Response, not an exception."""
        requests = _curl_cffi() if impersonate or agent else None
        if requests is not None:
            kwargs: dict = {"timeout": TIMEOUT}
            if impersonate:
                kwargs["impersonate"] = impersonate
            if agent:
                kwargs["headers"] = {"User-Agent": agent}
            r = requests.get(url, **kwargs)
            kind, _, _ = (r.headers.get("content-type") or "").partition(";")
            charset = r.charset_encoding or "utf-8"
            return Response(r.status_code, r.content, kind.strip().lower(), charset)
        req = urllib.request.Request(url, headers={"User-Agent": agent} if agent else {})
        try:
            resp = urllib.request.urlopen(req, timeout=TIMEOUT)  # noqa: S310
        except urllib.error.HTTPError as e:
            resp = e
        with resp:
            return Response(
                resp.status,
                resp.read(),
                resp.headers.get_content_type() or "",
                resp.headers.get_content_charset() or "utf-8",
            )

    def _open(self, url: str) -> tuple[bytes, str, str]:
        """``(body, content type, charset)`` of the page, asked for as ``[web]`` says.
        Sets ``self._via``: how the page was got, for the capture record."""
        settings = self._settings()
        if settings.impersonate and _curl_cffi() is not None:
            first = f"as {settings.impersonate}"
        else:
            first = "by Python's own client" + (
                " (curl_cffi is not installed)" if settings.impersonate else ""
            )
        tried: list[str] = []
        response = self._request(url, impersonate=settings.impersonate)
        why = refusal(response)
        if why is None:
            return self._answer(url, response, first, tried)
        tried.append(f"{why} {first}")
        if settings.preview_agents:
            for name, agent in PREVIEW_AGENTS:
                try:
                    other = self._request(url, agent=agent)
                except Exception as e:  # noqa: BLE001 - one agent failing is not the end
                    tried.append(f"{capture.error_detail(e)} as the {name}")
                    continue
                why = refusal(other)
                # Some sites answer the agents they don't serve with an empty page.
                if why is None and other.status < 400 and other.body.strip():
                    return self._answer(url, other, f"as the {name}", tried)
                tried.append(f"{why or f'HTTP {other.status} or an empty page'} as the {name}")
        hint = (
            ""
            if settings.preview_agents
            else "; [web] preview_agents = true asks again as a link preview"
        )
        raise QuarryError(f"web: the site refused the page ({'; '.join(tried)}{hint}): {url}")

    def _answer(self, url: str, response: Response, how: str, tried: list[str]):
        if response.status >= 400:
            raise QuarryError(f"web: HTTP {response.status} {how}: {url}")
        self._via = how + (f", after {'; '.join(tried)}" if tried else "")
        return response.body, response.content_type, response.charset

    def _download(self, url: str) -> str:
        data, content_type, charset = self._open(url)
        if data[:1024].lstrip().startswith(b"%PDF-") or content_type == "application/pdf":
            raise _PdfResponse(data, content_type)
        return data.decode(charset, errors="replace")

    def _as_pdf(self, url: str, response: _PdfResponse) -> FetchResult:
        from quarry.adapters.pdf import PdfAdapter

        pdf = PdfAdapter()
        pdf.cfg = self.cfg
        with tempfile.NamedTemporaryFile(suffix=".pdf") as fh:
            fh.write(response.data)
            fh.flush()
            result = pdf.from_path(url, Path(fh.name))
        kind = response.content_type or "no content type"
        result.stages.insert(
            0,
            capture.stage(
                "page fetched",
                capture.OK,
                f"{len(response.data):,} bytes; the URL served a PDF ({kind}), "
                "so it was read as one" + (f"; fetched {self._via}" if self._via else ""),
                **({"via": self._via} if self._via else {}),
            ),
        )
        return result

    # --- extraction (pure; needs the [web] extra) ------------------------
    def _extract(self, html: str, url: str) -> tuple[str, dict]:
        try:
            import trafilatura
        except ImportError as e:
            raise QuarryError(
                "web adapter needs the [web] extra (pip install 'quarry-kb[web]')"
            ) from e

        content = trafilatura.extract(html, url=url, include_comments=False) or ""
        if not content.strip():
            raise QuarryError(f"web adapter could not extract readable content from: {url}")

        title = author = date = None
        try:
            md = trafilatura.extract_metadata(html)
            if md is not None:
                title = getattr(md, "title", None)
                author = getattr(md, "author", None)
                date = getattr(md, "date", None)
        except Exception:  # noqa: BLE001 - metadata is best-effort
            pass

        host = urllib.parse.urlparse(url).netloc
        meta = {
            "title": title or host or url,
            "author": author or "unknown",
            "date": date or _dt.date.today().isoformat(),
            "url": url,
            "source_id": host or url,
        }
        return content, meta

    # --- contract --------------------------------------------------------
    def fetch(self, url: str) -> FetchResult:
        self._via = ""
        try:
            html = self._download(url)
        except _PdfResponse as response:
            return self._as_pdf(url, response)
        content, meta = self._extract(html, url)
        stages = [
            capture.stage(
                "page fetched",
                capture.OK,
                f"{len(html):,} characters of HTML"
                + (f", fetched {self._via}" if self._via else ""),
                **({"via": self._via} if self._via else {}),
            ),
            capture.stage(
                "article text",
                capture.OK if len(content.strip()) >= 200 else capture.EMPTY,
                f"{len(content):,} characters extracted"
                + (
                    ""
                    if len(content.strip()) >= 200
                    else " (a block, consent or script-only page?)"
                ),
            ),
        ]
        return FetchResult(content=content, metadata=meta, stages=stages)
