import { memo } from "react";
import { barWidths, type SummaryRow } from "../services/matchSummary";

interface Props {
  title?: string;
  description: string;
  leftTeam: string;
  rightTeam: string;
  rows: SummaryRow[];
  unattributed: boolean;
  reported: boolean;
}

const format = (value: number | null, row: SummaryRow) =>
  value === null ? "—" : value.toFixed(row.decimals ?? 0) + (row.unit ?? "");

export default memo(function MatchStats({
  title = "Match stats summary", description, leftTeam, rightTeam, rows, unattributed, reported,
}: Props) {
  return (
    <section id="match-stats" aria-labelledby="match-stats-heading" className="mt-8 scroll-mt-28 rounded-2xl border border-white/20 bg-[#101d2c] p-4 text-white sm:p-6">
      <h2 id="match-stats-heading" className="text-xl font-bold text-white">{title}</h2>
      <p className="mt-1 text-sm text-slate-300">{description}</p>
      {rows.length ? (
        <table className="mt-5 w-full table-fixed border-collapse text-sm">
          <colgroup><col style={{width:"24%"}} /><col style={{width:"52%"}} /><col style={{width:"24%"}} /></colgroup>
          <thead>
            <tr>
              <th scope="col" className="break-words pb-3 text-left font-semibold text-cyan-300">{leftTeam}</th>
              <th scope="col" className="pb-3 text-center text-xs font-semibold text-slate-300">Statistic</th>
              <th scope="col" className="break-words pb-3 text-right font-semibold text-amber-200">{rightTeam}</th>
            </tr>
          </thead>
          {rows.map((row) => {
            const [left, right] = barWidths(row);
            return (
              <tbody key={row.label} className="border-t border-white/10">
                <tr>
                  <td className="pb-1 pt-3 text-left font-bold tabular-nums text-cyan-300">{format(row.values[0], row)}</td>
                  <th scope="row" className="px-1 pb-1 pt-3 text-center font-medium text-slate-200">{row.label}</th>
                  <td className="pb-1 pt-3 text-right font-bold tabular-nums text-amber-200">{format(row.values[1], row)}</td>
                </tr>
                <tr aria-hidden="true">
                  <td colSpan={3} className="pb-3 pt-1">
                    <div className="grid grid-cols-2 gap-2" aria-hidden="true">
                      <div className="flex h-1.5 justify-end overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-cyan-300" style={{width:left+"%"}} /></div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-amber-200" style={{width:right+"%"}} /></div>
                    </div>
                  </td>
                </tr>
              </tbody>
            );
          })}
        </table>
      ) : <p className="mt-4 text-sm text-slate-300">This export has no comparable team stats.</p>}
      <p className="mt-3 text-xs leading-5 text-slate-300">
        A dash means unavailable, not zero. Event counts describe only the recorded footage. xG calculated from video is an estimate.
        {reported && " This report includes supplied totals where available."}
        {unattributed && " Events without a team are excluded from team totals."}
      </p>
    </section>
  );
});
