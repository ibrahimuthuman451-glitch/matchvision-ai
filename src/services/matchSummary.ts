export interface SummaryRow {
  label: string;
  values: [number | null, number | null];
  unit?: "%" | " m";
  decimals?: number;
}

export const BOX_SCORE_FIELDS = [
  { key: "xg", label: "Expected goals (xG)", decimals: 2, max: 1000 },
  { key: "shots_on_target", label: "Shots on target", decimals: 0, max: 10000 },
  { key: "shots_off_target", label: "Shots off target", decimals: 0, max: 10000 },
  { key: "blocked_shots", label: "Blocked shots", decimals: 0, max: 10000 },
  { key: "possession_pct", label: "Possession", decimals: 1, max: 100 },
  { key: "corners", label: "Corner kicks", decimals: 0, max: 10000 },
  { key: "offsides", label: "Offsides", decimals: 0, max: 10000 },
  { key: "fouls", label: "Fouls", decimals: 0, max: 10000 },
  { key: "throw_ins", label: "Throw-ins", decimals: 0, max: 10000 },
  { key: "yellow_cards", label: "Yellow cards", decimals: 0, max: 10000 },
  { key: "crosses", label: "Crosses", decimals: 0, max: 10000 },
  { key: "goalkeeper_saves", label: "Goalkeeper saves", decimals: 0, max: 10000 },
  { key: "goal_kicks", label: "Goal kicks", decimals: 0, max: 10000 },
] as const;
export type BoxScoreField = typeof BOX_SCORE_FIELDS[number];
export type BoxScoreKey = BoxScoreField["key"];
export type BoxScoreInput = Record<0 | 1, Partial<Record<BoxScoreKey, string>>>;
type Entry = Record<string, unknown>;
interface StatsPayload {
  team_metrics?: Entry[];
  events?: Entry[];
  box_score?: unknown;
}

const sides = [0, 1] as const;
const nonNegative = (v: unknown): number | null =>
  typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null;
const pair = (get: (id: 0 | 1) => number | null): SummaryRow["values"] => [get(0), get(1)];

function validValue(value: unknown, field: BoxScoreField) {
  const n = nonNegative(value);
  return n !== null && n <= field.max && (field.decimals || Number.isInteger(n)) ? n : null;
}

function verifiedRow(boxScore: unknown, id: 0 | 1): Entry | undefined {
  if (!Array.isArray(boxScore)) return;
  const rows = boxScore.filter((row) => row && typeof row === "object" && !Array.isArray(row) && row.team_id === id);
  return rows.length === 1 ? rows[0] : undefined;
}

export function boxScoreForUpload(existing: unknown, input: BoxScoreInput): unknown {
  if (!sides.some((id) => Object.values(input[id]).some((v) => v.trim() !== ""))) return existing;
  return sides.map((id) => {
    const row: Entry = { ...verifiedRow(existing, id), team_id: id };
    for (const field of BOX_SCORE_FIELDS) {
      const value = input[id][field.key]?.trim();
      if (!value) continue;
      const parsed = validValue(Number(value), field);
      if (parsed === null) throw Error(field.label + ": enter a valid non-negative number within range.");
      row[field.key] = parsed;
    }
    return row;
  });
}

export function summarizeMatch(payload: StatsPayload) {
  const metrics = Array.isArray(payload.team_metrics) ? payload.team_metrics : [];
  const allEvents = Array.isArray(payload.events) ? payload.events : [];
  const events = allEvents.filter((e) => e && (e.team_id === 0 || e.team_id === 1));
  const count = (accept: (event: Entry) => boolean) => {
    const recorded = events.filter(accept);
    return recorded.length ? pair((id) => recorded.filter((e) => e.team_id === id).length) : pair(() => null);
  };
  const metric = (key: string, max = Infinity) => pair((id) => {
    const n = nonNegative(metrics.find((m) => m?.team_id === id)?.[key]);
    return n !== null && n <= max ? n : null;
  });
  const possession = metric("possession_pct", 100);
  const shot = (e: Entry) => ["shot", "shot_on_target", "shot_off_target", "blocked_shot"].includes(String(e.event_type));
  const shots = events.filter(shot);
  const xg = pair((id) => {
    const ownShots = shots.filter((e) => e.team_id === id);
    const values = ownShots.map((e) => nonNegative(e.xg));
    return values.length && values.every((n) => n !== null && n <= 1)
      ? values.reduce<number>((sum, v) => sum + (v ?? 0), 0)
      : null;
  });
  const eventCount = (...names: string[]) => count((e) => names.includes(String(e.event_type)));
  const fallback: Record<BoxScoreKey, SummaryRow["values"]> = {
    xg,
    possession_pct: possession.some((v) => v !== null && v > 0) ? possession : [null, null],
    shots_on_target: count((e) => shot(e) && (e.event_type === "shot_on_target" || e.outcome === "on_target" || e.outcome === "saved" || e.outcome === "goal")),
    shots_off_target: count((e) => shot(e) && (e.event_type === "shot_off_target" || e.outcome === "off_target" || e.outcome === "missed")),
    blocked_shots: count((e) => shot(e) && (e.event_type === "blocked_shot" || e.outcome === "blocked")),
    corners: eventCount("corner", "corner_kick"),
    offsides: eventCount("offside"),
    fouls: eventCount("foul"),
    throw_ins: eventCount("throw_in"),
    yellow_cards: eventCount("yellow_card"),
    crosses: eventCount("cross"),
    goalkeeper_saves: eventCount("save", "goalkeeper_save"),
    goal_kicks: eventCount("goal_kick"),
  };
  const score = [verifiedRow(payload.box_score, 0), verifiedRow(payload.box_score, 1)];
  const reported = (id: 0 | 1, field: BoxScoreField) => validValue(score[id]?.[field.key], field);
  const rows: SummaryRow[] = BOX_SCORE_FIELDS.map((field) => ({
    label: field.label,
    values: pair((id) => reported(id, field) ?? fallback[field.key][id]),
    unit: field.key === "possession_pct" ? "%" : undefined,
    decimals: field.decimals,
  }));
  rows.push(...([
    { label: "Recorded completed passes", values: count((e) => e.event_type === "pass_complete" || e.event_type === "pass_completed" ||
      (e.event_type === "pass" && (e.outcome === "success" || e.outcome === "complete"))) },
    { label: "Recorded final-third entries", values: eventCount("final_third_entry") },
    { label: "Recorded turnovers", values: eventCount("turnover") },
    { label: "Team width", values: metric("team_width_m"), unit: " m", decimals: 1 },
    { label: "Team length", values: metric("team_length_m"), unit: " m", decimals: 1 },
  ] satisfies SummaryRow[]).filter((row) => row.values.some((v) => v !== null)));
  return {
    rows,
    reported: BOX_SCORE_FIELDS.some((field) => sides.some((id) => reported(id, field) !== null)),
    unattributed: allEvents.some((e) => e && e.team_id !== 0 && e.team_id !== 1),
  };
}

export function barWidths(row: SummaryRow): [number, number] {
  const [a, b] = row.values;
  if (row.unit === "%") return [a ?? 0, b ?? 0];
  if (a === null || b === null || a + b === 0) return [0, 0];
  return [100 * a / (a + b), 100 * b / (a + b)];
}
