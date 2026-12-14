"use client";

import { useEffect, useState } from "react";
import { requestJson } from "@/lib/api";
import { formatCurrencyVnd, formatQty, type QuoteType } from "@/lib/types";

export type ComparisonStatus =
  | "ALL"
  | "AMOUNT_DIFF"
  | "MISSING_PRICE"
  | "UNRESOLVED"
  | "INCLUDED"
  | "OUT_OF_SCOPE"
  | "MATCHED";

export interface ComparisonRow {
  id: string;
  filename: string;
  sheet: string;
  row_number: number;
  line_code: string;
  description: string;
  specification: string;
  brand: string;
  unit: string;
  group_path: { title: string; code: string; row_number: number }[];
  parent_row: number | null;
  child_count: number;
  in_scope: boolean;
  effective_role: "BILLABLE" | "INCLUDED" | "EXCLUDED";
  source_quantity: string | null;
  original_quantity: string | null;
  quoted_quantity: string | null;
  quantity_source: string | null;
  quantity_delta: string | null;
  source_material_price: string | null;
  source_labor_price: string | null;
  source_amount: string | null;
  quoted_material_price: string | null;
  quoted_labor_price: string | null;
  quoted_machine_price: string | null;
  quoted_amount: string | null;
  amount_delta: string | null;
  price_source: "MANUAL" | "EXCEL" | "CAD" | "KB" | "GROUP_RATE" | null;
  price_reference_id: string | null;
  decision_note: string;
  source_note: string;
  flags: string[];
  primary_status: Exclude<ComparisonStatus, "ALL">;
  error: string | null;
}

export interface SheetComparison {
  sheet: string;
  in_scope: boolean;
  source_total: string;
  quoted_total: string;
  delta: string;
  billable_count: number;
  included_count: number;
  excluded_count: number;
  amount_diff_count: number;
  missing_price_count: number;
  unresolved_count: number;
}

export interface ReleaseComparisonData {
  scope_sheets: string[];
  all_sheets: string[];
  quote_type: QuoteType;
  summary: {
    source_total: string;
    quoted_total: string;
    delta: string;
    billable_count: number;
    included_count: number;
    excluded_count: number;
    out_of_scope_count: number;
    amount_diff_count: number;
    missing_price_count: number;
    unresolved_count: number;
    double_count_warning: boolean;
  };
  sheets: SheetComparison[];
  rows: ComparisonRow[];
}

const PRICE_SOURCE_LABEL: Record<string, string> = {
  MANUAL: "Giá đã nhập (QS)",
  EXCEL: "Giá Excel nguồn",
  CAD: "Giá dòng CAD",
  KB: "Giá tham khảo KB",
  GROUP_RATE: "Tỷ lệ chi phí nhóm",
};

const STATUS_BADGE: Record<Exclude<ComparisonStatus, "ALL">, { label: string; cls: string }> = {
  MATCHED: { label: "Khớp nguồn", cls: "bg-emerald-50 text-emerald-800 border-emerald-200" },
  AMOUNT_DIFF: { label: "Lệch giá / KL", cls: "bg-rose-50 text-rose-800 border-rose-200" },
  MISSING_PRICE: { label: "Thiếu giá", cls: "bg-amber-50 text-amber-800 border-amber-200" },
  UNRESOLVED: { label: "Chưa đối chiếu", cls: "bg-orange-50 text-orange-800 border-orange-200" },
  INCLUDED: { label: "Chỉ diễn giải", cls: "bg-sky-50 text-sky-800 border-sky-200" },
  OUT_OF_SCOPE: { label: "Ngoài phạm vi", cls: "bg-slate-100 text-slate-600 border-slate-200" },
};

function formatSignedVnd(raw: string | null): string {
  if (raw === null) return "—";
  const value = Number(raw);
  if (!Number.isFinite(value)) return "—";
  if (Math.abs(value) < 0.005) return "0 đ";
  const prefix = value > 0 ? "+" : "-";
  return `${prefix}${formatCurrencyVnd(Math.abs(value))} đ`;
}

