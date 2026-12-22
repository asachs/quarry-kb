"""Links recognised in every form, single-photo posts, pushes that recover, and the rules
`finish` and `lint` enforce (0.12.0). No network."""

import subprocess
from pathlib import Path

import pytest

from quarry import config, finish, git, lint, manifest, pending, promo, transcribe, urls
from quarry.adapters import registry
from quarry.adapters.instagram import InstagramAdapter, best_image_url
from quarry.cli import main
from quarry.errors import QuarryError

# --- links -----------------------------------------------------------------------

IG_FORMS = [
    "https://www.instagram.com/reel/DhC_8-a/?knvt=MWF5Nm5s==",
    "https://instagram.com/reel/DhC_8-a",
    "https://www.instagram.com/reels/DhC_8-a/?lqvp=x&igsh=y",
    "https://www.instagram.com/p/DhC_8-a/?img_index=3",
    "https://www.instagram.com/some.user_1/reel/DhC_8-a/",
    "https://www.instagram.com/tv/DhC_8-a/#x",
]
YT_FORMS = [
    "https://youtu.be/5H-s-TIO0QE?si=abc",
    "https://www.youtube.com/watch?v=5H-s-TIO0QE&t=3s",
    "https://m.youtube.com/watch?list=PL1&v=5H-s-TIO0QE",
    "https://www.youtube.com/shorts/5H-s-TIO0QE",
    "https://www.youtube.com/live/5H-s-TIO0QE?feature=share",
]


@pytest.mark.parametrize("forms", [IG_FORMS, YT_FORMS])
def test_every_form_of_a_link_is_one_link(forms):
    assert len({pending.normalize_url(u) for u in forms}) == 1


def test_different_posts_stay_different():
    n = pending.normalize_url
    assert n("https://instagram.com/p/AbC") != n("https://instagram.com/p/abc")  # case counts
    assert n("https://instagram.com/bob/") == "https://instagram.com/bob"
    assert n("https://youtube.com/@chan/videos") == "https://youtube.com/@chan/videos"
    # another site's page that mentions a post in its query is not that post
    other = "https://example.com/r?u=https://instagram.com/p/ABC/"
    assert n(other).startswith("https://example.com/r?u=")


@pytest.mark.parametrize("url", IG_FORMS)
def test_every_instagram_form_reaches_the_instagram_adapter(cfg, url):
    a = registry.resolve_adapter(cfg, url)
    assert a.name == "instagram" and a._shortcode(url) == "DhC_8-a"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.instagram.com/reels/audio/123/",
        "https://www.instagram.com/share/reel/TOKEN",
        "https://www.instagram.com/reels/",
    ],
)
def test_instagram_links_that_name_no_post(url):
    assert urls.instagram_code(url) is None


# --- single-photo posts ----------------------------------------------------------

NO_VIDEO = "ERROR: [Instagram] DhK: There is no video in this post"


def _photo_adapter(monkeypatch, *, ocr=True, info=None):
    a = InstagramAdapter()
    a.cfg = type("Cfg", (), {"instagram": config.InstagramConfig(media=True, ocr=ocr)})()
    thumbs = [{"url": "https://cdn/s.jpg", "width": 100, "height": 100}]
    thumbs.append({"url": "https://cdn/big.jpg", "width": 1080, "height": 1350})
    base = {"description": "A free course\nmore", "thumbnails": thumbs}
    monkeypatch.setattr(a, "_info", lambda url: base if info is None else info)
    monkeypatch.setattr(
        a, "_video", lambda url, d: (_ for _ in ()).throw(RuntimeError(NO_VIDEO))
    )
    monkeypatch.setattr(a, "_download", lambda u, d: bool(Path(d).write_text(u)))
    monkeypatch.setattr(a, "_tool", lambda name: True)
    monkeypatch.setattr(a, "_ocr", lambda p: "SEEING THROUGH PHOTOGRAPHS")
    monkeypatch.setattr(transcribe, "available", lambda: True)
    monkeypatch.setattr(a, "_audio", lambda url, d: pytest.fail("a photo has no audio"))
    return a


