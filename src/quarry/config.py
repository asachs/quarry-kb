"""Configuration — the heart of Quarry's generic core.

Every convention (paths, layouts, frontmatter schema, thresholds, commit message)
is a field here, not a hardcoded literal elsewhere. A ``Config`` is loaded once and
threaded through every command, so no other module reads conventions directly.

NOTE: this module deliberately does *not* ``from __future__ import annotations``.
Real (non-stringized) field types are needed at runtime so ``load`` can type-check
the user's ``quarry.toml`` against the dataclass definitions.
"""

import sys
import tomllib
import types
import typing
from dataclasses import dataclass, field, fields
from pathlib import Path

from quarry.errors import ConfigError, QuarryError

CONFIG_FILENAME = "quarry.toml"
MANIFEST_GITIGNORE_LINE = ".quarry/"

ON_DUPLICATE_CHOICES = ("refuse", "warn", "allow")
DISCOVERY_BACKEND_CHOICES = ("qmd", "none")
DISCOVERY_MODE_CHOICES = ("auto", "on", "off")
DISCOVERY_SEARCH_CHOICES = ("query", "search", "vsearch")
FINISH_STAGE_CHOICES = ("scoped", "all")


# ---------------------------------------------------------------------------
# Sub-configs — one dataclass per quarry.toml table. Defaults are the example
# conventions carried from bin/kb; every value is overridable.
# ---------------------------------------------------------------------------


@dataclass
class StoreConfig:
    wiki: str = "wiki"
    raw: str = "raw"
    raw_layout: str = "{year}/{month}/{slug}.{ext}"
    manifest_dir: str = ".quarry"
    root: str | None = None  # explicit store root; None => dir containing quarry.toml


@dataclass
class FrontmatterConfig:
    required: list[str] = field(default_factory=lambda: ["title", "updated", "sources", "related"])
    sources_field: str = "sources"
    related_field: str = "related"
    verification_field: str = "verification"  # unverified | verified, for visual sources


@dataclass
class IngestConfig:
    default_ext: str = "md"
    slug: str = "{date}_{kebab_title}"
    on_duplicate: str = "refuse"  # refuse | warn | allow
    related_candidates: int = 0  # link candidates to print in the compile-spec (0 = off)
    assets_layout: str = "{year}/{month}/{slug}"  # media dir (relative to raw/) for adapter assets


@dataclass
class AdaptersConfig:
    enabled: list[str] = field(
        default_factory=lambda: ["youtube", "github", "instagram", "pdf", "web"]
    )


@dataclass
class DiscoveryConfig:
    backend: str = "qmd"  # qmd | none
    mode: str = "auto"  # auto | on | off
    collection: str = "wiki"
    dedup_threshold: int = 85
    densify_topk: int = 6
    search: str = "query"  # qmd subcommand: query (hybrid+rerank, slow) | search (BM25) | vsearch
    refresh: bool = False  # run `qmd update` before ingest-time lookups (keeps the index current)


@dataclass
class LintConfig:
    broken_links: bool = True
    require_sources_on_disk: bool = True
    orphan_check: bool = True
    groundedness: bool = False  # flag bolded named terms not traceable to cited text sources
    raw_layout: bool = True  # flag dated raw files sitting loose in raw/ when the layout nests them
    related_check: bool = True  # flag `related:` entries that don't resolve under the wiki root
    frontmatter_check: bool = True  # flag frontmatter that is missing or not valid YAML
    wikilinks: bool = True  # flag `[[wikilinks]]` in bodies (they don't render or link)
    # Require a verification status on articles whose cited source has images beside it.
    verification_check: bool = False
    # ISO date. A dated raw capture of a URL on or after it must have come through
    # `quarry ingest` (it carries a "## Capture quality" block). "" disables the check;
    # add "unmanaged_raw" to fail_on to make it a gate.
    managed_since: str = ""
    # Report links that rank far from either article's nearest neighbours (never a gate).
    link_relevance: bool = False
    weak_link_rank: int = 50  # a link is weak when it ranks beyond this in both directions
    index_file: str = "index.md"  # "" disables the not-in-index check
    fail_on: list[str] = field(default_factory=lambda: ["broken_links", "missing_sources"])


