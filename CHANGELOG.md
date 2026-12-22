# Changelog

All notable changes to Quarry are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and Quarry adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.12.0]

From a review of a month of captures: 69 of 69 links ended with an article, and most of what
went wrong did so after the capture.

### Fixed
- **A failed push is retried.** When the remote had newer commits, `finish --push` committed
  and failed, and running it again said "nothing committed", exited 0 and left the commit
  behind. A push now merges the newer commits in and tries again; a merge that conflicts is
  undone and reported as "committed here but NOT pushed". `finish --push` with nothing new to
  commit sends whatever the branch is ahead by.
- **A post shared twice is recognised.** `status` and `pending` compare Instagram posts by
  their code and YouTube videos by their id. Instagram's share keys change from month to
  month, and 140 of 392 captures carried one the old list did not know. `/p/`, `/reel/`,
  `/reels/`, `/tv/` and `/<user>/reel/` links to one post are now the same link, as are
  `youtu.be`, `watch`, `shorts`, `live` and `embed`.
- **`/reels/` and `/<user>/reel/` links reach the Instagram adapter.** They went to the web
  adapter, which saves no video, frames or speech.
- **A single-photo post keeps its picture** (`photo.jpg`, with OCR). It was recorded as a
  failed video and a failed transcript, and the picture was lost. Consider adding a photo
  post to `[canary] urls`.
- **Pictures are saved whole.** Instagram gives no image sizes for many posts, and Quarry then
  kept the first image listed, a square cut-out of a taller picture. Carousel slides saved by
  earlier versions can be missing their top and bottom; capture those posts again to get them.
- **`related:` backlinks are committed with the article.** Only files linking to it from the
  body were, so the rest needed a commit by hand.

### Added
- **`finish` says what failed.** A lint failure names the offending files, five per check,
  and says how to fix an orphan. The COMPILE-SPEC asks for a backlink before `finish` when
  orphans fail it.
- **`[finish] refuse_caption_names`** (off by default): refuses an article named after the
  caption of its post, and the COMPILE-SPEC asks for a subject name. Captions under six words
  are left alone, since a short one is often the subject.
- **`[lint] promo_marker`** (off by default), check name `promo`: an article whose source says
  "comment X and I'll send it" must carry the marker, and so must its index entry.
- **Four more lint checks**, printed only when they find something and gates only when named
  in `fail_on`: `required_fields` (a `[frontmatter] required` field is absent; an explicit
  empty list counts as present), `raw_links` and `index_links` (dead links into raw/ and in
  the index), and `bare_index` (an entry with no description).

## [0.11.0]

### Added
- **Speech can be transcribed by a service.** `[speech] service_url` names a server with
  OpenAI's `POST /v1/audio/transcriptions` route (tested against whisper.cpp's
  `whisper-server` and a faster-whisper server). The clip's sound is sent as 16 kHz mono
  FLAC; a reel takes a second or two on a GPU with large-v3 where the local `small` model
  on a CPU takes most of a minute. The same rules apply as for the local model (too little
  voice is withheld, a doubtful language is retried), and the stage record says which one
  did the work (`backend`), with `service_model` as the model's name.
- **The local model is the fallback.** When the service is down, times out or answers with
  an error, the clip is transcribed locally if the `[whisper]` extra is installed, and the
  stage record carries the reason. With neither, the stage fails as before.
- **Segments a server marks as probably not speech are dropped** (`max_no_speech_prob`,
  default 0.8). A server's own filter still returned invented words over a music-only clip,
  flagged 0.87; across 184 reels real speech never scored above 0.60. The language a server reports is ignored when no segments came back:
  whisper.cpp repeats the previous request's.
- `quarry doctor` checks that the configured service answers on `/health`.

## [0.10.0]

The next three changes from the review of the capture stage: what a reel's audio and
frames yield, and one path for every capture.

### Changed
- **Speech is transcribed with the non-speech filter on and the `small` model** (was
  `base`, filter off), and the audio is decoded by ffmpeg when it is installed, which takes
  PyAV out of the path that broke silently in November. New `[speech]` settings: `model`,
  `vad_filter`, `min_speech_seconds`, `fallback_language`, `min_language_probability`.
