"""Local browser controls for MatchVision. Never bind this service publicly."""
from dataclasses import dataclass, field
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import json
import mimetypes
from pathlib import Path
import secrets
import shutil
import tempfile
import threading
import time
import webbrowser

from analyze_video import analyze
from pipeline.footage_filter import parse_range

MAX_UPLOAD = 400 * 1024 * 1024
LIVE_SECONDS = 10 * 60
VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
OUTPUTS = {"report.html", "match.json", "tracked.mp4"}
ACTIVE = {"receiving", "starting", "working", "stopping"}


@dataclass
class Job:
    id: str
    folder: Path
    mode: str
    state: str
    status: dict = field(default_factory=dict)
    error: str = ""
    stop: threading.Event = field(default_factory=threading.Event)


class Control:
    def __init__(self, root, model, device, runner=analyze):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.model = model
        self.device = device
        self.runner = runner
        self.token = secrets.token_urlsafe(24)
        self.overlay_token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.current = None

    def reserve(self, mode, state):
        with self.lock:
            if self.current and self.current.state in ACTIVE:
                return None
            folder = Path(tempfile.mkdtemp(prefix="session-", dir=self.root))
            job = Job(secrets.token_hex(12), folder, mode, state)
            self.current = job
            return job

    def snapshot(self):
        with self.lock:
            job = self.current
            if not job:
                return {"state": "idle", "overlay": f"/overlay#{self.overlay_token}"}
            return {
                "state": job.state, "mode": job.mode, "progress": job.status,
                "overlay": f"/overlay#{self.overlay_token}",
                "error": job.error,
                "report": f"/results/{self.token}/{job.id}/report.html" if job.state == "complete" else None,
                "export": f"/results/{self.token}/{job.id}/match.json" if job.state == "complete" else None,
            }

    def overlay(self):
        with self.lock:
            job = self.current
            if not job or job.mode != "live" or job.state not in {"working", "stopping"} or not job.status:
                return {"visible": False}
            return {
                "visible": True,
                "possession": job.status.get("possession"),
                "candidates": job.status.get("candidates", 0),
            }

    def set_state(self, job, state, error=""):
        with self.lock:
            job.state = state
            job.error = error

    def start(self, job, source, exclude=()):
        def worker():
            began = time.monotonic()

            def update(metrics):
                with self.lock:
                    job.status = metrics
                    if job.state != "stopping":
                        job.state = "working"

            def should_stop():
                return job.stop.is_set() or (job.mode == "live" and time.monotonic() - began >= LIVE_SECONDS)

            try:
                self.runner(source, job.folder, exclude=exclude, model=self.model, device=self.device,
                            stop_requested=should_stop, on_progress=update)
                self.set_state(job, "complete")
            except Exception as exc:
                detail = str(exc).replace(str(job.folder), "the session folder")
                self.set_state(job, "error", detail or "Analysis failed.")
            finally:
                if isinstance(source, Path):
                    source.unlink(missing_ok=True)

        threading.Thread(target=worker, daemon=True, name="matchvision-" + job.mode).start()

    def request_stop(self):
        with self.lock:
            job = self.current
            if not job or job.state not in {"starting", "working", "stopping"}:
                return False
            job.stop.set()
            job.state = "stopping"
            return True

    def file(self, job_id, name):
        with self.lock:
            job = self.current
            if name not in OUTPUTS or not job or job.id != job_id or job.state != "complete":
                return None
            path = job.folder / name
            return path if path.is_file() else None


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, control, **kwargs):
        self.control = control
        super().__init__(*args, **kwargs)

    def log_message(self, *args):
        # Result URLs carry an ephemeral local secret; do not log it.
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(45)

    @property
    def origin(self):
        return f"http://127.0.0.1:{self.server.server_port}"

    def valid_host(self):
        return self.headers.get("Host") == self.origin.removeprefix("http://")

    def authorized(self):
        token = self.headers.get("X-MatchVision-Token", "")
        return secrets.compare_digest(token, self.control.token)

    def reply(self, code, body, kind="application/json; charset=utf-8", size=None, download=None):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body) if size is None else size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'; object-src 'none'")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        if size is None:
            self.wfile.write(body)
        else:
            with body.open("rb") as handle:
                shutil.copyfileobj(handle, self.wfile, 256 * 1024)

    def json(self, code, payload):
        self.reply(code, json.dumps(payload).encode("utf-8"))

    def deny(self):
        self.json(HTTPStatus.FORBIDDEN, {"error": "Open the local URL printed by the MatchVision launcher."})

    def do_GET(self):
        if not self.valid_host():
            return self.deny()
        if self.path == "/":
            page = Path(__file__).with_name("matchvision_control.html").read_bytes()
            return self.reply(200, page, "text/html; charset=utf-8")
        if self.path == "/overlay":
            page = Path(__file__).with_name("matchvision_overlay.html").read_bytes()
            return self.reply(200, page, "text/html; charset=utf-8")
        if self.path == "/api/overlay":
            key = self.headers.get("X-MatchVision-Overlay", "")
            if not secrets.compare_digest(key, self.control.overlay_token):
                return self.deny()
            return self.json(200, self.control.overlay())
        if self.path == "/api/status":
            if not self.authorized():
                return self.deny()
            return self.json(200, self.control.snapshot())
        parts = self.path.split("/")
        if len(parts) == 5 and parts[1] == "results":
            _, _, token, job_id, name = parts
            if not secrets.compare_digest(token, self.control.token):
                return self.deny()
            path = self.control.file(job_id, name)
            if path is not None:
                mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
                return self.reply(200, path, mime, size=path.stat().st_size,
                                  download=name if name in {"match.json", "tracked.mp4"} else None)
        self.json(404, {"error": "Not found."})

    def do_POST(self):
        if not self.valid_host() or self.headers.get("Origin") != self.origin or not self.authorized():
            return self.deny()
        if self.path == "/api/upload":
            return self.upload()
        if self.path == "/api/live":
            job = self.control.reserve("live", "starting")
            if job is None:
                return self.json(409, {"error": "A job is already running."})
            self.control.start(job, 0)
            return self.json(202, {"state": "starting"})
        if self.path == "/api/stop":
            if not self.control.request_stop():
                return self.json(409, {"error": "No analysis is ready to stop."})
            return self.json(202, {"state": "stopping"})
        self.json(404, {"error": "Not found."})

    def upload(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        suffix = self.headers.get("X-Video-Extension", "").lower()
        exclusions = self.headers.get("X-Exclude-Seconds", "")
        if not (0 < size <= MAX_UPLOAD):
            return self.json(413, {"error": "Choose a video smaller than 400 MB."})
        if suffix not in VIDEO_SUFFIXES or self.headers.get("Transfer-Encoding"):
            return self.json(400, {"error": "Choose a supported video file (MP4 recommended)."})
        try:
            if len(exclusions) > 256:
                raise ValueError("Use a shorter list of replay exclusions.")
            exclude = [parse_range(x.strip()) for x in exclusions.split(",") if x.strip()]
        except ValueError as exc:
            return self.json(400, {"error": str(exc)})
        job = self.control.reserve("upload", "receiving")
        if job is None:
            return self.json(409, {"error": "A job is already running."})
        source = job.folder / ("uploaded" + suffix)
        try:
            remaining = size
            with source.open("xb") as handle:
                while remaining:
                    block = self.rfile.read(min(remaining, 256 * 1024))
                    if not block:
                        raise OSError("Upload was interrupted.")
                    handle.write(block)
                    remaining -= len(block)
        except OSError:
            source.unlink(missing_ok=True)
            self.control.set_state(job, "error", "Upload was interrupted or could not be saved.")
            return self.json(400, {"error": job.error})
        self.control.set_state(job, "starting")
        self.control.start(job, source, exclude)
        self.json(202, {"state": "starting"})


def make_server(control, port=0):
    return ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, control=control))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--output-dir", type=Path, default=Path("matchvision-runs"))
    parser.add_argument("--model", default="yolov8n.pt")
    parser.add_argument("--device", default="auto")
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    control = Control(args.output_dir, args.model, args.device)
    with make_server(control, args.port) as server:
        url = f"http://127.0.0.1:{server.server_port}/#{control.token}"
        print(f"Open {url}\nKeep this window open. Press Ctrl+C to close MatchVision.", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            control.request_stop()


if __name__ == "__main__":
    main()
