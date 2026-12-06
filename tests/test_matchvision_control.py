from http.client import HTTPConnection
import json
from pathlib import Path
import threading
import time

from matchvision_control import Control, make_server


def test_control_wires_upload_live_stop_and_protected_results(tmp_path):
    received = []
    live_running = threading.Event()

    def runner(source, folder, *, exclude, model, device, stop_requested, on_progress):
        received.append((source if isinstance(source, int) else source.read_bytes(), exclude))
        on_progress({"frames": 9, "kept": 8, "skipped": 1, "candidates": 2, "possession": None})
        if isinstance(source, int):
            live_running.set()
            deadline = time.monotonic() + 3
            while not stop_requested() and time.monotonic() < deadline:
                time.sleep(0.015)
            assert stop_requested(), "Stop button did not reach camera job"
        for name in ("report.html", "match.json", "tracked.mp4"):
            (folder / name).write_text("test result", encoding="utf-8")

    control = Control(tmp_path, "model.pt", "cpu", runner=runner)
    with make_server(control) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        good = {"Origin": origin, "X-MatchVision-Token": control.token}

        def request(path, method="GET", body=None, headers=None):
            client = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                client.request(method, path, body, headers={} if headers is None else headers)
                res = client.getresponse()
                return res.status, res.read()
            finally:
                client.close()

        def complete():
            until = time.monotonic() + 3
            while time.monotonic() < until:
                status, data = request("/api/status", headers=good)
                assert status == 200
                item = json.loads(data)
                if item["state"] == "complete":
                    return item
                assert item["state"] != "error", item
                time.sleep(0.025)
            raise AssertionError("Job did not finish")

        try:
            page_status, page = request("/")
            assert page_status == 200 and b"Upload Video" in page and b"Start Live" in page
            overlay = {"X-MatchVision-Overlay": control.overlay_token}
            assert request("/overlay")[0] == 200
            assert request("/api/overlay", headers=good)[0] == 403
            assert json.loads(request("/api/overlay", headers=overlay)[1]) == {"visible": False}
            assert request("/api/live", "POST", headers={**overlay, "Origin": origin})[0] == 403
            assert request("/api/live", "POST")[0] == 403
            assert request("/api/live", "POST", headers={**good, "Origin": "https://example.org"})[0] == 403
            assert request("/api/status", headers={**good, "Host": "example.org"})[0] == 403
            assert request("/api/upload", "POST", b"blob", {**good, "X-Video-Extension": ".html"})[0] == 400
            uploaded = request("/api/upload", "POST", b"test bytes", {
                **good, "X-Video-Extension": ".mp4", "X-Exclude-Seconds": "3-4.5",
            })
            assert uploaded[0] == 202
            upload_report = complete()
            assert received[0] == (b"test bytes", [(3.0, 4.5)])
            assert upload_report["progress"]["frames"] == 9
            assert request(upload_report["report"]) == (200, b"test result")
            assert request(upload_report["report"].replace(control.token, "wrong"))[0] == 403
            assert request(upload_report["report"].replace("report.html", "uploaded.mp4"))[0] == 404
            assert request("/api/live", "POST", headers=good)[0] == 202
            assert live_running.wait(2)
            response = json.loads(request("/api/overlay", headers=overlay)[1])
            assert response == {"visible": True, "possession": None, "candidates": 2}
            assert request("/api/live", "POST", headers=good)[0] == 409
            assert request("/api/stop", "POST", headers=good)[0] == 202
            assert complete()["mode"] == "live" and received[1][0] == 0
            assert json.loads(request("/api/overlay", headers=overlay)[1]) == {"visible": False}
        finally:
            server.shutdown()
            worker.join(timeout=3)


def test_camera_pipeline_can_publish_progress_and_stop_with_a_simulated_device(tmp_path, monkeypatch):
    import cv2
    import pipeline.video_pipeline
    from analyze_video import analyze
    from pipeline.synthetic_match import SyntheticMatchProvider

    provider = SyntheticMatchProvider(width=480, height=270, fps=20)

    class Device:
        index = 0
        released = False

        def set(self, *_):
            return True

        def get(self, name):
            return {cv2.CAP_PROP_FRAME_WIDTH: 480, cv2.CAP_PROP_FRAME_HEIGHT: 270,
                    cv2.CAP_PROP_FPS: 20}.get(name, 0)

        def isOpened(self):
            return not self.released

        def read(self):
            image = provider.render_frame(self.index)
            self.index += 1
            return True, image

        def release(self):
            self.released = True

    cam = Device()
    def camera_only(index):
        assert index == 0
        return cam

    monkeypatch.setattr(pipeline.video_pipeline.cv2, "VideoCapture", camera_only)
    samples = []
    report = analyze(0, tmp_path, detector=provider, stop_requested=lambda: cam.index >= 45,
                     on_progress=samples.append)
    assert report.is_file() and cam.released
    assert samples[-1]["frames"] == 45 and samples[-1]["kept"] == 45
    exported = json.loads((tmp_path / "match.json").read_text())
    assert exported["video"]["input"] == "Camera 0"
