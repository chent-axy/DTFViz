"""DFTViz 1.0 desktop launcher and private, loopback-only preview service."""
import argparse
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
import tomllib
import webbrowser


def dialog(action, folder, filename):
    from tkinter import Tk, filedialog
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        if action == "open":
            result = filedialog.askopenfilename(
                parent=root, title="打开项目或数据", initialdir=folder,
                filetypes=[("DFTViz 支持的文件", "*.toml *.xyz *.extxyz *.cif *.cube *.cub *.csv *.out *.log"),
                           ("项目", "*.toml"), ("结构", "*.xyz *.extxyz *.cif"),
                           ("体数据", "*.cube *.cub"), ("Gaussian 输出", "*.out *.log"),
                           ("数据表", "*.csv")])
        else:
            result = filedialog.asksaveasfilename(
                parent=root, title="另存项目", initialdir=folder, initialfile=filename,
                defaultextension=".toml", filetypes=[("DFTViz 项目", "*.toml")])
        print(result)
    finally:
        root.destroy()


if __name__ == "__main__" and sys.argv[1:2] == ["--dialog"]:
    dialog(*sys.argv[2:])
    sys.exit()

from projects import (EXAMPLES, EXAMPLE_LABELS, LOCAL, ROOT, PreviewCache, Project,
                      csv_columns, load_config, write_file)


def choose_file(action, folder, filename=""):
    # Keep Tk on its own main thread, independent of concurrent browser requests.
    python = Path(sys.executable)
    if os.name == "nt":
        python = python.with_name("python.exe")
    result = subprocess.run([python, "-B", "-X", "utf8", __file__, "--dialog", action, folder, filename],
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), capture_output=True,
                            encoding="utf-8", check=True)
    selected = result.stdout.strip()
    return Path(selected).resolve() if selected else None


