"use client";

import { useState } from "react";
import type { CadUnit, CadWarning, DrawingStatusRead } from "@/lib/types";

const UNITS: Record<CadUnit, string> = { 1: "inch", 2: "ft", 4: "mm", 5: "cm", 6: "m" };
const SEVERITY = {
  error: { icon: "⛔", label: "Lỗi", className: "text-red-800" },
  warning: { icon: "⚠", label: "Cảnh báo", className: "text-amber-800" },
  info: { icon: "ⓘ", label: "Thông tin", className: "text-sky-800" },
};

export function CadWarningsPanel({ warnings, onFocus }: {
  warnings: CadWarning[];
  onFocus?: (warning: CadWarning) => void;
}) {
  const grouped = new Map<string, CadWarning[]>();
  for (const warning of warnings) {
    const entries = grouped.get(warning.code) ?? [];
    entries.push(warning);
    grouped.set(warning.code, entries);
  }
  if (!grouped.size) return null;

  return (
    <section className="rounded-lg border border-amber-200 bg-amber-50/60 p-3 text-xs text-slate-800">
      <h3 className="font-semibold">Cảnh báo bản vẽ</h3>
      <div className="mt-2 max-h-64 space-y-2 overflow-auto">
        {Array.from(grouped).map(([code, entries]) => (
          <details key={code} open={entries[0].severity === "error" || entries.length <= 3}>
            <summary className={`cursor-pointer font-semibold ${SEVERITY[entries[0].severity].className}`}>
              <span aria-hidden="true">{SEVERITY[entries[0].severity].icon}</span>{" "}
              {SEVERITY[entries[0].severity].label} · {code} ({entries.length})
            </summary>
            <ul className="mt-1 space-y-1.5 border-l border-amber-200 pl-3">
              {entries.map((warning, index) => (
                <li key={`${warning.layer ?? ""}:${warning.block ?? ""}:${index}`}>
                  {onFocus && (warning.layer || warning.block) ? (
                    <button type="button" onClick={() => onFocus(warning)} className="text-left font-medium underline">
                      {warning.message}
                    </button>
                  ) : <p>{warning.message}</p>}
                  <p className="text-slate-600">{warning.suggestion}</p>
                </li>
              ))}
            </ul>
          </details>
        ))}
      </div>
    </section>
  );
}

export function DrawingCadReview({ drawing, confirming, onConfirm, onFocus }: {
  drawing: DrawingStatusRead;
  confirming: boolean;
  onConfirm: (unit: CadUnit) => void;
  onFocus: (warning: CadWarning) => void;
}) {
  const [unit, setUnit] = useState<CadUnit | "">(drawing.units_confirmed ?? "");
  const declared = drawing.insunits ? UNITS[drawing.insunits as CadUnit] : undefined;

  return (
    <div className="space-y-2">
      <CadWarningsPanel warnings={drawing.warnings ?? []} onFocus={onFocus} />
      {drawing.status === "CALCULATED" && (
        <form className="flex flex-wrap items-end gap-2 rounded-lg border border-slate-200 bg-white p-3 text-xs"
          onSubmit={(event) => { event.preventDefault(); if (unit !== "") onConfirm(unit); }}>
          <label className="grid gap-1 font-medium text-slate-700">
            Đơn vị bản vẽ {declared ? `(DXF khai báo ${declared})` : "(DXF chưa rõ đơn vị)"}
            <select value={unit} onChange={(event) => setUnit(event.target.value ? Number(event.target.value) as CadUnit : "")}
              disabled={confirming} className="rounded-md border border-slate-300 px-2 py-1.5">
              <option value="">Chọn đơn vị đã đo kiểm</option>
              {Object.entries(UNITS).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
            </select>
          </label>
          <button type="submit" disabled={confirming || unit === "" || unit === drawing.units_confirmed}
            className="rounded-md bg-slate-800 px-2.5 py-1.5 font-semibold text-white disabled:opacity-50">
            {confirming ? "Đang tính lại…" : "Xác nhận đơn vị"}
          </button>
        </form>
      )}
    </div>
  );
}
