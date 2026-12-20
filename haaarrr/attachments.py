"""attachments.py: load images and standard document types as message blocks.

Images become base64 `ImageBlock`s passed through to the model provider.
Documents are converted to readable text locally using only the standard
library (plus `pdftotext` when available for PDFs):

  images:     png, jpg/jpeg, gif, webp
  text/code:  txt, md, rst, csv, tsv, json, jsonl, yaml, yml, toml, ini, xml, logs, source code
  documents:  html/htm, pdf, docx, xlsx, pptx, odt/ods/odp, rtf
"""

from __future__ import annotations

import base64
import re
import shutil
import subprocess
import zipfile
import zlib
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from haaarrr.tools.paths import resolve_in_cwd
from haaarrr.tools.tool import ToolError
from haaarrr.tools.truncate import truncate_middle
from haaarrr.types import ContentBlock, ImageBlock, Message, TextBlock

MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
MAX_DOCUMENT_CHARS = 100_000

IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}

TEXT_EXTENSIONS = {
    ".txt",
    ".text",
    ".md",
    ".markdown",
    ".rst",
    ".csv",
    ".tsv",
    ".json",
    ".jsonl",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
    ".log",
    ".xml",
    ".sql",
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".hpp",
    ".rb",
    ".php",
    ".sh",
    ".css",
    ".scss",
    ".jsx",
}


class AttachmentError(RuntimeError):
    """User-facing attachment loading error."""


class _HTMLText(HTMLParser):
    _BLOCK_TAGS = {
        "p",
        "div",
        "br",
        "li",
        "tr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "section",
        "article",
        "table",
        "ul",
        "ol",
        "pre",
        "blockquote",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in ("script", "style"):
            self._skip_depth += 1
        elif tag.lower() in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in ("script", "style") and self._skip_depth:
            self._skip_depth -= 1
        elif tag.lower() in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self.parts.append(data)


def _html_to_text(text: str) -> str:
    parser = _HTMLText()
    parser.feed(text)
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines()]
    return "\n".join(line for line in lines if line)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _numeric_stem(name: str) -> int:
    match = re.search(r"(\d+)", Path(name).stem)
    return int(match.group(1)) if match else 0