@dataclass
class FinishConfig:
    run_lint: bool = True
    auto_push: bool = False
    commit_template: str = "wiki: {slug}"
    stage: str = "scoped"  # scoped (this ingest's files only) | all (git add -A)
    auto_index: bool = False  # add a missing index entry for the article on finish
    # Stamp `verification: unverified` on an article whose source has images beside it.
    auto_verification: bool = False


@dataclass
class YoutubeConfig:
    comments: bool = False  # capture pinned + top community comments (needs yt-dlp getcomments)
    top_comments: int = 10  # how many top-by-likes comments to include when comments=true


@dataclass
class InstagramConfig:
    media: bool = False  # save frames / carousel slides next to the raw (as assets)
    keep_video: bool = False  # also keep the reel's video file (large) as an asset
    frame_interval: int = 2  # seconds between sampled video frames (0 = no frames)
    max_frames: int = 40  # cap on sampled frames (interval widens for long videos)
    # "settled": from each frame_interval window take the moment the picture was stillest,
    # and drop repeats of an unchanged picture. "clock": one frame every frame_interval.
    frame_selection: str = "settled"
    ocr: bool = True  # tesseract on frames + slides when media=true and tesseract is on PATH
    # Directory OUTSIDE the repository where each reel's video is kept, content-addressed,
    # so a capture can be re-transcribed or re-read later. "" keeps nothing.
    video_store: str = ""


@dataclass
class GithubConfig:
    max_chars: int = 200_000  # budget for file contents in one capture
    max_file_chars: int = 20_000  # cap per file, so one file cannot crowd out the rest
    max_file_bytes: int = 500_000  # files larger than this are not fetched at all
    max_tree_lines: int = 400  # the directory tree is cut to a depth that fits
    exclude: list[str] = field(default_factory=list)  # extra patterns, added to the built-in list


@dataclass
class SpeechConfig:
    model: str = "small"  # faster-whisper model; "base" is faster and mishears more
    vad_filter: bool = True  # drop non-speech before recognising (stops words over music)
    # With the filter on, under this many seconds of voice the words are withheld.
    min_speech_seconds: float = 5.0
    # Language to retry in when detection is doubtful ("" never retries).
    # 0.6 suits the local `small` model. large-v3 on a service was wrong at 0.77 (an English
    # reel heard as Italian) and never below 0.94 when right about a non-English one, over
    # 184 reels: with a service, 0.8 is the better setting.
    fallback_language: str = ""
    min_language_probability: float = 0.6
    # A transcription service with OpenAI's /v1/audio/transcriptions route, e.g.
    # "http://10.10.10.1:9000". "" uses the local model only. When the service fails the
    # local model (if installed) transcribes instead and the stage record says so.
    service_url: str = ""
    service_model: str = ""  # what the service runs, for the record only (it does not say)
    service_timeout: float = 300.0
    # Service segments with a higher no_speech_prob are dropped: a server's own filter can
    # still return invented words over music.
    max_no_speech_prob: float = 0.8


@dataclass
class WebConfig:
    # Browser whose TLS fingerprint the web adapter's requests carry (a curl_cffi target:
    # "safari", "chrome", "firefox"). Many sites turn away Python's own client on sight.
    # "" sends plain Python requests. Needs curl_cffi (in the [web] extra); without it the
    # adapter falls back to Python's client and the capture record says so.
    impersonate: str = "safari"
    # When a site refuses the page, ask again as the Slack and iMessage link previews,
    # which many sites let through. Off by default: it gets past sites that mean to keep
    # automated readers out, so turn it on knowing that.
    preview_agents: bool = False


@dataclass
class CanaryConfig:
    # One real, stable source per adapter you rely on, chosen so that every stage should
    # succeed on it (for a reel: narration and on-screen text). `quarry canary` captures
    # each without storing anything and fails if any stage is empty or failed.
    urls: list[str] = field(default_factory=list)
    max_age_hours: int = 36  # `quarry doctor` complains when the last run is older


