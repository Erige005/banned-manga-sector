"""On-disk library: one folder per volume.

    <root>/<id>/meta.json
    <root>/<id>/pages/0001.jpg ...
    <root>/<id>/ocr/0001.json ...
"""

import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from PIL import Image

MIN_SIDE = 200
KEEP_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}

_lock = threading.Lock()


class Library:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    # --- volumes -----------------------------------------------------------

    def ids(self) -> list[str]:
        return [p.name for p in self.root.iterdir() if (p / "meta.json").is_file()]

    def dir(self, book_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{12}", book_id):
            raise KeyError(book_id)
        d = self.root / book_id
        if not (d / "meta.json").is_file():
            raise KeyError(book_id)
        return d

    def meta(self, book_id: str) -> dict:
        return json.loads((self.dir(book_id) / "meta.json").read_text("utf-8"))

    def save_meta(self, book_id: str, meta: dict):
        d = self.dir(book_id)
        with _lock:
            tmp = d / "meta.json.tmp"
            tmp.write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
            tmp.replace(d / "meta.json")

    def update(self, book_id: str, **fields) -> dict:
        meta = self.meta(book_id)
        meta.update(fields)
        self.save_meta(book_id, meta)
        return meta

    def delete(self, book_id: str):
        shutil.rmtree(self.dir(book_id))

    def create(self, title: str, series: str, images: list[Path]) -> str:
        if not images:
            raise ValueError("no images found")
        book_id = uuid.uuid4().hex[:12]
        d = self.root / book_id
        (d / "pages").mkdir(parents=True)
        (d / "ocr").mkdir()
        pages = []
        try:
            for src in images:
                page = self._store_page(src, d / "pages", len(pages) + 1)
                if min(page["w"], page["h"]) < MIN_SIDE:  # spacers and icons from ebooks
                    (d / "pages" / page["file"]).unlink()
                    continue
                pages.append(page)
        except Exception:
            shutil.rmtree(d, ignore_errors=True)
            raise
        if not pages:
            shutil.rmtree(d, ignore_errors=True)
            raise ValueError("no images found")
        meta = {
            "id": book_id,
            "title": title,
            "series": series,
            "pages": pages,
            "progress": 0,
            "added": time.time(),
            "opened": 0,
        }
        (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
        return book_id

    @staticmethod
    def _store_page(src: Path, dst_dir: Path, n: int) -> dict:
        with Image.open(src) as im:
            w, h = im.size
            ext = KEEP_FORMATS.get(im.format)
            if ext:
                name = f"{n:04d}{ext}"
                shutil.copy(src, dst_dir / name)
            else:
                name = f"{n:04d}.png"
                im.convert("RGB").save(dst_dir / name)
        return {"file": name, "w": w, "h": h}

    # --- pages & ocr -------------------------------------------------------

    def page_path(self, book_id: str, n: int) -> Path:
        pages = self.meta(book_id)["pages"]
        if not 0 <= n < len(pages):
            raise KeyError(n)
        return self.dir(book_id) / "pages" / pages[n]["file"]

    def ocr_path(self, book_id: str, n: int) -> Path:
        return self.dir(book_id) / "ocr" / f"{n + 1:04d}.json"

    def ocr_done(self, book_id: str) -> int:
        return sum(1 for _ in (self.dir(book_id) / "ocr").glob("*.json"))

    def pending(self, book_id: str, start: int = 0) -> int | None:
        """First page without OCR, searching from `start` and wrapping."""
        total = len(self.meta(book_id)["pages"])
        for k in range(total):
            n = (start + k) % total
            if not self.ocr_path(book_id, n).exists():
                return n
        return None

    def summary(self, book_id: str) -> dict:
        meta = self.meta(book_id)
        return {
            "id": book_id,
            "title": meta["title"],
            "series": meta["series"],
            "total": len(meta["pages"]),
            "progress": meta["progress"],
            "ocr": self.ocr_done(book_id),
            "added": meta["added"],
            "opened": meta["opened"],
        }
