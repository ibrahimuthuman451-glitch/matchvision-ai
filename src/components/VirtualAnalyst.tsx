"use client";

import { useState } from "react";
import { makeCoachBrief, type AnalysisMode, type TeamSide } from "../services/coachBrief";

interface Props {
  teams: readonly [string, string];
  events?: Array<Record<string, unknown>>;
  currentTime?: number;
  onSeek?: (seconds: number) => void;
  sample?: boolean;
}

const modes: Array<{ id: AnalysisMode; label: string }> = [
  { id: "pre", label: "Pre-match scouting" },
  { id: "post", label: "Post-match review" },
  { id: "live", label: "Live rehearsal" },
];
const clock = (t: number) => Math.floor(t / 60) + ":" + (t % 60).toFixed(1).padStart(4, "0");
const pills = (active: boolean) =>
  "rounded-lg border px-3 py-2 text-sm font-semibold focus-visible:outline focus-visible:outline-2 focus-visible:outline-cyan-300 " +
  (active ? "border-cyan-300 bg-cyan-300 text-slate-950" : "border-white/20 bg-white/5 text-white hover:bg-white/10");

export default function VirtualAnalyst({ teams, events, currentTime, onSeek, sample = false }: Props) {
  const [mode, setMode] = useState<AnalysisMode>("pre");
  const [own, setOwn] = useState<TeamSide>(0);
  const brief = makeCoachBrief(events, teams, own, mode, currentTime);
  return (
    <section id="virtual-analyst" aria-labelledby="analyst-heading" className="mt-8 scroll-mt-28 rounded-2xl border border-cyan-300/25 bg-[#101d2c] p-4 text-white sm:p-6">
      <p className="text-xs font-semibold uppercase tracking-widest text-cyan-300">Coaching workspace</p>
      <h2 id="analyst-heading" className="mt-1 text-xl font-bold text-white">Virtual Video Analyst</h2>
      <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">
        {sample ? "Try scouting and review with a synthetic match. This is not analysis of the YouTube highlights." : "Build a coaching brief from the analyzed match export. Use a recent opponent match for scouting or your team’s latest match for review."}
      </p>
      <div className="mt-4 flex flex-wrap gap-2" role="group" aria-label="Analysis mode">
        {modes.filter((m) => m.id !== "live" || currentTime !== undefined).map((m) => (
          <button key={m.id} type="button" className={pills(mode === m.id)} aria-pressed={mode === m.id} onClick={() => setMode(m.id)}>{m.label}</button>
        ))}
      </div>
      <fieldset className="mt-4">
        <legend className="mb-2 text-sm font-semibold text-slate-200">Select your team</legend>
        <div className="flex flex-wrap gap-2">
          {([0, 1] as const).map((i) => <button key={i} className={pills(own === i)} type="button" aria-pressed={own === i} onClick={() => setOwn(i)}>{teams[i]}</button>)}
        </div>
      </fieldset>
      <p className="mt-3 text-sm text-slate-200">Your team: <strong>{teams[own]}</strong> · Opponent: <strong>{teams[own === 0 ? 1 : 0]}</strong></p>
      {mode === "live" && (
        <p className="mt-3 rounded-lg border border-amber-200/25 bg-amber-200/10 px-3 py-2 text-sm text-amber-100">
          Replay rehearsal at {clock(currentTime ?? 0)}. Play or scrub the recorded sample to reveal moments. No live video feed is connected.
        </p>
      )}
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        {brief.cards.map((card) => <article key={card.title} className="rounded-xl border border-white/15 bg-white/5 p-4">
          <h3 className="font-semibold text-white">{card.title}</h3>
          <p className="mt-1 text-sm leading-6 text-slate-300">{card.copy}</p>
        </article>)}
      </div>
      <h3 className="mt-5 font-semibold text-white">{mode === "live" ? "Moments so far" : "Moments to review"}</h3>
      {brief.moments.length === 0 ? <p className="mt-2 text-sm text-slate-300">No team-tagged moments are available for this view yet.</p> :
        <ul className="mt-2 space-y-1">
          {brief.moments.map((m, i) => <li key={m.time + "-" + m.team + "-" + m.kind + "-" + i} className="rounded-lg bg-white/5 px-3 py-2 text-sm">
            {onSeek ? <a href="#tactical-replay" className="text-cyan-300 underline hover:text-white" onClick={() => onSeek(m.time)}>{clock(m.time)} · {teams[m.team]} · {m.label}</a>
              : <span className="text-slate-200">{clock(m.time)} · {teams[m.team]} · {m.label}</span>}
          </li>)}
        </ul>
      }
      <p className="mt-4 text-xs leading-5 text-slate-300">Review suggestions use recorded, team-tagged events. Confirm patterns in the footage before making coaching decisions.</p>
    </section>
  );
}