- **Too little voice is not a transcript.** Transcribing 180 reels, music-only clips came
  back as "you" or "Thanks for watching!" from under a second of detected voice. Below
  `min_speech_seconds` (default 5) the words are withheld and the stage says why.
- **A doubtful language is retried.** Two English reels were detected as Italian at about
  0.5 and transcribed as nonsense. With `fallback_language` set, a detection below
  `min_language_probability` is transcribed again in that language.
- **The transcript stage records what was heard**: seconds of speech, clip length, language
  and model, in the stage's detail and as fields a script can read.
- **Frames are taken at settled moments** (`[instagram] frame_selection = "settled"`, the
  default; `"clock"` restores the old behaviour). From each `frame_interval` window the
  stillest moment is taken instead of wherever the tick fell, repeats of an unchanged
  picture are dropped, and when the cap bites the frames that differ least from their
  predecessor go first. The stage says how many of each were left out. Measured on 24
  stored reels: the chosen frame is a still moment in 118 of 510 windows, against 71 on a
  fixed clock. One frame per stable segment, as lecture-capture tools do, was tried first
  and rejected: hand-held footage changes in every half second. If the change analysis
  fails, the fixed clock is used and the stage says so.

### Added
- **`[lint] managed_since`**: from that date, a dated raw capture of a URL that carries no
  `## Capture quality` block (so was written by hand, not by `quarry ingest`) is listed
  under "Unmanaged captures". Add `unmanaged_raw` to `fail_on` to make it a gate. Captures
  with no URL, and files in named category folders, are exempt.

## [0.9.1]

Found by the canary on its first run: `https://arxiv.org/pdf/1706.03762` went to the web
adapter, which could not extract anything and said only that.

### Fixed
- **A PDF served from a URL that does not end in `.pdf` is read as a PDF.** The PDF adapter
  claims URLs by suffix, so download endpoints, arXiv `/pdf/<id>` links and DOIs fell to the
  web adapter. The web adapter now checks the response: if its first bytes are `%PDF-` or
  its content type is `application/pdf`, it hands the bytes to the PDF adapter, and the
  capture's first stage says so.
- **A PDF's fallback title keeps dots in the last path segment** (`1706.03762`, not `1706`).

## [0.9.0]

The three highest-ranked changes from a review of the capture stage. Two months of captures
had failed silently in ways no one could see from a raw file: audio transcription raised on
every reel for weeks, 28 captures had no media with nothing to say why, and a stage that
produced nothing looked the same as one that broke.

### Added
- **Every capture stage records its own outcome.** Adapters report stages (`ok`, `empty`,
  `skipped`, `failed`, each with a reason). `ingest` writes them into the manifest together
  with the versions of the tools involved (`stages`, `tools`), puts a `## Capture quality`
  block at the top of the raw file, and prints any failed or empty stage in the
  COMPILE-SPEC. The Instagram adapter reports metadata, caption, video or slides, the kept
  video, frames (including when the spacing was widened to fit the frame cap), on-screen
  text and audio transcript; YouTube, web, PDF and GitHub report theirs. An adapter that
  reports nothing gets a single `content` stage. "No audio could be downloaded" is now a
  failure, distinct from "no speech recognised".
- **`[instagram] video_store`**: a directory outside the repository where each reel's video
  is kept, content-addressed (`<store>/<ab>/<sha256>.mp4` plus `index.jsonl` for finding a
  capture by URL or id), with the hash in the manifest (`stored`) and in the raw. Keeping
  the video is what makes later improvements retroactive: re-transcribing, re-sampling
  frames and re-reading text all need it.
- **`quarry canary`** captures the known-good sources in `[canary] urls` (one per adapter,
  chosen so every stage should succeed), stores nothing, and fails if any stage is empty or
  failed, if a capture raises, or if the content shrinks to under half of its best run.
- **`quarry doctor`** reports the canary (never run, stale beyond `max_age_hours`, or
  failing, with the first reason) and **symptom rates** over the most recent captures: a
  stage that failed in more than a third of them, or was empty in more than two thirds.

