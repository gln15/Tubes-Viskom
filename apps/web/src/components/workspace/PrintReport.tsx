import { describeLocation, type Finding, formatPct, isFindingShown, type Rule } from "@/lib/analysis";
import { DISCLAIMER_TEXT } from "@/lib/constants";

/** Printed only (hidden on screen): the browser's print dialog saves it as PDF; nothing leaves the browser. */
export function PrintReport({
  imageUrl,
  findings,
  rule,
  title,
  analysisText,
  modelInfo,
}: {
  imageUrl: string;
  findings: Finding[];
  rule: Rule;
  title: string;
  analysisText: string;
  modelInfo: string;
}) {
  return (
    <article className="hidden text-[11pt] leading-snug text-black print:block">
      <header className="mb-3 flex items-baseline justify-between border-b border-black pb-2">
        <h1 className="text-lg font-bold">Laporan Analisis ThoraxGround</h1>
        <p className="text-sm">{new Date().toLocaleString("id-ID")}</p>
      </header>
      <p className="mb-2 text-sm">{title}</p>
      {/* eslint-disable-next-line @next/next/no-img-element -- in-memory data URL of the overlay canvas */}
      <img src={imageUrl} alt="Citra dengan hasil lokalisasi" className="mx-auto mb-3 max-h-[120mm] w-auto" />
      <table className="mb-3 w-full border-collapse text-sm">
        <thead>
          <tr className="border-b border-black text-left">
            <th className="py-1">No.</th>
            <th>Temuan</th>
            <th>Lokasi</th>
            <th className="text-right">Keyakinan</th>
            <th className="text-right">Status</th>
          </tr>
        </thead>
        <tbody>
          {findings.map((f, i) => {
            const shown = isFindingShown(f, rule);
            return (
              <tr key={`${f.label}-${i}`} className="border-b border-gray-300">
                <td className="py-0.5">{i + 1}</td>
                <td>{f.label}</td>
                <td>{shown ? describeLocation(f) : "–"}</td>
                <td className="text-right tabular-nums">{formatPct(f.confidence_score)}</td>
                <td className="text-right">{shown ? "Curiga" : "Di bawah ambang"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <h2 className="mb-1 font-bold">Analisis</h2>
      <p className="mb-3 text-sm whitespace-pre-wrap">{analysisText}</p>
      <p className="text-xs">{modelInfo}</p>
      <p className="mt-2 border-t border-black pt-2 text-xs">{DISCLAIMER_TEXT}</p>
    </article>
  );
}