def _stages(r):
    return {s["name"]: s["status"] for s in r.stages}


def test_photo_post_keeps_its_picture(monkeypatch):
    r = _photo_adapter(monkeypatch).fetch("https://www.instagram.com/p/DhK/")
    assert Path(r.assets["photo.jpg"]).read_text() == "https://cdn/big.jpg"
    assert "SEEING THROUGH PHOTOGRAPHS" in r.content and "failed" not in r.content
    assert r.metadata["kind"] == "photo"
    assert _stages(r) == {"metadata": "ok", "caption": "ok", "photo": "ok", "on-screen text": "ok"}


def test_photo_post_without_ocr_or_image(monkeypatch):
    r = _photo_adapter(monkeypatch, ocr=False).fetch("https://www.instagram.com/p/DhK/")
    assert _stages(r)["on-screen text"] == "skipped" and "photo.jpg" in r.assets
    r = _photo_adapter(monkeypatch, info={"description": "c"}).fetch(
        "https://www.instagram.com/p/DhK/"
    )
    assert _stages(r)["photo"] == "failed" and "photo download failed" in r.content


def test_photo_download_error_is_recorded(monkeypatch):
    a = _photo_adapter(monkeypatch)
    monkeypatch.setattr(a, "_download", lambda u, d: (_ for _ in ()).throw(OSError("gone")))
    r = a.fetch("https://www.instagram.com/p/DhK/")
    bad = next(s for s in r.stages if s["name"] == "photo")
    assert bad["status"] == "failed" and "gone" in bad["detail"] and r.assets == {}


CDN = "https://cdn.example/a.jpg?_nc_cat=1&stp="
SQUARE = {"url": CDN + "c0.248.1504.1504a_dst-jpg_e35_s1080x1080_tt6"}
SMALL_SQUARE = {"url": CDN + "c0.248.1504.1504a_dst-jpg_e35_s150x150_tt6"}
SCALED = {"url": CDN + "dst-jpg_e35_p1080x1080_tt6"}
FULL = {"url": CDN + "dst-jpg_e35_tt6"}


@pytest.mark.parametrize(
    ("entry", "want"),
    [
        # what yt-dlp returns for a tall post: no sizes, square cut-outs first
        ({"thumbnails": [SQUARE, SMALL_SQUARE, SCALED, FULL], "thumbnail": FULL["url"]}, FULL),
        ({"thumbnails": [SQUARE, SCALED, FULL]}, FULL),
        ({"thumbnails": [SQUARE, FULL], "thumbnail": SQUARE["url"]}, FULL),
        ({"thumbnails": [SQUARE], "thumbnail": FULL["url"]}, FULL),
        # a small whole picture beats a big cut-out
        (
            {
                "thumbnails": [
                    SQUARE | {"width": 1080, "height": 1080},
                    SCALED | {"width": 640, "height": 800},
                ]
            },
            SCALED,
        ),
        # only cut-outs on offer: better than nothing
        ({"thumbnails": [SMALL_SQUARE, SQUARE]}, SQUARE),
        ({"thumbnail": SQUARE["url"]}, SQUARE),
    ],
)
def test_whole_picture_is_chosen_over_a_square_cut_out(entry, want):
    assert best_image_url(entry) == want["url"]


def test_no_image_at_all():
    assert best_image_url({}) is None


def test_photo_answer_is_not_printed_as_an_error(capsys):
    yt_dlp = pytest.importorskip("yt_dlp")
    from quarry.adapters.instagram import YtdlpLog

    with yt_dlp.YoutubeDL({"quiet": True, "logger": YtdlpLog()}) as y:
        for message in (NO_VIDEO, "ERROR: [Instagram] DhK: empty media response"):
            with pytest.raises(yt_dlp.utils.DownloadError):
                y.report_error(message.removeprefix("ERROR: "))
    err = capsys.readouterr().err
    assert "no video in this post" not in err and "empty media response" in err