### Changed
- The COMPILE-SPEC calls link candidates what they are (keyword matches, candidates and not
  instructions).

## [0.8.4]

Agents told to link "2-3 related articles" pad to reach the count: an article about a
bookmarking app was linked to an identity server because both are self-hosted. The link
resolves, so the lint passed it.

### Added
- **`quarry links [article]`** reports cross-links that look like padding. For a link from
  A to B it asks how many other articles are closer to A than B is, using a term-weighted
  vector per article (no model, no index to keep fresh; under four seconds on 546 articles).
  A link that ranks beyond `[lint] weak_link_rank` (default 50) in both directions is
  listed. For one article it also offers the closest articles it does not link, and only
  those that are near in both directions.
- **`[lint] link_relevance`** (default off): `quarry lint` adds a count of weak links and
  `quarry finish` prints the weak links around the article it just finished.

It is a prompt to look and never fails a run. Measured on a live wiki: the median existing
link ranked 7th, 15% of existing links are listed at the default, and of the two padded
links in the case that prompted it, it catches one. Two rightly linked articles can share
no vocabulary, and a padded link can share enough to pass. A plain similarity threshold was
tried first and rejected: padded and real links overlap on the raw score.

## [0.8.3]

A capture of a 2,300-file monorepo spent its whole 200,000-character budget on the licence
text and the first part of a lockfile, stopped before any source code, and said nothing
about it. The article written from it could not answer which database the project uses.

### Fixed
- **The GitHub adapter chooses what a capture keeps instead of cutting the digest off.**
  Lockfiles, licence text, minified and generated files are never fetched. The rest is
  ranked: top-level documentation, manifests, other prose, code whose name suggests the
  project's shape (schema, models, index, main, server, routes, workers, config), then other
  code; config noise, tests, release notes and translations only get what is left. Each
  class has a share of the budget, so a long docs folder cannot leave the source out, and
  each file is capped so one cannot crowd out the rest.
- **The capture says what it left out.** A `## Capture notes` section gives the number of
  files kept, shortened and not included, and states that anything about the files not
  included is unverified.
- **The directory tree is cut to a depth that fits** (`max_tree_lines`, default 400) and the
  notes give the depth; a 2,700-line tree used to precede the contents.

### Added
- **`[github]` settings**: `max_chars`, `max_file_chars`, `max_file_bytes`, `max_tree_lines`
  and `exclude` (extra patterns on top of the built-in list).

## [0.8.2]

`ingest` needs no model; writing the article does. When the model is rate-limited the
capture can still be taken, and these two commands let a queue of submitted URLs be drained
later without asking a model what is outstanding.

### Added
- **`quarry pending`** lists captures whose raw source no article cites yet (a manifest is
  the record that an article is owed). `--json` for scripts.
- **`quarry status <url>`** says whether a URL is `absent`, `captured` or `compiled`. It
  matches on a normalised URL (tracking parameters, `www.` and trailing slashes ignored) and
  reads the `source:` line of every raw file as well as the manifests, so a capture made on
  another machine or by hand counts. `--json` for scripts.

## [0.8.1]

A review of two months of captures in a live store found three steps that had been failing
without a trace. Audio transcription had raised on every Instagram reel for weeks
(faster-whisper passes PyAV an argument that PyAV 19 removed) and the adapter, treating
audio as best-effort, wrote the capture with no transcript and no note. The discovery
index had not been refreshed in 43 days. No ingest had ever been given a link candidate.

### Fixed
- **`[whisper]` extra pins `av<19`**, the newest PyAV that faster-whisper 1.2.1 can decode
  with.
