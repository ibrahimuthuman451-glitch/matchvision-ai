import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { barWidths, summarizeMatch } from "../src/services/matchSummary.ts";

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
  assert.equal(byLabel["Recorded shots"], undefined);
  assert.equal(byLabel["Expected goals (xG estimate)"], undefined);
});

test("missing values remain absent and tagged events are compared by team", () => {
  assert.deepEqual(summarizeMatch({}).rows, []);
  const s = summarizeMatch({
    team_metrics: [{team_id: 0, possession_pct: 0},{team_id: 1, possession_pct: 0}],
    events: [
      {event_type:"shot",outcome:"on_target",team_id:0,xg:0.2},
      {event_type:"shot",outcome:"blocked",team_id:1},
      {event_type:"corner",team_id:null},
    ]
  });
  const byLabel=Object.fromEntries(s.rows.map((r)=>[r.label,r]));
  assert.equal(byLabel.Possession, undefined);
  assert.equal(byLabel["Recorded corners"], undefined);
  assert.deepEqual(byLabel["Expected goals (xG estimate)"].values, [0.2, null]);
  assert.deepEqual(barWidths(byLabel["Expected goals (xG estimate)"]), [0,0]);
  assert.deepEqual(byLabel["Recorded shots on target"].values,[1,0]);
  assert.deepEqual(byLabel["Recorded blocked shots"].values,[0,1]);
});
