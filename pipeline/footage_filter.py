"""Low-cost, conservative pitch-view screen for local broadcast recordings.

This models visible turf, not whether play is live. Replays on the pitch need
separately validated timestamps before use in a match analysis.
"""
import math


def parse_range(value: str) -> tuple[float, float]:
    try:
        left, right = map(float, value.split("-", 1))
    except (ValueError, TypeError) as exc:
        raise ValueError("Use START-END in seconds, e.g. 90-105.5") from exc
    if not (math.isfinite(left) and math.isfinite(right) and 0 <= left < right):
        raise ValueError("An exclusion needs 0 <= START < END, in seconds")
    return left, right


class FootageFilter:
    def __init__(self, exclude=()):
        self.exclude = tuple(exclude)
        self.segments = []
        self.segment_count = 0
        self.last_segment = None
        self.counts = {"likely_pitch": 0, "no_clear_pitch": 0, "excluded_range": 0}

    def frame_kind(self, frame, timestamp):
        if any(start <= timestamp < end for start, end in self.exclude):
            return "excluded_range"
        import cv2
        scaled = cv2.resize(frame, (144, 81), interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(scaled, cv2.COLOR_BGR2HSV)
        turf = cv2.inRange(hsv, (29, 45, 35), (92, 255, 255))
        # Concentrated green in a logo or ticker is not enough; it should occupy
        # a substantial band in the center and lower half of the image.
        center = turf[25:67, 20:124]
        lower = turf[46:76, 12:132]
        center_ratio = cv2.countNonZero(center) / center.size
        lower_ratio = cv2.countNonZero(lower) / lower.size
        return "likely_pitch" if center_ratio >= 0.37 and lower_ratio >= 0.30 else "no_clear_pitch"

    def observe(self, frame, timestamp, end):
        kind = self.frame_kind(frame, timestamp)
        self.counts[kind] += 1
        if self.last_segment and self.last_segment["kind"] == kind:
            self.last_segment["end_sec"] = end
        else:
            self.last_segment = {"kind": kind, "start_sec": timestamp, "end_sec": end}
            self.segment_count += 1
            if len(self.segments) < 1000:
                self.segments.append(self.last_segment)
        return kind

    def result(self, coverage, fps):
        # A noisy camera can produce many short scene changes; the console and
        # JSON expose full counts, while the timeline is bounded for import.
        return {
            "filter": "visible_pitch_v1",
            "footage_frames": self.counts.copy(),
            "segments": [
                {**s, "start_sec": round(s["start_sec"], 3), "end_sec": round(s["end_sec"], 3)}
                for s in self.segments
            ],
            "segment_count": self.segment_count,
            "possession_samples": coverage,
            "possession_available": coverage >= max(math.ceil(fps), math.ceil(self.counts["likely_pitch"] * 0.05)),
            "scope": "Recorded likely-pitch footage only; on-pitch replays are not identified automatically.",
        }
