#!/usr/bin/env python3
"""A small build server for macOS: compiles C++ and tests Python 3 projects.

Runs with the Python that ships with macOS. The C++ toolchain comes from
Apple's Command Line Tools (one-time setup):

    xcode-select --install

Usage:

    python3 build_server.py ~/Projects

Then open http://127.0.0.1:8010/ — every folder inside ~/Projects is a
project. Click Build and the server:

  * C++  — builds with CMake, or make, or `clang++ *.cpp` (auto-detected)
  * Python — byte-compiles every .py file, then runs the test suite if a
    tests/ folder exists

Only folders already on this Mac are built; nothing can be uploaded or
executed from outside. Binds to 127.0.0.1 unless you pass --lan.
"""

import argparse
import html
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BUILD_TIMEOUT_SECONDS = 15 * 60

jobs = {}  # project name -> {"status": str, "log": str}
jobs_lock = threading.Lock()

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{refresh}
<title>Mac build server</title>
<style>
  body {{ font-family: -apple-system, sans-serif; margin: 2rem auto; max-width: 720px; padding: 0 1rem; color: #1c1c1e; }}
  h1 {{ font-size: 1.3rem; }}
  table {{ border-collapse: collapse; width: 100%; }}
  td, th {{ text-align: left; padding: 0.5rem 0.4rem; border-bottom: 1px solid #e5e5ea; }}
  .ok {{ color: #1e7d34; }} .fail {{ color: #c62828; }} .running {{ color: #b26a00; }}
  pre {{ background: #f2f2f7; border-radius: 10px; padding: 1rem; overflow-x: auto; font-size: 0.85rem; }}
  button {{ font-size: 0.95rem; }}
  a {{ color: #0a60ff; }}
  @media (prefers-color-scheme: dark) {{
    body {{ background: #1c1c1e; color: #f2f2f7; }}
    td, th {{ border-color: #3a3a3c; }}
    pre {{ background: #2c2c2e; }}
  }}
</style>
</head>
<body>
<h1>{title}</h1>
{body}
</body>
</html>
"""


# --------------------------------------------------------------------------
# build logic
# --------------------------------------------------------------------------
def detect_kinds(path):
    kinds = []
    entries = os.listdir(path)
    if "CMakeLists.txt" in entries or "Makefile" in entries or any(
        name.endswith((".cpp", ".cc", ".cxx")) for name in entries
    ):
        kinds.append("c++")
    if any(name.endswith(".py") for name in entries) or any(
        name in entries for name in ("pyproject.toml", "setup.py", "tests")
    ):
        kinds.append("python")
    return kinds


def run_step(log, title, cmd, cwd):
    log.append(f"\n$ {' '.join(cmd)}   # {title}\n")
    try:
        result = subprocess.run(
            cmd, cwd=cwd, timeout=BUILD_TIMEOUT_SECONDS,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
    except FileNotFoundError:
        log.append(f"{cmd[0]}: not installed. Run: xcode-select --install\n")
        return False
    except subprocess.TimeoutExpired:
        log.append(f"timed out after {BUILD_TIMEOUT_SECONDS // 60} minutes\n")
        return False
    log.append(result.stdout or "(no output)\n")
    return result.returncode == 0


def build_project(name, path):
    log = []
    ok = True
    kinds = detect_kinds(path)
    log.append(f"Project: {name}  (detected: {', '.join(kinds) or 'nothing buildable'})\n")

    if "c++" in kinds:
        entries = os.listdir(path)
        if "CMakeLists.txt" in entries:
            ok = run_step(log, "configure", ["cmake", "-S", ".", "-B", "build"], path) and ok
            if ok:
                ok = run_step(log, "compile", ["cmake", "--build", "build"], path) and ok
        elif "Makefile" in entries:
            ok = run_step(log, "compile", ["make"], path) and ok
        else:
            sources = sorted(
                n for n in entries if n.endswith((".cpp", ".cc", ".cxx"))
            )
            os.makedirs(os.path.join(path, "build"), exist_ok=True)
            out = os.path.join("build", name)
            ok = run_step(
                log, "compile",
                ["clang++", "-std=c++17", "-Wall", "-o", out, *sources], path,
            ) and ok
            if ok:
                log.append(f"\nBinary ready: {os.path.join(path, out)}\n")

    if "python" in kinds:
        ok = run_step(
            log, "syntax-check every .py file",
            [sys.executable, "-m", "compileall", "-q", "."], path,
        ) and ok
        if os.path.isdir(os.path.join(path, "tests")):
            ok = run_step(
                log, "run test suite",
                [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                path,
            ) and ok

    if not kinds:
        ok = False
        log.append("Nothing to build: no C++ sources, Makefile, CMakeLists.txt, or .py files.\n")

    with jobs_lock:
        jobs[name] = {"status": "success" if ok else "failed", "log": "".join(log)}


# --------------------------------------------------------------------------
# web UI
# --------------------------------------------------------------------------
class BuildHandler(BaseHTTPRequestHandler):
    server_version = "MacBuildServer/1.0"
    workspace = None  # set in main()

    def _projects(self):
        return sorted(
            name for name in os.listdir(self.workspace)
            if os.path.isdir(os.path.join(self.workspace, name))
            and not name.startswith(".")
        )

    def _send_page(self, body, title, refresh=False):
        tag = '<meta http-equiv="refresh" content="3">' if refresh else ""
        page = PAGE.format(title=html.escape(title), body=body, refresh=tag).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def _redirect(self, location):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            return self._index()
        if url.path == "/log":
            name = parse_qs(url.query).get("project", [""])[0]
            return self._log(name)
        self.send_error(404)

    def do_POST(self):
        url = urlparse(self.path)
        if url.path != "/build":
            return self.send_error(404)
        name = parse_qs(url.query).get("project", [""])[0]
        if name not in self._projects():
            return self.send_error(404, "No such project folder")
        with jobs_lock:
            if jobs.get(name, {}).get("status") == "running":
                return self._redirect(f"/log?project={name}")
            jobs[name] = {"status": "running", "log": "Building…\n"}
        path = os.path.join(self.workspace, name)
        threading.Thread(target=build_project, args=(name, path), daemon=True).start()
        self._redirect(f"/log?project={name}")

    def _index(self):
        rows = []
        for name in self._projects():
            kinds = ", ".join(detect_kinds(os.path.join(self.workspace, name))) or "—"
            status = jobs.get(name, {}).get("status", "not built yet")
            css = {"success": "ok", "failed": "fail", "running": "running"}.get(status, "")
            link = (
                f' — <a href="/log?project={name}">log</a>' if name in jobs else ""
            )
            rows.append(
                f"<tr><td>{html.escape(name)}</td><td>{html.escape(kinds)}</td>"
                f'<td class="{css}">{status}{link}</td>'
                f'<td><form method="post" action="/build?project={name}">'
                f"<button>Build</button></form></td></tr>"
            )
        if rows:
            body = (
                "<table><tr><th>Project</th><th>Type</th><th>Last build</th><th></th></tr>"
                + "".join(rows) + "</table>"
            )
        else:
            body = (
                f"<p>No project folders found in <code>{html.escape(self.workspace)}</code>. "
                "Each folder inside it becomes a buildable project.</p>"
            )
        self._send_page(body, "Mac build server")

    def _log(self, name):
        with jobs_lock:
            job = jobs.get(name)
        if job is None:
            return self.send_error(404, "No build has run for this project")
        running = job["status"] == "running"
        body = (
            f'<p><a href="/">&#8617; all projects</a></p>'
            f"<p>Status: <strong>{job['status']}</strong>"
            + (" (this page refreshes automatically)" if running else "")
            + f"</p><pre>{html.escape(job['log'])}</pre>"
        )
        self._send_page(body, f"Build log — {name}", refresh=running)


def main():
    parser = argparse.ArgumentParser(
        description="Build C++ and test Python 3 projects on this Mac from a browser."
    )
    parser.add_argument(
        "workspace", nargs="?", default=os.path.expanduser("~/Projects"),
        help="folder whose subfolders are your projects (default: ~/Projects)",
    )
    parser.add_argument("--port", type=int, default=8010, help="port to listen on")
    parser.add_argument(
        "--lan", action="store_true",
        help="let other devices on your network open the dashboard "
             "(default: this Mac only)",
    )
    args = parser.parse_args()

    workspace = os.path.abspath(os.path.expanduser(args.workspace))
    if not os.path.isdir(workspace):
        sys.exit(
            f"error: {workspace} does not exist.\n"
            f"Create it and put each project in its own folder: mkdir -p {workspace}"
        )

    BuildHandler.workspace = workspace
    bind = "0.0.0.0" if args.lan else "127.0.0.1"
    server = ThreadingHTTPServer((bind, args.port), BuildHandler)

    print(f"Workspace: {workspace}")
    print(f"Dashboard: http://127.0.0.1:{args.port}/")
    if not shutil.which("clang++"):
        print("Note: clang++ not found — run `xcode-select --install` to build C++.")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