export function ReleaseComparisonPanel({
  projectId,
  selectedSheets,
  onToggleSheetScope,
  revision,
  onJumpToRow,
}: {
  projectId: string;
  selectedSheets: string[];
  onToggleSheetScope: (sheet: string) => void;
  revision: number;
  onJumpToRow: (rowId: string, sheet: string) => void;
}) {
  const [data, setData] = useState<ReleaseComparisonData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [statusFilter, setStatusFilter] = useState<ComparisonStatus>("ALL");
  const [sheetFilter, setSheetFilter] = useState<string>("");
  const [search, setSearch] = useState("");

  const scopeKey = selectedSheets.join("|");

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams();
    for (const s of selectedSheets) {
      params.append("sheets", s);
    }
    const qs = params.toString();
    setLoading(true);
    setError("");
    requestJson<ReleaseComparisonData>(
      `/projects/${projectId}/work-list/comparison${qs ? `?${qs}` : ""}`,
      { signal: controller.signal }
    )
      .then((res) => setData(res))
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Không tải được bảng so sánh trước phát hành.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [projectId, scopeKey, revision]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) {
    return (
      <section className="rounded-xl border border-red-200 bg-red-50/50 p-4 text-sm text-red-800">
        {error}
      </section>
    );
  }

  if (!data) {
    return (
      <section className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
        {loading ? "Đang tính bảng đối chiếu trước phát hành…" : "Chưa có dữ liệu so sánh."}
      </section>
    );
  }

  const { summary } = data;
  const deltaNum = Number(summary.delta);
  const needle = search.trim().toLocaleLowerCase("vi");

  const filteredRows = data.rows.filter((row) => {
    if (sheetFilter && row.sheet !== sheetFilter) return false;
    if (statusFilter !== "ALL") {
      if (!row.flags.includes(statusFilter) && row.primary_status !== statusFilter) return false;
    }
    if (needle) {
      const hay = [
        row.sheet,
        `dòng ${row.row_number}`,
        String(row.row_number),
        row.description,
        row.specification,
        row.brand,
        row.decision_note,
        ...row.group_path.map((g) => g.title),
      ]
        .join(" ")
        .toLocaleLowerCase("vi");
      if (!hay.includes(needle)) return false;
    }
    return true;
  });

  const filterChips: { id: ComparisonStatus; label: string; count: number }[] = [
    { id: "ALL", label: "Tất cả", count: data.rows.length },
    { id: "AMOUNT_DIFF", label: "Lệch giá / KL", count: summary.amount_diff_count },
    { id: "MISSING_PRICE", label: "Thiếu giá", count: summary.missing_price_count },
    { id: "UNRESOLVED", label: "Chưa đối chiếu", count: summary.unresolved_count },
    { id: "INCLUDED", label: "Chỉ diễn giải", count: summary.included_count },
    { id: "OUT_OF_SCOPE", label: "Ngoài phạm vi", count: summary.out_of_scope_count },
  ];

  return (
    <details open className="rounded-xl border border-indigo-200 bg-indigo-50/25 p-4">
      <summary className="flex cursor-pointer flex-wrap items-center justify-between gap-2 text-sm font-bold text-indigo-950">
        <span>So sánh trước khi phát hành (Nguồn Excel ↔ Báo giá chào)</span>
        <span className="text-xs font-medium text-indigo-800">
          Phạm vi: {data.scope_sheets.length}/{data.all_sheets.length} sheet · {summary.billable_count} dòng tính tiền · {summary.included_count} chỉ diễn giải
        </span>
      </summary>

      <div className="mt-3 space-y-4">
        {/* KPI summary cards */}
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="rounded-lg border border-slate-200 bg-white p-3">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Tổng thành tiền nguồn (trong phạm vi)
            </div>
            <div className="mt-1 text-lg font-bold text-slate-900">
              {formatCurrencyVnd(summary.source_total)} đ
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-3">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Tổng thành tiền chào (trực tiếp)
            </div>
            <div className="mt-1 text-lg font-bold text-blue-900">
              {formatCurrencyVnd(summary.quoted_total)} đ
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              setSheetFilter("");
              setStatusFilter(summary.amount_diff_count > 0 ? "AMOUNT_DIFF" : "ALL");
            }}
            className={`rounded-lg border p-3 text-left transition-colors ${
              Math.abs(deltaNum) >= 1
                ? "border-rose-300 bg-rose-50 hover:bg-rose-100/70"
                : "border-emerald-300 bg-emerald-50 hover:bg-emerald-100/70"
            }`}
          >
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-600">
              Tổng chênh lệch (bấm để xem dòng lệch)
            </div>
            <div
              className={`mt-1 text-lg font-bold ${
                Math.abs(deltaNum) >= 1 ? "text-rose-800" : "text-emerald-800"
              }`}
            >
              {formatSignedVnd(summary.delta)}
            </div>
          </button>
        </div>

        {/* Per-sheet breakdown table */}
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="w-full min-w-[700px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-[11px] font-semibold uppercase text-slate-600">
                <th className="px-3 py-2">Phạm vi</th>
                <th className="px-3 py-2">Sheet</th>
                <th className="px-2 py-2 text-right">Tính tiền / Diễn giải</th>
                <th className="px-3 py-2 text-right">Tổng nguồn (đ)</th>
                <th className="px-3 py-2 text-right">Tổng chào (đ)</th>
                <th className="px-3 py-2 text-right">Chênh lệch</th>
                <th className="px-3 py-2 text-right">Cần chú ý</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.sheets.map((st) => {
                const isSelectedSheet = sheetFilter === st.sheet;
                const dVal = Number(st.delta);
                return (
                  <tr
                    key={st.sheet}
                    className={`${!st.in_scope ? "bg-slate-50/80 text-slate-500" : ""} ${
                      isSelectedSheet ? "bg-indigo-50/70" : "hover:bg-slate-50"
                    }`}
                  >
                    <td className="px-3 py-2">
                      <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium">
                        <input
                          type="checkbox"
                          checked={st.in_scope}
                          onChange={() => onToggleSheetScope(st.sheet)}
                        />
                        <span>{st.in_scope ? "Trong phạm vi" : "Ngoài phạm vi"}</span>
                      </label>
                    </td>
                    <td className="px-3 py-2">
                      <button
                        type="button"
                        onClick={() => setSheetFilter(isSelectedSheet ? "" : st.sheet)}
                        className="font-semibold text-indigo-900 underline-offset-2 hover:underline"
                      >
                        {st.sheet}
                      </button>
                    </td>
                    <td className="px-2 py-2 text-right whitespace-nowrap">
                      <strong>{st.billable_count}</strong> / {st.included_count}
                      {st.excluded_count > 0 && (
                        <span className="ml-1 text-slate-400">({st.excluded_count} loại)</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right font-mono">{formatCurrencyVnd(st.source_total)}</td>
                    <td className="px-3 py-2 text-right font-mono font-semibold text-slate-900">
                      {formatCurrencyVnd(st.quoted_total)}
                    </td>
                    <td
                      className={`px-3 py-2 text-right font-mono font-semibold ${
                        !st.in_scope
                          ? "text-slate-400"
                          : Math.abs(dVal) >= 1
                          ? "text-rose-700"
                          : "text-emerald-700"
                      }`}
                    >
                      {formatSignedVnd(st.delta)}
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      {st.amount_diff_count > 0 && (
                        <button
                          type="button"
                          onClick={() => {
                            setSheetFilter(st.sheet);
                            setStatusFilter("AMOUNT_DIFF");
                          }}
                          className="mr-1 rounded bg-rose-100 px-1.5 py-0.5 text-[11px] font-semibold text-rose-800 hover:bg-rose-200"
                        >
                          {st.amount_diff_count} lệch
                        </button>
                      )}
                      {st.missing_price_count > 0 && (
                        <button
                          type="button"
                          onClick={() => {
                            setSheetFilter(st.sheet);
                            setStatusFilter("MISSING_PRICE");
                          }}
                          className="mr-1 rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold text-amber-800 hover:bg-amber-200"
                        >
                          {st.missing_price_count} thiếu giá
                        </button>
                      )}
                      {st.unresolved_count > 0 && (
                        <button
                          type="button"
                          onClick={() => {
                            setSheetFilter(st.sheet);
                            setStatusFilter("UNRESOLVED");
                          }}
                          className="rounded bg-orange-100 px-1.5 py-0.5 text-[11px] font-semibold text-orange-800 hover:bg-orange-200"
                        >
                          {st.unresolved_count} chưa chốt
                        </button>
                      )}
                      {st.amount_diff_count === 0 && st.missing_price_count === 0 && st.unresolved_count === 0 && (
                        <span className="text-emerald-700">✓ Sạch</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {/* Quick Filter Chips & Search */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Bộ lọc so sánh trước phát hành">
            {filterChips.map((chip) => {
              const active = statusFilter === chip.id;
              return (
                <button
                  key={chip.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setStatusFilter(chip.id)}
                  className={`rounded-full border px-2.5 py-1 text-xs font-semibold transition-colors ${
                    active
                      ? "border-indigo-700 bg-indigo-700 text-white"
                      : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  {chip.label} ({chip.count})
                </button>
              );
            })}
          </div>

          <div className="flex items-center gap-2">
            {sheetFilter && (
              <button
                type="button"
                onClick={() => setSheetFilter("")}
                className="rounded-md border border-indigo-200 bg-white px-2 py-1 text-xs font-medium text-indigo-800 hover:bg-indigo-50"
              >
                Sheet: {sheetFilter} ✕
              </button>
            )}
            <input
              type="search"
              aria-label="Tìm trong bảng so sánh"
              placeholder="Tìm tên, dòng, ghi chú…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs"
            />
          </div>
        </div>

        {/* Row-by-row side-by-side comparison table */}
        <div className="max-h-[420px] overflow-auto rounded-lg border border-slate-200 bg-white">
          <table className="w-full min-w-[960px] border-collapse text-left text-xs">
            <thead className="sticky top-0 z-10 border-b border-slate-200 bg-slate-50 text-[11px] font-semibold uppercase text-slate-600">
              <tr>
                <th className="px-3 py-2">Sheet · Dòng</th>
                <th className="px-3 py-2">Công việc / Trạng thái</th>
                <th className="px-2 py-2 text-right">KL nguồn</th>
                <th className="px-2 py-2 text-right">KL chào</th>
                <th className="px-3 py-2 text-right">Tiền nguồn (đ)</th>
                <th className="px-3 py-2 text-right">Tiền chào (đ)</th>
                <th className="px-3 py-2 text-right">Chênh lệch</th>
                <th className="px-3 py-2">Nguồn đơn giá & Lý do QS</th>
                <th className="px-3 py-2 text-right">Truy ngược</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filteredRows.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-6 text-center text-slate-500">
                    Không có dòng nào khớp bộ lọc hiện tại.
                  </td>
                </tr>
              ) : (
                filteredRows.map((row) => {
                  const badge = STATUS_BADGE[row.primary_status];
                  const deltaVal = row.amount_delta !== null ? Number(row.amount_delta) : null;
                  return (
                    <tr key={row.id} className="hover:bg-slate-50">
                      <td className="whitespace-nowrap px-3 py-2 align-top font-mono text-[11px] text-slate-600">
                        <div className="font-semibold text-slate-800">{row.sheet}</div>
                        <div>
                          dòng {row.row_number}
                          {row.parent_row ? ` (con d.${row.parent_row})` : ""}
                        </div>
                      </td>
                      <td className="max-w-[260px] px-3 py-2 align-top">
                        <div className="font-semibold text-slate-900">{row.description}</div>
                        {row.group_path.length > 0 && (
                          <div className="text-[11px] text-slate-500">
                            {row.group_path.map((g) => g.title).join(" › ")}
                          </div>
                        )}
                        <div className="mt-1 flex flex-wrap items-center gap-1">
                          <span className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${badge.cls}`}>
                            {badge.label}
                          </span>
                          {row.error && (
                            <span className="text-[10px] font-medium text-rose-700">{row.error}</span>
                          )}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-2 py-2 text-right align-top font-mono text-slate-700">
                        {row.source_quantity !== null ? `${formatQty(row.source_quantity)} ${row.unit}` : "—"}
                        {row.original_quantity && row.original_quantity !== row.source_quantity && (
                          <div className="text-[10px] text-slate-400">
                            TK: {formatQty(row.original_quantity)}
                          </div>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-2 py-2 text-right align-top font-mono font-semibold text-slate-900">
                        {row.quoted_quantity !== null ? `${formatQty(row.quoted_quantity)} ${row.unit}` : "—"}
                        {row.quantity_source && (
                          <div className="text-[10px] font-normal text-slate-500">{row.quantity_source}</div>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-right align-top font-mono text-slate-700">
                        {row.source_amount !== null ? formatCurrencyVnd(row.source_amount) : "—"}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-right align-top font-mono font-semibold text-slate-900">
                        {row.quoted_amount !== null ? formatCurrencyVnd(row.quoted_amount) : "—"}
                      </td>
                      <td
                        className={`whitespace-nowrap px-3 py-2 text-right align-top font-mono font-semibold ${
                          deltaVal === null
                            ? "text-slate-400"
                            : Math.abs(deltaVal) >= 1
                            ? "text-rose-700"
                            : "text-emerald-700"
                        }`}
                      >
                        {formatSignedVnd(row.amount_delta)}
                      </td>
                      <td className="max-w-[220px] px-3 py-2 align-top text-[11px] text-slate-700">
                        <div className="font-medium">
                          {row.price_source ? PRICE_SOURCE_LABEL[row.price_source] || row.price_source : "Chưa có giá"}
                        </div>
                        {row.quoted_material_price !== null && row.effective_role === "BILLABLE" && (
                          <div className="text-[10px] text-slate-500">
                            VT: {formatCurrencyVnd(row.quoted_material_price)} · NC:{" "}
                            {formatCurrencyVnd(row.quoted_labor_price || "0")}
                          </div>
                        )}
                        {row.decision_note && (
                          <div className="mt-0.5 text-indigo-900">Lý do: {row.decision_note}</div>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-right align-top">
                        <button
                          type="button"
                          onClick={() => onJumpToRow(row.id, row.sheet)}
                          className="rounded border border-indigo-300 bg-indigo-50 px-2 py-1 text-[11px] font-semibold text-indigo-900 hover:bg-indigo-100"
                        >
                          Mở dòng →
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </details>
  );
}
