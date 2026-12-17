"use client";

import { useEffect, useRef, useState } from "react";
import { listCadSchedules, saveCadScheduleSelection } from "@/lib/api";
import type { BoqItemRead, CadSchedule, CadScheduleCell, DrawingStatusRead } from "@/lib/types";

type Pick = { table_id: string; row_id: string; column: number; cell: CadScheduleCell; sheet: string };

const action = "rounded border border-slate-300 px-2 py-1 text-xs disabled:opacity-50";

export function CadSchedulesPanel({ drawing, selected, onSaved, trackSave }: {
  drawing: DrawingStatusRead;
  selected: BoqItemRead | null;
  onSaved: (item: BoqItemRead) => void;
  trackSave: (operation: () => Promise<void>) => Promise<void>;
}) {
  const [tables, setTables] = useState<CadSchedule[]>([]);
  const [pick, setPick] = useState<Pick | null>(null);
  const [engineer, setEngineer] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const ready = drawing.status === "CALCULATED" && !!selected && !busy;
  const request = useRef<{ key: string; promise: Promise<CadSchedule[]> }>();

  useEffect(() => {
    let active = true;
    const key = `${drawing.id}:${drawing.status}`;
    if (request.current?.key !== key) request.current = { key, promise: listCadSchedules(drawing.id) };
    request.current.promise.then((next) => { if (active) setTables(next); })
      .catch((error: unknown) => { if (active) setMessage(String(error)); });
    return () => { active = false; };
  }, [drawing.id, drawing.status]);

  useEffect(() => { setPick(null); }, [drawing.id, drawing.status, selected?.id]);

  async function save(useSchedule: boolean, unlink = false) {
    if (!selected || (!pick && !unlink)) return;
    setBusy(true);
    setMessage("");
    try {
      await trackSave(async () => {
        const source = pick && !unlink ? { table_id: pick.table_id, row_id: pick.row_id, column: pick.column } : {};
        onSaved(await saveCadScheduleSelection(selected.id, { ...source, use_schedule: useSchedule, confirmed_by: engineer.trim() }));
        setMessage(unlink ? "Đã bỏ liên kết." : "Đã lưu lựa chọn.");
      });
    } catch (error) {
      setMessage(String(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="rounded-lg border border-slate-200 bg-white p-3 text-slate-900">
      <summary className="cursor-pointer text-sm font-semibold">Bảng thống kê trong bản vẽ ({tables.length})</summary>
      <div className="mt-2 space-y-2 text-xs">
        {tables.length === 0 && <p>Chưa có bảng thống kê được nhận diện.</p>}
        {tables.length > 0 && <p>{selected ? `Dòng BOQ đã chọn: ${selected.description}` : "Chọn dòng BOQ để liên kết một ô số liệu."}</p>}
        {tables.map((table) => (
          <details key={table.id} className="rounded border border-slate-200 p-2">
            <summary className="cursor-pointer font-medium">{table.sheet} · {table.title || "Bảng số liệu"} · {table.confidence === "high" ? `${table.rows.length} dòng` : "Cần kiểm tra ô gốc"}</summary>
            {table.confidence === "low" ? (
              <ul className="mt-2 max-h-48 overflow-auto">
                {table.raw_cells.map((cell, index) => <li key={`${cell.source_key}:${index}`}>{cell.text} <span className="text-slate-500">({cell.handle})</span></li>)}
              </ul>
            ) : (
              <div className="mt-2 max-h-64 overflow-auto">
                <table className="w-full text-left">
                  <thead className="sticky top-0 bg-slate-100"><tr>{table.header.map((cell) => <th key={cell.source_key} className="p-1">{cell.text}</th>)}</tr></thead>
                  <tbody>{table.rows.map((row) => (
                    <tr key={row.id} className="border-t border-slate-100">
                      {row.cells.map((cell, column) => (
                        <td key={column} className="p-1" title={cell?.handle ?? undefined}>
                          {cell?.value != null && ready ? <button type="button" className="font-medium text-blue-700 underline"
                            aria-pressed={pick?.table_id === table.id && pick.row_id === row.id && pick.column === column}
                            onClick={() => setPick({ table_id: table.id, row_id: row.id, column, cell, sheet: table.sheet })}>{cell.text}</button> : cell?.text}
                        </td>
                      ))}
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}
          </details>
        ))}
        {selected && (pick || selected.schedule_comparison) && (
          <div className="space-y-1 border-t border-slate-200 pt-2">
            {pick && <p>Ô đã chọn · {pick.sheet} · {pick.cell.text} {pick.cell.unit || "(chưa rõ đơn vị)"} · {pick.cell.handle}</p>}
            <div className="flex flex-wrap gap-2">
              <input className="rounded border border-slate-300 px-2 py-1" aria-label="Kỹ sư xác nhận bảng thống kê"
                placeholder="Kỹ sư xác nhận" maxLength={128} value={engineer} onChange={(event) => setEngineer(event.target.value)} />
              <button type="button" className={action} disabled={!ready || !pick || !engineer.trim()} onClick={() => void save(false)}>Liên kết tham chiếu</button>
              <button type="button" className={action} disabled={!ready || !pick?.cell.unit || !engineer.trim()} onClick={() => void save(true)}>Dùng khối lượng bảng</button>
              {selected.schedule_comparison && <button type="button" className={action} disabled={!ready || !engineer.trim()}
                onClick={() => void save(false, true)}>Bỏ liên kết</button>}
            </div>
          </div>
        )}
        {message && <p role="status">{message}</p>}
      </div>
    </details>
  );
}