@dataclass
class Config:
    """The fully-resolved configuration threaded through every command."""

    root: Path
    config_path: Path
    store: StoreConfig
    frontmatter: FrontmatterConfig
    ingest: IngestConfig
    adapters: AdaptersConfig
    discovery: DiscoveryConfig
    lint: LintConfig
    finish: FinishConfig
    youtube: YoutubeConfig
    instagram: InstagramConfig
    github: GithubConfig
    speech: SpeechConfig
    canary: CanaryConfig
    web: WebConfig


# Maps a quarry.toml table name to its dataclass + the Config attribute it fills.
_TABLES: dict[str, tuple[type, str]] = {
    "store": (StoreConfig, "store"),
    "frontmatter": (FrontmatterConfig, "frontmatter"),
    "ingest": (IngestConfig, "ingest"),
    "adapters": (AdaptersConfig, "adapters"),
    "discovery": (DiscoveryConfig, "discovery"),
    "lint": (LintConfig, "lint"),
    "finish": (FinishConfig, "finish"),
    "youtube": (YoutubeConfig, "youtube"),
    "instagram": (InstagramConfig, "instagram"),
    "github": (GithubConfig, "github"),
    "speech": (SpeechConfig, "speech"),
    "canary": (CanaryConfig, "canary"),
    "web": (WebConfig, "web"),
}


# ---------------------------------------------------------------------------
# Type checking — validate the parsed TOML against the dataclass field types.
# ---------------------------------------------------------------------------


def _matches(value: object, expected: object) -> bool:
    """Recursive isinstance that understands ``X | Y`` unions and ``list[T]``."""
    origin = typing.get_origin(expected)
    if origin in (typing.Union, types.UnionType):
        return any(_matches(value, arg) for arg in typing.get_args(expected))
    if origin is list:
        args = typing.get_args(expected) or (object,)
        return isinstance(value, list) and all(_matches(item, args[0]) for item in value)
    if expected is type(None):
        return value is None
    # bool is a subclass of int, but TOML distinguishes them — don't let a bool
    # silently satisfy an int field (or vice versa).
    if expected is int and isinstance(value, bool):
        return False
    if expected is bool and not isinstance(value, bool):
        return False
    return isinstance(value, expected)


def _type_name(expected: object) -> str:
    origin = typing.get_origin(expected)
    if origin in (typing.Union, types.UnionType):
        return " | ".join(_type_name(a) for a in typing.get_args(expected))
    if origin is list:
        args = typing.get_args(expected) or (object,)
        return f"list[{_type_name(args[0])}]"
    if expected is type(None):
        return "none"
    return getattr(expected, "__name__", str(expected))


def _build(cls: type, data: dict, table: str, warnings: list[str]):
    """Instantiate a sub-config dataclass from a TOML table dict.

    Unknown keys are collected as warnings (non-fatal). Type mismatches raise
    ConfigError. Missing keys fall back to the dataclass default.
    """
    spec = {f.name: f for f in fields(cls)}
    kwargs: dict[str, object] = {}
    for key, value in data.items():
        if key not in spec:
            warnings.append(f"[{table}] {key}")
            continue
        expected = spec[key].type
        if not _matches(value, expected):
            raise ConfigError(
                f"[{table}] {key}: expected {_type_name(expected)}, got {type(value).__name__}"
            )
        kwargs[key] = value
    return cls(**kwargs)


# ---------------------------------------------------------------------------
# Discovery of the config file
# ---------------------------------------------------------------------------


def find_config(start: Path | None = None) -> tuple[Path, dict]:
    """Walk up from ``start`` (default CWD) for ``quarry.toml``.

    Falls back to a ``[tool.quarry]`` table in a ``pyproject.toml`` found on the
    way up. Raises ConfigError if neither is found.
    """
    start = (start or Path.cwd()).resolve()
    pyproject_fallback: tuple[Path, dict] | None = None
    for d in (start, *start.parents):
        cfg = d / CONFIG_FILENAME
        if cfg.is_file():
            return cfg, _parse_toml(cfg)
        if pyproject_fallback is None:
            pp = d / "pyproject.toml"
            if pp.is_file():
                table = _parse_toml(pp).get("tool", {}).get("quarry")
                if isinstance(table, dict):
                    pyproject_fallback = (pp, table)
    if pyproject_fallback is not None:
        return pyproject_fallback
    raise ConfigError("no quarry.toml found (run 'quarry init')")


