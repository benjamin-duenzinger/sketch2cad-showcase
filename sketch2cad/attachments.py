"""Files the user attaches: sketches, extra images, PDFs and text files.

Every attachment is turned into something the model can read:
images -> image blocks, PDFs -> document blocks, text files -> inline text.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePath

IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}
TEXT_EXTENSIONS = {"txt", "md", "csv", "json", "yaml", "yml"}
PDF_TYPE = "application/pdf"

# For Streamlit / CLI upload filters
UPLOAD_TYPES = sorted(set(IMAGE_TYPES) | TEXT_EXTENSIONS | {"pdf"})
TEXT_UPLOAD_TYPES = sorted(TEXT_EXTENSIONS)
MAX_TEXT_CHARS = 30_000  # keep one pasted file from flooding the prompt


@dataclass
class Attachment:
    name: str
    data: bytes
    media_type: str

    @property
    def kind(self) -> str:
        if self.media_type.startswith("image/"):
            return "image"
        if self.media_type == PDF_TYPE:
            return "pdf"
        return "text"

    def text(self) -> str:
        content = self.data.decode("utf-8", errors="replace")
        if len(content) > MAX_TEXT_CHARS:
            content = content[:MAX_TEXT_CHARS] + "\n[... truncated ...]"
        return content


def sniff_image_type(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return None


def make_attachment(name: str, data: bytes) -> Attachment:
    """Classify a file by its content (images, PDF) or extension (text)."""
    image_type = sniff_image_type(data)
    if image_type:
        return Attachment(name, data, image_type)
    if data.startswith(b"%PDF"):
        return Attachment(name, data, PDF_TYPE)
    ext = PurePath(name).suffix.lower().lstrip(".")
    if ext in TEXT_EXTENSIONS:
        return Attachment(name, data, "text/plain")
    raise ValueError(f"Unsupported file type: {name}. Use images (PNG/JPEG/WEBP), PDF or text files ({', '.join(sorted(TEXT_EXTENSIONS))}).")


def read_text_upload(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").strip()
