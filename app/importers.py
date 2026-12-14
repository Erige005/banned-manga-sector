"""Turn uploaded files into an ordered list of page images."""

import posixpath
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif", ".tif", ".tiff"}
ARCHIVE_EXTS = {".zip", ".cbz", ".rar", ".cbr", ".7z", ".cb7"}
BOOK_EXTS = {".pdf", ".epub", ".mobi", ".azw3", ".azw"} | ARCHIVE_EXTS


def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def is_image(name: str) -> bool:
    return Path(name).suffix.lower() in IMAGE_EXTS


def is_book(name: str) -> bool:
    return Path(name).suffix.lower() in BOOK_EXTS


def _images_in_dir(root: Path) -> list[Path]:
    files = [
        p for p in root.rglob("*")
        if p.is_file() and is_image(p.name)
        and not any(part.startswith((".", "__MACOSX")) for part in p.relative_to(root).parts)
    ]
    return sorted(files, key=lambda p: natural_key(str(p.relative_to(root))))


def extract(src: Path, work: Path) -> list[Path]:
    """Extract `src` into `work` and return page image paths in reading order."""
    ext = src.suffix.lower()
    if ext == ".pdf":
        return _from_pdf(src, work)
    if ext == ".epub":
        return _from_epub(src, work)
    if ext in {".mobi", ".azw3", ".azw"}:
        return _from_mobi(src, work)
    if ext in {".zip", ".cbz"}:
        with zipfile.ZipFile(src) as z:
            z.extractall(work)
        return _images_in_dir(work)
    if ext in {".rar", ".cbr", ".7z", ".cb7"}:
        _bsdtar(src, work)
        return _images_in_dir(work)
    raise ValueError(f"unsupported file type: {ext}")


def _bsdtar(src: Path, work: Path):
    tar = shutil.which("bsdtar") or shutil.which("tar")
    if not tar:
        raise RuntimeError("need bsdtar (libarchive) to open rar/7z files")
    r = subprocess.run([tar, "-xf", str(src), "-C", str(work)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"could not extract {src.name}: {r.stderr.strip()}")


def _from_pdf(src: Path, work: Path) -> list[Path]:
    import pymupdf as fitz

    out = []
    with fitz.open(src) as doc:
        for i, page in enumerate(doc):
            # Scanned manga PDFs are usually one image per page; keep it as-is when we can.
            imgs = page.get_images(full=True)
            if len(imgs) == 1:
                info = doc.extract_image(imgs[0][0])
                if info and info.get("width", 0) >= 600:
                    p = work / f"{i + 1:04d}.{info['ext']}"
                    p.write_bytes(info["image"])
                    out.append(p)
                    continue
            # Otherwise render it so the long side is about 2000px.
            scale = 2000 / max(page.rect.width, page.rect.height)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale))
            p = work / f"{i + 1:04d}.png"
            pix.save(p)
            out.append(p)
    return out


def _from_epub(src: Path, work: Path) -> list[Path]:
    with zipfile.ZipFile(src) as z:
        z.extractall(work)
        names = z.namelist()

    try:
        container = (work / "META-INF/container.xml").read_text("utf-8", "ignore")
        opf_path = re.search(r'full-path="([^"]+)"', container).group(1)
        opf = (work / opf_path).read_text("utf-8", "ignore")
    except (OSError, AttributeError):
        return _images_in_dir(work)

    opf_dir = posixpath.dirname(opf_path)
    manifest = {}
    for item in re.finditer(r"<item\b[^>]*>", opf):
        tag = item.group(0)
        iid = re.search(r'\bid="([^"]+)"', tag)
        href = re.search(r'\bhref="([^"]+)"', tag)
        if iid and href:
            manifest[iid.group(1)] = posixpath.normpath(posixpath.join(opf_dir, href.group(1)))
    spine = re.findall(r'<itemref\b[^>]*\bidref="([^"]+)"', opf)

    pages, seen = [], set()
    for idref in spine:
        doc_path = manifest.get(idref)
        if not doc_path:
            continue
        if is_image(doc_path):
            refs = [doc_path]
        else:
            try:
                html = (work / doc_path).read_text("utf-8", "ignore")
            except OSError:
                continue
            base = posixpath.dirname(doc_path)
            refs = [
                posixpath.normpath(posixpath.join(base, r))
                for r in re.findall(r'(?:src|xlink:href|href)="([^"#]+)"', html)
                if is_image(r)
            ]
        for r in refs:
            p = work / r
            if r not in seen and p.is_file():
                seen.add(r)
                pages.append(p)

    if not pages:
        pages = [work / n for n in sorted(names, key=natural_key) if is_image(n)]
    return pages


def _from_mobi(src: Path, work: Path) -> list[Path]:
    import mobi

    tmp, path = mobi.extract(str(src))
    try:
        if path.lower().endswith(".epub"):
            return _from_epub(Path(path), work)
        imgs = _images_in_dir(Path(tmp))
        out = []
        for i, p in enumerate(imgs):
            dst = work / f"{i + 1:04d}{p.suffix.lower()}"
            shutil.copy(p, dst)
            out.append(dst)
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def new_workdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="bms-"))
