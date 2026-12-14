import argparse
import os

import uvicorn

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="banned manga sector")
    ap.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to read from other devices on your network")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--library", help="where volumes are stored (default: ./library)")
    ap.add_argument("--cpu", action="store_true", help="run OCR on the CPU even if a GPU is available")
    args = ap.parse_args()
    if args.library:
        os.environ["BMS_LIBRARY"] = args.library
    if args.cpu:
        os.environ["BMS_CPU"] = "1"
    print(f"open http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}")
    uvicorn.run("app.main:app", host=args.host, port=args.port, log_level="warning")
