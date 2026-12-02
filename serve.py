"""Serve the calculator and pack its workouts into a FIT zip."""

import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from export_fit import workouts_to_zip

ROOT = Path(__file__).resolve().parent
MAX_BODY = 256 * 1024


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _reject(self, message):
        self.close_connection = True
        body = message.encode("utf-8")
        self.send_response(400)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/export":
            self.close_connection = True
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except (TypeError, ValueError):
            self._reject("Некорректный запрос.")
            return
        if length < 0 or length > MAX_BODY:
            self._reject("Слишком большой запрос.")
            return
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
            data = workouts_to_zip(payload)
        except json.JSONDecodeError:
            self._reject("Некорректный запрос.")
            return
        except ValueError as exc:
            self._reject(str(exc).strip() or "Не удалось собрать FIT.")
            return
        except Exception:
            self._reject("Не удалось собрать FIT.")
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", 'attachment; filename="week.zip"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
