"use client";

import { useCallback, useEffect, useState } from "react";
import { requestJson } from "@/lib/api";

interface Suggestion {
  cad_id: string;
  line_id: string;
  score: number;
  reasons: string[];
  learned: { project: string; confirmations: number; confidence: number } | null;
}

interface Source {
  id: string;
  filename: string;
  layer: string;
  block: string | null;
  description: string;
  unit: string;
  unit_key: string;
  measured_quantity: string;
  review_required: boolean;
  line_ids: string[];
  sheets: { sheet_id: string | null; label: string }[];
  schedule: { sheet: string; handle: string | null } | null;
  allocatable_sheets: Record<string, number>;
}

interface Line {
  id: string;
  description: string;
  sheet: string;
  row_number: number;
  unit: string;
  unit_key: string;
  quantity: string | null;
  resolved_quantity: string | null;
  manual_quantity: boolean;
  review_required: boolean;
  cad_ids: string[];
}

interface LinkData {
  revision: string;
  families: Source[];
  lines: Line[];
  by_family: Record<string, Suggestion[]>;
  by_line: Record<string, Suggestion[]>;
  unlinked_families: number;
  unlinked_lines: number;
  unlinked_vnd: string;
  unpriced_unlinked_lines: number;
}

interface Change {
  line_id: string;
  parts: { cad_id: string; split_quantity?: string; sheet_ids?: string[] }[];
  note?: string;
  replace_manual?: boolean;
}

const number = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 4 });
const qty = (value: string | null) => value === null ? "—" : number.format(Number(value));
const input = "rounded-lg border border-slate-300 bg-white px-2 py-1 text-sm";
const button = "rounded-lg border border-slate-300 bg-white px-2 py-1 font-medium hover:bg-slate-50 disabled:opacity-50";
const primary = "rounded-lg bg-blue-700 px-3 py-1.5 font-semibold text-white hover:bg-blue-800 disabled:opacity-50";

