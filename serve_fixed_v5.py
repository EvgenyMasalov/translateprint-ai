"""Безопасный статический сервер для LyricAI Studio.

Отдаёт только три страницы и файлы из ``assets/``. Раньше здесь был
``SimpleHTTPRequestHandler`` с ``directory="."``: он раздавал весь корень проекта
(``.env``, ``users.db``, исходники, ``ai_debug.log``), отдавал листинг каталога
и позволял выйти за пределы каталога в ветке для ``.js``/``.css``.

Запуск:
    python serve_fixed_v5.py                 # http://127.0.0.1:8080
    STATIC_HOST=0.0.0.0 STATIC_PORT=8080 python serve_fixed_v5.py
"""
from __future__ import annotations

import os
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

ROOT = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(ROOT, "assets")

# Белый список страниц: путь -> (файл, content-type)
PAGES: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/agent.html": ("agent.html", "text/html; charset=utf-8"),
    "/registration.html": ("registration.html", "text/html; charset=utf-8"),
}

# Разрешённые расширения ассетов и их MIME-типы (без mimetypes/реестра Windows).
ASSET_TYPES: dict[str, str] = {
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}

MAX_BYTES = 2 * 1024 * 1024


def resolve_asset(url_path: str) -> str | None:
    """Возвращает путь внутри assets/ или None, если путь недопустим."""
    rel = unquote(url_path)[len("/assets/"):]
    if not rel or "\x00" in rel:
        return None

    candidate = os.path.realpath(os.path.join(ASSETS_DIR, rel))
    assets_root = os.path.realpath(ASSETS_DIR)
    try:
        if os.path.commonpath([candidate, assets_root]) != assets_root:
            return None  # попытка выйти за пределы каталога ассетов
    except ValueError:  # разные диски/некорректные пути
        return None

    if not os.path.isfile(candidate):
        return None
    if os.path.splitext(candidate)[1].lower() not in ASSET_TYPES:
        return None
    return candidate


class Handler(BaseHTTPRequestHandler):
    server_version = "LyricAIStatic/1.0"
    sys_version = ""

    # --- служебное -------------------------------------------------------

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")

    def _send_file(self, path: str, content_type: str, cache: str) -> None:
        try:
            if os.path.getsize(path) > MAX_BYTES:
                return self._send_error(HTTPStatus.NOT_FOUND)
            with open(path, "rb") as fh:
                body = fh.read()
        except OSError:
            return self._send_error(HTTPStatus.NOT_FOUND)

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self._security_headers()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_error(self, status: HTTPStatus) -> None:
        body = f"{status.value} {status.phrase}\n".encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._security_headers()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    # --- запросы ---------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        self._handle()

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle()

    def _reject_method(self) -> None:
        self._send_error(HTTPStatus.METHOD_NOT_ALLOWED)

    do_POST = _reject_method        # noqa: N815
    do_PUT = _reject_method         # noqa: N815
    do_DELETE = _reject_method      # noqa: N815
    do_PATCH = _reject_method       # noqa: N815
    do_OPTIONS = _reject_method     # noqa: N815

    def _handle(self) -> None:
        path = urlsplit(self.path).path

        if path in PAGES:
            name, content_type = PAGES[path]
            return self._send_file(os.path.join(ROOT, name), content_type, "no-store")

        if path.startswith("/assets/"):
            target = resolve_asset(path)
            if target is None:
                return self._send_error(HTTPStatus.NOT_FOUND)
            ext = os.path.splitext(target)[1].lower()
            return self._send_file(target, ASSET_TYPES[ext], "public, max-age=300")

        # Всё остальное (.env, users.db, *.py, каталоги, листинг) — 404.
        return self._send_error(HTTPStatus.NOT_FOUND)

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


def main() -> None:
    host = os.environ.get("STATIC_HOST", "127.0.0.1")
    port = int(os.environ.get("STATIC_PORT", os.environ.get("PORT", "8080")))

    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"LyricAI static server: http://{host}:{port}")
    print("Доступны только index.html, agent.html, registration.html и /assets/")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
