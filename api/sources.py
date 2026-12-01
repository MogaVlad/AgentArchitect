"""Drawings the user adds for the Floor Plan Parser (DXF, PDF, images, JSON).

Each one is copied into user_sources/; removing one deletes that copy only,
never the user's original file.
"""
import base64
import binascii
import os
import re
from typing import Any, Dict, List, Optional

# Formats the parser's tools can read: DXF through the DXF parser, images and
# PDF through the vision tool, JSON as text for the model.
FORMATS = {
    ".dxf": "DXF",
    ".pdf": "PDF",
    ".png": "PNG",
    ".jpg": "JPG",
    ".jpeg": "JPG",
    ".bmp": "BMP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".gif": "GIF",
    ".json": "JSON",
}
MAX_BYTES = 25 * 1024 * 1024
_ID_RE = re.compile(r"[A-Za-z0-9_\-]+\.[a-z0-9]+")


class SourceError(ValueError):
    """A problem the user can fix, with a message meant for them."""


def _safe_name(filename: str) -> str:
    stem, ext = os.path.splitext(os.path.basename(filename))
    stem = re.sub(r"[^A-Za-z0-9_\-]+", "_", stem).strip("_") or "drawing"
    return stem[:60] + ext.lower()


class SourceStore:
    def __init__(self, directory: str):
        self.dir = directory

    def path(self, source_id: str) -> Optional[str]:
        if not _ID_RE.fullmatch(source_id):
            return None
        p = os.path.join(self.dir, source_id)
        return p if os.path.isfile(p) else None

    def list(self) -> List[Dict[str, Any]]:
        if not os.path.isdir(self.dir):
            return []
        out = []
        for name in sorted(os.listdir(self.dir)):
            ext = os.path.splitext(name)[1].lower()
            if ext not in FORMATS:
                continue
            out.append({
                "id": name,
                "name": name,
                "format": FORMATS[ext],
                "size": os.path.getsize(os.path.join(self.dir, name)),
            })
        return out

    def add(self, filename: str, data_base64: str) -> Dict[str, Any]:
        ext = os.path.splitext(filename)[1].lower()
        if ext not in FORMATS:
            allowed = ", ".join(sorted({f for f in FORMATS.values()}))
            raise SourceError(f"The Floor Plan Parser can't read \"{ext or filename}\" files. It reads {allowed}.")
        too_big = f"\"{filename}\" is larger than {MAX_BYTES // (1024 * 1024)} MB."
        # Base64 is 4 characters per 3 bytes (rounded up): refuse an oversized upload before decoding it.
        if len(data_base64) > (MAX_BYTES + 2) // 3 * 4:
            raise SourceError(too_big)
        try:
            data = base64.b64decode(data_base64, validate=True)
        except (binascii.Error, ValueError) as e:
            raise SourceError("The file could not be read.") from e
        if not data:
            raise SourceError(f"\"{filename}\" is empty.")
        if len(data) > MAX_BYTES:
            raise SourceError(too_big)
        os.makedirs(self.dir, exist_ok=True)
        name = _safe_name(filename)
        stem, ext = os.path.splitext(name)
        n = 2
        while os.path.exists(os.path.join(self.dir, name)):
            name = f"{stem}_{n}{ext}"
            n += 1
        with open(os.path.join(self.dir, name), "wb") as f:
            f.write(data)
        return next(s for s in self.list() if s["id"] == name)

    def remove(self, source_id: str) -> None:
        p = self.path(source_id)
        if not p:
            raise KeyError(source_id)
        os.remove(p)