- **A failed or skipped audio transcript is written into the capture.** The Instagram
  adapter adds a line to the raw's `## Capture notes` (`audio transcript failed (TypeError:
  ...)`, or `skipped` when the extra is absent) instead of leaving a silent gap.

### Added
- **`quarry doctor` checks that audio can be decoded** (a fraction of a second of generated
  silence through faster-whisper's decoder, no model load) and **that the qmd index covers
  the wiki** (files indexed against files on disk).
- **The manifest records what the link-candidate lookup did** (`discovery`: whether qmd
  was available, the index refresh's exit code, queries run, articles matched), and the
  COMPILE-SPEC says so when there are no candidates, so "nothing matched" can be told from
  "the lookup never ran".

## [0.8.0]

Driven by the same audit as 0.7.0: of the articles compiled from reel frames and carousel
slides that were checked against their images, every one had factual errors, and nothing
in the store said which articles had been checked.

### Added
- **Verification status for articles from visual sources (`[lint] verification_check`,
  opt-in; `fail_on` name `verification`).** A cited source is visual when it has images
  saved beside it (`raw/x.md` + `raw/x/`, the layout `ingest` writes for adapter media).
  An article citing one must carry `verification: unverified`, or
  `verification: verified` together with `verified_on` and `verified_by`. The report
  lists articles whose status is missing or incomplete, and counts those still
  unverified as a backlog figure. The field name is `[frontmatter] verification_field`.
- **`finish` stamps the status (`[finish] auto_verification`, opt-in).** An article from
  a visual source that carries no status gets `verification: unverified` appended to its
  frontmatter before lint and commit, so the default is distrust and does not depend on
  the agent remembering. An existing status is never overwritten.

Quarry still never calls a model: it records whether verification happened, and an agent
or a person does the checking.

## [0.7.0]

Driven by auditing 174 ingested articles in a live store: four defect classes had passed
`finish` and `lint` without a word, because nothing looked for them.

### Added
- **`related:` entries are checked (`[lint] related_check`, on by default; `fail_on`
  name `related`).** An entry must be a wiki-root-relative path to an existing article,
  or a trailing-slash path to an existing wiki folder. A `wiki/` prefix, a `../` path,
  markdown-link syntax, a missing `.md` or a non-string entry is reported as
  `article -> entry`. 50 such entries had accumulated unnoticed.
- **Unparseable frontmatter is reported (`[lint] frontmatter_check`, on by default;
  `fail_on` name `frontmatter`).** Frontmatter parsing degrades to an empty mapping so
  callers never crash, which also meant an article with one malformed YAML line silently
  lost its `sources` and `related`. The report gives the reason and the line.
- **`[[wikilinks]]` are reported (`[lint] wikilinks`, on by default; `fail_on` name
  `wikilinks`).** They do not render in plain markdown and never counted as links.
  Code fences and code spans are ignored, so an article can still discuss the syntax.
- **Orphans say whether a frontmatter backlink exists.** An orphan that other articles
  name in `related:` is listed as `(in N related: lists, no body link)`: the backlink was
  written, just not where the orphan check counts it. `LintResult.orphan_related` carries
  the counts.

### Changed
- **Groundedness matches names the way sources actually write them.** A bolded name is
  now also grounded when its words appear glued together in a hashtag or handle
  (`**Bambu Lab**` against `#bambulab`), and a name made only of short tokens
  (`**NW-L1 V2**`) is matched as a phrase instead of being flagged because it has no
  content words. Names read off images remain unverifiable by a text check.

The three new summary lines and sections print only when they have something to report,
so the report for a clean store is unchanged.

## [0.6.0]

Driven by measuring an agent's ingests: across 143 Instagram/web ingest turns, 47% of
tool calls went on extracting media by hand (browser walks, yt-dlp/ffmpeg/tesseract,
image reads) and 25% on finding link targets and editing the index. Quarry now does the
deterministic parts of both, so the agent's work is mostly the article itself.

### Added
- **Instagram carousels ingest instead of failing.** Image-only `/p/` posts made yt-dlp
  stop with "No video formats found". The adapter now passes `ignore_no_formats_error`
  and reads each slide's image URL, so carousels ingest like reels.