# --- finish: pushing ---------------------------------------------------------------

SLUG = "2026-12-01_comment-guide-and-ill-send-the-whole-thing-over"
RAW = f"raw/2026/12/{SLUG}.md"
CAPTION = "Comment GUIDE and I'll send the whole thing over"


def _git(root, *args):
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True)
    return r.stdout.strip()


def _identity(root):
    _git(root, "config", "user.email", "t@e.com")
    _git(root, "config", "user.name", "T")


def _article(root, name="wiki/ai/guide-reel.md", body="Text. See [Base](base.md).\n", extra=""):
    p = root / name
    p.write_text(f"---\ntitle: G\nsources:\n  - {RAW}\n{extra}---\n\n{body}", encoding="utf-8")
    return name


@pytest.fixture
def clone(tmp_path):
    """A store cloned from a bare remote, with one capture waiting for its article."""
    _git(tmp_path, "init", "-q", "--bare", "remote.git")
    _git(tmp_path, "clone", "-q", "remote.git", "a")
    root = tmp_path / "a"
    _identity(root)
    (root / "quarry.toml").write_text("[store]\n")
    (root / ".gitignore").write_text(".quarry/\n")
    (root / "wiki/ai").mkdir(parents=True)
    (root / "wiki/ai/base.md").write_text("---\ntitle: Base\n---\n\nbase\n")
    (root / RAW).parent.mkdir(parents=True)
    (root / RAW).write_text(f"---\nsource: https://x\n---\n\n## Caption\n{CAPTION}\n")
    cfg = config.load(root)
    m = manifest.build(
        slug=SLUG,
        source_url="https://x",
        adapter="fake",
        raw_path=RAW,
        content="c",
        target_wiki_path=None,
        required_frontmatter=[],
        metadata={"title": CAPTION, "title_is_caption": True},
    )
    manifest.write(cfg, SLUG, m)
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    _git(root, "push", "-q", "-u", "origin", "HEAD")
    return root


def _someone_else_pushes(root, rel="other.txt", text="x\n"):
    other = root.parent / "b"
    _git(root.parent, "clone", "-q", "remote.git", "b")
    _identity(other)
    (other / rel).write_text(text)
    _git(other, "add", "-A")
    _git(other, "commit", "-qm", "other")
    _git(other, "push", "-q")


def _unpushed(root):
    _git(root, "fetch", "-q")
    return git.ahead(root)


def test_push_takes_in_newer_remote_commits(clone):
    _someone_else_pushes(clone)
    _article(clone)
    (clone / "wiki/ai/base.md").write_text("---\ntitle: Base\n---\n\nunfinished\n")
    res = finish.run(config.load(clone), SLUG, push=True)
    assert res["committed"] and res["pushed"] and _unpushed(clone) == 0
    assert (clone / "other.txt").exists()
    # another ingest's unfinished edit is neither lost nor committed
    assert "unfinished" in (clone / "wiki/ai/base.md").read_text()
    assert _git(clone, "status", "--porcelain") == "M wiki/ai/base.md"


def test_finish_again_pushes_what_was_left_behind(clone, monkeypatch, capsys):
    """The bug: the second run said all was well and pushed nothing."""
    _article(clone)
    monkeypatch.chdir(clone)
    real = git.push
    monkeypatch.setattr(git, "push", lambda root: (_ for _ in ()).throw(QuarryError("offline")))
    assert main(["finish", SLUG, "--push"]) == 1
    assert _unpushed(clone) == 1
    monkeypatch.setattr(git, "push", real)
    assert main(["finish", SLUG, "--push"]) == 0
    assert "pushed what an earlier run had committed" in capsys.readouterr().out
    assert _unpushed(clone) == 0
    res = finish.run(config.load(clone), SLUG, push=True)  # nothing left: says so
    assert not res["committed"] and not res["pushed"]


