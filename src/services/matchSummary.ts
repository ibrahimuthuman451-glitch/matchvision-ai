export interface SummaryRow {
  label: string;
  values: [number | null, number | null];
  unit?: "%" | " m";
  decimals?: number;
}

interface StatsPayload {
  team_metrics?: Array<Record<string, unknown>>;
  events?: Array<Record<string, unknown>>;
}
const nonNegative = (v: unknown): number | null =>
  typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null;
const pair = (get: (id: number) => number | null): SummaryRow["values"] => [get(0), get(1)];

/** Summarize only metrics supported by the supplied export. Never assign an unknown team. */
export function summarizeMatch(payload: StatsPayload) {
  const metrics = Array.isArray(payload.team_metrics) ? payload.team_metrics : [];
  const events = (Array.isArray(payload.events) ? payload.events : []).filter(
    (e) => e && (e.team_id === 0 || e.team_id === 1),
  );
  const teamMetric = (key: string, max = Infinity) => pair((id) => {
    const n = nonNegative(metrics.find((m) => m?.team_id === id)?.[key]);
    return n !== null && n <= max ? n : null;
  });
  const possession = teamMetric("possession_pct", 100);
  const rows: SummaryRow[] = [];
  if (possession.some((value) => value !== null && value > 0)) {
    rows.push({ label: "Possession", values: possession, unit: "%", decimals: 1 });
  }
  const addCount = (label: string, accept: (event: Record<string, unknown>) => boolean) => {
    const recorded = events.filter(accept);
    if (recorded.length) rows.push({ label, values: pair((id) => recorded.filter((e) => e.team_id === id).length) });
  };
  const shot = (e: Record<string, unknown>) =>
    e.event_type === "shot" || e.event_type === "shot_on_target" || e.event_type === "shot_off_target";
  const shots = events.filter(shot);
  const xg = pair((id) => {
    const teamShots = shots.filter((e) => e.team_id === id);
    const values = teamShots.map((e) => nonNegative(e.xg));
    return values.length && values.every((n) => n !== null && n <= 1)
      ? values.reduce<number>((sum, v) => sum + (v ?? 0), 0)
      : null;
  });
  if (xg.some((v) => v !== null)) rows.unshift({ label: "Expected goals (xG estimate)", values: xg, decimals: 2 });
  addCount("Recorded shots", shot);
  addCount("Recorded shots on target", (e) => shot(e) && (e.event_type === "shot_on_target" || e.outcome === "on_target" || e.outcome === "saved" || e.outcome === "goal"));
  addCount("Recorded shots off target", (e) => shot(e) && (e.event_type === "shot_off_target" || e.outcome === "off_target" || e.outcome === "missed"));
  addCount("Recorded blocked shots", (e) => shot(e) && e.outcome === "blocked");
  addCount("Recorded completed passes", (e) => e.event_type === "pass_complete" || e.event_type === "pass_completed" ||
    (e.event_type === "pass" && (e.outcome === "success" || e.outcome === "complete")));
  addCount("Recorded final-third entries", (e) => e.event_type === "final_third_entry");
  addCount("Recorded turnovers", (e) => e.event_type === "turnover");
  const additional = [
    ["Recorded corners", "corner"], ["Recorded offsides", "offside"], ["Recorded fouls", "foul"],
    ["Recorded throw-ins", "throw_in"], ["Recorded yellow cards", "yellow_card"],
    ["Recorded crosses", "cross"], ["Recorded saves", "save"], ["Recorded goal kicks", "goal_kick"],
  ] as const;
  for (const [name, type] of additional) addCount(name, (e) => e.event_type === type);
  rows.push({ label: "Team width", values: teamMetric("team_width_m"), unit: " m", decimals: 1 });
  rows.push({ label: "Team length", values: teamMetric("team_length_m"), unit: " m", decimals: 1 });
  return {
    rows: rows.filter((row) => row.values.some((v) => v !== null)),
    unattributed: (Array.isArray(payload.events) ? payload.events : []).some(
      (e) => e && e.team_id !== 0 && e.team_id !== 1,
    ),
  };
}

export function barWidths(row: SummaryRow): [number, number] {
  const [a, b] = row.values;
  const total = (a ?? 0) + (b ?? 0);
  if (row.unit === "%") return [a ?? 0, b ?? 0];
  if (a === null || b === null || total === 0) return [0, 0];
  return [100 * a / total, 100 * b / total];
}