- **Instagram media capture (`[instagram] media = true`, opt-in).** Carousel slides and
  reel frames (every `frame_interval` s, capped at `max_frames`) are saved next to the raw,
  OCR'd with tesseract (`ocr`), and listed in a `## Media` section; consecutive frames
  with the same text are collapsed so the OCR reads like a transcript of the on-screen
  text. The audio transcript is taken from the downloaded video (no second download).
  `keep_video` also keeps the video file (off by default: often 5–20 MB). Quarry still
  never calls a model — describing images stays with the agent, which now only needs to
  look where OCR falls short.
- **Adapter assets.** `FetchResult` gains `assets` (name → local file) and `tmpdir`;
  `ingest` copies assets per `[ingest] assets_layout` (default `{year}/{month}/{slug}`
  under `raw/`), records them in the manifest, and always removes the adapter's scratch
  directory (also when ingest refuses a duplicate or an existing raw).
- **Link candidates in the compile-spec (`[ingest] related_candidates = N`).** Existing
  articles worth linking are printed with their titles and stored in the manifest. With
  `[discovery] search = "search"` (BM25) a few distinctive keywords are queried one at a
  time and scores summed, requiring two shared keywords when three or more were used;
  the index file is never suggested.
- **`[discovery] search`** picks the qmd mode: `query` (hybrid + rerank, previous
  behaviour), `search` (BM25, instant) or `vsearch`. **`[discovery] refresh`** runs
  `qmd update` before ingest-time lookups so recent articles are found.
- **`[finish] auto_index`** adds a missing index entry, placed under the heading whose
  entries share the article's wiki folder (appended at the end otherwise); a `summary` or
  `description` frontmatter field becomes the entry's blurb.
- **`finish` finds the article by its source citation** when it isn't at the suggested
  path, so writing it under a shorter name no longer needs a manifest edit (several
  citing articles → an error asking for `--article`).
- **Instagram posts carry their own date** (`upload_date`/`timestamp`) instead of the
  ingest day, so raw paths and slugs date correctly.

### Changed
- **`finish` commits only this ingest's files by default (`[finish] stage = "scoped"`).**
  Previously it ran `git add -A`, sweeping any other uncommitted work (another ingest in
  progress, unrelated edits) into the commit. Scoped staging takes the raw, its assets,
  the article, sources it cites, the index, and changed wiki files that link to the
  article. `stage = "all"` restores the old behaviour. When nothing in scope changed,
  `finish` reports it instead of failing on an empty commit.

## [0.5.3]

### Added
- **`lint` now flags dated raw captures left loose in the raw root.** `[store] raw_layout`
  declares where raw material belongs, but nothing checked that it went there, so a store
  could drift to hundreds of misfiled captures with a clean lint. The check is narrow by
  design — only the root is inspected, since a store may legitimately keep dated files under
  a named category folder the template can't express — and it stays silent on a flat layout.
  Toggle with `[lint] raw_layout` (default on); add `"raw_layout"` to `fail_on` to gate on it.

## [0.5.2]

### Changed
- **Groundedness is no longer defeated by plurals or directory sources.** The check compared
  raw lowercased words, so `**Webhook Verification**` was flagged against a source that said
  "verifying webhooks", and a cited directory (a notes export, a scan bundle) contributed no
  words at all. Terms and source text are now lightly stemmed before comparison, and a cited
  directory's `.md`/`.txt` files are read (bounded at 500 files). Real fabrications are still
  caught; the false-positive rate drops.

## [0.5.1]

### Fixed
- **`lint` treated any link target starting with `http` as an external URL.** `_body_links`
  tested `target.startswith("http")`, so a relative link to a file whose name begins with
  `http` — `http-status-codes.md` being the obvious one — was discarded before resolution.
  The target could never accumulate inbound links and was reported as an orphan no matter how
  many articles linked to it, while the linking articles lost an outgoing edge. The test is
  now scheme-qualified (`http://`, `https://`), matching `_is_local_source` in the same module.

## [0.5.0]

### Added
- **YouTube: capture the video description (and, optionally, comments) into the raw.** The
  youtube adapter now always folds the **video description** (via yt-dlp) into the raw as a
  `## Description` section above the transcript — it carries source links, chapter
  timestamps, and the creator's own summary. Best-effort: omitted if the `[youtube]` extra is
  absent or extraction fails (transcript still written).
