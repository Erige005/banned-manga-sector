"""Background OCR worker. One page at a time, starting from where the reader is."""

import json
import logging
import threading
import time

import numpy as np

from .library import Library

log = logging.getLogger("ocr")


def _plain(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


class OcrWorker:
    def __init__(self, library: Library, force_cpu: bool = False):
        self.lib = library
        self.force_cpu = force_cpu
        self.model = None
        self.state = "idle"  # idle | loading | running | error
        self.error = ""
        self._focus: tuple[str, int] | None = None
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def focus(self, book_id: str, page: int):
        self._focus = (book_id, page)
        self._wake.set()

    def poke(self):
        self._wake.set()

    def _next_task(self) -> tuple[str, int] | None:
        if self._focus:
            book_id, page = self._focus
            try:
                n = self.lib.pending(book_id, page)
            except KeyError:
                n = None
            if n is not None:
                return book_id, n
            self._focus = None
        ids = []
        for i in self.lib.ids():
            try:
                ids.append((self.lib.meta(i)["added"], i))
            except (KeyError, OSError, ValueError):
                pass
        for _, book_id in sorted(ids):
            n = self.lib.pending(book_id)
            if n is not None:
                return book_id, n
        return None

    def _load(self):
        self.state = "loading"
        from mokuro.manga_page_ocr import MangaPageOcr

        self.model = MangaPageOcr(force_cpu=self.force_cpu)

    def _run(self):
        while True:
            try:
                task = self._next_task()
            except Exception:
                log.exception("picking next page failed")
                task = None
            if task is None:
                self.state = "idle"
                self._wake.wait(timeout=30)
                self._wake.clear()
                continue

            book_id, n = task
            try:
                if self.model is None:
                    self._load()
                self.state = "running"
                img = self.lib.page_path(book_id, n)
                t = time.time()
                result = self.model(str(img))
                log.info("ocr %s p%d: %d blocks, %.1fs", book_id, n + 1, len(result["blocks"]), time.time() - t)
            except KeyError:
                continue  # volume deleted while we were working
            except Exception as e:
                if self.model is None:
                    self.state, self.error = "error", str(e)
                    log.exception("could not load OCR model")
                    time.sleep(60)
                    continue
                log.exception("ocr failed on %s p%d", book_id, n + 1)
                result = {"blocks": [], "error": str(e)}

            out = {
                "w": result.get("img_width"),
                "h": result.get("img_height"),
                "blocks": [
                    {
                        "box": b["box"],
                        "vertical": b["vertical"],
                        "font_size": b["font_size"],
                        "lines": b["lines"],
                    }
                    for b in result["blocks"]
                ],
            }
            try:
                path = self.lib.ocr_path(book_id, n)
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(out, ensure_ascii=False, default=_plain), "utf-8")
                tmp.replace(path)
            except (KeyError, OSError):
                pass
