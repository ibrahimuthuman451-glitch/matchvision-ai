"""Run the local MatchVision video filter, tracker and automatic report."""
import argparse
import json
from pathlib import Path
import tempfile
import webbrowser
from pipeline.footage_filter import FootageFilter, parse_range


def analyze(video, directory, exclude=(), model="yolov8n.pt", device="auto", max_frames=None, detector=None,
            stop_requested=None, on_progress=None):
    from pipeline.video_pipeline import MatchVisionPipeline
    from pipeline.auto_report import make_html_report, qualified_payload

    pipeline = MatchVisionPipeline(model_path=model, device=device, detector=detector)
    if detector is None and pipeline.detector.model is None:
        raise RuntimeError("No YOLO model loaded. Install requirements.txt and provide working YOLO weights with --model.")
    output = directory / "tracked.mp4"
    source = video if isinstance(video, int) else str(video)
    result = pipeline.process_video(source, str(output), max_frames=max_frames,
                                    footage_filter=FootageFilter(exclude),
                                    stop_requested=stop_requested, on_progress=on_progress)
    if not result["processed_frames"]:
        raise RuntimeError("The input opened but no video frames could be decoded.")
    payload = qualified_payload(pipeline, result)
    (directory / "match.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    report = directory / "report.html"
    report.write_text(make_html_report(payload), encoding="utf-8")
    return report


def choose_video():
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    try:
        return filedialog.askopenfilename(title="Choose a football recording",
                                          filetypes=[("Video", "*.mp4 *.mkv *.mov *.avi"), ("All files", "*.*")])
    finally:
        root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--video", type=Path, help="A local video file, not a YouTube URL")
    inputs.add_argument("--pick", action="store_true", help="Pick a video in a desktop file dialog")
    parser.add_argument("--exclude", action="append", default=[], metavar="START-END",
                        help="Skip an interval in source seconds; repeat to exclude known replays")
    parser.add_argument("--model", default="yolov8n.pt", help="YOLO weights path")
    parser.add_argument("--device", default="auto", help="e.g. cpu, 0, or auto")
    parser.add_argument("--max-frames", type=int, help="Optional positive cap for a quick test")
    parser.add_argument("--output-dir", type=Path, default=Path("matchvision-runs"))
    parser.add_argument("--open", action="store_true", help="Open the HTML report after analysis")
    args = parser.parse_args()
    try:
        picked = choose_video() if args.pick else args.video
        if not picked:
            return 0
        video = Path(picked).resolve(strict=True)
        if not video.is_file() or video.suffix.lower() not in {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"}:
            raise ValueError("Select a supported video file (MP4 recommended).")
        exclude = [parse_range(x) for x in args.exclude]
        if args.max_frames is not None and args.max_frames <= 0:
            raise ValueError("--max-frames must be positive.")
        args.output_dir.mkdir(parents=True, exist_ok=True)
        run = Path(tempfile.mkdtemp(prefix="match-", dir=args.output_dir)).resolve()
        print(f"Analyzing {video.name}. This runs locally and may take several minutes.", flush=True)
        report = analyze(video, run, exclude, args.model, args.device, args.max_frames)
        print(f"Report: {report}\nImport {run / 'match.json'} to open it in the MatchVision workspace.")
        if args.open:
            webbrowser.open(report.as_uri())
        return 0
    except (ImportError, RuntimeError, OSError, ValueError) as exc:
        print(f"Analysis could not finish: {exc}", flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