- **Optional comments** via new `[youtube]` config (`comments`, default `false`;
  `top_comments`, default `10`). When enabled, captures the **pinned comment** (creator
  errata/links — high signal) and the **top-by-likes** comments, each labelled
  `## Pinned comment` / `## Top comments (community — not the creator's claims)` so the
  article writer treats them as context, not source truth. Off by default because it needs
  yt-dlp's `getcomments` (slower); bounded via a `max_comments` cap (top-level only, no replies).
  Config now reaches adapters: `registry.resolve_adapter` attaches the resolved `Config` to
  the adapter (`adapter.cfg`).

## [0.4.0]

### Removed
- **Reddit adapter (and the `[reddit]` / `[reddit-oauth]` extras).** Reddit is no longer a
  viable deterministic, no-auth source: TLS/JA3 fingerprint-blocking of pure-Python clients,
  IP-reputation throttling with no `Retry-After`, and the Nov-2025 Responsible Builder Policy
  gating all API apps (incl. read-only OAuth) behind manual approval. It violated Quarry's
  "runnable without keys" principle and only ever half-worked. Removed the adapter, registry
  entry, the two extras, and the `reddit` default in `[adapters] enabled`. To ingest a Reddit
  thread, save the page/`.json` and use the `web`/`pdf` adapter, or supply your own adapter
  via the entry-point hook. `curl_cffi` remains (the `instagram` extra uses it). See README.

## [0.3.2]

### Fixed
- **Instagram: correct root cause — it's a yt-dlp version gap, not authentication.** Public
  reels remain fetchable WITHOUT cookies; the mid-2026 "empty media response" failure is fixed
  by yt-dlp's Instagram impersonation rework ([PR #17075](https://github.com/yt-dlp/yt-dlp/pull/17075),
  merged 2026-06-28; in yt-dlp master / the first stable after 2026.06.09) backed by `curl_cffi`.
  Verified end-to-end on a server from a non-residential IP. Changes: the `[instagram]` extra now
  pulls `curl_cffi`; the failure message now points at the yt-dlp upgrade (and clarifies cookies
  are only for private posts/stories), correcting 0.3.1's misleading "authentication required"
  wording. Cookie support from 0.3.1 (`QUARRY_INSTAGRAM_COOKIES` /
  `QUARRY_INSTAGRAM_COOKIES_FROM_BROWSER`) stays for private content.

## [0.3.1]

