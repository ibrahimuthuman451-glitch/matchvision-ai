"""Build a readable report from MatchVision's measured evidence, never placeholders."""
from html import escape
from pathlib import Path

BOX_STATS = (
    "Expected goals (xG)", "Shots on target", "Shots off target", "Blocked shots",
    "Possession", "Corner kicks", "Offsides", "Fouls", "Throw-ins", "Yellow cards",
    "Crosses", "Goalkeeper saves", "Goal kicks",
)
CANDIDATES = {
    "pass_complete": "Pass completion candidate",
    "turnover": "Turnover candidate",
    "shot_candidate": "Shot candidate (outcome not verified)",
}


def qualified_payload(pipeline, results):
    payload = pipeline.export_match_payload(results)
    quality = results["footage_analysis"]
    fps = results["source_fps"]
    payload["footage_analysis"] = quality
    payload["video"]["input"] = Path(results["input_video"]).name
    payload["video"]["output"] = "tracked.mp4"
    total = quality["possession_samples"]
    for team in payload["team_metrics"]:
        team_id = team["team_id"]
        team["possession_pct"] = (
            round(100 * pipeline.analytics.possession_frames[team_id] / total, 1)
            if quality["possession_available"] and total else None
        )
        for key in ("defensive_line_height_m", "team_length_m", "team_width_m",
                    "compactness_m2", "centroid", "xg_total", "field_tilt_pct", "ppda"):
            team[key] = None
    for player in payload["players"]:
        # Distances and speeds from an unverified camera projection are not match stats.
        for key in ("distance_m", "avg_speed_kmh", "max_speed_kmh", "sprints"):
            player[key] = None
    payload["summary"]["total_distance_m"] = None
    payload["summary"]["source_duration_sec"] = (
        sum(quality["footage_frames"].values()) / fps if fps else None
    )
    return payload


def make_html_report(payload):
    title = escape(payload["video"].get("input") or "Match recording")
    quality = payload["footage_analysis"]
    counts = quality["footage_frames"]
    fps = payload["video"]["fps"]
    team = {m["team_id"]: m for m in payload["team_metrics"]}
    events = payload["events"]
    known = [e for e in events if e["team_id"] in (0, 1)]
    displayed = [e for e in known if e["event_type"] in CANDIDATES]
    skipped = counts["no_clear_pitch"] + counts["excluded_range"]
    rows = []
    for name in BOX_STATS:
        value = [team.get(i, {}).get("possession_pct") if name == "Possession" else None for i in (0, 1)]
        cells = ["—" if v is None else f"{v:.1f}%" for v in value]
        rows.append(f"<tr><th scope='row'>{name}</th><td>{cells[0]}</td><td>{cells[1]}</td></tr>")
    for key, label in CANDIDATES.items():
        totals = [sum(e["event_type"] == key and e["team_id"] == i for e in displayed) for i in (0, 1)]
        if any(totals):
            rows.append(f"<tr><th scope='row'>{label}s</th><td>{totals[0]}</td><td>{totals[1]}</td></tr>")
    highlights = sorted(displayed, key=lambda event: (
        event["event_type"] != "shot_candidate", event["time_sec"]
    ))[:12]
    moments = "".join(
        f'<li><a href="tracked.mp4#t={e["time_sec"]:.2f}">{e["time_sec"]:.2f}s</a>'
        f' · Team {"A" if e["team_id"] == 0 else "B"} · {CANDIDATES[e["event_type"]]}</li>'
        for e in highlights
    ) or "<li>No team-tagged candidate moments to review.</li>"
    segments = "".join(
        f"<li>{s['start_sec']:.2f}–{s['end_sec']:.2f}s · "
        + {"likely_pitch": "Likely pitch", "no_clear_pitch": "No clear pitch",
           "excluded_range": "Excluded by timestamp"}[s["kind"]] + "</li>"
        for s in quality["segments"][:60]
    )
    coverage = quality["possession_samples"]
    analysis = "No possession estimate meets the coverage threshold." if not quality["possession_available"] else (
        "Possession is estimated only from retained frames where a visible ball could be assigned to a team. "
        "Compare the candidate moments before drawing tactical conclusions."
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MatchVision AI · Video analysis</title>
<style>
body{{margin:0;background:#0c1828;color:#e8f2ff;font:16px/1.55 system-ui}}
main{{max-width:920px;margin:auto;padding:24px}}section{{background:#15263b;border:1px solid #33465d;border-radius:16px;padding:18px;margin:16px 0}}
table{{width:100%;border-collapse:collapse}}th,td{{padding:7px 5px;border-bottom:1px solid #33465d;text-align:left}}
a{{color:#9ee8ff}}.tag{{color:#9ee8ff;font-size:.9rem}}h1,h2{{line-height:1.2}}details{{margin-top:12px}}li{{margin:4px 0}}
</style>
<main><p class="tag">MATCHVISION AI · AUTOMATIC VIDEO REPORT</p><h1>{title}</h1>
<p>Analysis of likely pitch footage, not official full-match statistics. Team A/B are inferred kit groups; confirm their identities in the annotated video.</p>
<p><a href="tracked.mp4">Annotated video</a> · <a href="match.json">MatchVision JSON</a></p>
<section><h2>Footage coverage</h2><p>{counts["likely_pitch"]/fps:.1f}s kept · {skipped/fps:.1f}s skipped · {coverage} frames with attributed ball possession.</p>
<p>Ads and studio shots without a clear pitch are screened out. On-pitch replays can pass the filter; add excluded timestamps when needed. Camera projection is unverified.</p>
<details><summary>View footage intervals (first 60 of {quality["segment_count"]})</summary><ol>{segments}</ol></details></section>
<section><h2>Match stats</h2><table><thead><tr><th>Metric</th><th>Team A</th><th>Team B</th></tr></thead><tbody>{"".join(rows)}</tbody></table><p>A dash means not measured. Candidate events need review.</p></section>
<section><h2>Analysis and moments to review</h2><p>{analysis}</p><ul>{moments}</ul></section>
</main></html>
"""
