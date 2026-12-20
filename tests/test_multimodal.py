from __future__ import annotations

import base64
import zipfile
from pathlib import Path
from typing import cast

import pytest

from haaarrr.attachments import AttachmentError, build_user_message, load_attachment
from haaarrr.cli import parse_args
from haaarrr.providers.anthropic import to_anthropic_messages
from haaarrr.providers.openrouter import to_openai_messages
from haaarrr.types import ImageBlock, Message, TextBlock, user_text
from haaarrr.ui.commands import SessionState, cmd_attach, cmd_detach
from tests.helpers import temp_dir


def make_pdf() -> bytes:
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /Contents 4 0 R >> endobj\n"
        b"4 0 obj << /Length 44 >> stream\n"
        b"BT /F1 12 Tf (Hello PDF) Tj ET\n"
        b"endstream endobj\n"
        b"trailer << /Root 1 0 R >>\n%%EOF\n"
    )


def test_image_attachments_become_base64_image_blocks() -> None:
    d = Path(temp_dir())
    raw = b"fake-png-bytes"
    (d / "pic.png").write_bytes(raw)
    block = cast(ImageBlock, load_attachment(str(d), "pic.png"))
    assert block["type"] == "image"
    assert block["media_type"] == "image/png"
    assert block["data"] == base64.b64encode(raw).decode("ascii")
    assert block["path"] == "pic.png"


def test_text_html_and_document_extraction() -> None:
    d = Path(temp_dir())
    (d / "notes.md").write_text("# Title\nhello world\n", encoding="utf-8")
    text_block = cast(TextBlock, load_attachment(str(d), "notes.md"))
    assert text_block["type"] == "text"
    assert '<document path="notes.md" type="text">' in text_block["text"]
    assert "hello world" in text_block["text"]

    (d / "page.html").write_text(
        "<html><head><style>p{color:red}</style><script>alert(1)</script></head>"
        "<body><h1>Hello</h1><p>World &amp; friends</p></body></html>",
        encoding="utf-8",
    )
    html_block = cast(TextBlock, load_attachment(str(d), "page.html"))
    assert html_block["type"] == "text"
    assert "Hello" in html_block["text"] and "World & friends" in html_block["text"]
    assert "alert" not in html_block["text"] and "color:red" not in html_block["text"]

    (d / "doc.pdf").write_bytes(make_pdf())
    pdf_block = cast(TextBlock, load_attachment(str(d), "doc.pdf"))
    assert pdf_block["type"] == "text"
    assert "Hello PDF" in pdf_block["text"]

    with zipfile.ZipFile(d / "doc.docx", "w") as zf:
        zf.writestr(
            "word/document.xml",
            '<w:document xmlns:w="w"><w:body><w:p><w:r><w:t>Docx Hello</w:t></w:r></w:p></w:body></w:document>',
        )
    docx_block = cast(TextBlock, load_attachment(str(d), "doc.docx"))
    assert "Docx Hello" in docx_block["text"]

    with zipfile.ZipFile(d / "book.xlsx", "w") as zf:
        zf.writestr(
            "xl/sharedStrings.xml",
            '<sst xmlns="x"><si><t>Alpha</t></si><si><t>Beta</t></si></sst>',
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet xmlns="x"><sheetData><row><c t="s"><v>0</v></c><c t="s"><v>1</v></c></row></sheetData></worksheet>',
        )
    xlsx_block = cast(TextBlock, load_attachment(str(d), "book.xlsx"))
    assert "Alpha\tBeta" in xlsx_block["text"]

    with zipfile.ZipFile(d / "slides.pptx", "w") as zf:
        zf.writestr(
            "ppt/slides/slide1.xml",
            '<p:sld xmlns:p="p" xmlns:a="a"><a:t>Slide One</a:t></p:sld>',
        )
    pptx_block = cast(TextBlock, load_attachment(str(d), "slides.pptx"))
    assert "Slide One" in pptx_block["text"]

    with zipfile.ZipFile(d / "doc.odt", "w") as zf:
        zf.writestr(
            "content.xml",
            '<office:document xmlns:office="o"><office:body><office:text><text:p xmlns:text="t">ODT Text</text:p></office:text></office:body></office:document>',
        )
    odt_block = cast(TextBlock, load_attachment(str(d), "doc.odt"))
    assert "ODT Text" in odt_block["text"]


def test_attachment_errors_and_path_jail() -> None:
    d = Path(temp_dir())
    (d / "data.bin").write_text("x", encoding="utf-8")
    with pytest.raises(AttachmentError, match="Unsupported"):
        load_attachment(str(d), "data.bin")
    with pytest.raises(AttachmentError, match="not found"):
        load_attachment(str(d), "missing.png")
    with pytest.raises(AttachmentError):
        load_attachment(str(d), "../outside.txt")
    (d / "empty.txt").write_text("   \n", encoding="utf-8")
    with pytest.raises(AttachmentError, match="No readable text"):
        load_attachment(str(d), "empty.txt")


def test_build_user_message_and_provider_serialization() -> None:
    d = Path(temp_dir())
    (d / "pic.png").write_bytes(b"img")
    (d / "notes.txt").write_text("doc text", encoding="utf-8")
    msg = build_user_message("What is this?", ["pic.png", "notes.txt"], str(d))
    assert msg["role"] == "user"
    assert [b["type"] for b in msg["content"]] == ["image", "text", "text"]
    assert msg["content"][-1] == {"type": "text", "text": "What is this?"}

    openai_messages = to_openai_messages("sys", [msg])
    user_part = openai_messages[1]
    assert isinstance(user_part["content"], list)
    assert user_part["content"][0]["type"] == "image_url"
    assert user_part["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert any(part.get("text") == "What is this?" for part in user_part["content"])

    # Plain text-only messages keep the old compact string representation.
    plain = to_openai_messages("sys", [user_text("hi")])
    assert plain[1] == {"role": "user", "content": "hi"}

    anthropic_messages = to_anthropic_messages([msg])
    image = anthropic_messages[0]["content"][0]
    assert image["type"] == "image"
    assert image["source"]["type"] == "base64"
    assert image["source"]["media_type"] == "image/png"
    assert image["source"]["data"] == base64.b64encode(b"img").decode("ascii")


def test_cli_attach_trajectory_and_slash_commands() -> None:
    args = parse_args(["-p", "hi", "--attach", "a.png", "-a", "b.pdf", "--trajectory", "t.jsonl"])
    assert args.attach == ["a.png", "b.pdf"]
    assert args.trajectory == "t.jsonl"
    assert parse_args(["--git-checkpoints", "--worktree", "--sandbox", "bwrap"]).sandbox == "bwrap"

    state = SessionState()
    assert "Attached a.png" in cmd_attach("a.png", state)
    assert state.pending_attachments == ["a.png"]
    assert "Pending attachments:\na.png" == cmd_attach("", state)
    assert cmd_detach("", state) == "Cleared pending attachments."
    assert cmd_detach("", state) == "No pending attachments."


def test_compaction_counts_image_tokens_reasonably() -> None:
    from haaarrr.agent.compaction import estimate_tokens

    msg: Message = {
        "role": "user",
        "content": [
            {"type": "text", "text": "abcd"},
            {"type": "image", "media_type": "image/png", "data": "a" * 100000},
        ],
    }
    # 4 chars text + 4000 image estimate chars = 4004 / 4 = 1001 tokens.
    assert estimate_tokens([msg]) == 1001