### Fixed
- **Instagram adapter — cookie support + correct error classification.** As of 2026
  Instagram blocks logged-out yt-dlp extraction even for public reels ("Instagram sent an
  empty media response"). The adapter now accepts optional cookies — `QUARRY_INSTAGRAM_COOKIES`
  (path to a Netscape cookies.txt from a logged-in browser) or
  `QUARRY_INSTAGRAM_COOKIES_FROM_BROWSER` (e.g. `firefox`, or `chrome:Profile`) — passed
  through to yt-dlp for both metadata and audio. Without cookies it now raises a clean,
  actionable error naming the env vars (previously the "empty media response" phrasing fell
  through the login-hint classifier and dumped the raw yt-dlp error). Mirrors the reddit-OAuth
  optional-credential pattern: the core stays key-free; adapters may use optional credentials.

## [0.3.0]

### Added
- **Groundedness lint check** (`[lint] groundedness`, default off) — an anti-fabrication /
  anti-cross-source-bleed guardrail. For each article it extracts **bolded named terms**
  (`**...**` spans containing an uppercase letter — build names, products, proper nouns)
  and flags any whose content words are **all absent** from the article's cited *text*
  sources (`.md`/`.txt`; PDFs/binaries and source-less articles are skipped — unverifiable).
  Word-level (not phrase-level) matching means faithful paraphrase and synthesis are *not*
  flagged — only wholly-foreign named things surface. Advisory by default; add
  `"groundedness"` to `[lint] fail_on` to make `quarry finish` abort on ungrounded terms.
  Reports under `--- UNGROUNDED TERMS ---` with an `Ungrounded terms:` count.
  Motivation: an LLM compiling an article pulled build names from a *neighbouring* cited
  source during cross-linking and merged them into an article that credited only one
  source — code catches what trusting the model didn't.

## [0.2.3]

### Added
- `reddit` adapter optional **OAuth path** (PRAW, read-only client-credentials — only
  `QUARRY_REDDIT_CLIENT_ID` + `QUARRY_REDDIT_CLIENT_SECRET`, no username/password). Used
  automatically when both env vars are set; falls back to the no-key curl_cffi path
  otherwise. OAuth gets Reddit's ~100 QPM authenticated budget, immune to the IP-reputation
  throttle that hits the no-key path (which communicates no Retry-After). New
  `[reddit-oauth]` extra; setup process documented in the adapter. `quarry doctor` reports
  whether OAuth is configured.

### Note
- Principle refinement: the core never reads the environment and needs no keys, but
  **adapters may use optional credentials** (reddit OAuth, instagram cookies); the no-key
  path remains the default and the test suite still runs with zero keys.

## [0.2.2]

### Changed
- `reddit` adapter now fetches via **curl_cffi** (`impersonate="chrome"`) instead of
  stdlib urllib — Reddit TLS/JA3-fingerprint-blocks pure-Python clients (urllib 403,
  browser-handshake 200). Uses Reddit's required descriptive User-Agent format. `[reddit]`
  extra is now `curl_cffi` (was stdlib-only). No-key/best-effort (rate-limited); OAuth/PRAW
  remains the reliable upgrade. Resolves `/s/` share links via the redirect.

## [0.2.1]

### Fixed
- `reddit` adapter now resolves `/s/` share links to the canonical permalink before
  fetching `.json` (share links are redirects and don't accept a `.json` suffix directly).

## [0.2.0]

### Added
- New source adapters: **`reddit`** (public `.json`, stdlib-only), **`github`** (via
  `gitingest`), **`pdf`** (PyMuPDF4LLM + auto Tesseract OCR for scanned pages),
  **`instagram`** (best-effort caption + audio; public reels/posts only).
- YouTube adapter gains a deterministic transcript **fallback chain**: captions →
  yt-dlp auto-subs → local **faster-whisper** (audio via yt-dlp + ffmpeg).
- `transcribe` module: local speech-to-text via faster-whisper.
- New extras: `[reddit]` (none), `[github]`, `[pdf]`, `[instagram]`, `[whisper]`.
  Heavy local models ship as optional extras, never core (PEP 771).

### Principle
- Adapters extract RAW content deterministically (no LLM, no API key); generative
  steps (distillation, summarization, vision-reading) stay outside the harness.

## [Unreleased]

### Added
- Initial implementation, generalised from the private `bin/kb` harness.
- Configuration layer (`quarry.toml`) with `quarry init` scaffolding a fully-commented
  default; walk-up discovery, `[tool.quarry]` fallback, validation (unknown-key warnings,
  type and enum errors), and a `Config` dataclass threaded through every command.
- Store path templating: `raw_layout` and `slug` from config across the full token set.
- Compile-manifest seam (`manifest.py`) — write/load/hash round-trip.
- Adapters: contract + registry with entry-point plugin discovery and an `enabled`
  allowlist; built-in `youtube` and `web` adapters (extras-gated, hermetically tested).
- `ingest` (resolve → fetch → raw → manifest with an `on_duplicate` dedup pre-check) and
  `finish` (provenance verify → lint → commit, push only when opted in).
- Config-driven structural-health `lint` returning a structured `LintResult`, with a
  golden-output test.
- Optional `discovery` backend (`qmd`) powering dedup, `related`, and `densify`; degrades
  gracefully when the backend is `none` or the tool is absent.
- `doctor` command; commands `init`, `adapters`, `ingest`, `finish`, `lint`, `related`,
  `densify`.
- Extensive hermetic test suite (no network, no API keys) with a ≥90% coverage gate,
  `ruff`, and a Python 3.11–3.13 CI matrix.

[Unreleased]: https://github.com/asachs/quarry-kb/commits/master