def _parse_toml(path: Path) -> dict:
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path.name}: invalid TOML — {e}") from e


# ---------------------------------------------------------------------------
# Load
# ---------------------------------------------------------------------------


def load(start: Path | None = None) -> Config:
    """Discover, parse, validate, and resolve a Config from quarry.toml."""
    config_path, raw = find_config(start)

    warnings: list[str] = []
    built: dict[str, object] = {}
    for table, (cls, attr) in _TABLES.items():
        section = raw.get(table, {})
        if not isinstance(section, dict):
            raise ConfigError(f"[{table}]: expected a table, got {type(section).__name__}")
        built[attr] = _build(cls, section, table, warnings)

    # Unknown top-level tables also warn (but a bare pyproject [tool.quarry]
    # fallback legitimately carries only known tables).
    for key in raw:
        if key not in _TABLES and key != "tool":
            warnings.append(f"[{key}] (unknown table)")

    if warnings:
        joined = ", ".join(warnings)
        print(f"quarry: warning: unknown config keys ignored: {joined}", file=sys.stderr)

    _validate_enums(built)

    store: StoreConfig = built["store"]  # type: ignore[assignment]
    root = Path(store.root).expanduser() if store.root else config_path.parent
    return Config(root=root.resolve(), config_path=config_path, **built)  # type: ignore[arg-type]


def _validate_enums(built: dict[str, object]) -> None:
    ingest: IngestConfig = built["ingest"]  # type: ignore[assignment]
    if ingest.on_duplicate not in ON_DUPLICATE_CHOICES:
        raise ConfigError(
            f"[ingest] on_duplicate: must be one of {ON_DUPLICATE_CHOICES}, "
            f"got '{ingest.on_duplicate}'"
        )
    disc: DiscoveryConfig = built["discovery"]  # type: ignore[assignment]
    if disc.backend not in DISCOVERY_BACKEND_CHOICES:
        raise ConfigError(
            f"[discovery] backend: must be one of {DISCOVERY_BACKEND_CHOICES}, got '{disc.backend}'"
        )
    if disc.search not in DISCOVERY_SEARCH_CHOICES:
        raise ConfigError(
            f"[discovery] search: must be one of {DISCOVERY_SEARCH_CHOICES}, got '{disc.search}'"
        )
    fin: FinishConfig = built["finish"]  # type: ignore[assignment]
    if fin.stage not in FINISH_STAGE_CHOICES:
        raise ConfigError(
            f"[finish] stage: must be one of {FINISH_STAGE_CHOICES}, got '{fin.stage}'"
        )
    if disc.mode not in DISCOVERY_MODE_CHOICES:
        raise ConfigError(
            f"[discovery] mode: must be one of {DISCOVERY_MODE_CHOICES}, got '{disc.mode}'"
        )


# ---------------------------------------------------------------------------
# init — scaffold a documented default quarry.toml
# ---------------------------------------------------------------------------

