"""Decode a real MP4 fixture of generated pitch and ad frames through the pipeline."""
import json

import cv2
import numpy as np
import pytest

from analyze_video import analyze
from pipeline.footage_filter import FootageFilter, parse_range
from pipeline.synthetic_match import SyntheticMatchProvider


def test_filter_rejects_small_green_overlay_and_excludes_requested_range():
    screen = np.zeros((180, 320, 3), dtype=np.uint8)
    screen[:12, :, :] = (40, 170, 50)
    field = np.full((180, 320, 3), (52, 132, 52), dtype=np.uint8)
    gate = FootageFilter([parse_range("2-3")])
    assert gate.frame_kind(screen, 0) == "no_clear_pitch"
    assert gate.frame_kind(field, 0) == "likely_pitch"
    assert gate.frame_kind(field, 2) == "excluded_range"
    assert gate.frame_kind(field, 3) == "likely_pitch"
    for value in ("abc", "1-1", "2-1", "0-inf"):
        with pytest.raises(ValueError):
            parse_range(value)


def test_mixed_recording_produces_report_without_counting_ad_frames(tmp_path):
    provider = SyntheticMatchProvider(width=480, height=270, fps=20)
    source = tmp_path / "fixture.mp4"
    writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*"mp4v"), 20, (480, 270))
    assert writer.isOpened()
    for i in range(120):
        if 40 <= i < 60:
            ad = np.full((270, 480, 3), (125, 42, 28), dtype=np.uint8)
            cv2.putText(ad, "TEST AD", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
            writer.write(ad)
        else:
            writer.write(provider.render_frame(i))
    writer.release()

    class CountingProvider:
        frames = 0

        def detect(self, frame):
            self.frames += 1
            return provider.detect(frame)

    detector = CountingProvider()
    report = analyze(source, tmp_path, exclude=[(4, 4.5)], detector=detector)
    data = json.loads((tmp_path / "match.json").read_text())
    coverage = data["footage_analysis"]
    assert coverage["footage_frames"] == {"likely_pitch": 90, "no_clear_pitch": 20, "excluded_range": 10}
    assert detector.frames == 90
    assert data["video"]["duration_sec"] == 6
    assert all(not (40 < e["frame_idx"] <= 60 or 80 < e["frame_idx"] <= 90) for e in data["events"])
    assert all(e["xg"] is None for e in data["events"])
    assert all(team["team_width_m"] is None for team in data["team_metrics"])
    assert data["summary"]["events_detected"] == len(data["events"])
    assert data["summary"]["players_tracked"] > 0
    output = cv2.VideoCapture(str(tmp_path / "tracked.mp4"))
    try:
        assert output.isOpened()
        assert output.get(cv2.CAP_PROP_FRAME_COUNT) == 120
    finally:
        output.release()
    html = report.read_text()
    assert "4.5s kept · 1.5s skipped" in html
    assert "Expected goals (xG)</th><td>—</td><td>—" in html
    assert "Analysis and moments to review" in html


def test_missing_yolo_does_not_create_a_fake_report(tmp_path, monkeypatch):
    from ai.detector import FootballDetector
    monkeypatch.setattr(FootballDetector, "_init_model", lambda self: None)
    with pytest.raises(RuntimeError, match="No YOLO model loaded"):
        analyze(tmp_path / "input.mp4", tmp_path)
    assert not (tmp_path / "report.html").exists()


def test_detector_does_not_count_coco_vehicle_classes_as_players_or_ball():
    from ai.detector import FootballDetector
    for label in ("bicycle", "car", "motorcycle"):
        assert FootballDetector._football_class(label) is None
    assert FootballDetector._football_class("person") == 0
    assert FootballDetector._football_class("sports ball") == 3
    assert FootballDetector._football_class("goalkeeper") == 1
