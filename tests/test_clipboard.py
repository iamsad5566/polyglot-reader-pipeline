import subprocess

import pytest

from src.ingestion.clipboard import (
    ClipboardError,
    article_from_clipboard_text,
    clipboard_commands,
    clipboard_url,
    read_clipboard,
)


def fake_runner(outputs):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd[0])
        code, out = outputs[cmd[0]]
        return subprocess.CompletedProcess(cmd, code, stdout=out, stderr="")

    run.calls = calls
    return run


def test_platform_commands():
    assert clipboard_commands("darwin") == [["pbpaste"]]
    assert clipboard_commands("win32")[0][0] == "powershell"
    assert [c[0] for c in clipboard_commands("linux")] == ["wl-paste", "xclip", "xsel"]


def test_read_clipboard_macos():
    runner = fake_runner({"pbpaste": (0, "Hello – café")})
    assert read_clipboard("darwin", runner=runner, which=lambda c: "/usr/bin/" + c) == "Hello – café"


def test_read_clipboard_linux_falls_back_to_available_tool():
    runner = fake_runner({"xclip": (1, ""), "xsel": (0, "from xsel")})
    which = lambda c: None if c == "wl-paste" else f"/usr/bin/{c}"  # noqa: E731
    assert read_clipboard("linux", runner=runner, which=which) == "from xsel"
    assert runner.calls == ["xclip", "xsel"]


def test_read_clipboard_no_tool():
    with pytest.raises(ClipboardError, match="wl-paste"):
        read_clipboard("linux", runner=fake_runner({}), which=lambda c: None)


@pytest.mark.parametrize(
    "text,url",
    [
        ("  https://example.com/a?b=1 \n", "https://example.com/a?b=1"),
        ("http://x.org", "http://x.org"),
        ("see https://example.com", None),
        ("https://a.com https://b.com", None),
        ("plain text", None),
    ],
)
def test_clipboard_url(text, url):
    assert clipboard_url(text) == url


def test_markdown_heading_becomes_title():
    art = article_from_clipboard_text("# Night Trains\n\nOperators doubled down on routes.")
    assert art.title == "Night Trains"
    assert art.text == "Operators doubled down on routes."
    assert art.source == "clipboard" and art.url is None


def test_short_headline_line_becomes_title():
    art = article_from_clipboard_text("The Quiet Return\n\nBody sentence one. Body two.")
    assert art.title == "The Quiet Return"
    assert art.text.startswith("Body sentence one.")


def test_plain_paragraph_gets_generated_title():
    art = article_from_clipboard_text("Operators doubled down on routes.\n\nAnother paragraph here.")
    assert art.title.startswith("Clipboard ")
    assert art.text.startswith("Operators doubled down")


def test_same_text_same_article_id():
    a = article_from_clipboard_text("Some article text that is pasted.")
    b = article_from_clipboard_text("Some   article text that is pasted.\n")
    assert a.article_id == b.article_id


@pytest.mark.parametrize("text", ["", "   \n\n ", "# Only a title"])
def test_empty_or_title_only_rejected(text):
    with pytest.raises(ClipboardError):
        article_from_clipboard_text(text)
