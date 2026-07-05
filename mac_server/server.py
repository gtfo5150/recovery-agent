#!/usr/bin/env python3
"""A small personal file server for macOS.

Runs with the Python that ships with macOS — no pip installs needed.

    python3 server.py ~/Public --lan --password mysecret

Then open the printed URL from any device on your home network to
browse, download, and upload files in that folder.

Safety defaults:
  * Binds to 127.0.0.1 (this Mac only) unless you pass --lan.
  * Never leaves your network unless you deliberately forward a port
    on your router (don't, unless you know you want that).
  * Optional password protects every request when --password is set.
"""

import argparse
import base64
import hmac
import html
import io
import os
import re
import socket
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote

MAX_UPLOAD_BYTES = 1 << 30  # 1 GiB per upload

PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  body {{ font-family: -apple-system, sans-serif; margin: 2rem auto; max-width: 640px; padding: 0 1rem; color: #1c1c1e; }}
  h1 {{ font-size: 1.3rem; }}
  ul {{ list-style: none; padding: 0; }}
  li {{ padding: 0.45rem 0.2rem; border-bottom: 1px solid #e5e5ea; display: flex; justify-content: space-between; gap: 1rem; }}
  a {{ color: #0a60ff; text-decoration: none; word-break: break-all; }}
  .size {{ color: #8e8e93; white-space: nowrap; }}
  form {{ margin-top: 1.5rem; padding: 1rem; background: #f2f2f7; border-radius: 10px; }}
  @media (prefers-color-scheme: dark) {{
    body {{ background: #1c1c1e; color: #f2f2f7; }}
    li {{ border-color: #3a3a3c; }}
    form {{ background: #2c2c2e; }}
  }}
</style>
</head>
<body>
<h1>{title}</h1>
<ul>
{rows}
</ul>
<form method="post" enctype="multipart/form-data">
  <input type="file" name="file" required>
  <button type="submit">Upload here</button>
</form>
</body>
</html>
"""


class FileServerHandler(SimpleHTTPRequestHandler):
    server_version = "MacMiniFileServer/1.0"
    password = None  # set from CLI in main()

    # ---- auth -----------------------------------------------------------
    def _authorized(self):
        if not self.password:
            return True
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            decoded = base64.b64decode(header[6:]).decode("utf-8", "replace")
        except (ValueError, UnicodeDecodeError):
            return False
        _, _, supplied = decoded.partition(":")
        return hmac.compare_digest(supplied, self.password)

    def _require_auth(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Mac file server"')
        self.send_header("Content-Length", "0")
        self.end_headers()

    # ---- request methods --------------------------------------------------
    def do_GET(self):
        if not self._authorized():
            return self._require_auth()
        super().do_GET()

    def do_HEAD(self):
        if not self._authorized():
            return self._require_auth()
        super().do_HEAD()

    def do_POST(self):
        if not self._authorized():
            return self._require_auth()
        self._handle_upload()

    # ---- upload -----------------------------------------------------------
    def _handle_upload(self):
        target_dir = self.translate_path(self.path)
        if not os.path.isdir(target_dir):
            return self.send_error(400, "Uploads only work inside a folder view")

        ctype = self.headers.get("Content-Type", "")
        match = re.search(r'boundary="?([^";]+)"?', ctype)
        if "multipart/form-data" not in ctype or not match:
            return self.send_error(400, "Expected a multipart file upload")
        boundary = match.group(1).encode()

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0:
            return self.send_error(400, "Empty upload")
        if length > MAX_UPLOAD_BYTES:
            return self.send_error(413, "File larger than the 1 GiB upload limit")

        body = self.rfile.read(length)
        saved = None
        for part in body.split(b"--" + boundary):
            headers, _, content = part.partition(b"\r\n\r\n")
            name_match = re.search(rb'filename="([^"]*)"', headers)
            if not name_match or not name_match.group(1):
                continue
            raw_name = name_match.group(1).decode("utf-8", "replace")
            filename = os.path.basename(raw_name.replace("\\", "/"))
            if not filename or filename.startswith("."):
                continue
            content = content[:-2] if content.endswith(b"\r\n") else content

            dest = os.path.join(target_dir, filename)
            stem, ext = os.path.splitext(filename)
            counter = 1
            while os.path.exists(dest):  # never overwrite an existing file
                dest = os.path.join(target_dir, f"{stem} ({counter}){ext}")
                counter += 1
            with open(dest, "wb") as fh:
                fh.write(content)
            saved = os.path.basename(dest)
            break

        if saved is None:
            return self.send_error(400, "No file found in the upload")

        self.log_message("saved upload %r in %s", saved, self.path)
        self.send_response(303)
        self.send_header("Location", self.path)
        self.send_header("Content-Length", "0")
        self.end_headers()

    # ---- directory listing -------------------------------------------------
    def list_directory(self, path):
        try:
            entries = sorted(os.listdir(path), key=str.lower)
        except OSError:
            self.send_error(404, "Cannot list this folder")
            return None

        rows = []
        if self.path.rstrip("/") not in ("", "/"):
            rows.append('<li><a href="../">&#8617; up one folder</a></li>')
        for name in entries:
            if name.startswith("."):
                continue
            full = os.path.join(path, name)
            if os.path.isdir(full):
                rows.append(
                    f'<li><a href="{quote(name)}/">&#128193; {html.escape(name)}/</a></li>'
                )
            else:
                size = os.path.getsize(full)
                rows.append(
                    f'<li><a href="{quote(name)}">{html.escape(name)}</a>'
                    f'<span class="size">{human_size(size)}</span></li>'
                )
        if not rows:
            rows.append("<li>This folder is empty.</li>")

        title = html.escape(unquote(self.path))
        page = PAGE_TEMPLATE.format(title=title, rows="\n".join(rows)).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        return io.BytesIO(page)


def human_size(size):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:,.0f} {unit}" if unit == "B" else f"{size:,.1f} {unit}"
        size /= 1024


def lan_ip():
    """Best-effort local network address of this machine."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 80))  # no traffic is sent for UDP connect
        return probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()


def main():
    parser = argparse.ArgumentParser(
        description="Serve one folder over your home network from this Mac."
    )
    parser.add_argument(
        "folder", nargs="?", default=".",
        help="folder to share (default: current directory)",
    )
    parser.add_argument("--port", type=int, default=8000, help="port to listen on")
    parser.add_argument(
        "--lan", action="store_true",
        help="let other devices on your network connect (default: this Mac only)",
    )
    parser.add_argument(
        "--password",
        help="require this password from every device before serving anything",
    )
    args = parser.parse_args()

    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        sys.exit(f"error: {folder} is not a folder")

    FileServerHandler.password = args.password
    bind = "0.0.0.0" if args.lan else "127.0.0.1"
    handler = partial(FileServerHandler, directory=folder)
    server = ThreadingHTTPServer((bind, args.port), handler)

    print(f"Sharing:  {folder}")
    print(f"This Mac: http://127.0.0.1:{args.port}/")
    if args.lan:
        ip = lan_ip()
        if ip:
            print(f"Network:  http://{ip}:{args.port}/   (other devices on your Wi-Fi)")
        print("Reachable by devices on your local network only —"
              " nothing outside your router can connect.")
    else:
        print("Local-only mode: only this Mac can connect. Add --lan to share.")
    if args.password:
        print("Password required (any username, the password you chose).")
    else:
        print("No password set. Add --password <secret> if others use your Wi-Fi.")
    print("Press Ctrl+C to stop.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
