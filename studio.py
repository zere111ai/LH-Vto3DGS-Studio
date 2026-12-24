"""Single-user local console. Bind loopback only, never accept remote commands."""
import json
import os
from pathlib import Path
import secrets
import subprocess as sp
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import BASE, BRUSH, COLMAP, BIREF, PROJECTS, NO_WINDOW, parse_config, latest, iteration

KEY = secrets.token_urlsafe(32)
LOCK = threading.Lock()
active = None
current = None
stopping = False


def library():
    jobs = {d.name: d for d in PROJECTS.iterdir() if d.is_dir() and (d/"config.json").is_file()}
    for entry in os.getenv("LH_LIBRARY", "").split(os.pathsep):
        if entry and Path(entry).is_dir():
            jobs["★ " + Path(entry).name] = Path(entry).resolve()
    return jobs


def tail(path):
    if not path.exists():
        return ""
    with path.open("rb") as f:
        f.seek(max(0, path.stat().st_size-4096))
        return f.read().decode("utf8", "replace")[-1800:]


def start(data):
    global active, current, stopping
    if active and active.poll() is None:
        raise ValueError("已有训练进行中")
    cfg = parse_config(data)
    name = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
    config = PROJECTS/(name+".json")
    config.write_text(json.dumps(cfg), encoding="utf8")
    with (PROJECTS/(name+".log")).open("wb") as log:
        active = sp.Popen([sys.executable, "-X", "utf8", "-u", BASE/"pipeline.py",
                           "--config", config, "--job", PROJECTS/name],
                          stdout=log, stderr=sp.STDOUT, creationflags=NO_WINDOW)
    current = name
    stopping = False
    return {"id": name}


def status():
    code = active.poll() if active else None
    running = bool(active and code is None)
    state = "等待任务" if not active else ("训练流程运行中" if running else
             ("已停止" if stopping else ("已完成" if code == 0 else "任务失败")))
    jobs = []
    for name, job in sorted(library().items(), reverse=True):
        ply = latest(job)
        cfg = job/"config.json"
        try:
            params = json.loads(cfg.read_text(encoding="utf-8-sig")) if cfg.is_file() else {}
        except (ValueError, OSError):
            params = {}
        jobs.append(dict(id=name, file=ply.name if ply else "", step=iteration(ply) if ply else 0,
                         total=params.get("steps", 0), size=params.get("resolution", 0)))
    return dict(current=current, state=state, running=running, jobs=jobs,
                log=tail(PROJECTS/(current+".log")) if current else "",
                brush=BRUSH.is_file(), colmap=COLMAP.is_file(),
                mask=(BIREF/"BiRefNet_lite/model.safetensors").is_file())


def action(data):
    global stopping
    op = data["op"]
    if op == "select":
        command = """Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$d=New-Object System.Windows.Forms.OpenFileDialog
$d.Filter='Video|*.mp4;*.mov;*.mkv;*.webm;*.avi;*.m4v'
if($d.ShowDialog() -eq 'OK'){[Console]::Write($d.FileName)}"""
        result = sp.check_output(["powershell.exe", "-NoProfile", "-STA", "-Command", command],
                                 creationflags=NO_WINDOW)
        return {"path": result.decode("utf8")}
    with LOCK:
        if op == "status":
            return status()
        if op == "start":
            return start(data)
        if op == "stop" and active and active.poll() is None:
            sp.run(["taskkill", "/PID", str(active.pid), "/T", "/F"], check=True, creationflags=NO_WINDOW)
            stopping = True
            return {}
        job = library().get(data.get("id"))
        if not job:
            raise ValueError("未找到项目")
        if op == "folder":
            os.startfile(str(job))
        elif op == "view" and latest(job):
            sp.Popen([BRUSH, "--with-viewer", latest(job)], creationflags=NO_WINDOW)
        else:
            raise ValueError("还没有可查看的模型")
        return {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_body(self, data, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path != "/" or self.headers.get("Host") != self.server.address:
            return self.send_error(404)
        html = (BASE/"index.html").read_text(encoding="utf8").replace("__KEY__", KEY)
        self.send_body(html.encode(), "text/html")

    def do_POST(self):
        if (self.path != "/api" or self.headers.get("Host") != self.server.address
                or self.headers.get("Origin") != "http://"+self.server.address
                or self.headers.get("X-LH-Key") != KEY):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 16384:
                return self.send_error(400)
            result = action(json.loads(self.rfile.read(size)))
        except Exception as exc:
            result = {"error": str(exc)}
        self.send_body(json.dumps(result).encode(), "application/json")


if __name__ == "__main__":
    PROJECTS.mkdir(exist_ok=True, parents=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.address = "127.0.0.1:"+str(server.server_port)
    url = "http://"+server.address+"/"
    print(url, flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    server.serve_forever()
