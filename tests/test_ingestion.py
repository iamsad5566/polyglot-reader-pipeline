import pytest

from src.ingestion.http import MIN_INTERVAL_SECONDS, RateLimiter
from src.ingestion.local import load_local_article
from src.ingestion.store import ArticleStore
from src.ingestion.text_utils import normalize_text, slugify, strip_html
from src.ingestion.web import MIN_FULLTEXT_CHARS, fetch_article, fetch_rss
from src.models import Article, compute_article_id, sha256_hex
from tests.conftest import SAMPLE_ARTICLE

LONG_PARA = "Rail operators have doubled down on overnight services across the continent. " * 30
ARTICLE_HTML = f"""<html><head><title>Teaser Story</title></head><body>
<nav>Home | About</nav>
<article><h1>Teaser Story</h1><p>{LONG_PARA}</p><p>{LONG_PARA}</p></article>
<footer>Copyright</footer></body></html>"""


def rss_feed(full_text: str) -> bytes:
    return f"""<?xml version="1.0"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
<title>Test Feed</title><link>https://example.com</link><description>d</description>
<item><title>Full Story</title><link>https://example.com/full</link>
<pubDate>Mon, 01 Jan 2026 00:00:00 GMT</pubDate>
<content:encoded><![CDATA[<p>{full_text}</p>]]></content:encoded></item>
<item><title>Teaser Story</title><link>https://example.com/teaser</link>
<description>Short teaser only.</description></item>
<item><title>Old Story</title><link>https://example.com/old</link>
<content:encoded><![CDATA[<p>{full_text}</p>]]></content:encoded></item>
</channel></rss>""".encode()


class FakeFetcher:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        return self.pages[url]


# ---- ids / text utils ------------------------------------------------------

def test_article_id_uses_url_hash():
    assert compute_article_id("https://a.com/x", "text") == sha256_hex("https://a.com/x")
    assert compute_article_id(None, "body") == sha256_hex("body")
    assert Article(title="t", text="x", source="s", url="https://a.com/x").article_id == sha256_hex("https://a.com/x")


def test_normalize_text_keeps_paragraphs():
    assert normalize_text("a   b\n c\n\n\n d e") == "a b c\n\nd e"


def test_strip_html():
    assert strip_html("<p>Hello <b>world</b></p><script>x()</script><p>Bye</p>") == "Hello world\n\nBye"


@pytest.mark.parametrize("title,slug", [("The Quiet Return!", "the-quiet-return"), ("???", "article"), ("Café Ü", "cafe-u")])
def test_slugify(title, slug):
    assert slugify(title) == slug


# ---- local -----------------------------------------------------------------

def test_load_local_markdown_uses_heading_as_title():
    art = load_local_article(SAMPLE_ARTICLE)
    assert art.title == "The Quiet Return of the Night Train"
    assert not art.text.startswith("#")
    assert art.source == "local:sample_article.md"
    assert art.url is None
    assert art.article_id == sha256_hex(art.text)


def test_load_local_txt_title_from_filename(tmp_path):
    p = tmp_path / "my_test-article.txt"
    p.write_text("Body text here.\n\nSecond paragraph.")
    art = load_local_article(p)
    assert art.title == "my test article"
    assert art.text == "Body text here.\n\nSecond paragraph."


def test_load_local_rejects_other_types(tmp_path):
    p = tmp_path / "x.pdf"
    p.write_text("x")
    with pytest.raises(ValueError):
        load_local_article(p)


# ---- store / dedup -----------------------------------------------------------

def test_store_roundtrip_and_dedup(tmp_path, article):
    store = ArticleStore(tmp_path / "raw")
    assert not store.has_url(article.url)
    store.save(article)
    assert store.exists(article.article_id)
    assert store.has_url(article.url)
    loaded = store.load(article.article_id)
    assert loaded == article


# ---- rate limiter ------------------------------------------------------------

def test_rate_limiter_enforces_min_interval():
    now = [100.0]
    slept = []

    def sleeper(s):
        slept.append(s)
        now[0] += s

    lim = RateLimiter(clock=lambda: now[0], sleeper=sleeper)
    assert lim.wait() == 0.0
    now[0] += 0.5
    assert lim.wait() == pytest.approx(MIN_INTERVAL_SECONDS - 0.5)
    now[0] += 5
    assert lim.wait() == 0.0
    assert slept == [pytest.approx(1.5)]


