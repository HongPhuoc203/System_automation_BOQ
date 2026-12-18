"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { exportCommercialQuote, requestJson } from "@/lib/api";
import { WorkListDraftPanel } from "@/components/WorkListDraftPanel";
import { WorkListLinkPanel } from "@/components/WorkListLinkPanel";
import { formatQty, type QuoteType } from "@/lib/types";
import { ReleaseComparisonPanel } from "./ReleaseComparisonPanel";

type Source = "LIST" | "CAD" | "ADJUSTED" | "EXCLUDED";
type GroupRate = { group_row: number; percent: string; base: "DIRECT" | "MATERIAL" };
type PriceFields = { material_price?: string | null; labor_price?: string | null; machine_price?: string | null };
type Decision = {
  quantity_source: Source; cad_ids: string[]; adjusted_quantity?: string | null; note: string; price_mode?: QuoteType;
  price_reference_id?: string | null;
  group_rate?: GroupRate | null;
} & PriceFields;
type WorkRow = {
  id: string; description: string; unit: string; unit_key?: string; specification: string; filename: string;
  sheet: string; row_number: number; list_quantity: string | null; decision: Decision | null;
  resolved_quantity: string | null; suggested_cad_ids: string[];
  prices?: Partial<Record<QuoteType, PriceFields>>;
  effective_role?: "BILLABLE" | "INCLUDED" | "EXCLUDED";
  child_count?: number;
  parent_row?: number | null;
  group_path?: { title: string; code: string; row_number: number }[];
  source_prices?: PriceFields;
  source_note?: string;
  source_amount?: string | null;
  original_quantity?: string | null;
  brand?: string;
  private_price_source?: "MANUAL" | "EXCEL" | "CAD" | "KB" | "GROUP_RATE" | null;
  price_reference_id?: string | null;
  group_rate?: GroupRate | null;
};
type PriceSuggestion = {
  id: string; project: string; date: string; sheet?: string; row?: number; material_price: string; labor_price: string;
};
type CadRow = { id: string; description: string; unit: string; unit_key?: string; floor: string; layer: string; quantity: string; specification: string | null };
type Sheet = { name: string; rows: string[][] };
type Preview = { new_rows: WorkRow[]; updates: WorkRow[]; duplicates: WorkRow[]; conflicts: WorkRow[] };
type Columns = {
  first_row: number; last_row: number | null; description: number; unit: number;
  quantity: number | null; original_quantity: number | null; specification: number | null; line_code: number | null;
  amount: number | null; brand: number | null; material_price: number | null; labor_price: number | null; note: number | null;
};

const inputClass = "rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm";
const buttonClass = "rounded-md bg-blue-700 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-800 disabled:opacity-50";

export interface WorkListSummary {
  loaded: boolean;
  totalRows: number;
  sheets: { name: string; count: number }[];
  pendingCount: number;
  missingPriceCount: number;
  doubleCountClusters: number;
  hasDoubleCount: boolean;
}

export type WorkListSection = "all" | "intake" | "review" | "export";