def test_push_conflict_is_undone_and_reported(clone):
    _someone_else_pushes(clone, "wiki/ai/guide-reel.md", "theirs\n")
    _article(clone)
    with pytest.raises(QuarryError, match="NOT pushed"):
        finish.run(config.load(clone), SLUG, push=True)
    assert _git(clone, "status", "--porcelain") == ""  # no half-finished merge
    assert _unpushed(clone) == 1


def test_ahead_without_an_upstream_is_zero(tmp_path):
    _git(tmp_path, "init", "-q")
    assert git.ahead(tmp_path) == 0


# --- finish: names, backlinks, messages ----------------------------------------------


def test_backlink_in_related_is_committed_with_the_article(clone):
    _article(clone)
    (clone / "wiki/ai/base.md").write_text(
        "---\ntitle: Base\nrelated:\n  - ai/guide-reel.md\n---\n\nbase\n"
    )
    (clone / "wiki/ai/bad.md").write_text("---\nrelated: [\n---\n\nx\n")
    res = finish.run(config.load(clone), SLUG)
    assert "wiki/ai/base.md" in res["staged"] and "wiki/ai/bad.md" not in res["staged"]


def _refusing(root):
    (root / "quarry.toml").write_text("[store]\n[finish]\nrefuse_caption_names = true\n")
    return config.load(root)


@pytest.mark.parametrize(
    "stem",
    [
        "comment-guide-and-ill-send-the-whole-thing-over",
        SLUG,
        "comment-guide-and-ill-send-the-whole-thing",  # cut short
    ],
)
def test_caption_names_are_refused_when_asked(clone, stem):
    _article(clone, f"wiki/ai/{stem}.md")
    with pytest.raises(QuarryError, match="named after the post's caption"):
        finish.run(_refusing(clone), SLUG)


def test_subject_names_pass(clone):
    _article(clone)
    assert finish.run(_refusing(clone), SLUG)["committed"]


def test_caption_rule_leaves_other_names_alone():
    def why(title, stem, caption=True):
        m = {"metadata": {"title": title, "title_is_caption": caption}}
        return finish.caption_name_problem(m, f"wiki/x/{stem}.md")

    assert why("Same-day focaccia", "same-day-focaccia") is None  # a caption that is a subject
    long = "How Uber evals one million agent skills"
    assert why(long, "how-uber-evals-one-million-agent-skills")
    assert why(long, "how-uber-evals-one-million-agent-skills", caption=False) is None
    assert finish.caption_name_problem({}, "wiki/x/a.md") is None


def test_lint_failure_names_the_culprit_and_the_fix(clone):
    (clone / "quarry.toml").write_text('[store]\n[lint]\nfail_on = ["orphans", "nonsense"]\n')
    _article(clone)
    with pytest.raises(QuarryError) as e:
        finish.run(config.load(clone), SLUG)
    assert "orphans: ai/guide-reel.md" in str(e.value) and "does not count" in str(e.value)


def test_details_are_capped():
    r = lint.LintResult(broken=[(f"{i}.md", "x.md") for i in range(8)])
    text = r.details(["broken_links"])
    assert "0.md -> x.md" in text and "3 more" in text


def test_compile_spec_asks_for_name_backlink_and_flag(cfg, monkeypatch, capsys):
    from quarry.adapters.base import Adapter, FetchResult

    class Fake(Adapter):
        name = "fake"

        def fetch(self, url):
            meta = {"title": CAPTION, "date": "2026-12-01", "url": url, "title_is_caption": True}
            return FetchResult(content=f"# t\n\n## Caption\n{CAPTION}\n", metadata=meta)

        def matches(self, url):
            return True

    monkeypatch.setattr(registry, "resolve_adapter", lambda c, u: Fake())
    toml = '[lint]\npromo_marker = "⚠️"\nfail_on = ["orphans"]\n[finish]\n'
    (cfg.root / "quarry.toml").write_text(toml + "refuse_caption_names = true\n", encoding="utf-8")
    assert main(["ingest", "https://x", "--topic", "ai"]) == 0
    out = capsys.readouterr().out
    assert "wiki/ai/<subject>.md" in out
    assert "BEFORE finish: link to the new article" in out
    assert "PROMOTIONAL SOURCE" in out and "Comment GUIDE and I'll" in out