def test_rate_limiter_rejects_too_fast():
    with pytest.raises(ValueError):
        RateLimiter(min_interval=0.5)


# ---- web (offline, fetcher injected) ----------------------------------------

def test_fetch_article_with_trafilatura():
    fetcher = FakeFetcher({"https://example.com/teaser": ARTICLE_HTML.encode()})
    art = fetch_article("https://example.com/teaser", fetcher=fetcher)
    assert "doubled down on overnight services" in art.text
    assert "Copyright" not in art.text
    assert art.url == "https://example.com/teaser"
    assert art.article_id == sha256_hex("https://example.com/teaser")


def test_fetch_rss_full_text_and_teaser_fallback():
    full = "Operators doubled down on night trains. " * 60
    assert len(full) > MIN_FULLTEXT_CHARS
    fetcher = FakeFetcher({
        "https://example.com/feed": rss_feed(full),
        "https://example.com/teaser": ARTICLE_HTML.encode(),
    })
    arts = fetch_rss("https://example.com/feed", limit=2, fetcher=fetcher)
    assert [a.title for a in arts] == ["Full Story", "Teaser Story"]
    assert arts[0].source == "Test Feed"
    assert arts[0].published_at.startswith("Mon, 01 Jan 2026")
    assert "doubled down on overnight services" in arts[1].text
    # full-text entry required no page fetch
    assert fetcher.calls == ["https://example.com/feed", "https://example.com/teaser"]


def test_fetch_rss_skips_known_urls_before_fetching():
    full = "Operators doubled down on night trains. " * 60
    fetcher = FakeFetcher({"https://example.com/feed": rss_feed(full)})
    arts = fetch_rss(
        "https://example.com/feed",
        limit=5,
        fetcher=fetcher,
        skip=lambda url: url in {"https://example.com/full", "https://example.com/teaser"},
    )
    assert [a.title for a in arts] == ["Old Story"]
    assert fetcher.calls == ["https://example.com/feed"]


def test_fetch_rss_bad_feed():
    fetcher = FakeFetcher({"https://example.com/feed": b"not xml at all <<<"})
    with pytest.raises(ValueError):
        fetch_rss("https://example.com/feed", fetcher=fetcher)


def test_fetch_rss_newest_first():
    body = "Operators doubled down on night trains. " * 60
    feed = f"""<?xml version="1.0"?><rss version="2.0"
xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>T</title>
<item><title>Older</title><link>https://e.com/1</link><pubDate>Mon, 01 Jan 2024 00:00:00 GMT</pubDate>
<content:encoded><![CDATA[<p>{body}</p>]]></content:encoded></item>
<item><title>Undated</title><link>https://e.com/2</link>
<content:encoded><![CDATA[<p>{body}</p>]]></content:encoded></item>
<item><title>Newest</title><link>https://e.com/3</link><pubDate>Sun, 01 Dec 2026 00:00:00 GMT</pubDate>
<content:encoded><![CDATA[<p>{body}</p>]]></content:encoded></item>
</channel></rss>""".encode()
    fetcher = FakeFetcher({"https://e.com/feed": feed})
    arts = fetch_rss("https://e.com/feed", limit=3, fetcher=fetcher)
    assert [a.title for a in arts] == ["Newest", "Older", "Undated"]
    assert [a.title for a in fetch_rss("https://e.com/feed", limit=1, fetcher=fetcher)] == ["Newest"]


# ---- feeds.yaml options: window / full_text_in_rss / min_word_count / category ----

def _feed(items):
    xml = "".join(
        f"<item><title>{t}</title><link>https://e.com/{slug}</link><pubDate>{d}</pubDate>"
        f"<content:encoded><![CDATA[<p>{body}</p>]]></content:encoded></item>"
        for t, slug, d, body in items
    )
    return (
        '<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">'
        f"<channel><title>T</title>{xml}</channel></rss>"
    ).encode()


LONG = "Operators doubled down on night trains. " * 60
SHORT = "Breaking: short flash."