DEFAULT_TOML = """\
# quarry.toml — knowledge-ingestion harness configuration.
# Every convention Quarry uses lives here; nothing is hardcoded. Run `quarry doctor`
# to validate this file and check optional dependencies.

[store]
# root is the directory containing this quarry.toml unless set explicitly.
# root = "/abs/path/to/store"
wiki = "wiki"                 # compiled articles (relative to root)
raw  = "raw"                  # immutable source material (relative to root)
# raw_layout tokens: {year} {month} {date} {slug} {kebab_title} {ext} {topic} {source_id}
raw_layout = "{year}/{month}/{slug}.{ext}"   # raw path template (relative to raw/)
manifest_dir = ".quarry"      # compile-manifests (gitignored)

[frontmatter]
required = ["title", "updated", "sources", "related"]   # fields an article must carry
sources_field = "sources"     # frontmatter field whose entries cite raw/ material
related_field = "related"     # frontmatter field listing related wiki articles
verification_field = "verification"   # unverified | verified, for articles from visual sources

[ingest]
default_ext = "md"
slug = "{date}_{kebab_title}" # slug template
on_duplicate = "refuse"       # refuse | warn | allow  (governs the dedup pre-check)
related_candidates = 0        # print N discovery link candidates in the compile-spec (0 = off)
assets_layout = "{year}/{month}/{slug}"   # where adapter media (frames, slides) goes, under raw/

[adapters]
# allowlist; order = resolution priority (specific adapters before the catch-all web)
enabled = ["youtube", "github", "instagram", "pdf", "web"]

[discovery]
backend = "qmd"               # qmd | none
mode = "auto"                 # auto (use if available) | on (required) | off
collection = "wiki"
dedup_threshold = 85          # % match at ingest that triggers on_duplicate
densify_topk = 6              # mutual top-K for the densify sweep
search = "query"              # qmd mode: query (hybrid + rerank; slow cold start) | search (BM25,
                              # instant) | vsearch (vectors only)
refresh = false               # `qmd update` before ingest-time lookups so new articles are found

[lint]
broken_links = true
require_sources_on_disk = true
orphan_check = true           # inbound-from-body only (frontmatter related: does NOT count)
groundedness = false          # flag bolded names absent from cited sources (anti-fabrication)
raw_layout = true             # flag dated raw files loose in the raw root
related_check = true          # flag `related:` entries that aren't a wiki-root-relative path
                              # to an existing article (or a trailing-slash wiki folder)
frontmatter_check = true      # flag frontmatter that is missing or doesn't parse as YAML
wikilinks = true              # flag [[wikilinks]] outside code (they don't render or link)
verification_check = false    # an article whose cited source has images beside it (frames,
                              # slides) must carry `verification: unverified` or
                              # `verification: verified` + `verified_on` + `verified_by`
managed_since = ""            # ISO date: a dated raw capture of a URL on or after it must have come
                              # through `quarry ingest` (it has a "## Capture quality" block);
                              # add "unmanaged_raw" to fail_on to make it a gate
link_relevance = false        # report cross-links that look like padding: the two articles
                              # rank far from each other's nearest neighbours (a prompt to
                              # look, never a gate; `quarry links` lists them)
weak_link_rank = 50           # weak = ranks beyond this in both directions
index_file = "index.md"       # "" disables the not-in-index check
fail_on = ["broken_links", "missing_sources"]   # which checks make finish/lint exit non-zero
# add "groundedness" to fail_on to make finish ABORT on ungrounded terms (else advisory-only)
# other fail_on names: "orphans", "not_indexed", "raw_layout", "related", "frontmatter",
# "wikilinks", "verification"

[finish]
# what `quarry finish` does after provenance + lint pass
run_lint = true               # run the lint report as part of finish
auto_push = false             # push after commit (otherwise push only with --push)
commit_template = "wiki: {slug}"
stage = "scoped"              # scoped: commit only this ingest's raw, assets, article, index and
                              # files that link to the article | all: git add -A (pre-0.6 behaviour)
auto_index = false            # add the article to [lint] index_file if it is missing (placed under
                              # the heading whose entries share its wiki folder)
auto_verification = false     # stamp `verification: unverified` on an article whose source has
                              # images beside it and that carries no status yet

[youtube]
# The youtube adapter always captures the video DESCRIPTION (via yt-dlp) into the raw.
comments = false              # also capture the pinned + top community comments (needs yt-dlp
                              # getcomments — slower; off by default keeps ingest fast). When on,
                              # the pinned comment + top-by-likes are added, clearly labelled as
                              # community content (not the creator's claims).
top_comments = 10             # how many top-by-likes comments to include when comments = true

[instagram]
media = false                 # save reel frames / carousel slides next to the raw (as assets)
keep_video = false            # also keep the reel's video file (often 5-20 MB) as an asset
frame_interval = 2            # seconds between sampled video frames (0 = no frames)
max_frames = 40               # cap on sampled frames; the interval widens for long videos
frame_selection = "settled"   # "settled": from each frame_interval window take the moment the
                              # picture was stillest and drop repeats of an unchanged picture;
                              # "clock": one frame every frame_interval seconds
ocr = true                    # tesseract on frames + slides (needs the tesseract binary)
video_store = ""              # directory OUTSIDE the repository that keeps each reel's video,
                              # content-addressed (<store>/<ab>/<sha256>.mp4 + index.jsonl),
                              # with the hash in the manifest; "" keeps nothing. Needs media.

[github]
max_chars = 200000            # budget for file contents in one capture
max_file_chars = 20000        # cap per file, so one file cannot crowd out the rest
max_file_bytes = 500000       # files larger than this are not fetched at all
max_tree_lines = 400          # the directory tree is cut to a depth that fits
exclude = []                  # extra patterns to skip, on top of the built-in list
                              # (lockfiles, licence text, minified and generated files)

[speech]
model = "small"               # faster-whisper model ("base" is faster and mishears more)
vad_filter = true             # drop non-speech first; without it the model writes words over music
min_speech_seconds = 5.0      # under this much detected voice the words are withheld
fallback_language = ""        # retry in this language when detection is doubtful, e.g. "en"
min_language_probability = 0.6  # with a large model on a service use 0.8: it was
                              # confidently wrong at 0.77
service_url = ""              # a transcription service with OpenAI's /v1/audio/transcriptions
                              # route, e.g. "http://10.10.10.1:9000". "" = local model only.
                              # If it fails, the local model (when installed) is used and
                              # the stage record says so
service_model = ""            # what the service runs, for the record (it does not report it)
service_timeout = 300.0
max_no_speech_prob = 0.8      # drop service segments it marks as probably not speech

[web]
impersonate = "safari"        # browser whose TLS fingerprint requests carry (curl_cffi target:
                              # safari | chrome | firefox); "" = Python's own client, which
                              # many sites refuse on sight. Without curl_cffi installed the
                              # adapter uses Python's client and the capture record says so
preview_agents = false        # when a site refuses the page, ask again as the Slack and
                              # iMessage link previews. Gets past sites that mean to keep
                              # automated readers out: turn it on knowing that

[canary]
urls = []                     # one real, stable source per adapter you rely on, chosen so
                              # every stage should succeed on it. `quarry canary` captures
                              # each (storing nothing) and fails on any empty or failed
                              # stage; schedule it daily. For web, add a page behind a bot
                              # check too, so a fetch that starts being refused shows up
max_age_hours = 36            # `quarry doctor` complains when the last run is older
"""


