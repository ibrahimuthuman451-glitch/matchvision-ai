"""End-to-End Modular Video Processing Pipeline for MatchVision AI.

Coordinates:
1. Video Ingestion & Stream Decoding
2. YOLO Football Object Detection
3. Persistent Player Tracking (ByteTrack)
4. Team Identification & Official Differentiation
5. Homography Pitch Calibration & Ground-Contact Projection
6. Ball Tracking & Possession Reasoning
7. Real-Time Tactical & Spatial Analytics
8. Diagnostic Video Generation with Overlays (tracked_match.mp4)
"""

import os
import time
from typing import Dict, List, Optional
import cv2
import numpy as np

from ai.detector import FootballDetector
from ai.tracker import PersistentPlayerTracker
from ai.team_identifier import TeamIdentifier
from ai.pitch_calibrator import PitchCalibrator
from ai.ball_tracker import BallTracker
from ai.event_detector import FootballEventDetector
from ai.tactical_analytics import TacticalAnalyticsEngine


class MatchVisionPipeline:
    """Production-grade pipeline orchestrator for recorded matches and live RTSP/RTMP feeds."""

    def __init__(
        self,
        config_path: str = "config/football_rules.yaml",
        model_path: str = "yolov8m.pt",
        device: str = "auto",
        detector=None
    ):
        # Allow callers (demo mode, tests) to inject a detector implementation
        self.detector = detector if detector is not None else FootballDetector(
            model_path=model_path, device=device
        )
        self.tracker = PersistentPlayerTracker()
        self.team_identifier = TeamIdentifier()
        self.calibrator = PitchCalibrator()
        self.ball_tracker = BallTracker()
        self.event_detector = FootballEventDetector()
        self.analytics = TacticalAnalyticsEngine()

        # Bounded buffer of torso crops used to calibrate the two team kit colours
        self._team_calibration_crops: List = []
        self.team_calibration_min_crops = 16

        # Confirmed match events, exposed for artefact export
        self.events: List = []

        # Sparse replay timeline (tracked pitch positions sampled at ~4 Hz)
        self.timeline: List[Dict] = []
        self.timeline_hz = 4.0
        self.timeline_stride = 1

        # Telemetry metrics
        self.total_frames_processed = 0
        self.fps_throughput = 0.0
        self.avg_latency_ms = 0.0

    def process_video(
        self,
        input_video_path: str | int,
        output_video_path: str = "tracked_match.mp4",
        max_frames: Optional[int] = None,
        stride: int = 1,
        show_preview: bool = False,
        footage_filter=None,
        stop_requested=None,
        on_progress=None,
    ) -> Dict:
        """Processes a video file end-to-end and outputs diagnostic tracked footage.

        Args:
            input_video_path: Path to input mp4/avi/mkv football footage.
            output_video_path: Path to output annotated MP4.
            max_frames: Optional limit for benchmarking.
            stride: Process every Nth frame (default 1 for full temporal continuity).
            show_preview: If True, renders live cv2.imshow window.
            footage_filter: Optional FootageFilter for evidence-gated broadcast analysis.

        Returns:
            Dictionary of summary telemetry, event counts, and tracking statistics.
        """
        is_camera = isinstance(input_video_path, int)
        if not is_camera and not os.path.exists(input_video_path):
            raise FileNotFoundError(f"Input video file not found: {input_video_path}")

        if footage_filter is not None and stride != 1:
            raise ValueError("Evidence-gated analysis needs consecutive frames (stride=1).")
        if not is_camera and os.path.abspath(input_video_path) == os.path.abspath(output_video_path):
            raise ValueError("Input and output video paths must be different.")

        # A pipeline instance can process several matches; never leak state between runs
        self._reset_match_state()

        cap = cv2.VideoCapture(input_video_path)
        if is_camera and cap.isOpened():
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        if not cap.isOpened():
            raise RuntimeError(f"Failed to open video source: {input_video_path}")

        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        src_fps = cap.get(cv2.CAP_PROP_FPS)
        if not np.isfinite(src_fps) or src_fps <= 0:
            src_fps = 30.0


        # Keep every kinematic/event model on the real source frame rate
        self.ball_tracker.fps = float(src_fps)
        self.event_detector.fps = float(src_fps)
        self.analytics.fps = float(src_fps)
        self.timeline_stride = max(1, int(round(float(src_fps) / self.timeline_hz)))

        # Setup standard homography view for source resolution
        self.calibrator.set_default_tactical_homography(src_w, src_h)

        # Output video writer
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(output_video_path, fourcc, src_fps / stride, (src_w, src_h))

        if not writer.isOpened():
            cap.release()
            raise RuntimeError(f"Failed to create output video: {output_video_path}")

        frame_idx = 0
        processed_count = 0
        possession_coverage = 0
        previous_pitch = False
        had_pitch = False
        start_time = time.time()
        latencies = []
        last_update = 0.0

        def publish_progress(force=False):
            nonlocal last_update
            if on_progress is None:
                return
            now = time.monotonic()
            if not force and now - last_update < 0.75:
                return
            last_update = now
            frames = footage_filter.counts if footage_filter is not None else {}
            estimated = None
            if possession_coverage >= max(src_fps, frames.get("likely_pitch", 0) * 0.05):
                estimated = [round(100 * self.analytics.possession_frames[i] / possession_coverage, 1)
                             for i in (0, 1)]
            on_progress({
                "frames": processed_count, "kept": frames.get("likely_pitch", processed_count),
                "skipped": frames.get("excluded_range", 0) + frames.get("no_clear_pitch", 0),
                "candidates": len(self.events), "possession": estimated,
            })

        try:
            while cap.isOpened():
                if stop_requested is not None and stop_requested():
                    break
                ret, frame = cap.read()
                if not ret or frame is None:
                    break

                frame_idx += 1
                if frame_idx % stride != 0:
                    continue

                if max_frames and processed_count >= max_frames:
                    break

                if footage_filter is not None:
                    # Retain source time in the output. Skipped frames are never
                    # passed to detection, tracking, or the event counters.
                    kind = footage_filter.observe(frame, (frame_idx - 1) / src_fps, frame_idx / src_fps)
                    if kind != "likely_pitch":
                        if previous_pitch or frame_idx % self.timeline_stride == 0:
                            self.timeline.append({"t": round(frame_idx / src_fps, 2), "b": None, "p": {}})
                        previous_pitch = False
                        cv2.rectangle(frame, (0, 0), (src_w, 40), (18, 18, 18), -1)
                        cv2.putText(frame, "SKIPPED: " + kind.replace("_", " "), (12, 27),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (240, 240, 240), 1, cv2.LINE_AA)
                        writer.write(frame)
                        processed_count += 1
                        publish_progress()
                        continue
                    if had_pitch and not previous_pitch:
                        self.tracker.tracked_players.clear()
                        self.tracker.lost_players.clear()
                        self.ball_tracker = BallTracker(fps=float(src_fps))
                        self.event_detector.reset_continuity()
                    previous_pitch = had_pitch = True

                t0 = time.time()

                # Step 1: Detect football objects
                detections = self.detector.detect(frame)

                # Step 2: Persistent multi-player tracking
                tracked_players = self.tracker.update(detections, frame)

                # Step 3: Classify teams and project pitch coordinates
                self._calibrate_team_colors(tracked_players)
                for p in tracked_players:
                    # Ground contact feet point projected via homography
                    pitch_pt = self.calibrator.image_to_pitch(p.foot_point)
                    p.pitch_coords = pitch_pt

                    # Team classification from the torso crop retained by the tracker
                    is_ref = (p.class_id == 2)
                    team_id, team_label = self.team_identifier.classify_player(
                        p.appearance_embedding, p.track_id, is_ref
                    )
                    p.team_id = team_id

                # Step 4: Ball tracking & possession estimation
                ball_det = next((d for d in detections if d.class_id == 3), None)
                ball_state = self.ball_tracker.update(ball_det, self.calibrator, tracked_players, frame_idx)

                # Step 5: Technical and tactical event detection
                if footage_filter is None or (ball_state.is_detected and self.team_identifier.team_centers is not None):
                    new_events = self.event_detector.update(ball_state, tracked_players, frame_idx)
                    if footage_filter is not None:
                        # Existing shot outcome and final-third heuristic are not
                        # sufficiently grounded for automatic box-score totals.
                        new_events = [event for event in new_events if event.event_type in
                                      ("pass_complete", "turnover", "shot")]
                        for event in new_events:
                            if event.event_type == "shot":
                                event.event_type = "shot_candidate"
                                event.outcome = "unverified"
                                event.metadata.pop("xg", None)
                    self.events.extend(new_events)
                elif self.event_detector.pass_origin_player is not None:
                    if self.ball_tracker.consecutive_misses > round(src_fps * 0.25):
                        self.event_detector.reset_continuity()

                # Step 6: Kinematics & spatial metrics
                self.analytics.update_player_kinematics(tracked_players)
                if ball_state.possession_team_id in (0, 1) and (
                    footage_filter is None or (
                        ball_state.is_detected and ball_state.possession_confidence >= 0.35
                        and self.team_identifier.team_centers is not None
                    )
                ):
                    self.analytics.possession_frames[ball_state.possession_team_id] += 1
                    possession_coverage += 1

                # Step 6b: Record a sparse, real replay timeline for the web studio
                if frame_idx % self.timeline_stride == 0:
                    self._record_timeline_sample(frame_idx, float(src_fps), ball_state, tracked_players)

                # Step 7: Render broadcast diagnostic overlays onto frame
                annotated_frame = self._render_overlays(frame, tracked_players, ball_state, frame_idx, src_fps)
                writer.write(annotated_frame)

                t1 = time.time()
                latencies.append((t1 - t0) * 1000.0)
                processed_count += 1
                publish_progress()

                if show_preview:
                    cv2.imshow("MatchVision AI Diagnostic Output", annotated_frame)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break

        finally:
            cap.release()
            writer.release()
            if show_preview:
                cv2.destroyAllWindows()

        publish_progress(force=True)
        elapsed = time.time() - start_time
        self.fps_throughput = round(processed_count / elapsed, 1) if elapsed > 0 else 0.0
        self.avg_latency_ms = round(float(np.mean(latencies)), 1) if latencies else 0.0

        return {
            "input_video": f"Camera {input_video_path}" if is_camera else input_video_path,
            "output_video": output_video_path,
            "processed_frames": processed_count,
            "source_fps": round(src_fps, 1),
            "throughput_fps": self.fps_throughput,
            "avg_latency_ms": self.avg_latency_ms,
            "unique_players_tracked": self.tracker.next_id - 1,
            "total_events_detected": len(self.events),
            "timeline_samples": len(self.timeline),
            "calibration_status": "Default camera projection (unverified)" if footage_filter is not None
                else ("Calibrated" if self.calibrator.is_calibrated else "Degraded"),
            **({"footage_analysis": footage_filter.result(possession_coverage, src_fps)} if footage_filter is not None else {}),
        }

    def _reset_match_state(self) -> None:
        """Clears per-match state so one instance can process multiple matches."""
        self.tracker = PersistentPlayerTracker()
        self.team_identifier = TeamIdentifier()
        self.ball_tracker = BallTracker()
        self.event_detector = FootballEventDetector()
        self.analytics = TacticalAnalyticsEngine()
        self._team_calibration_crops = []
        self.events = []
        self.timeline = []

    def _record_timeline_sample(self, frame_idx: int, fps: float, ball_state, tracked_players: List) -> None:
        """Stores tracked pitch positions for replay (compact keys keep the artefact small)."""
        players: Dict[str, List[float]] = {}
        for p in tracked_players:
            coords = getattr(p, "pitch_coords", None)
            if coords is not None:
                players[str(p.track_id)] = [round(float(coords[0]), 2), round(float(coords[1]), 2)]

        ball = None
        if getattr(ball_state, "pitch_coords", None) is not None:
            ball = [
                round(float(ball_state.pitch_coords[0]), 2),
                round(float(ball_state.pitch_coords[1]), 2),
            ]

        self.timeline.append(
            {
                "t": round(frame_idx / fps, 2),
                "b": ball,
                "p": players,
            }
        )

    def export_match_payload(self, results: Dict) -> Dict:
        """Builds the versioned match artefact consumed by the web workspace."""
        from pipeline.export import build_match_payload

        return build_match_payload(self, results)

    def _calibrate_team_colors(self, tracked_players: List) -> None:
        """Collects torso crops until both team kit colours can be K-Means calibrated.

        TeamIdentifier.fit_teams() needs a pool of jersey samples; without this step the
        classifier stays on its single-sample heuristic for the whole match.
        """
        if self.team_identifier.team_centers is not None:
            return

        for p in tracked_players:
            crop = getattr(p, "appearance_embedding", None)
            if crop is not None and getattr(crop, "size", 0) > 0:
                self._team_calibration_crops.append(crop)

        # Keep the pool bounded so memory stays flat on long feeds
        if len(self._team_calibration_crops) > 4 * self.team_calibration_min_crops:
            self._team_calibration_crops = self._team_calibration_crops[-self.team_calibration_min_crops:]

        if len(self._team_calibration_crops) >= self.team_calibration_min_crops:
            self.team_identifier.fit_teams(self._team_calibration_crops)
            self._team_calibration_crops = []

    def _render_overlays(
        self,
        frame: np.ndarray,
        tracked_players: List,
        ball_state,
        frame_idx: int,
        fps: float
    ) -> np.ndarray:
        """Renders tactical badges, player IDs, velocities, and ball trails onto frame."""
        vis = frame.copy()

        # Render Players
        for p in tracked_players:
            x1, y1, x2, y2 = map(int, p.box)
            team_id = getattr(p, "team_id", 0)

            # Color by team
            if team_id == 0:
                box_color = (40, 40, 235)  # Team A Red (BGR)
            elif team_id == 1:
                box_color = (235, 160, 40)  # Team B Sky Blue
            elif team_id == 2:
                box_color = (30, 220, 230)  # Referee Yellow
            else:
                box_color = (50, 200, 50)  # GK Green

            # Bounding box
            cv2.rectangle(vis, (x1, y1), (x2, y2), box_color, 2)

            # Ground contact foot point dot
            foot_x, foot_y = map(int, p.foot_point)
            cv2.circle(vis, (foot_x, foot_y), 4, (0, 255, 255), -1)

            # Player Label Badge
            speed_txt = f"{p.speed_kmh:.1f}kph" if p.speed_kmh > 0 else ""
            coords_txt = f"({p.pitch_coords[0]:.0f}m,{p.pitch_coords[1]:.0f}m)" if p.pitch_coords else ""
            badge_txt = f"#{p.track_id} {speed_txt} {coords_txt}".strip()

            cv2.rectangle(vis, (x1, max(0, y1 - 22)), (x1 + len(badge_txt) * 9, max(22, y1)), box_color, -1)
            cv2.putText(vis, badge_txt, (x1 + 3, max(16, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)

        # Render Ball
        if ball_state and ball_state.image_coords:
            bx, by = map(int, ball_state.image_coords)
            cv2.circle(vis, (bx, by), 7, (0, 165, 255), -1)  # Orange outer
            cv2.circle(vis, (bx, by), 4, (255, 255, 255), -1)  # White inner
            ball_label = f"BALL {ball_state.velocity_mps:.1f}m/s"
            cv2.putText(vis, ball_label, (bx + 10, by - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)

        # HUD Top Banner
        h, w = vis.shape[:2]
        cv2.rectangle(vis, (0, 0), (w, 42), (20, 20, 24), -1)
        hud_text = (
            f"MATCHVISION AI | Frame: {frame_idx} | Time: {frame_idx/fps:.1f}s | "
            f"Tracks: {len(tracked_players)} | Calib: {'ACTIVE' if self.calibrator.is_calibrated else 'DEGRADED'}"
        )
        cv2.putText(vis, hud_text, (20, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 180), 2)

        return vis