class Workspace:
    def __init__(self, initial, local=LOCAL):
        self.initial = initial
        self.cache = PreviewCache(local / "cache")
        self.history = local / "recent.json"
        self.current = self.pending = self.csv = None
        self.revision = 0
        self.lock = threading.Lock()

    def recent(self):
        try:
            paths = json.loads(self.history.read_text(encoding="utf8"))
            return [p for p in paths if isinstance(p, str) and Path(p).is_file()][:6]
        except (OSError, TypeError, ValueError):
            return []

    def remember(self):
        path = str(self.current.path)
        if self.current.path not in EXAMPLES:
            try:
                self.history.parent.mkdir(parents=True, exist_ok=True)
                write_file(self.history, json.dumps([path] + [p for p in self.recent() if p != path][:5]))
            except OSError:
                pass

    def describe(self):
        path = self.current.path
        return {**self.current.describe(), "recent": self.recent(), "revision": self.revision,
                "example": EXAMPLES.index(path) if path in EXAMPLES else None}

    def prepare(self, path, config):
        project = Project(path, config, self.cache)
        self.pending = project
        return {"preview": self.revision + 1}

    def open(self, path):
        if path is None:
            return {"cancelled": True}
        if path.suffix.lower() == ".csv":
            columns = csv_columns(path)
            if len(columns) < 3:
                raise ValueError("CSV 至少需要构型、位点和一个数值指标三列。")
            self.csv = path
            return {"columns": columns, "name": path.name}
        return self.prepare(path, load_config(path))

    def run(self, action, body):
        if action == "start":
            return self.describe() if self.current else self.open(self.initial)
        if body.get("revision") != self.revision:
            raise ValueError("项目已切换，请刷新窗口。")
        if action == "commit" and self.pending:
            self.current, self.pending = self.pending, None
            self.revision += 1
            self.remember()
            return self.describe()
        if action == "example":
            return self.open(EXAMPLES[body["index"]])
        if action == "recent" and body["path"] in self.recent():
            return self.open(Path(body["path"]))
        if action == "open":
            folder = self.current.path.parent if self.current else ROOT
            return self.open(choose_file("open", folder))
        if action == "csv" and self.csv:
            return self.prepare(self.csv, load_config(self.csv, body))
        if action == "apply":
            config = tomllib.loads(body["text"]) if "text" in body else body["config"]
            return self.prepare(self.current.path, config)
        if action == "save":
            path = self.current.path
            target = choose_file("save", path.parent, path.stem + "-项目.toml")
            if not target:
                return {"cancelled": True}
            self.current.save(target, body["session"])
            self.remember()
            return self.describe()
        if action == "export":
            return self.current.html(body["session"])
        raise ValueError("项目或操作已过期，请重新打开。")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_data(self, data, mime="application/json", status=200):
        content = data.encode("utf8") if isinstance(data, str) else data
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def route(self):
        prefix = self.server.prefix
        if self.headers.get("Host") == self.server.host and self.path.startswith(prefix):
            return self.path[len(prefix):]
        return None

    def do_GET(self):
        route = self.route()
        if route == "":
            page = (ROOT / "app.html").read_text(encoding="utf8")
            buttons = "".join(
                f"<button><i>&#xe809;</i><span>{escape(title)}<small>{escape(subtitle)}</small></span></button>"
                for title, subtitle in EXAMPLE_LABELS.values()
            )
            self.send_data(page.replace("<!--EXAMPLES-->", buttons), "text/html")
            return
        static = {"app.js": ("app.js", "text/javascript"),
                  "app.css": ("app.css", "text/css")}
        if route in static:
            name, mime = static[route]
            self.send_data((ROOT / name).read_bytes(), mime)
            return
        workspace = self.server.workspace
        if route == "preview" and workspace.pending:
            project = workspace.pending
        elif route == "current" and workspace.current:
            project = workspace.current
        else:
            self.send_error(404)
            return
        self.send_data(project.html(), "text/html")

    def do_POST(self):
        action = self.route()
        if not action or self.headers.get("Origin") != "http://" + self.server.host:
            self.send_error(403)
            return
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 <= length <= 2_000_000:
            self.send_error(413)
            return
        data = self.rfile.read(length)
        self.server.deadline = time.monotonic() + (5 if action == "close" else 150)
        if action in {"ping", "close"}:
            self.send_data("{}")
            return
        workspace = self.server.workspace
        try:
            with workspace.lock:
                result = workspace.run(action, json.loads(data))
            if action == "export":
                self.send_data(result, "text/html")
            else:
                self.send_data(json.dumps(result, allow_nan=False))
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            message = f"请核对配置项或数据列 {exc}" if isinstance(exc, KeyError) else str(exc)
            self.send_data(json.dumps({"error": message or type(exc).__name__}), status=400)


def launch(url):
    for folder in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        edge = Path(os.environ.get(folder, "")) / "Microsoft/Edge/Application/msedge.exe"
        if edge.is_file():
            subprocess.Popen([edge, "--app=" + url, "--window-size=1510,960", "--no-first-run"])
            return
    if not webbrowser.open(url):
        raise RuntimeError("无法启动本机浏览器。")


def main():
    parser = argparse.ArgumentParser(description="DFTViz 1.0")
    parser.add_argument("project", nargs="?", type=Path, default=EXAMPLES[0])
    parser.add_argument("--no-window", action="store_true", help="仅输出本地访问地址")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.workspace = Workspace(args.project.resolve())
        server.host = f"127.0.0.1:{server.server_port}"
        server.prefix = "/" + secrets.token_urlsafe(24) + "/"
        url = "http://" + server.host + server.prefix
        server.deadline = time.monotonic() + 150
        server.timeout = 1
        if args.no_window:
            print(url, flush=True)
        else:
            launch(url)
        while time.monotonic() < server.deadline or server.workspace.lock.locked():
            server.handle_request()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        if sys.stderr:
            raise
        from tkinter import messagebox
        messagebox.showerror("DFTViz 启动失败", str(error))