def init(directory: Path | None = None, *, force: bool = False) -> Path:
    """Scaffold a documented ``quarry.toml`` and gitignore the manifest dir.

    Returns the path written. Refuses to overwrite an existing config unless
    ``force`` is set (raises QuarryError -> exit 1).
    """
    directory = (directory or Path.cwd()).resolve()
    config_path = directory / CONFIG_FILENAME
    if config_path.exists() and not force:
        raise QuarryError(
            f"{CONFIG_FILENAME} already exists at {config_path} (use --force to overwrite)"
        )
    config_path.write_text(DEFAULT_TOML, encoding="utf-8")
    _ensure_gitignore(directory)
    return config_path


def _ensure_gitignore(directory: Path) -> bool:
    """Add the manifest-dir line to .gitignore (creating it if absent).

    Returns True if the file was modified.
    """
    gitignore = directory / ".gitignore"
    existing = gitignore.read_text(encoding="utf-8") if gitignore.exists() else ""
    lines = {ln.strip() for ln in existing.splitlines()}
    if MANIFEST_GITIGNORE_LINE in lines:
        return False
    prefix = "" if existing == "" or existing.endswith("\n") else "\n"
    gitignore.write_text(existing + prefix + MANIFEST_GITIGNORE_LINE + "\n", encoding="utf-8")
    return True
