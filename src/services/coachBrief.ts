export type AnalysisMode = "pre" | "post" | "live";
export type TeamSide = 0 | 1;

type RawEvent = Record<string, unknown>;
type Moment = { time: number; team: TeamSide; kind: string; label: string };

function eventLabel(event: RawEvent) {
  switch (event.event_type) {
    case "final_third_entry": return "Final-third entry";
    case "box_entry": return "Penalty-area entry";
    case "pass_completed":
    case "pass_complete": return "Completed pass";
    case "turnover": return "Turnover event";
    case "shot_on_target": return "Shot on target";
    case "shot_off_target": return "Shot off target";
    case "shot": return "Shot";
    default: return undefined;
  }
}

export function recordedMoments(events: RawEvent[] | undefined, until = Infinity): Moment[] {
  const moments: Moment[] = [];
  for (const event of Array.isArray(events) ? events : []) {
    if (!event) continue;
    const time = event.time_sec;
    const team = event.team_id;
    const label = eventLabel(event);
    if (label && typeof time === "number" && Number.isFinite(time) &&
      time >= 0 && time <= until && (team === 0 || team === 1)) {
      moments.push({ time, team, label, kind: String(event.event_type) });
    }
  }
  return moments.sort((a, b) => a.time - b.time);
}

export function makeCoachBrief(events: RawEvent[] | undefined, teams: readonly [string, string], own: TeamSide, mode: AnalysisMode, at?: number) {
  const opponent = own === 0 ? 1 : 0;
  const moments = recordedMoments(events, mode === "live" ? at ?? -1 : Infinity);
  const owned = moments.filter((m) => m.team === own);
  const other = moments.filter((m) => m.team === opponent);
  const entries = (list: Moment[]) => list.filter((m) => m.kind === "final_third_entry");
  const ownEntries = entries(owned);
  const oppEntries = entries(other);
  const focus = mode === "pre" ? oppEntries : ownEntries;
  const cards = mode === "live" ? [
    { title: "Your team so far", copy: owned.length ? teams[own] + " · " + owned[owned.length - 1].label + ". Review the team shape around that moment." : "No team-tagged moment to review yet." },
    { title: "Opponent so far", copy: other.length ? teams[opponent] + " · " + other[other.length - 1].label + ". Check how your team responds." : "No opponent-tagged moment to review yet." },
  ] : [
    { title: mode === "pre" ? "Scout the opponent" : "Review your team",
      copy: focus.length ? "Start with " + (mode === "pre" ? teams[opponent] : teams[own]) + "’s recorded final-third entries. Check how each move starts and whether it follows a repeatable pattern." : "This export has no tagged final-third entries for the selected side. Review a fuller export before drawing a conclusion." },
    { title: "Compare both teams",
      copy: (ownEntries.length || oppEntries.length) ? teams[own] + " recorded " + ownEntries.length + " final-third entries; " + teams[opponent] + " recorded " + oppEntries.length + ". These counts describe this export only." : "No final-third entries were attributed to either team in this export." },
  ];
  const forMode = mode === "pre" ? other : mode === "post" ? owned : moments;
  const prioritized = mode === "live" ? forMode.slice(-5).reverse() : [...entries(forMode), ...forMode.filter((m) => m.kind !== "final_third_entry")].slice(0, 5);
  return { cards, moments: prioritized };
}
