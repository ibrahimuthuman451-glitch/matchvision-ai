"use client";

import { useEffect, useState } from "react";
import MatchStats from "./MatchStats";
import VirtualAnalyst from "./VirtualAnalyst";
import { summarizeMatch } from "../services/matchSummary";
import { buildArtefact, sampleArtefact, type TimelineFrame } from "../services/artefactAdapter";
import sample from "../../samples/demo_match.json";

const point = (pair: number[] | null): [number, number] | null =>
  pair?.length === 2 && pair.every(Number.isFinite) ? [pair[0], pair[1]] : null;

const timeline = sample.timeline.map((frame): TimelineFrame => {
  const p: Record<string, [number, number]> = {};
  for (const [id, coords] of Object.entries(frame.p)) {
    const pair = point(coords);
    if (pair) p[id] = pair;
  }
  return { t: frame.t, b: point(frame.b), p };
});

const match = buildArtefact({ ...sample, timeline }, { id: "synthetic-demo", title: "Synthetic match" });
const summary = summarizeMatch(sample);
const teams = [match.stats[0]?.teamName ?? "Team A", match.stats[1]?.teamName ?? "Team B"] as const;
const palette = ["#64deff", "#ffcc79"];
const x = (m: number) => (m + 52.5) * 10;
const y = (m: number) => (34 - m) * 10;
const labels: Record<string, string> = { pass: "Completed pass", final_third_entry: "Final-third entry", turnover: "Turnover" };

export default function PublicReplay({ backHref = "/", backLabel = "MatchVision home" }: { backHref?: string; backLabel?: string }) {
  const [time, setTime] = useState(0);
  const [origin, setOrigin] = useState<number | null>(null);
  useEffect(() => {
    if (origin === null) return;
    let id: number;
    const tick = (now: number) => {
      const next = Math.min(match.durationSec, (now - origin) / 1000);
      setTime(next);
      if (next >= match.durationSec) setOrigin(null);
      else id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [origin]);

  const { players, ball } = sampleArtefact(match, time);
  const current = match.events.reduce((last, event, i) => event.timeSec <= time ? i : last, -1);
  const seek = (next: number) => { setOrigin(null); setTime(next); };
  const toggle = () => {
    if (origin !== null) { setOrigin(null); return; }
    const start = time >= match.durationSec ? 0 : time;
    setTime(start);
    setOrigin(performance.now() - start * 1000);
  };

  return <div className="bg-[#081523] px-4 py-10 text-white sm:px-8 sm:py-14">
    <div className="mx-auto max-w-6xl">
      <a href={backHref} className="text-sm font-semibold text-cyan-300 hover:text-white">← {backLabel}</a>
      <p className="mt-7 text-xs font-bold uppercase tracking-widest text-cyan-300">Interactive demo · Synthetic match</p>
      <h1 className="mt-2 text-4xl font-bold text-white sm:text-6xl">MatchVision AI</h1>
      <p className="mt-4 max-w-2xl leading-7 text-slate-200">Replay {match.durationSec} seconds of sample tracking data. Follow player movement, jump to key moments and compare team shape and possession.</p>
      <p className="mt-2 text-sm text-slate-300">No video upload, live analysis or broadcast integration in this demo.</p>
      <a href="#match-stats" className="mt-4 inline-block text-sm font-semibold text-cyan-300 underline hover:text-white">Jump to match stats</a>
      <a href="#virtual-analyst" className="ml-4 mt-4 inline-block text-sm font-semibold text-cyan-300 underline hover:text-white">Open Virtual Video Analyst</a>
      <div className="mt-7 grid items-start gap-4 lg:grid-cols-[2fr_1fr]">
        <section id="tactical-replay" aria-label="Tactical replay" className="min-w-0 scroll-mt-28 rounded-2xl border border-white/20 bg-white/5 p-3 sm:p-5">
          <div className="mb-3 flex flex-wrap gap-4 text-xs font-bold">
            {match.stats.map((team) => <span style={{ color: palette[team.teamId] }} key={team.teamId}>● {team.teamName}</span>)}
            <span>● Ball</span>
          </div>
          <svg role="img" aria-label="Top-down pitch with tracked players and ball" viewBox="-20 -20 1090 720" className="block w-full rounded-xl bg-[#153e34]">
            <g fill="none" stroke="#b4e8d3" strokeWidth="3" opacity=".65">
              <rect width="1050" height="680" />
              <path d="M525 0V680 M0 138H165V542H0 M1050 138H885V542H1050 M0 248H55V432H0 M1050 248H995V432H1050" />
              <circle cx="525" cy="340" r="91.5" />
            </g>
            {players.map((p) => <g key={p.trackId} transform={"translate(" + x(p.x) + " " + y(p.y) + ")"}>
              <circle r="17" fill={palette[p.teamId] ?? "#fff"} stroke="#0a2923" strokeWidth="3" />
              <text textAnchor="middle" dy=".34em" fontSize="18" fontWeight="700" fill="#0a2923">{p.trackId}</text>
            </g>)}
            <circle cx={x(ball.x)} cy={y(ball.y)} r="10" fill="white" stroke="#0a2923" strokeWidth="3" />
          </svg>
          <div className="mt-4 flex items-center gap-3">
            <button type="button" onClick={toggle} className="min-w-20 rounded-lg bg-cyan-300 px-3 py-2 text-sm font-bold text-slate-950 hover:bg-white">{origin !== null ? "Pause" : time >= match.durationSec ? "Replay" : "Play"}</button>
            <input type="range" min={0} max={match.durationSec} step={0.01} value={time} onChange={(e) => seek(Number(e.target.value))} aria-label="Replay position" aria-valuetext={time.toFixed(1) + " seconds"} className="min-w-0 flex-1 accent-cyan-300" />
            <span className="whitespace-nowrap text-xs tabular-nums">{time.toFixed(1)} / {match.durationSec}s</span>
          </div>
        </section>
        <section aria-labelledby="moments" className="min-w-0 rounded-2xl border border-white/20 bg-white/5 p-4">
          <h2 id="moments" className="text-lg font-bold text-white">Key moments</h2>
          <p className="mt-1 text-xs text-slate-300">Select a moment to jump to it.</p>
          <ol className="mt-3 max-h-80 space-y-1 overflow-y-auto pr-1">
            {match.events.map((event, i) => <li key={event.id}>
              <button type="button" aria-current={i === current ? "true" : undefined} onClick={() => seek(event.timeSec)} className={"w-full rounded-lg px-3 py-2 text-left text-sm text-white hover:bg-white/20 " + (i === current ? "bg-white/20" : "bg-white/5")}>
                <span className="mr-2 font-mono text-xs text-cyan-300">{event.timeSec.toFixed(2)}s</span>{labels[event.type] ?? event.type.replaceAll("_", " ")}
              </button>
            </li>)}
          </ol>
        </section>
      </div>
      <MatchStats
        description="Comparison for the 20-second synthetic sample, not the YouTube match."
        leftTeam={match.stats[0]?.teamName ?? "Team A"}
        rightTeam={match.stats[1]?.teamName ?? "Team B"}
        {...summary}
      />
      <VirtualAnalyst teams={teams} events={sample.events} currentTime={time} onSeek={seek} sample />
    </div>
  </div>;
}