def _docx_to_text(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/document.xml")
    root = ET.fromstring(xml)
    lines: list[str] = []
    for paragraph in root.iter():
        if _local_name(paragraph.tag) != "p":
            continue
        text = "".join(node.text or "" for node in paragraph.iter() if _local_name(node.tag) == "t")
        if text.strip():
            lines.append(text)
        else:
            if lines and lines[-1] != "":
                lines.append("")
    return "\n".join(lines).strip()


def _xlsx_to_text(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.iter():
                if _local_name(si.tag) == "si":
                    shared.append("".join(t.text or "" for t in si.iter() if _local_name(t.tag) == "t"))
        sheets = sorted(
            (n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")),
            key=_numeric_stem,
        )
        out: list[str] = []
        for sheet in sheets:
            out.append(f"## {Path(sheet).stem}")
            root = ET.fromstring(zf.read(sheet))
            for row in root.iter():
                if _local_name(row.tag) != "row":
                    continue
                cells: list[str] = []
                for cell in row:
                    if _local_name(cell.tag) != "c":
                        continue
                    cell_type = cell.attrib.get("t", "")
                    value = ""
                    if cell_type == "inlineStr":
                        value = "".join(t.text or "" for t in cell.iter() if _local_name(t.tag) == "t")
                    else:
                        v = next((n for n in cell if _local_name(n.tag) == "v"), None)
                        raw = v.text or "" if v is not None else ""
                        if cell_type == "s" and raw.isdigit() and int(raw) < len(shared):
                            value = shared[int(raw)]
                        else:
                            value = raw
                    cells.append(value)
                while cells and not cells[-1]:
                    cells.pop()
                if cells:
                    out.append("\t".join(cells))
    return "\n".join(out).strip()


def _pptx_to_text(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        slides = sorted(
            (n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=_numeric_stem,
        )
        out: list[str] = []
        for index, slide in enumerate(slides, 1):
            root = ET.fromstring(zf.read(slide))
            texts = [node.text or "" for node in root.iter() if _local_name(node.tag) == "t"]
            if any(t.strip() for t in texts):
                out.append(f"## Slide {index}")
                out.append("\n".join(t for t in texts if t.strip()))
    return "\n\n".join(out).strip()


def _odf_to_text(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("content.xml")
    root = ET.fromstring(xml)
    lines: list[str] = []
    for node in root.iter():
        name = _local_name(node.tag)
        if name in ("p", "h") and (node.text or "").strip():
            lines.append((node.text or "").strip())
        elif name == "table-cell" and (node.text or "").strip():
            lines.append((node.text or "").strip())
    return "\n".join(lines).strip()


def _rtf_to_text(text: str) -> str:
    text = re.sub(r"\\par[d]?\b", "\n", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", text)
    text = text.replace("{", "").replace("}", "")
    text = text.replace("\\'", " ")
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def _pdf_from_streams(data: bytes) -> str:
    chunks: list[bytes] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL):
        raw = match.group(1)
        try:
            chunks.append(zlib.decompress(raw))
        except zlib.error:
            chunks.append(raw)
    pieces: list[str] = []
    for chunk in chunks:
        if b"BT" not in chunk and b"Tj" not in chunk and b"TJ" not in chunk:
            continue
        for literal in re.finditer(rb"\((?:\\.|[^()\\])*\)", chunk):
            token = literal.group(0)[1:-1]
            token = token.replace(b"\\(", b"(").replace(b"\\)", b")").replace(b"\\\\", b"\\")
            pieces.append(token.decode("latin-1", errors="replace"))
        if pieces and not pieces[-1].endswith(("\n", " ")):
            pieces.append("\n")
    return " ".join(" ".join(pieces).split()).strip()


def _pdf_to_text(path: Path) -> str:
    data = path.read_bytes()
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run(
            [pdftotext, str(path), "-"], capture_output=True, text=True, check=False, timeout=30
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    return _pdf_from_streams(data)


def _wrap_document(path: Path, kind: str, text: str) -> str:
    text = truncate_middle(text.strip(), MAX_DOCUMENT_CHARS)
    return f'<document path="{path}" type="{kind}">\n{text}\n</document>'


def load_attachment(cwd: str, path: str) -> ContentBlock:
    try:
        full = resolve_in_cwd(cwd, path)
    except ToolError as e:
        raise AttachmentError(str(e)) from None
    p = Path(full)
    if not p.is_file():
        raise AttachmentError(f"Attachment not found: {path}")
    try:
        size = p.stat().st_size
    except OSError as e:
        raise AttachmentError(f"Cannot read attachment {path}: {e}") from None
    if size > MAX_ATTACHMENT_BYTES:
        raise AttachmentError(
            f"Attachment too large: {path} is {size} bytes (limit {MAX_ATTACHMENT_BYTES} bytes)"
        )
    ext = p.suffix.lower()
    if ext in IMAGE_TYPES:
        try:
            encoded = base64.b64encode(p.read_bytes()).decode("ascii")
        except OSError as e:
            raise AttachmentError(f"Cannot read image {path}: {e}") from None
        image: ImageBlock = {
            "type": "image",
            "media_type": IMAGE_TYPES[ext],
            "data": encoded,
            "path": path,
        }
        return image

    try:
        if ext in TEXT_EXTENSIONS:
            text = p.read_text(encoding="utf-8", errors="replace")
            kind = "text"
        elif ext in (".html", ".htm"):
            text = _html_to_text(p.read_text(encoding="utf-8", errors="replace"))
            kind = "html"
        elif ext == ".pdf":
            text = _pdf_to_text(p)
            kind = "pdf"
        elif ext == ".docx":
            text = _docx_to_text(p)
            kind = "docx"
        elif ext in (".xlsx", ".xlsm"):
            text = _xlsx_to_text(p)
            kind = "xlsx"
        elif ext == ".pptx":
            text = _pptx_to_text(p)
            kind = "pptx"
        elif ext in (".odt", ".ods", ".odp"):
            text = _odf_to_text(p)
            kind = ext.lstrip(".")
        elif ext == ".rtf":
            text = _rtf_to_text(p.read_text(encoding="utf-8", errors="replace"))
            kind = "rtf"
        else:
            raise AttachmentError(
                f"Unsupported attachment type '{ext or '(none)'}' for {path}. "
                "Supported: images (png/jpg/gif/webp), text/code, html, pdf, docx, xlsx, pptx, odt/ods/odp, rtf."
            )
    except AttachmentError:
        raise
    except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise AttachmentError(f"Could not read attachment {path}: {e}") from None
    if not text.strip():
        raise AttachmentError(f"No readable text found in {path}")
    block: TextBlock = {"type": "text", "text": _wrap_document(Path(path), kind, text)}
    return block


def build_user_message(prompt: str, attachments: list[str], cwd: str) -> Message:
    content: list[ContentBlock] = []
    for attachment in attachments:
        content.append(load_attachment(cwd, attachment))
    if prompt:
        content.append({"type": "text", "text": prompt})
    if not content:
        content.append({"type": "text", "text": ""})
    return {"role": "user", "content": content}


def attachment_summary(block: ContentBlock) -> str:
    if block["type"] == "image":
        return f"image {block.get('path', '')} ({block['media_type']})"
    if block["type"] == "text":
        first = block["text"].splitlines()[0] if block["text"] else ""
        return first[:100]
    return "attachment"