export function WorkListLinkPanel({ projectId, revision, cadRevision, onSaved }: {
  projectId: string;
  revision: number;
  cadRevision: unknown;
  onSaved: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<LinkData>();
  const [sourceIds, setSourceIds] = useState<string[]>([]);
  const [lineId, setLineId] = useState("");
  const [sourceQuery, setSourceQuery] = useState("");
  const [lineQuery, setLineQuery] = useState("");
  const [engineer, setEngineer] = useState("");
  const [manual, setManual] = useState(false);
  const [split, setSplit] = useState(false);
  const [allocations, setAllocations] = useState<{ line_id: string; quantity: string; replace_manual?: boolean; sheet_ids?: string[] }[]>([]);
  const [note, setNote] = useState("");
  const [threshold, setThreshold] = useState("70");
  const [bulk, setBulk] = useState<{ revision: string; threshold: number; pairs: Suggestion[] }>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const url = `/projects/${projectId}/work-list/links`;

  const load = useCallback(async (signal?: AbortSignal) => {
    setData(await requestJson<LinkData>(url, { signal }));
  }, [url]);

  useEffect(() => {
    if (!open) return;
    const abort = new AbortController();
    void load(abort.signal).catch((error) => { if (!abort.signal.aborted) setMessage(String(error)); });
    return () => abort.abort();
  }, [open, load, revision, cadRevision]);

  const byFamily = new Map(data?.families.map((family) => [family.id, family]));
  const byLine = new Map(data?.lines.map((line) => [line.id, line]));
  const chosenLine = byLine.get(lineId);
  const firstSource = byFamily.get(sourceIds[0]);
  const compatible = sourceIds.length > 0 && !!chosenLine && sourceIds.every((id) => byFamily.get(id)?.unit_key === chosenLine.unit_key);

  function selectPair(pair: Suggestion) {
    setSourceIds([pair.cad_id]);
    setLineId(pair.line_id);
    setManual(false);
    setSplit(false);
  }

  async function mutate(path: string, payload: object, confirmed = false) {
    setBusy(true);
    setMessage("");
    try {
      await requestJson(`${url}/${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      if (confirmed) {
        setBulk(undefined);
        setManual(false);
        await onSaved();
      }
      await load();
      setMessage(confirmed ? "Đã xác nhận và cập nhật khối lượng." : "Đã loại gợi ý này.");
    } catch (error) {
      setMessage(String(error));
    } finally {
      setBusy(false);
    }
  }

  function confirm(changes: Change[], reviewedRevision = data?.revision, minimum?: number) {
    void mutate("confirm", { confirmed_by: engineer.trim(), revision: reviewedRevision, threshold: minimum, lines: changes }, true);
  }

  function previewBulk() {
    if (!data) return;
    const minimum = Number(threshold);
    const offered = Object.values(data.by_line).flat().sort((a, b) => b.score - a.score || a.line_id.localeCompare(b.line_id) || a.cad_id.localeCompare(b.cad_id));
    const lines = new Set<string>();
    const sources = new Set<string>();
    const pairs = offered.filter((pair) => {
      const line = byLine.get(pair.line_id);
      if (pair.score <= minimum || !line || line.manual_quantity || line.cad_ids.length || byFamily.get(pair.cad_id)?.line_ids.length ||
          lines.has(pair.line_id) || sources.has(pair.cad_id)) return false;
      lines.add(pair.line_id);
      sources.add(pair.cad_id);
      return true;
    }).slice(0, 100);
    setBulk({ revision: data.revision, threshold: minimum, pairs });
  }

  const fold = (value: string) => value.normalize("NFD").toLowerCase().replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");
  const matches = (text: string, query: string) => fold(text).includes(fold(query.trim()));
  const lineLabel = (line: Line) => `${line.sheet} · ${line.row_number} · ${line.description}`;

  const showSuggestions = (pairs: Suggestion[], direction: "cad" | "line") => (
    <ul className="mt-2 space-y-2">
      {pairs.map((pair) => <li key={`${pair.cad_id}:${pair.line_id}`} className="rounded border border-blue-100 bg-blue-50 p-2">
        <p><strong>Gợi ý {pair.score}/100</strong> · {direction === "line" ? byFamily.get(pair.cad_id)?.description : byLine.get(pair.line_id)?.description}</p>
        <p className="mt-1 text-slate-700">{pair.reasons.join(" · ")}</p>
        {pair.learned && <p className="text-slate-600">{pair.learned.confirmations} dự án xác nhận · độ tin cậy học {Math.round(pair.learned.confidence * 100)}%</p>}
        <div className="mt-1 flex gap-2">
          <button type="button" className={button} onClick={() => selectPair(pair)}>Chọn để xác nhận</button>
          <button type="button" className={button} disabled={busy} onClick={() => void mutate("reject", { cad_id: pair.cad_id, line_id: pair.line_id, revision: data?.revision })}>Loại gợi ý</button>
        </div>
      </li>)}
    </ul>
  );

  return (
    <details className="rounded-xl border border-slate-200 bg-white p-4 text-sm" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold text-slate-900">Ghép bóc tách CAD với danh mục</summary>
      {open && !data && <p className="mt-2">Đang tải gợi ý…</p>}
      {open && data && <div className="mt-3 space-y-3">
        <div className="flex flex-wrap gap-x-5 gap-y-1 rounded-lg bg-slate-50 p-2">
          <span><strong>{data.unlinked_families}</strong> nguồn CAD chưa ghép</span>
          <span><strong>{data.unlinked_lines}</strong> dòng chưa ghép · <strong>{qty(data.unlinked_vnd)} VND</strong></span>
          {data.unpriced_unlinked_lines > 0 && <span>{data.unpriced_unlinked_lines} dòng chưa có giá trị tham chiếu</span>}
        </div>
        <div className="grid gap-3 lg:grid-cols-2">
          <section className="min-w-0 space-y-2 rounded-lg border border-slate-200 p-3">
            <h3 className="font-semibold">Nguồn CAD</h3>
            <input type="search" aria-label="Tìm nguồn CAD" className={`${input} w-full`} value={sourceQuery} onChange={(event) => setSourceQuery(event.target.value)} />
            <div className="max-h-44 space-y-1 overflow-y-auto">
              {data.families.filter((source) => matches(`${source.description} ${source.layer} ${source.block ?? ""} ${source.filename}`, sourceQuery)).map((source) => (
                <label key={source.id} className="flex items-start gap-2 rounded bg-slate-50 p-1.5">
                  <input type="checkbox" checked={sourceIds.includes(source.id)} onChange={(event) => {
                    setSourceIds((ids) => event.target.checked ? [...ids, source.id] : ids.filter((id) => id !== source.id));
                    setSplit(false);
                  }} />
                  <span>{source.block || source.layer} · <strong>{qty(source.measured_quantity)} {source.unit}</strong>{source.line_ids.length ? " · Đã ghép" : ""}
                    <small className="block text-slate-600">{source.filename}{source.sheets.length ? ` · ${source.sheets.map((sheet) => sheet.label).join(", ")}` : ""}{source.schedule ? ` · Bảng thống kê ${source.schedule.sheet}` : ""}{source.review_required ? " · Cần rà soát CAD" : ""}</small>
                  </span>
                </label>
              ))}
            </div>
            {firstSource && showSuggestions(data.by_family[firstSource.id] ?? [], "cad")}
          </section>
          <section className="min-w-0 space-y-2 rounded-lg border border-slate-200 p-3">
            <h3 className="font-semibold">Dòng danh mục</h3>
            <input type="search" aria-label="Tìm dòng danh mục để ghép" className={`${input} w-full`} value={lineQuery} onChange={(event) => setLineQuery(event.target.value)} />
            <div className="max-h-44 space-y-1 overflow-y-auto">
              {data.lines.filter((line) => matches(lineLabel(line), lineQuery)).map((line) => (
                <label key={line.id} className="flex items-start gap-2 rounded bg-slate-50 p-1.5">
                  <input type="radio" name={`${projectId}-work-link-line`} checked={line.id === lineId} onChange={() => { setLineId(line.id); setManual(false); }} />
                  <span>{lineLabel(line)}
                    <small className="block text-slate-600">List {qty(line.quantity)} {line.unit}{line.cad_ids.length ? ` · Đã ghép ${qty(line.resolved_quantity)}` : ""}{line.review_required ? " · Cần rà soát" : ""}</small>
                  </span>
                </label>
              ))}
            </div>
            {chosenLine && showSuggestions(data.by_line[chosenLine.id] ?? [], "line")}
          </section>
        </div>
        <div className="space-y-2 rounded-lg border border-slate-200 p-3">
          <label className="flex flex-wrap items-center gap-2">Người xác nhận
            <input className={input} value={engineer} onChange={(event) => setEngineer(event.target.value)} maxLength={128} />
          </label>
          {chosenLine?.manual_quantity && <label className="flex items-center gap-2 text-amber-900">
            <input type="checkbox" checked={manual} onChange={(event) => setManual(event.target.checked)} /> Xác nhận thay khối lượng đã chốt trên dòng này
          </label>}
          {compatible && !split && <p>{sourceIds.length} nguồn CAD · {qty(String(sourceIds.reduce((sum, id) => sum + Number(byFamily.get(id)?.measured_quantity), 0)))} {chosenLine.unit} → {lineLabel(chosenLine)}</p>}
          <div className="flex flex-wrap gap-2">
            {!split && <button type="button" className={primary} disabled={busy || !engineer.trim() || !compatible || !!chosenLine?.manual_quantity && !manual}
              onClick={() => confirm([{ line_id: lineId, parts: sourceIds.map((cad_id) => ({ cad_id })), replace_manual: manual }])}>Xác nhận ghép và lấy khối lượng CAD</button>}
            {sourceIds.length === 1 && <button type="button" className={button} onClick={() => {
              setSplit(!split);
              if (!split) setAllocations([{ line_id: lineId, quantity: "" }, { line_id: "", quantity: "" }]);
            }}>{split ? "Đóng phân bổ" : "Phân bổ nguồn CAD cho nhiều dòng"}</button>}
          </div>
          {split && firstSource && <div className="space-y-2">
            <p>Phân bổ tối đa {qty(firstSource.measured_quantity)} {firstSource.unit} từ {firstSource.block || firstSource.layer}.</p>
            {allocations.map((allocation, index) => <div key={index} className="flex flex-wrap gap-2">
              <select className={`${input} min-w-0 max-w-full`} aria-label={`Dòng nhận phân bổ ${index + 1}`} value={allocation.line_id}
                onChange={(event) => setAllocations((current) => current.map((entry, i) => i === index ? { ...entry, line_id: event.target.value, replace_manual: false } : entry))}>
                <option value="">Chọn dòng</option>
                {data.lines.filter((line) => line.unit_key === firstSource.unit_key).map((line) => <option key={line.id} value={line.id}>{lineLabel(line)}</option>)}
              </select>
              <input className={`${input} w-28`} aria-label={`Khối lượng phân bổ ${index + 1}`} type="number" min="0.0001" step="0.0001"
                value={allocation.quantity} disabled={!!allocation.sheet_ids?.length}
                onChange={(event) => setAllocations((current) => current.map((entry, i) => i === index ? { ...entry, quantity: event.target.value } : entry))} />
              {byLine.get(allocation.line_id)?.manual_quantity && <label className="flex items-center gap-2 text-amber-900">
                <input type="checkbox" checked={!!allocation.replace_manual}
                  onChange={(event) => setAllocations((current) => current.map((entry, i) => i === index ? { ...entry, replace_manual: event.target.checked } : entry))} />
                Xác nhận thay khối lượng đã chốt
              </label>}
              {!!Object.keys(firstSource.allocatable_sheets).length && <fieldset className="flex w-full flex-wrap gap-2 text-xs">
                <legend>Tờ dùng cho dòng {index + 1}</legend>
                {firstSource.sheets.filter((sheet) => sheet.sheet_id && sheet.sheet_id in firstSource.allocatable_sheets).map((sheet) => {
                  const id = sheet.sheet_id!;
                  return <label key={id} className="flex items-center gap-1">
                    <input type="checkbox" checked={allocation.sheet_ids?.includes(id) ?? false}
                      disabled={allocations.some((other, i) => i !== index && other.sheet_ids?.includes(id))}
                      onChange={(event) => setAllocations((current) => current.map((entry, i) => {
                        if (i !== index) return entry;
                        const selected = entry.sheet_ids ?? [];
                        const ids = event.target.checked ? [...selected, id] : selected.filter((value) => value !== id);
                        return { ...entry, sheet_ids: ids, quantity: ids.length ? ids.reduce((sum, key) => sum + Number(firstSource.allocatable_sheets[key]), 0).toFixed(4) : "" };
                      }))} />
                    {sheet.label} ({qty(String(firstSource.allocatable_sheets[id]))})
                  </label>;
                })}
              </fieldset>}
            </div>)}
            <input className={`${input} w-full`} aria-label="Lý do phân bổ" placeholder="Lý do phân bổ" value={note} maxLength={500} onChange={(event) => setNote(event.target.value)} />
            <div className="flex gap-2">
              <button type="button" className={button} onClick={() => setAllocations([...allocations, { line_id: "", quantity: "" }])}>Thêm dòng phân bổ</button>
              <button type="button" className={primary} disabled={busy || !engineer.trim() || !note.trim() || allocations.some((entry) =>
                !entry.line_id || Number(entry.quantity) <= 0 || !!byLine.get(entry.line_id)?.manual_quantity && !entry.replace_manual)}
                onClick={() => confirm(allocations.map((entry) => ({ line_id: entry.line_id, note, replace_manual: entry.replace_manual,
                  parts: [{ cad_id: firstSource.id, split_quantity: entry.quantity, sheet_ids: entry.sheet_ids?.length ? entry.sheet_ids : undefined }] })))}>Xác nhận phân bổ</button>
            </div>
          </div>}
        </div>
        <div className="space-y-2 rounded-lg border border-slate-200 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <label>Ngưỡng điểm gợi ý <input type="number" min="0" max="100" step="0.1" className={`${input} w-20`} value={threshold} onChange={(event) => { setThreshold(event.target.value); setBulk(undefined); }} /></label>
            <button type="button" className={button} disabled={!threshold || Number(threshold) < 0 || Number(threshold) > 100 || busy} onClick={previewBulk}>Xem trước ghép hàng loạt</button>
          </div>
          {bulk && <>
            <p>{bulk.pairs.length} gợi ý có điểm cao hơn {bulk.threshold}. Kiểm tra nguồn và dòng trước khi xác nhận.</p>
            <ul className="max-h-60 space-y-2 overflow-y-auto">
              {bulk.pairs.map((pair) => <li key={pair.line_id} className="rounded bg-slate-50 p-2">
                <strong>{pair.score}</strong> · {byFamily.get(pair.cad_id)?.description} → {byLine.get(pair.line_id)?.description}
                <small className="block">List {qty(byLine.get(pair.line_id)?.quantity ?? null)} → CAD {qty(byFamily.get(pair.cad_id)?.measured_quantity ?? null)} {byLine.get(pair.line_id)?.unit}</small>
                <small className="block">{pair.reasons.join(" · ")}</small>
                <button type="button" className={button} onClick={() => setBulk({ ...bulk, pairs: bulk.pairs.filter((entry) => entry.line_id !== pair.line_id) })}>Bỏ khỏi lượt xác nhận</button>
              </li>)}
            </ul>
            <button type="button" className={primary} disabled={busy || !engineer.trim() || !bulk.pairs.length || bulk.revision !== data.revision}
              onClick={() => confirm(bulk.pairs.map((pair) => ({ line_id: pair.line_id, parts: [{ cad_id: pair.cad_id }] })), bulk.revision, bulk.threshold)}>Xác nhận {bulk.pairs.length} gợi ý đã xem</button>
          </>}
        </div>
      </div>}
      {open && message && <p className="mt-2" role="status">{message}</p>}
    </details>
  );
}