# --- lint ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Comment “TRADE” and I’ll send you the repo",
        'comment "SETUP" below to receive the free guide',
        "COMMENT ROADMAP to get the complete kit",
        "Comment Kronosis and I'll send you the link",
        "comment with the word “Joints” for the file",
    ],
)
def test_comment_bait_is_recognised(text):
    assert promo.comment_bait(f"## Caption\n{text}\n")


@pytest.mark.parametrize(
    "raw",
    [
        "## Caption\nLeave a comment below. What do you think?\n",
        "## Caption\nQuestions? Comment or DM me to get in touch\n",
        "## Capture notes\nComment X and I'll send it\n",  # not the creator's words
        "Comment X and I'll send it\n",  # an article about the trick
    ],
)
def test_ordinary_text_is_not_bait(raw):
    assert promo.comment_bait(raw) is None


def _lint(root, toml=""):
    (root / "quarry.toml").write_text("[store]\n" + toml, encoding="utf-8")
    return lint.run(config.load(root))


def test_promo_needs_the_marker_in_article_and_index(clone):
    on = '[lint]\npromo_marker = "⚠️"\nfail_on = ["promo"]\n'
    _article(clone)
    index = clone / "wiki/index.md"
    index.write_text("- [G](ai/guide-reel.md) — a guide\n- [B](ai/base.md) — b\n")
    assert _lint(clone).unflagged_promo == []  # off by default
    r = _lint(clone, on)
    assert [a for a, _ in r.unflagged_promo] == ["ai/guide-reel.md"] * 2
    assert r.fails(["promo"]) and "PROMOTIONAL SOURCE NOT FLAGGED" in r.report
    # U+26A0 with and without the variation selector are the same sign
    _article(clone, body="\u26a0 Lead-gen reel. [Base](base.md)\n")
    index.write_text("- [G](ai/guide-reel.md) — \u26a0\ufe0f a guide\n", encoding="utf-8")
    assert _lint(clone, on).unflagged_promo == []


def test_dead_raw_and_index_links_fields_and_bare_entries(clone):
    (clone / "raw/apple").mkdir()
    (clone / "raw/apple/Note (1) Name.md").write_text("x")
    _article(
        clone,
        body="[ok](<../../raw/apple/Note (1) Name.md>) [ok2](../../raw/apple/Note%20(1)%20Name.md)"
        " [dir](../../raw/apple/) [web](https://e.com/raw/x) `[code](../../raw/code.md)`\n"
        "[dead](../../raw/gone/) [short](../raw/apple/)\n",
        extra="updated: 2026-12-01\nrelated: []\n",
    )
    (clone / "wiki/index.md").write_text(
        "- [G](ai/guide-reel.md)\n- [B](ai/base.md) — base\n- [Gone](guide-reel.md) — moved\n"
    )
    r = _lint(clone)
    assert r.broken_raw == [
        ("ai/guide-reel.md", "../../raw/gone/"),
        ("ai/guide-reel.md", "../raw/apple/"),
    ]
    assert r.broken_index == ["guide-reel.md"] and r.bare_index == ["ai/guide-reel.md"]
    assert r.missing_fields == [("ai/base.md", k) for k in ("updated", "sources", "related")]
    for name in ("raw_links", "index_links", "required_fields", "bare_index"):
        assert r.fails([name]) and not r.fails(["broken_links"])
    assert "DEAD LINKS IN THE INDEX: 1" in r.report


def test_lint_without_an_index(clone):
    assert _lint(clone).broken_index == []
    assert _lint(clone, '[lint]\nindex_file = ""\n').bare_index == []
