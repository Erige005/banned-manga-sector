# banned manga sector

A local reader for raw Japanese manga. Hover a speech bubble and its text appears as real, selectable text right on top of the page, so you can look words up with [Yomitan](https://github.com/yomidevs/yomitan) or copy them anywhere.

Drop in whatever you have: **PDF, EPUB, MOBI/AZW3, CBZ/ZIP, CBR/RAR, 7z**, or just **a folder of images**. Text detection and OCR run in the background on your own machine using [mokuro](https://github.com/kha-white/mokuro) (comic-text-detector + manga-ocr), starting from the page you are reading.

The hover-text idea comes from [Bilingual-Manga](https://github.com/B-M-dev/Bilingual-Manga-archive), which shipped pre-made OCR for its own catalogue. This project does the OCR itself, so it works on any file.

## Install

Needs Python 3.10–3.12 (PyTorch does not support newer versions yet).

```sh
git clone https://github.com/Erige005/banned-manga-sector
cd banned-manga-sector
python3.12 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run

```sh
python run.py
```

Open http://localhost:8000. The first OCR job downloads the models (about 450 MB) once.

| Option | |
|---|---|
| `--host 0.0.0.0` | read from a tablet or phone on the same network |
| `--port 8000` | |
| `--library PATH` | where volumes are kept (default `./library`) |
| `--cpu` | force OCR on the CPU |

OCR uses CUDA or Apple Silicon (MPS) when available. On an M-series Mac a page takes about 0.5–2 s; on CPU, several seconds.

## Reading

| Key / action | |
|---|---|
| `←` / click left half / swipe right | next page (right-to-left) |
| `→` / click right half / swipe left | previous page |
| `Home` / `End` | first / last page |
| pinch / `+` `-` `0` | zoom in / out / reset |
| two-finger scroll while zoomed | move around the page; swipe again at the edge to turn |
| `Esc` | back to the library |
| move the mouse to the top edge | single / double page, shift spread |

Zoom stays on when you turn the page, and the view jumps to the top-right corner, where a manga page starts.

Your place in every volume is saved. Volumes are grouped by series; the series is guessed from the file or folder name and can be changed with *edit*.

## Formats

- **Folder of images**: one volume per folder. Subfolders become separate volumes of the same series.
- **PDF**: embedded page images are taken as-is; other pages are rendered.
- **EPUB / MOBI / AZW3**: pages follow the book's reading order. DRM-protected files cannot be read.
- **RAR / CBR / 7z**: opened with `bsdtar`, which ships with macOS and Windows 10+. On Linux install `libarchive-tools`.

## How it is stored

```
library/<id>/meta.json      title, series, page sizes, progress
library/<id>/pages/0001.jpg
library/<id>/ocr/0001.json  text blocks: box, vertical, font size, lines
```

## License

MIT
