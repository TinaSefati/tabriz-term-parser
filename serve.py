#!/usr/bin/env python3
"""Tiny localhost-only web UI for the Tabriz term parser."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import webbrowser
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from parse_tabriz_term import parse_pdf
from schedule_renderer import render_schedule


ROOT = Path(__file__).resolve().parent
INDEX = ROOT / "ui" / "index.html"
MAX_UPLOAD = 300 * 1024 * 1024
MAX_FILES = 25


def safe_stem(name: str) -> str:
    stem = Path(unquote(name or "courses.pdf")).stem
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-.")
    return stem or "tabriz-courses"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_bytes(
        self, code: int, body: bytes, content_type: str, headers: dict[str, str] | None = None
    ) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, code: int, message: str) -> None:
        body = json.dumps({"error": message}, ensure_ascii=False).encode("utf-8")
        self.send_bytes(code, body, "application/json; charset=utf-8")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            self.send_bytes(200, INDEX.read_bytes(), "text/html; charset=utf-8")
        elif path == "/favicon.ico":
            self.send_bytes(204, b"", "image/x-icon")
        else:
            self.send_bytes(404, b"not found", "text/plain; charset=utf-8")

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/parse":
            self.handle_parse()
        elif path == "/schedule":
            self.handle_schedule()
        else:
            self.send_error_json(404, "Endpoint not found.")

    def handle_parse(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_UPLOAD:
                raise ValueError("حجم مجموع فایل‌های PDF باید کمتر از ۳۰۰ مگابایت باشد.")

            data = self.rfile.read(length)
            content_type = self.headers.get("Content-Type", "")
            uploads: list[tuple[str, bytes]] = []
            if content_type.startswith("multipart/form-data"):
                envelope = (
                    f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
                    + data
                )
                message = BytesParser(policy=policy.default).parsebytes(envelope)
                for part in message.iter_parts():
                    if part.get_content_disposition() != "form-data" or not part.get_filename():
                        continue
                    uploads.append((part.get_filename() or "courses.pdf", part.get_payload(decode=True) or b""))
            elif content_type.startswith("application/pdf"):
                uploads.append((unquote(self.headers.get("X-Filename", "courses.pdf")), data))
            else:
                raise ValueError("فقط فایل PDF قابل پردازش است.")

            if not uploads:
                raise ValueError("حداقل یک فایل PDF انتخاب کنید.")
            if len(uploads) > MAX_FILES:
                raise ValueError(f"در هر نوبت حداکثر {MAX_FILES} فایل قابل پردازش است.")
            if any(not payload.lstrip().startswith(b"%PDF-") for _, payload in uploads):
                raise ValueError("یکی از فایل‌های انتخاب‌شده PDF معتبر نیست.")

            with tempfile.TemporaryDirectory() as directory:
                records = []
                for index, (filename, payload) in enumerate(uploads):
                    source = Path(directory) / f"input-{index}.pdf"
                    source.write_bytes(payload)
                    records.extend(parse_pdf(source, source_name=filename))

            if not records:
                raise ValueError("هیچ جدول برنامه ترمی دانشگاه تبریز پیدا نشد.")

            body = (json.dumps(records, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            filename = f'{safe_stem(uploads[0][0])}.json' if len(uploads) == 1 else "tabriz-courses.json"
            self.send_bytes(
                200,
                body,
                "application/json; charset=utf-8",
                {
                    "Content-Disposition": f'attachment; filename="{filename}"',
                    "X-Record-Count": str(len(records)),
                    "X-PDF-Count": str(len(uploads)),
                },
            )
        except (Exception, SystemExit) as error:
            self.send_error_json(400, str(error) or "Parsing failed.")

    def handle_schedule(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 10 * 1024 * 1024:
                raise ValueError("دادهٔ برنامه برای ساخت جدول معتبر نیست.")
            payload = json.loads(self.rfile.read(length) or b"{}")
            records = payload.get("records")
            teacher = str(payload.get("teacher", "")).strip()
            if not isinstance(records, list) or not records or len(records) > 10_000:
                raise ValueError("ابتدا PDF را پارس کنید.")
            if not all(isinstance(row, dict) for row in records) or len(teacher) > 200:
                raise ValueError("دادهٔ ورودی معتبر نیست.")

            output_format = parse_qs(urlsplit(self.path).query).get("format", ["png"])[0]
            body, _, session_count = render_schedule(records, teacher, output_format)
            content_type = "image/png" if output_format == "png" else "application/pdf"
            self.send_bytes(
                200,
                body,
                content_type,
                {
                    "Content-Disposition": f'attachment; filename="teacher-schedule.{output_format}"',
                    "X-Session-Count": str(session_count),
                },
            )
        except (Exception, SystemExit) as error:
            self.send_error_json(400, str(error) or "ساخت برنامه استاد ناموفق بود.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Local web UI for the term parser.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true", help="do not open the browser")
    args = parser.parse_args()

    if not INDEX.is_file():
        sys.exit(f"error: {INDEX} not found")

    server = None
    for port in range(args.port, args.port + 10):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if server is None:
        sys.exit(f"error: no free port in {args.port}..{args.port + 9}")

    url = f"http://127.0.0.1:{port}"
    print(f"Tabriz term parser UI running at {url}   (press Ctrl-C to stop)")
    if not args.no_open:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