def test_window_limits_checked_entries():
    fetcher = FakeFetcher({"https://e.com/feed": _feed([
        ("A", "a", "Mon, 03 Jan 2026 00:00:00 GMT", LONG),
        ("B", "b", "Mon, 02 Jan 2026 00:00:00 GMT", LONG),
        ("C", "c", "Mon, 01 Jan 2026 00:00:00 GMT", LONG),
    ])})
    arts = fetch_rss("https://e.com/feed", fetcher=fetcher, window=2, skip=lambda u: u.endswith("/a"))
    # A is read; only B is inside the 2-entry window, C is too old
    assert [a.title for a in arts] == ["B"]


def test_full_text_true_never_fetches_page():
    fetcher = FakeFetcher({"https://e.com/feed": _feed([("S", "s", "Mon, 01 Jan 2026 00:00:00 GMT", SHORT)])})
    arts = fetch_rss("https://e.com/feed", fetcher=fetcher, full_text_in_rss=True)
    assert arts[0].text == SHORT
    assert fetcher.calls == ["https://e.com/feed"]


def test_full_text_false_always_fetches_page():
    fetcher = FakeFetcher({
        "https://e.com/feed": _feed([("Long RSS", "teaser", "Mon, 01 Jan 2026 00:00:00 GMT", LONG)]),
        "https://e.com/teaser": ARTICLE_HTML.encode(),
    })
    (art,) = fetch_rss("https://e.com/feed", fetcher=fetcher, full_text_in_rss=False)
    assert "doubled down on overnight services" in art.text  # page text, not RSS body
    assert fetcher.calls == ["https://e.com/feed", "https://e.com/teaser"]


def test_min_word_count_skips_and_reports():
    fetcher = FakeFetcher({"https://e.com/feed": _feed([
        ("Long", "long", "Mon, 02 Jan 2026 00:00:00 GMT", LONG),
        ("Short", "short", "Mon, 01 Jan 2026 00:00:00 GMT", SHORT),
    ])})
    skipped = []
    arts = fetch_rss("https://e.com/feed", fetcher=fetcher, full_text_in_rss=True, min_word_count=350,
                     on_skip=lambda art, reason: skipped.append((art.title, reason)))
    assert [a.title for a in arts] == ["Long"]
    assert skipped == [("Short", "too short (3 < 350 words)")]


def test_category_is_attached():
    fetcher = FakeFetcher({"https://e.com/feed": _feed([("A", "a", "Mon, 01 Jan 2026 00:00:00 GMT", LONG)])})
    (art,) = fetch_rss("https://e.com/feed", fetcher=fetcher, category="tech")
    assert art.category == "tech"


def test_store_mark_skipped_counts_as_read(tmp_path):
    store = ArticleStore(tmp_path / "raw")
    art = Article(title="t", text="short", source="s", url="https://e.com/short")
    store.mark_skipped(art, "too short")
    assert store.has_url("https://e.com/short")


@pytest.mark.parametrize(
    "raw,clean",
    [
        ("https://e.com/a/?utm_source=feed", "https://e.com/a/"),
        ("https://E.com/a?id=3&utm_medium=rss&fbclid=x#top", "https://e.com/a?id=3"),
        ("https://e.com/a?page=2", "https://e.com/a?page=2"),
    ],
)
def test_canonical_url(raw, clean):
    from src.models import canonical_url

    assert canonical_url(raw) == clean


def test_tracking_params_do_not_break_dedup(tmp_path):
    store = ArticleStore(tmp_path / "raw")
    store.save(Article(title="t", text="x", source="s", url="https://e.com/a/?utm_source=feed"))
    assert store.has_url("https://e.com/a/")
    assert store.has_url("https://e.com/a/?utm_source=twitter&utm_medium=social")


def test_truncated_full_text_feed_warns(capsys):
    fetcher = FakeFetcher({"https://e.com/feed": _feed([("S", "s", "Mon, 01 Jan 2026 00:00:00 GMT", SHORT)])})
    assert fetch_rss("https://e.com/feed", fetcher=fetcher, full_text_in_rss=True, min_word_count=350) == []
    assert "full_text_in_rss: false" in capsys.readouterr().out
