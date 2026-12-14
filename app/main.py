import logging
import os
import posixpath
import re
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import importers
from .library import Library
from .ocr import OcrWorker

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("BMS_LIBRARY", ROOT / "library")).expanduser()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")
for noisy in ("httpx", "httpx2", "huggingface_hub"):
    logging.getLogger(noisy).setLevel(logging.WARNING)

lib = Library(DATA)
worker = OcrWorker(lib, force_cpu=os.environ.get("BMS_CPU") == "1")


@asynccontextmanager
async def lifespan(_):
    worker.start()
    yield


app = FastAPI(lifespan=lifespan)


def _get(book_id: str):
    try:
        return lib.meta(book_id)
    except KeyError:
        raise HTTPException(404, "no such volume")


def clean_title(name: str) -> str:
    # drop download-site ids like "[3a1b1c6a]"
    return re.sub(r"\s*\[[0-9a-f]{6,}\]\s*$", "", name, flags=re.I).strip() or name


def guess_series(title: str) -> str:
    s = re.sub(r"[\[【(（].*?[\]】)）]", " ", title)
    s = re.sub(r"(?i)(第\s*\d+\s*[巻話]|\d+\s*巻|v(ol)?\.?\s*\d+|#\s*\d+|\b\d+\b|[_\-\s]+$)", " ", s)
    s = re.sub(r"[_\s]+", " ", s).strip(" -_")
    return s or title


# --- api -------------------------------------------------------------------


@app.get("/api/books")
def list_books():
    books = []
    for i in lib.ids():
        try:
            books.append(lib.summary(i))
        except (KeyError, OSError, ValueError):
            pass
    return {"books": books, "ocr": {"state": worker.state, "error": worker.error}}


@app.post("/api/books")
def upload(files: list[UploadFile] = File(...), paths: list[str] = Form(default=[])):
    work = importers.new_workdir()
    created, errors = [], []
    try:
        groups: dict[str, list[Path]] = {}
        singles: list[tuple[str, Path]] = []
        for k, f in enumerate(files):
            rel = (paths[k] if k < len(paths) and paths[k] else f.filename or f"file{k}").replace("\\", "/")
            rel = posixpath.normpath("/" + rel).lstrip("/")
            dst = work / "in" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            with dst.open("wb") as out:
                shutil.copyfileobj(f.file, out)
            if importers.is_image(rel):
                groups.setdefault(posixpath.dirname(rel), []).append(dst)
            elif importers.is_book(rel):
                singles.append((rel, dst))

        for n, (rel, src) in enumerate(singles):
            title = clean_title(Path(rel).stem)
            parent = posixpath.basename(posixpath.dirname(rel))
            out = work / f"x{n}"
            out.mkdir()
            try:
                pages = importers.extract(src, out)
                created.append(lib.create(title, parent or guess_series(title), pages))
            except Exception as e:
                errors.append(f"{Path(rel).name}: {e}")

        for folder, imgs in groups.items():
            imgs.sort(key=lambda p: importers.natural_key(p.name))
            parts = [p for p in folder.split("/") if p]
            title = clean_title(parts[-1]) if parts else (imgs[0].stem if len(imgs) == 1 else "Untitled")
            series = parts[-2] if len(parts) > 1 else guess_series(title)
            try:
                created.append(lib.create(title, series, imgs))
            except Exception as e:
                errors.append(f"{folder or 'images'}: {e}")
    finally:
        shutil.rmtree(work, ignore_errors=True)

    if not created and not errors:
        errors.append("nothing readable in the upload")
    worker.poke()
    return JSONResponse({"created": created, "errors": errors}, status_code=200 if created else 400)


@app.get("/api/books/{book_id}")
def get_book(book_id: str):
    meta = _get(book_id)
    return {**meta, "ocr": [lib.ocr_path(book_id, n).exists() for n in range(len(meta["pages"]))]}


class Patch(BaseModel):
    title: str | None = None
    series: str | None = None
    progress: int | None = None


@app.patch("/api/books/{book_id}")
def patch_book(book_id: str, body: Patch):
    meta = _get(book_id)
    fields = {k: v.strip() if isinstance(v, str) else v for k, v in body.model_dump().items() if v is not None}
    if "progress" in fields:
        fields["progress"] = max(0, min(fields["progress"], len(meta["pages"]) - 1))
        fields["opened"] = time.time()
        worker.focus(book_id, fields["progress"])
    if fields.get("title") == "":
        del fields["title"]
    return lib.update(book_id, **fields)


@app.delete("/api/books/{book_id}")
def delete_book(book_id: str):
    _get(book_id)
    lib.delete(book_id)
    return {"ok": True}


@app.get("/api/books/{book_id}/pages/{n}")
def page(book_id: str, n: int):
    try:
        return FileResponse(lib.page_path(book_id, n), headers={"Cache-Control": "max-age=31536000, immutable"})
    except KeyError:
        raise HTTPException(404)


@app.get("/api/books/{book_id}/ocr/{n}")
def ocr(book_id: str, n: int):
    _get(book_id)
    p = lib.ocr_path(book_id, n)
    if not p.exists():
        return Response(status_code=204)
    return FileResponse(p, media_type="application/json")


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
