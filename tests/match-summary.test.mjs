import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { barWidths, boxScoreForUpload, summarizeMatch, BOX_SCORE_FIELDS } from "../src/services/matchSummary.ts";

const sample = JSON.parse(readFileSync(new URL("../samples/demo_match.json", import.meta.url), "utf8"));

test("uses genuine sample numbers and does not assign events of unknown team", () => {
  const s = summarizeMatch(sample);
  const byLabel = Object.fromEntries(s.rows.map((r) => [r.label, r]));
  assert.deepEqual(byLabel.Possession.values, [41.9, 58.1]);
  assert.deepEqual(barWidths(byLabel.Possession), [41.9, 58.1]);
  assert.deepEqual(byLabel["Recorded completed passes"].values, [2, 0]);
  assert.deepEqual(byLabel["Recorded final-third entries"].values, [4, 6]);
  assert.deepEqual(byLabel["Recorded turnovers"].values, [0, 3]);
  assert.equal(s.unattributed, true);
  assert.deepEqual(byLabel["Shots on target"].values, [null, null]);
  assert.deepEqual(byLabel["Expected goals (xG)"].values, [null, null]);
});

test("missing values remain absent and tagged events are compared by team", () => {
  const empty = summarizeMatch({}).rows;
  assert.equal(empty.length, 13);
  assert.ok(empty.every((row) => row.values.every((n) => n === null)));
  const s = summarizeMatch({
    team_metrics: [{team_id: 0, possession_pct: 0},{team_id: 1, possession_pct: 0}],
    events: [
      {event_type:"shot",outcome:"on_target",team_id:0,xg:0.2},
      {event_type:"shot",outcome:"blocked",team_id:1},
      {event_type:"corner",team_id:null},
    ]
  });
  const byLabel=Object.fromEntries(s.rows.map((r)=>[r.label,r]));
  assert.deepEqual(byLabel.Possession.values, [null, null]);
  assert.deepEqual(byLabel["Corner kicks"].values, [null, null]);
  assert.deepEqual(byLabel["Expected goals (xG)"].values, [0.2, null]);
  assert.deepEqual(barWidths(byLabel["Expected goals (xG)"]), [0,0]);
  assert.deepEqual(byLabel["Shots on target"].values,[1,0]);
  assert.deepEqual(byLabel["Blocked shots"].values,[0,1]);
});

test("all 13 optional box score fields populate and preserve explicit zeros", () => {
  const input = { 0: Object.fromEntries(BOX_SCORE_FIELDS.map(f => [f.key, "0"])), 1: { fouls: "4", xg: "1.18", possession_pct: "60" } };
  const box_score = boxScoreForUpload(undefined, input);
  const s = summarizeMatch({box_score});
  assert.equal(s.rows.length, 13);
  assert.ok(s.rows.every(row => row.values[0] === 0));
  assert.deepEqual(s.rows.find(row => row.label === "Fouls").values, [0, 4]);
  assert.deepEqual(s.rows.find(row => row.label === "Expected goals (xG)").values, [0, 1.18]);
  assert.equal(s.reported, true);
  assert.throws(() => boxScoreForUpload(undefined, { 0: { yellow_cards: "1.5" }, 1: {} }));
});
