import assert from "node:assert/strict";
import test from "node:test";
import { makeCoachBrief, recordedMoments } from "../src/services/coachBrief.ts";
const teams=["Team A","Team B"];
const events=[
 {event_type:"final_third_entry",time_sec:4,team_id:1},
 {event_type:"final_third_entry",time_sec:2,team_id:0},
 {event_type:"pass_complete",time_sec:3,team_id:0},
 {event_type:"turnover",time_sec:1,team_id:null},
];
test("scouting uses opposing events and debrief uses my team",()=>{
 assert.deepEqual(makeCoachBrief(events,teams,0,"pre").moments.map(x=>x.time),[4]);
 assert.deepEqual(makeCoachBrief(events,teams,1,"pre").moments.map(x=>x.time),[2,3]);
 assert.deepEqual(makeCoachBrief(events,teams,0,"post").moments.map(x=>x.time),[2,3]);
});
test("rehearsal excludes future and unattributed events",()=>{
 assert.deepEqual(makeCoachBrief(events,teams,0,"live",3).moments.map(x=>x.time),[3,2]);
 assert.deepEqual(makeCoachBrief(events,teams,1,"live",0).moments,[]);
 assert.deepEqual(recordedMoments(events).map(x=>x.time),[2,3,4]);
});