export function WorkListPanel({
  projectId,
  quoteType,
  cadRevision,
  visible,
  section = "all",
  onSummaryChange,
  onGoToExport,
  finalExportDisabled = false,
  canStartFinalExport,
}: {
  projectId: string;
  quoteType: QuoteType;
  cadRevision: unknown;
  visible: boolean;
  section?: WorkListSection;
  onSummaryChange?: (summary: WorkListSummary) => void;
  onGoToExport?: () => void;
  finalExportDisabled?: boolean;
  canStartFinalExport?: () => Promise<boolean>;
}) {
  const [showImport, setShowImport] = useState(false);
  const [noListChosen, setNoListChosen] = useState(false);
  const [loadedOnce, setLoadedOnce] = useState(false);
  const [query, setQuery] = useState("");
  const [pendingOnly, setPendingOnly] = useState(false);
  const [cabinetsOnly, setCabinetsOnly] = useState(false);
  const [sheetFilter, setSheetFilter] = useState("");
  const [exportScope, setExportScope] = useState<string[]>([]);
  const knownSheetsRef = useRef<Set<string>>(new Set());
  const [comparisonRevision, setComparisonRevision] = useState(0);
  const [focusedRowId, setFocusedRowId] = useState<string | null>(null);
  const [system, setSystem] = useState("");
  const [confirmSourceQuantities, setConfirmSourceQuantities] = useState(false);
  const [rows, setRows] = useState<WorkRow[]>([]);
  const [cad, setCad] = useState<CadRow[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [sheets, setSheets] = useState<Sheet[]>([]);
  const [sheetName, setSheetName] = useState("");
  const [columns, setColumns] = useState<Columns>({
    first_row: 2, last_row: null, description: 2, unit: 3, quantity: 4, original_quantity: null, specification: null,
    line_code: null, amount: null, brand: null, material_price: null, labor_price: null, note: null,
  });
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const url = `/projects/${projectId}/work-list`;
  const sheet = sheets.find((entry) => entry.name === sheetName);

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const data = await requestJson<{ rows: WorkRow[]; cad: CadRow[] }>(url, { signal });
      setRows(data.rows);
      setCad(data.cad);
      setLoadedOnce(true);
      setComparisonRevision((v) => v + 1);
      const nextSheets = Array.from(new Set(data.rows.map((row) => row.sheet)));
      const known = knownSheetsRef.current;
      const newlyAdded = nextSheets.filter((name) => !known.has(name));
      nextSheets.forEach((name) => known.add(name));
      setExportScope((prev) => {
        const kept = prev.filter((name) => nextSheets.includes(name));
        return [...kept, ...newlyAdded];
      });
    } catch (err) {
      if (!signal?.aborted) setError(err instanceof Error ? err.message : "Không tải được danh mục.");
    }
  }, [url]);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, cadRevision]);

  async function upload(next: File) {
    setFile(next);
    setSheets([]);
    setSheetName("");
    setPreview(null);
    setBusy(true);
    setError("");
    try {
      const form = new FormData();
      form.append("file", next);
      const data = await requestJson<{ sheets: Sheet[] }>(`${url}/import`, { method: "POST", body: form });
      setSheets(data.sheets);
      setSheetName(data.sheets[0]?.name || "");
      if (!data.sheets.length) setError("File không có sheet chứa dữ liệu.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không đọc được file.");
    } finally {
      setBusy(false);
    }
  }

  async function importRows(apply: boolean) {
    if (!file || !sheetName) return;
    setBusy(true);
    setError("");
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("columns", JSON.stringify({ ...columns, sheet: sheetName, system: system || null }));
      form.append("apply", String(apply));
      form.append("confirm_source_quantities", String(confirmSourceQuantities));
      const result = await requestJson<Preview>(`${url}/import`, { method: "POST", body: form });
      setPreview(apply ? null : result);
      if (apply) {
        setShowImport(false);
        setFile(null);
        setSheets([]);
        setSheetName("");
        await load();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không nhập được danh mục.");
    } finally {
      setBusy(false);
    }
  }

  async function saveRow(rowId: string, decision: Decision) {
    await requestJson(`${url}/${rowId}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(decision),
    });
    await load();
  }

  async function savePackage(rowId: string, strategy: "PACKAGE" | "COMPONENTS") {
    await requestJson(`${url}/${rowId}/package`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ strategy }),
    });
    await load();
  }

  const toggleSheetScope = (sheetTitle: string) => {
    setExportScope((prev) =>
      prev.includes(sheetTitle) ? prev.filter((name) => name !== sheetTitle) : [...prev, sheetTitle]
    );
  };

  const jumpToRow = (rowId: string, sheetTitle: string) => {
    setQuery("");
    setPendingOnly(false);
    setCabinetsOnly(false);
    setSheetFilter(sheetTitle);
    setFocusedRowId(rowId);
    setTimeout(() => {
      const el = document.getElementById(`work-row-${rowId}`);
      if (el) {
        if (el instanceof HTMLDetailsElement) el.open = true;
        el.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }, 60);
  };

  const workSheets = Array.from(new Set(rows.map((row) => row.sheet)));
  const sheetCounts = workSheets.map((name) => ({
    name,
    count: rows.filter((row) => row.sheet === name).length,
  }));
  const linkedIds = new Set(rows.flatMap((row) => row.effective_role === "BILLABLE" ? row.decision?.cad_ids || [] : []));
  const needsReview = (row: WorkRow) => row.effective_role === "BILLABLE" && row.resolved_quantity === null;
  const pendingCount = rows.filter(needsReview).length;
  const missingPriceCount =
    quoteType === "PRIVATE"
      ? rows.filter((row) => row.effective_role === "BILLABLE" && !row.private_price_source && row.resolved_quantity !== "0").length
      : 0;
  const billableParents = new Set(rows.filter((row) => row.child_count && row.effective_role === "BILLABLE")
    .map((row) => `${row.filename}/${row.sheet}/${row.row_number}`));
  const doubleCountParentKeys = new Set(
    rows
      .filter((row) => row.parent_row && row.effective_role === "BILLABLE" && billableParents.has(`${row.filename}/${row.sheet}/${row.parent_row}`))
      .map((row) => `${row.filename}/${row.sheet}/${row.parent_row}`)
  );
  const doubleCountClusters = doubleCountParentKeys.size;
  const hasDoubleCount = doubleCountClusters > 0;
  const totalAttentionCount = pendingCount + missingPriceCount + doubleCountClusters;

  const onSummaryRef = useRef(onSummaryChange);
  onSummaryRef.current = onSummaryChange;
  useEffect(() => {
    onSummaryRef.current?.({
      loaded: loadedOnce,
      totalRows: rows.length,
      sheets: sheetCounts,
      pendingCount,
      missingPriceCount,
      doubleCountClusters,
      hasDoubleCount,
    });
  }, [loadedOnce, rows.length, pendingCount, missingPriceCount, doubleCountClusters, hasDoubleCount, workSheets.join("|")]); // eslint-disable-line react-hooks/exhaustive-deps

  const needle = query.trim().toLocaleLowerCase("vi");
  const visibleRows = rows.filter((row) => (!pendingOnly || needsReview(row))
    && (!cabinetsOnly || !!row.child_count)
    && (!sheetFilter || row.sheet === sheetFilter)
    && [row.description, row.specification, row.brand, row.sheet, ...row.group_path?.map((group) => group.title) || []]
      .join(" ").toLocaleLowerCase("vi").includes(needle));

  if (!visible) return null;

  const showIntake = section === "all" || section === "intake";
  const showReview = section === "all" || section === "review";
  const showExport = section === "all" || section === "export";

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-slate-900">
            {section === "intake"
              ? "List danh sách công việc (Tuỳ chọn)"
              : section === "export"
              ? "Xuất file Excel báo giá từ danh mục"
              : "Báo giá & Xác nhận danh mục công việc"}
          </h2>
          <p className="mt-1 text-xs text-slate-600">
            {rows.length
              ? `${rows.length} công tác (${workSheets.length} sheet) · ${pendingCount} chưa đối chiếu${
                  doubleCountClusters > 0 ? ` · ${doubleCountClusters} cụm tủ chờ chọn cách tính` : ""
                }${missingPriceCount > 0 ? ` · ${missingPriceCount} thiếu giá` : ""}`
              : "Tải file Excel danh mục công việc nếu có, hoặc chọn Không có list để bóc trực tiếp từ bản vẽ CAD."}
          </p>
        </div>
        {showIntake && rows.length > 0 && (
          <button type="button" aria-expanded={showImport} className={buttonClass}
            onClick={() => setShowImport(!showImport)}>
            {showImport ? "Đóng nhập Excel" : "+ Nhập thêm sheet Excel"}
          </button>
        )}
      </div>
      {error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}
      <div className="mt-4 space-y-4">
        {showIntake && rows.length === 0 && section === "intake" && (
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setNoListChosen(false)}
              className={`rounded-lg border px-3 py-2 text-xs font-semibold ${
                !noListChosen
                  ? "border-blue-600 bg-blue-50 text-blue-900"
                  : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              Có list công việc (.xlsx / .xls)
            </button>
            <button
              type="button"
              onClick={() => setNoListChosen(true)}
              className={`rounded-lg border px-3 py-2 text-xs font-semibold ${
                noListChosen
                  ? "border-teal-600 bg-teal-50 text-teal-900"
                  : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              Không có list (chỉ dùng bản vẽ CAD)
            </button>
          </div>
        )}

        {showIntake && section === "intake" && noListChosen && rows.length === 0 && (
          <div className="rounded-xl border border-teal-200 bg-teal-50/60 p-4 text-xs leading-relaxed text-teal-950">
            <p className="font-semibold">Bạn đã chọn chế độ không dùng list công việc.</p>
            <p className="mt-1">
              Hệ thống sẽ tự động sinh bảng báo giá từ các đối tượng bóc tách trên bản vẽ CAD bên trái. Khi tải bản vẽ xong, hãy bấm <strong>Hoàn thành thêm &amp; Xem báo giá →</strong> ở bên dưới.
            </p>
          </div>
        )}

        {showIntake && section === "intake" && rows.length > 0 && (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3">
            <p className="text-xs font-semibold text-emerald-900">Đã nhập {workSheets.length} sheet danh mục:</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {sheetCounts.map((s) => (
                <span key={s.name} className="rounded-full border border-emerald-300 bg-white px-2.5 py-1 text-xs font-medium text-emerald-950">
                  {s.name} · <strong>{s.count} dòng</strong>
                </span>
              ))}
            </div>
          </div>
        )}

        {showIntake && (showImport || (!rows.length && !(section === "intake" && noListChosen))) && <div className="rounded-xl border border-blue-200 bg-blue-50/40 p-4">
            <label className="text-sm font-semibold">
              File công việc (.xlsx, .xls, .xlsm)
              <input type="file" accept=".xlsx,.xls,.xlsm" disabled={busy}
                className="mt-2 block w-full text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-blue-100 file:px-3 file:py-2 file:font-semibold file:text-blue-900"
                onChange={(event) => { const next = event.target.files?.[0]; if (next) void upload(next); }} />
            </label>
            {sheet && (
              <form className="mt-3 space-y-3" onSubmit={(event) => { event.preventDefault(); void importRows(false); }}>
                <label className="flex flex-wrap items-center gap-2 text-sm">Sheet
                  <select className={inputClass} value={sheetName} onChange={(event) => { setSheetName(event.target.value); setPreview(null); }}>
                    {sheets.map((entry) => <option key={entry.name}>{entry.name}</option>)}
                  </select>
                </label>
                <label className="flex flex-wrap items-center gap-2 text-sm">Hệ của sheet
                  <select className={inputClass} value={system} onChange={(event) => { setSystem(event.target.value); setPreview(null); }}>
                    <option value="">Chưa phân hệ</option>
                    <option value="ELECTRICAL_POWER">Điện và điện nhẹ</option>
                    <option value="PLUMBING">Cấp thoát nước</option>
                    <option value="HVAC">Điều hòa và thông gió</option>
                  </select>
                </label>
                <div className="max-h-52 overflow-auto rounded-md border border-slate-200 bg-white">
                  <table className="text-left text-xs">
                    <thead><tr><th className="p-2">Dòng</th>{sheet.rows[0].map((_, idx) => <th key={idx} className="p-2">{idx + 1}</th>)}</tr></thead>
                    <tbody>{sheet.rows.map((line, idx) => <tr key={idx} className="border-t border-slate-100">
                      <th className="p-2">{idx + 1}</th>
                      {line.map((cell, col) => <td key={col} title={cell} className="max-w-48 truncate whitespace-nowrap p-2">{cell}</td>)}
                    </tr>)}</tbody>
                  </table>
                </div>
                <div className="flex flex-wrap gap-3">
                  {([
                    ["first_row", "Dòng bắt đầu", true], ["last_row", "Dòng kết thúc", false],
                    ["description", "Cột công việc", true], ["unit", "Cột đơn vị", true],
                    ["quantity", "Cột KL dùng để chào", false], ["original_quantity", "Cột KL thiết kế gốc", false], ["specification", "Cột quy cách", false],
                    ["line_code", "Cột số thứ tự / nhóm", false], ["amount", "Cột thành tiền chính", false],
                    ["brand", "Cột hãng / xuất xứ", false], ["note", "Cột ghi chú", false],
                    ["material_price", "Cột đơn giá vật tư", false], ["labor_price", "Cột đơn giá nhân công", false],
                  ] as const).map(([key, label, required]) => (
                    <label key={key} className="grid gap-1 text-xs font-medium">{label}
                      <input type="number" required={required} min={1} max={key.endsWith("_row") ? undefined : 30}
                        className={`${inputClass} w-24`} value={columns[key] ?? ""}
                        onChange={(event) => {
                          setColumns({ ...columns, [key]: event.target.value ? Number(event.target.value) : null });
                          setPreview(null);
                        }} />
                    </label>
                  ))}
                </div>
                <button type="submit" disabled={busy} className={buttonClass}>Đối chiếu trước khi nhập</button>
              </form>
            )}
            {busy && <p role="status" className="mt-2 text-xs text-slate-600">Đang đọc danh mục…</p>}
            {preview && (
              <div className="mt-3 space-y-2 border-t border-slate-200 pt-3 text-sm">
                <p>{preview.new_rows.length} dòng mới · {preview.updates.length} dòng bổ sung thông tin · {preview.duplicates.length} dòng đã có · {preview.conflicts.length} dòng xung đột</p>
                <ul className="max-h-32 overflow-y-auto text-xs">
                  {[...preview.new_rows, ...preview.updates, ...preview.conflicts].map((row) => <li key={row.id}>
                    Dòng {row.row_number} · {row.description} · {row.list_quantity ?? "Chưa có KL"} {row.unit}
                    {row.parent_row && ` · Linh kiện của dòng ${row.parent_row}`}
                  </li>)}
                </ul>
                {preview.new_rows.length > 0 && <label className="flex items-center gap-2 text-xs">
                  <input type="checkbox" checked={confirmSourceQuantities} onChange={(event) => setConfirmSourceQuantities(event.target.checked)} />
                  Chốt khối lượng Excel cho dòng mới đã có số lượng
                </label>}
                <button type="button" disabled={busy || !!preview.conflicts.length || !(preview.new_rows.length || preview.updates.length)}
                  className={buttonClass} onClick={() => void importRows(true)}>Lưu kết quả nhập</button>
              </div>
            )}
          </div>}
        {showReview && rows.length > 0 && (
          totalAttentionCount > 0 ? (
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 className="text-sm font-bold text-amber-950">
                    Cần bạn xác nhận ({totalAttentionCount} mục)
                  </h3>
                  <p className="mt-1 text-xs text-amber-900">
                    Báo giá dự kiến đã hiển thị bên dưới. Hãy xác nhận các mục sau trước khi xuất bản gửi khách (hoặc tải ngay bản nháp ở Bước 3):
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {hasDoubleCount && (
                    <button
                      type="button"
                      onClick={() => {
                        setCabinetsOnly(true);
                        setPendingOnly(false);
                        setSheetFilter("");
                        setQuery("");
                      }}
                      className="rounded-lg bg-amber-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-800"
                    >
                      Chọn cách tính {doubleCountClusters} cụm tủ →
                    </button>
                  )}
                  {pendingCount > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setPendingOnly(true);
                        setCabinetsOnly(false);
                        setSheetFilter("");
                        setQuery("");
                      }}
                      className="rounded-lg border border-amber-400 bg-white px-3 py-1.5 text-xs font-semibold text-amber-950 hover:bg-amber-100"
                    >
                      Xác nhận {pendingCount} dòng chưa chốt KL
                    </button>
                  )}
                  {missingPriceCount > 0 && (
                    <span className="rounded-lg border border-amber-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-amber-900">
                      {missingPriceCount} dòng thiếu đơn giá
                    </span>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4">
              <div>
                <h3 className="text-sm font-bold text-emerald-900">✓ Đã xác nhận đầy đủ các mục cần duyệt</h3>
                <p className="mt-0.5 text-xs text-emerald-800">
                  Mọi dòng trong phạm vi đã có khối lượng &amp; đơn giá rõ ràng. Bạn có thể kiểm tra bảng báo giá bên dưới rồi tải file Excel.
                </p>
              </div>
              {onGoToExport && (
                <button
                  type="button"
                  onClick={onGoToExport}
                  className="rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800"
                >
                  Tải file Excel báo giá →
                </button>
              )}
            </div>
          )
        )}

        {(showReview || showExport) && rows.length > 0 && (
          <WorkListDraftPanel key={`${quoteType}:${section}`} projectId={projectId} sheets={exportScope}
            revision={comparisonRevision} cadRevision={cadRevision} defaultOpen={section !== "all"} />
        )}

        {showReview && rows.length > 0 && (
          <ReleaseComparisonPanel
            projectId={projectId}
            selectedSheets={exportScope}
            onToggleSheetScope={toggleSheetScope}
            revision={comparisonRevision}
            onJumpToRow={jumpToRow}
          />
        )}

        {showExport && quoteType === "PRIVATE" && workSheets.length > 0 && (
          <CommercialExportForm
            projectId={projectId}
            sheets={workSheets}
            scope={exportScope}
            onScopeChange={setExportScope}
            defaultOpen={section === "export"}
            disabled={finalExportDisabled}
            canStart={canStartFinalExport}
          />
        )}

        {showReview && rows.length > 0 && (
          <>
            <WorkListLinkPanel projectId={projectId} revision={comparisonRevision} cadRevision={cadRevision} onSaved={load} />
            <div className="flex flex-wrap items-center gap-3 rounded-xl bg-slate-50 p-3">
              <input type="search" aria-label="Tìm công tác" placeholder="Tìm công tác, quy cách hoặc sheet"
                value={query} onChange={(event) => setQuery(event.target.value)} className={`${inputClass} min-w-0 flex-1`} />
              <label className="flex items-center gap-2 text-sm font-medium text-slate-700">
                <input type="checkbox" checked={pendingOnly} onChange={(event) => {
                  setPendingOnly(event.target.checked);
                  if (event.target.checked) setCabinetsOnly(false);
                }} />
                Chỉ hiện dòng cần đối chiếu
              </label>
              {hasDoubleCount && (
                <label className="flex items-center gap-2 text-sm font-medium text-amber-800">
                  <input type="checkbox" checked={cabinetsOnly} onChange={(event) => {
                    setCabinetsOnly(event.target.checked);
                    if (event.target.checked) setPendingOnly(false);
                  }} />
                  Chỉ hiện cụm tủ ({doubleCountClusters})
                </label>
              )}
              <select aria-label="Lọc sheet" className={inputClass} value={sheetFilter} onChange={(event) => setSheetFilter(event.target.value)}>
                <option value="">Tất cả sheet</option>
                {workSheets.map((title) => <option key={title}>{title}</option>)}
              </select>
            </div>
            {!visibleRows.length && <p className="px-1 py-4 text-sm text-slate-600">Không có công tác khớp bộ lọc.</p>}
            {visibleRows.map((row) => (
              <WorkListRow key={`${row.id}:${quoteType}:${row.decision?.quantity_source}:${row.decision?.cad_ids.join(",")}`} row={row} quoteType={quoteType}
                focused={focusedRowId === row.id}
                cad={cad.filter((item) => !linkedIds.has(item.id) || row.decision?.cad_ids.includes(item.id))}
                onPackage={(strategy) => savePackage(row.id, strategy)}
                onSuggest={() => requestJson<PriceSuggestion[]>(`${url}/${row.id}/price-suggestions`)}
                onSave={(decision) => saveRow(row.id, decision)} />
            ))}
            {cad.some((item) => !linkedIds.has(item.id)) && (
              <details className="rounded-lg border border-slate-200 p-3 text-xs">
                <summary className="cursor-pointer font-semibold">Đối tượng CAD chưa ghép · {cad.filter((item) => !linkedIds.has(item.id)).length}</summary>
                <ul className="mt-2 max-h-48 space-y-1 overflow-y-auto">
                  {cad.filter((item) => !linkedIds.has(item.id)).map((item) => (
                    <li key={item.id}>{item.floor} · {item.description} · {formatQty(item.quantity)} {item.unit}</li>
                  ))}
                </ul>
                <p className="mt-2 text-slate-600">Các đối tượng chưa ghép nằm ngoài báo giá từ list. Nhập thêm đầu mục nếu cần đưa vào báo giá.</p>
              </details>
            )}
          </>
        )}
      </div>
    </section>
  );
}

function CommercialExportForm({
  projectId,
  sheets,
  scope,
  onScopeChange,
  defaultOpen = false,
  disabled,
  canStart,
}: {
  projectId: string;
  sheets: string[];
  scope: string[];
  onScopeChange: (next: string[]) => void;
  defaultOpen?: boolean;
  disabled: boolean;
  canStart?: () => Promise<boolean>;
}) {
  const [customer, setCustomer] = useState("");
  const [validity, setValidity] = useState("");
  const [payment, setPayment] = useState("");
  const [vat, setVat] = useState("8");
  const [fixed, setFixed] = useState("");
  const [percent, setPercent] = useState("");
  const [fixedLabel, setFixedLabel] = useState("Giàn giáo, xe nâng");
  const [percentLabel, setPercentLabel] = useState("Shopdrawing, hồ sơ");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [downloaded, setDownloaded] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (disabled || (canStart && !await canStart())) return;
    setBusy(true);
    setError("");
    setDownloaded("");
    const charges: Parameters<typeof exportCommercialQuote>[1]["charges"] = [];
    if (fixed) charges.push({ label: fixedLabel, kind: "FIXED", value: fixed });
    if (percent) charges.push({ label: percentLabel, kind: "PERCENT", value: percent });
    try {
      setDownloaded(await exportCommercialQuote(projectId, {
        sheets: scope, vat_rate: (Number(vat) / 100).toFixed(6), customer, validity, payment, charges,
      }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không xuất được báo giá.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details open={defaultOpen} className="rounded-xl border border-teal-200 bg-teal-50/40 p-4">
      <summary className="cursor-pointer text-sm font-semibold text-teal-900">Chuẩn bị bản gửi khách</summary>
      <form className="mt-3 space-y-3" onSubmit={submit}>
        <fieldset className="flex flex-wrap gap-3 text-sm">
          <legend className="mb-1 font-semibold">Sheet đưa vào giá chào</legend>
          {sheets.map((sheet) => (
            <label key={sheet} className="flex items-center gap-2">
              <input type="checkbox" checked={scope.includes(sheet)} onChange={(event) => {
                onScopeChange(event.target.checked ? [...scope, sheet] : scope.filter((name) => name !== sheet));
              }} />
              {sheet}
            </label>
          ))}
        </fieldset>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="grid gap-1 text-xs">Khách hàng<input maxLength={255} className={inputClass} value={customer} onChange={(event) => setCustomer(event.target.value)} /></label>
          <label className="grid gap-1 text-xs">Hiệu lực báo giá<input maxLength={160} className={inputClass} value={validity} onChange={(event) => setValidity(event.target.value)} /></label>
          <label className="grid gap-1 text-xs">Điều kiện thanh toán<input maxLength={500} className={inputClass} value={payment} onChange={(event) => setPayment(event.target.value)} /></label>
          <label className="grid gap-1 text-xs">VAT (%)<input className={inputClass} type="number" required min={0} max={50} step="0.01" value={vat} onChange={(event) => setVat(event.target.value)} /></label>
          <label className="grid gap-1 text-xs">Tên khoản chi phí cố định<input className={inputClass} maxLength={140} required={!!fixed} value={fixedLabel} onChange={(event) => setFixedLabel(event.target.value)} /></label>
          <label className="grid gap-1 text-xs">Chi phí cố định (đ)<input className={inputClass} type="number" min={0} step="0.01" value={fixed} onChange={(event) => setFixed(event.target.value)} /></label>
          <label className="grid gap-1 text-xs">Tên khoản chi phí theo tỷ lệ<input className={inputClass} maxLength={140} required={!!percent} value={percentLabel} onChange={(event) => setPercentLabel(event.target.value)} /></label>
          <label className="grid gap-1 text-xs">Tỷ lệ trên tổng trực tiếp (%)<input className={inputClass} type="number" min={0} step="0.0001" value={percent} onChange={(event) => setPercent(event.target.value)} /></label>
        </div>
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        {downloaded && <p role="status" className="text-sm text-teal-900">Đã xuất {downloaded}</p>}
        <button type="submit" className={buttonClass} disabled={busy || disabled || !scope.length}>{busy ? "Đang xuất…" : "Xuất báo giá gửi khách"}</button>
      </form>
    </details>
  );
}

function WorkListRow({ row, quoteType, cad, focused, onSave, onPackage, onSuggest }: {
  row: WorkRow; quoteType: QuoteType; cad: CadRow[]; focused?: boolean; onSave: (decision: Decision) => Promise<void>;
  onPackage: (strategy: "PACKAGE" | "COMPONENTS") => Promise<void>;
  onSuggest: () => Promise<PriceSuggestion[]>;
}) {
  const [source, setSource] = useState<Source>(row.decision?.quantity_source || (row.list_quantity === null ? "CAD" : "LIST"));
  const [ids, setIds] = useState<string[]>(row.decision?.cad_ids || []);
  const [qty, setQty] = useState(row.decision?.adjusted_quantity || "");
  const [note, setNote] = useState(row.decision?.note || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [prices, setPrices] = useState<PriceFields>(row.prices?.[quoteType] || {});
  const [reference, setReference] = useState(row.price_reference_id ?? null);
  const [groupRate, setGroupRate] = useState<GroupRate | null>(row.group_rate ?? null);
  const [suggestions, setSuggestions] = useState<PriceSuggestion[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [open, setOpen] = useState(Boolean(focused));
  useEffect(() => {
    if (focused) setOpen(true);
  }, [focused]);
  const keyOf = (value: string) => value.normalize("NFC").trim().toLocaleLowerCase("vi").replace(/\s+/g, " ");
  const choices = open ? cad.filter((item) => (item.unit_key ?? keyOf(item.unit)) === (row.unit_key ?? keyOf(row.unit))) : [];
  const selected = choices.filter((item) => ids.includes(item.id));

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await onSave({
        quantity_source: source, cad_ids: source === "EXCLUDED" ? [] : ids,
        adjusted_quantity: source === "ADJUSTED" ? qty : null, note, price_mode: quoteType, ...prices,
        price_reference_id: quoteType === "PRIVATE" && !groupRate ? reference : null,
        group_rate: quoteType === "PRIVATE" ? groupRate : null,
      });
      if (source === "EXCLUDED") setIds([]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không lưu được dòng.");
    } finally {
      setBusy(false);
    }
  }

  async function choosePackage(strategy: "PACKAGE" | "COMPONENTS") {
    setBusy(true);
    setError("");
    try {
      await onPackage(strategy);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không lưu được cách tính tủ điện.");
    } finally {
      setBusy(false);
    }
  }

  async function findPrices() {
    setSearching(true);
    setError("");
    try {
      setSuggestions(await onSuggest());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không tra được giá tham khảo.");
    } finally {
      setSearching(false);
    }
  }

  return (
    <details id={`work-row-${row.id}`} open={open} onToggle={(event) => setOpen(event.currentTarget.open)}
      className={`rounded-lg border p-3 text-sm ${focused ? "border-indigo-500 ring-2 ring-indigo-200" : "border-slate-200"}`}>
      <summary className="cursor-pointer font-semibold">
        {row.description} · {row.decision?.quantity_source === "EXCLUDED" ? "Ngoài báo giá"
          : row.effective_role === "INCLUDED" ? "Chỉ diễn giải"
          : row.resolved_quantity === null ? "Chưa đối chiếu" : `${formatQty(row.resolved_quantity)} ${row.unit}`}
        {!!row.child_count && ` · ${row.child_count} linh kiện`}
        {quoteType === "PRIVATE" && row.effective_role === "BILLABLE" && (
          <span className={`ml-2 rounded px-1.5 py-0.5 text-xs ${row.private_price_source ? "bg-blue-50 text-blue-800" : "bg-amber-50 text-amber-800"}`}>
            {row.private_price_source ? { MANUAL: "Giá đã nhập", EXCEL: "Giá Excel", CAD: "Giá dòng CAD", KB: "Giá tham khảo KB", GROUP_RATE: "Theo tỷ lệ nhóm" }[row.private_price_source] : "Chưa có giá"}
          </span>
        )}
      </summary>
      {open && <form className="mt-3 space-y-3" onSubmit={save}>
        <p className="text-xs text-slate-600">{row.filename} · {row.sheet} · dòng {row.row_number} · KL list {row.list_quantity ?? "—"} {row.unit}
          {row.original_quantity != null && ` · KL thiết kế ${formatQty(row.original_quantity)} ${row.unit}`}
          {row.specification && ` · ${row.specification}`}</p>
        {!!row.group_path?.length && <p className="text-xs text-slate-600">{row.group_path.map((group) => group.title).join(" › ")}</p>}
        {!!row.parent_row && <p className="text-xs text-slate-600">Linh kiện của tủ ở dòng {row.parent_row}</p>}
        {row.source_note && <p className="text-xs text-slate-600">{row.source_note}</p>}
        {row.source_amount != null && <p className="text-xs text-slate-600">Thành tiền Excel nguồn: {Number(row.source_amount).toLocaleString("vi-VN")} đ</p>}
        {!!row.child_count && <div className="flex flex-wrap items-center gap-2 rounded-lg bg-blue-50 p-2 text-xs">
          <span>Tính tiền tủ hoặc {row.child_count} linh kiện:</span>
          <button type="button" disabled={busy} className={buttonClass} onClick={() => void choosePackage("PACKAGE")}>Tính trọn bộ tủ</button>
          <button type="button" disabled={busy} className={inputClass} onClick={() => void choosePackage("COMPONENTS")}>Tính từng linh kiện</button>
        </div>}
        <label className="grid gap-1 text-xs font-semibold">
          Dòng CAD cùng đơn vị · KL chọn {formatQty(selected.reduce((sum, item) => sum + Number(item.quantity), 0))} {row.unit}
          <select multiple size={Math.max(2, Math.min(5, choices.length))} aria-label="Dòng CAD để ghép" disabled={source === "EXCLUDED"}
            className={inputClass} value={ids} onChange={(event) => setIds(Array.from(event.target.selectedOptions, (option) => option.value))}>
            {choices.map((item) => <option key={item.id} value={item.id}>
              {item.floor} · {item.description} · {item.specification || item.layer} · {formatQty(item.quantity)} {item.unit}
            </option>)}
          </select>
        </label>
        {row.suggested_cad_ids.some((id) => choices.some((choice) => choice.id === id)) && (
          <button type="button" className="text-xs font-semibold text-blue-700" onClick={() => {
            setIds(row.suggested_cad_ids); setSource("CAD");
          }}>Chọn dòng CAD được gợi ý</button>
        )}
        {ids.length > selected.length && (
          <div className="flex items-center gap-2 text-xs text-amber-800">
            <span>Kết quả CAD đã đổi. Chọn lại dòng liên kết.</span>
            <button type="button" onClick={() => setIds(selected.map((item) => item.id))} className="underline">Bỏ liên kết cũ</button>
          </div>
        )}
        {row.decision && row.resolved_quantity === null && <p className="text-xs text-amber-800">Cần rà soát và chốt lại khối lượng.</p>}
        <fieldset disabled={source === "EXCLUDED" || (quoteType === "PRIVATE" && !!groupRate)} className="flex flex-wrap gap-3 disabled:opacity-50">
          <legend className="mb-1 text-xs font-semibold">Đơn giá {quoteType === "STATE" ? "Nhà nước" : "Tư nhân"} · để trống để dùng giá từ dòng CAD đã ghép</legend>
          {([
            ["material_price", "Vật tư"], ["labor_price", "Nhân công"], ["machine_price", "Máy thi công"],
          ] as const).filter(([key]) => quoteType === "STATE" || key !== "machine_price").map(([key, label]) => (
            <label key={key} className="grid gap-1 text-xs">
              {label}
              <input type="number" min={0} step="0.01" value={prices[key] ?? ""} className={inputClass}
                onChange={(event) => {
                  setReference(null);
                  setPrices({ ...prices, [key]: event.target.value || null });
                }} />
              {quoteType === "PRIVATE" && row.source_prices?.[key] != null && <span>Giá Excel: {row.source_prices[key]}</span>}
            </label>
          ))}
        </fieldset>
        {quoteType === "PRIVATE" && source !== "EXCLUDED" && !!row.group_path?.length && (
          <div className="space-y-2 rounded bg-slate-50 p-2 text-xs">
            <label className="flex items-center gap-2 font-semibold">
              <input type="checkbox" checked={!!groupRate} onChange={(event) => {
                const group = row.group_path?.at(-1);
                setGroupRate(event.target.checked && group ? { percent: "", group_row: group.row_number, base: "DIRECT" } : null);
              }} />
              Tính theo tỷ lệ chi phí nhóm
            </label>
            {groupRate && <div className="flex flex-wrap gap-2">
              <label className="grid gap-1">Nhóm làm căn cứ
                <select className={inputClass} value={groupRate.group_row}
                  onChange={(event) => setGroupRate({ ...groupRate, group_row: Number(event.target.value) })}>
                  {row.group_path.map((group) => <option key={group.row_number} value={group.row_number}>{group.title}</option>)}
                </select>
              </label>
              <label className="grid gap-1">Căn cứ
                <select className={inputClass} value={groupRate.base}
                  onChange={(event) => setGroupRate({ ...groupRate, base: event.target.value as GroupRate["base"] })}>
                  <option value="DIRECT">Tổng trực tiếp</option><option value="MATERIAL">Chi phí vật tư</option>
                </select>
              </label>
              <label className="grid gap-1">Tỷ lệ (%)
                <input required type="number" min={0} max={100} step="0.0001" className={inputClass} value={groupRate.percent}
                  onChange={(event) => setGroupRate({ ...groupRate, percent: event.target.value })} />
              </label>
              <span className="self-end">Dùng cho công tác có khối lượng bằng 1.</span>
            </div>}
          </div>
        )}
        {quoteType === "PRIVATE" && source !== "EXCLUDED" && !groupRate && !!row.group_path?.length && !row.source_note?.includes("%") && (
          <div className="space-y-2 text-xs">
            <button type="button" disabled={searching} className={inputClass} onClick={() => void findPrices()}>
              {searching ? "Đang tra…" : "Tra giá cùng nhóm và quy cách"}
            </button>
            {suggestions?.length === 0 && <p>Chưa tìm thấy dòng cùng nhóm, quy cách và đơn vị.</p>}
            {suggestions?.map((match) => (
              <div key={match.id} className="flex flex-wrap items-center justify-between gap-2 rounded bg-slate-50 p-2">
                <span>{match.project} · {match.date} · {match.sheet || "Excel"}{match.row ? ` dòng ${match.row}` : ""}<br />
                  Vật tư {Number(match.material_price).toLocaleString("vi-VN")} đ · Nhân công {Number(match.labor_price).toLocaleString("vi-VN")} đ
                </span>
                <button type="button" aria-pressed={reference === match.id} className={inputClass} onClick={() => {
                  setPrices({ material_price: match.material_price, labor_price: match.labor_price });
                  setReference(match.id);
                }}>{reference === match.id ? "Đã chọn" : "Chọn giá này"}</button>
              </div>
            ))}
          </div>
        )}
        <div className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-xs font-semibold">Nguồn khối lượng chào
            <select className={inputClass} value={source} onChange={(event) => setSource(event.target.value as Source)}>
              <option value="LIST" disabled={row.list_quantity === null}>Khối lượng từ list</option>
              <option value="CAD">Khối lượng từ CAD</option>
              <option value="ADJUSTED">Khối lượng điều chỉnh</option>
              <option value="EXCLUDED">Ngoài báo giá</option>
            </select>
          </label>
          {source === "ADJUSTED" && <label className="grid gap-1 text-xs font-semibold">Khối lượng
            <input type="number" required min="0" step="0.0001" value={qty} onChange={(event) => setQty(event.target.value)} className={inputClass} />
          </label>}
          <label className="grid min-w-44 flex-1 gap-1 text-xs font-semibold">Lý do / Ghi chú
            <input required={source === "ADJUSTED"} maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} className={inputClass} />
          </label>
          <button type="submit" disabled={busy || (source === "CAD" && selected.length === 0)} className={buttonClass}>
            {busy ? "Đang lưu…" : "Chốt dòng"}
          </button>
        </div>
        {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
      </form>}
    </details>
  );
}
