"use client";

import { useEffect, useState } from "react";
import {
  formatCurrencyVnd,
  formatQty,
  toNumber,
  type BoqItemRead,
  type BoqItemUpdate,
  type MappingSource,
  type NormCatalogRead,
  type QuoteType,
} from "@/lib/types";

interface BoqTableProps {
  items: BoqItemRead[];
  norms: NormCatalogRead[];
  quoteType: QuoteType;
  unitsConfirmed: boolean;
  selectedItemId: string | null;
  onSelectItem: (item: BoqItemRead) => void;
  onSaveItem: (boqItemId: string, patch: BoqItemUpdate) => Promise<void>;
  onApproveItem: (boqItemId: string, normCode: string) => Promise<void>;
  onOpenKbForRow: (item: BoqItemRead) => void;
  showCanvas: boolean;
  onToggleCanvas: () => void;
  loading: boolean;
}

interface RowDraft {
  totalQty: string;
  normCode: string;
  matPrice: string;
  labPrice: string;
  specification: string;
  brandOrigin: string;
  dirty: boolean;
}

const SOURCE_BADGE: Record<MappingSource, string> = {
  MEMORY: "bg-purple-100 text-purple-800",
  AI_RAG: "bg-sky-100 text-sky-800",
  MANUAL: "bg-emerald-100 text-emerald-800",
  HISTORICAL_KB: "bg-amber-100 text-amber-800",
  UNMAPPED: "bg-rose-100 text-rose-700",
};

function getRowDraft(item: BoqItemRead, quoteType: QuoteType): RowDraft {
  const quantity = toNumber(item.total_qty);
  const stateRate = (amount: BoqItemRead["material_cost_state"]) =>
    quantity > 0 ? Math.round((toNumber(amount) / quantity) * 100) / 100 : 0;
  return {
    totalQty: String(quantity),
    normCode: item.norm_code || "UNMAPPED",
    matPrice: String(quoteType === "PRIVATE"
      ? toNumber(item.market_material_price)
      : stateRate(item.material_cost_state)),
    labPrice: String(quoteType === "PRIVATE"
      ? toNumber(item.market_labor_price)
      : stateRate(item.labor_cost_state)),
    specification: item.specification || "",
    brandOrigin: item.brand_origin || "",
    dirty: false,
  };
}

export function BoqTable({
  items,
  norms,
  quoteType,
  unitsConfirmed,
  selectedItemId,
  onSelectItem,
  onSaveItem,
  onApproveItem,
  onOpenKbForRow,
  showCanvas,
  onToggleCanvas,
  loading,
}: BoqTableProps) {
  const [drafts, setDrafts] = useState<Record<string, RowDraft>>({});
  const [busyRowId, setBusyRowId] = useState<string | null>(null);

  const isState = quoteType === "STATE";

  useEffect(() => {
    setDrafts(Object.fromEntries(items.map((item) => [item.id, getRowDraft(item, quoteType)])));
  }, [items, quoteType]);

  const updateDraft = (item: BoqItemRead, patch: Partial<RowDraft>) => {
    setDrafts((prev) => ({
      ...prev,
      [item.id]: { ...(prev[item.id] || getRowDraft(item, quoteType)), ...patch, dirty: true },
    }));
  };

  const getPatch = (item: BoqItemRead, draft: RowDraft) => {
    const initial = getRowDraft(item, quoteType);
    const payload: BoqItemUpdate = {};
    if (draft.totalQty !== initial.totalQty) payload.total_qty = Number(draft.totalQty);
    if (draft.matPrice !== initial.matPrice) payload.material_unit_price = Number(draft.matPrice);
    if (draft.labPrice !== initial.labPrice) payload.labor_unit_price = Number(draft.labPrice);
    if (isState && draft.normCode !== initial.normCode) payload.norm_code = draft.normCode.trim() || "UNMAPPED";
    if (!isState && draft.specification !== initial.specification) payload.specification = draft.specification;
    if (!isState && draft.brandOrigin !== initial.brandOrigin) payload.brand_origin = draft.brandOrigin;
    return payload;
  };

  const handleSave = async (item: BoqItemRead) => {
    const draft = drafts[item.id];
    if (!draft) return;
    setBusyRowId(item.id);
    try {
      await onSaveItem(item.id, getPatch(item, draft));
    } catch {
      // The workspace displays the API error.
    } finally {
      setBusyRowId(null);
    }
  };

  const handleApprove = async (item: BoqItemRead) => {
    const draft = drafts[item.id];
    const normCode = (draft?.normCode || item.norm_code || "").trim();
    if (!normCode || normCode === "UNMAPPED") return;
    setBusyRowId(item.id);
    try {
      if (draft?.dirty) {
        await onSaveItem(item.id, getPatch(item, draft));
      }
      await onApproveItem(item.id, normCode);
    } catch {
      // The workspace displays the API error.
    } finally {
      setBusyRowId(null);
    }
  };

  const rowTotal = (item: BoqItemRead) => isState
    ? toNumber(item.material_cost_state) + toNumber(item.labor_cost_state) + toNumber(item.machine_cost_state)
    : Math.round(toNumber(item.total_qty) * toNumber(item.market_material_price) * 100) / 100
      + Math.round(toNumber(item.total_qty) * toNumber(item.market_labor_price) * 100) / 100;
  const totalCostSum = items.reduce((sum, item) => sum + rowTotal(item), 0);
  const approvedCount = items.filter((item) => item.is_approved).length;

  return (
    <section className="flex flex-col rounded-lg border border-slate-200 bg-white shadow-sm">
      {isState && <datalist id="norm-catalog-options">
        {norms.map((n) => (
          <option key={n.id} value={n.norm_code}>
            {n.norm_code} — {n.name} ({n.unit})
          </option>
        ))}
      </datalist>}

      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
        <div className="flex flex-wrap items-center gap-4">
          <h2 className="text-sm font-bold text-slate-900">{isState ? "Dự toán Nhà nước" : "Báo giá Tư nhân"} ({items.length} hạng mục)</h2>
          {isState && <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
            Đã duyệt: <strong>{approvedCount}/{items.length}</strong>
          </span>}
          <span className="rounded bg-blue-50 px-2.5 py-0.5 text-xs font-semibold text-blue-800">
            {isState ? "Tổng trực tiếp" : "Tổng trước thuế"} · {formatCurrencyVnd(totalCostSum)} đ
          </span>
        </div>

        <button
          type="button"
          onClick={onToggleCanvas}
          className={`rounded-md border px-2.5 py-1 text-xs font-semibold ${
            showCanvas
              ? "border-blue-400 bg-blue-50 text-blue-800"
              : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
          }`}
        >
          {showCanvas ? "Ẩn bản vẽ 2D" : "Xem bản vẽ 2D (Canvas)"}
        </button>
      </div>

      {loading ? (
        <div className="p-8 text-center text-xs text-slate-500">Đang tải bảng BOQ...</div>
      ) : items.length === 0 ? (
        <div className="p-10 text-center text-xs text-slate-500">
          Chưa có dữ liệu BOQ. Hãy tạo/chọn dự án và upload file <code>.dxf</code> hoặc <code>.dwg</code> ở cột trái.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[980px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-[11px] font-semibold uppercase tracking-wide text-slate-600">
                <th className="px-3 py-2.5">Hạng mục / Layer</th>
                <th className="px-2 py-2.5 text-right">KL Ngang / Đứng</th>
                <th className="px-2 py-2.5 text-right">Tổng KL</th>
                <th className="px-2 py-2.5">ĐVT</th>
                <th className="px-2 py-2.5">{isState ? "Mã định mức" : "Quy cách / Hãng – Xuất xứ"}</th>
                <th className="px-2 py-2.5 text-right">{isState ? "ĐG VL" : "ĐG Vật tư"}</th>
                <th className="px-2 py-2.5 text-right">{isState ? "ĐG NC" : "ĐG Nhân công"}</th>
                {isState && <th className="px-2 py-2.5 text-right">ĐG Máy</th>}
                <th className="px-3 py-2.5 text-right">{isState ? "Thành tiền trực tiếp" : "Thành tiền"} (đ)</th>
                <th className="px-3 py-2.5 text-right">Thao tác</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((item) => {
                const draft = drafts[item.id] || getRowDraft(item, quoteType);
                const isSelected = selectedItemId === item.id;
                const isBusy = busyRowId === item.id;
                const canApprove = unitsConfirmed && draft.normCode.trim() !== "" && draft.normCode.trim() !== "UNMAPPED";
                const quantity = toNumber(item.total_qty);
                const machineRate = isState && quantity > 0 ? toNumber(item.machine_cost_state) / quantity : 0;
                const initial = getRowDraft(item, quoteType);
                const amountsChanged = draft.totalQty !== initial.totalQty
                  || draft.matPrice !== initial.matPrice || draft.labPrice !== initial.labPrice;
                const displayedCost = amountsChanged
                  ? (Number(draft.totalQty) || 0) * ((Number(draft.matPrice) || 0) + (Number(draft.labPrice) || 0) + machineRate)
                  : rowTotal(item);

                return (
                  <tr
                    key={item.id}
                    onClick={() => onSelectItem(item)}
                    className={`cursor-pointer transition-colors ${
                      isSelected ? "bg-blue-50/70" : "hover:bg-slate-50"
                    }`}
                  >
                    <td className="max-w-[260px] px-3 py-2.5 align-top">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700">
                          {item.system_category}
                        </span>
                        <span className="font-mono text-[11px] text-slate-500">{item.layer_name}</span>
                        {item.block_name && (
                          <span className="font-mono text-[11px] font-semibold text-slate-700">
                            · {item.sheet_breakdown?.find((sheet) => sheet.outline_source_block)?.outline_source_block ?? item.block_name}
                          </span>
                        )}
                        {item.sheet_breakdown?.some((sheet) => sheet.unclassified_plan_count != null) && (
                          <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[11px] text-amber-900">chưa phân loại</span>
                        )}
                      </div>
                      <div className="mt-1 font-medium text-slate-900">{item.description}</div>
                      {item.project_suppressions?.map((part) => (
                        <div key={`${part.sheet_id}:${part.reason}`} className="mt-1 text-[11px] text-slate-600">
                          {part.label} · {part.count} vị trí {part.reason === "recount_required" ? "chờ tính lại" :
                            part.reason === "discipline" ? "loại theo bộ môn" : "loại do trùng giữa bản vẽ"}
                        </div>
                      ))}
                      {!!item.sheet_breakdown?.length && (
                        <ul className="mt-1 space-y-0.5 text-[11px] text-slate-600" aria-label="Khối lượng theo tờ">
                          {item.sheet_breakdown.map((sheet) => (
                            <li key={sheet.sheet_id}>
                              {sheet.label} · {formatQty(sheet.length_m ?? sheet.count ?? 0)} {sheet.length_m != null ? "m" : item.unit}
                              {!!sheet.saved_count && ` · gộp ${sheet.saved_count} vị trí trùng`}
                              {sheet.unclassified_plan_count != null && <span title={sheet.unclassified_retained_handles?.join(", ")}>
                                {` · giữ ${sheet.unclassified_plan_count} vị trí chưa phân loại`}
                              </span>}
                              {sheet.outline_widths?.map((width) => (
                                <details key={width.width_mm}>
                                  <summary>{width.width_mm} mm · ước tính {formatQty(width.estimated_length_m)} m · {width.retained_outline_count}/{width.raw_outline_count} đường viền</summary>
                                  {width.sources.map((source, index) => <div key={`${source.path}:${index}`}>
                                    {source.path} · độ sâu {source.depth} · {source.width_mm} mm · {formatQty(source.estimated_length_m)} m
                                    {source.duplicate_of && ` · trùng ${source.duplicate_of}`}
                                  </div>)}
                                </details>
                              ))}
                              {sheet.raw_length_m != null && (
                                <div>Gốc {formatQty(sheet.raw_length_m)} m · Gộp {formatQty(sheet.merged_length_m ?? 0)} m ·
                                  Trùng {formatQty(sheet.overlapped_length_m ?? 0)} m · Dùng {sheet.length_rule === "merged" ? "gộp" : "gốc"}</div>
                              )}
                              {!!sheet.dedup_decisions?.length && (
                                <details>
                                  <summary>Vị trí gộp trùng ({sheet.dedup_decisions.length})</summary>
                                  {sheet.dedup_decisions.map((decision) => (
                                    <div key={decision.source_handle}>
                                      {decision.source_handle} → {decision.winner_sheet} ({decision.winner_handle}) · {({
                                        discipline_match: "đúng bộ môn", no_matching_sheet: "thiếu tờ đúng bộ môn",
                                        unknown_device_class: "chưa rõ loại thiết bị",
                                      } as Record<string, string>)[decision.rule]}
                                    </div>
                                  ))}
                                </details>
                              )}
                            </li>
                          ))}
                        </ul>
                      )}
                      {item.schedule_comparison && (
                        <div className={`mt-1 text-[11px] ${item.schedule_comparison.exceeds_threshold || item.schedule_comparison.stale ? "text-amber-800" : "text-slate-600"}`}>
                          {item.schedule_comparison.sheet} · Bảng {item.schedule_comparison.source_value} {item.schedule_comparison.unit}
                          {item.schedule_comparison.handle && ` (${item.schedule_comparison.handle})`}
                          {` · Mặt bằng ${formatQty(item.schedule_comparison.plan_value)} ${item.unit}`}
                          {item.schedule_comparison.difference != null && ` · Chênh ${formatQty(item.schedule_comparison.difference)} ${item.unit}`}
                          {item.schedule_comparison.difference_pct != null && ` (${formatQty(item.schedule_comparison.difference_pct)}%)`}
                          {item.schedule_comparison.exceeds_threshold && ` · Vượt ${item.schedule_comparison.threshold_pct}%`}
                          {item.schedule_comparison.applied && " · Đang dùng số bảng"}
                          {item.schedule_comparison.stale && " · Ô nguồn cần chọn lại"}
                        </div>
                      )}
                      {item.unit_mapping_needs_review && (
                        <p className="mt-1 text-xs font-medium text-amber-800" title={item.ai_reason ?? undefined}>
                          Cần ghép lại định mức do đơn vị CAD khác loại
                        </p>
                      )}
                      {item.calculation_formula && (
                        <div className="mt-0.5 text-[11px] text-slate-400">{item.calculation_formula}</div>
                      )}
                    </td>

                    <td className="whitespace-nowrap px-2 py-2.5 text-right align-top text-[11px] text-slate-600">
                      <div>Ngang: {formatQty(item.horizontal_qty)}</div>
                      <div className={toNumber(item.vertical_qty) > 0 ? "font-semibold text-blue-700" : ""}>
                        Đứng: {formatQty(item.vertical_qty)}
                      </div>
                    </td>

                    <td className="px-2 py-2.5 text-right align-top" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="number"
                        aria-label="Tổng khối lượng"
                        step="0.0001"
                        min="0"
                        value={draft.totalQty}
                        onChange={(e) => updateDraft(item, { totalQty: e.target.value })}
                        className="w-28 rounded border border-slate-300 bg-white px-1.5 py-1 text-right font-semibold text-slate-900 focus:border-blue-500 focus:outline-none"
                      />
                    </td>

                    <td className="px-2 py-2.5 align-top text-slate-700">
                      {item.unit}
                      {isState && item.norm_unit && item.norm_quantity != null && item.norm_unit !== item.unit && (
                        <div className="mt-1 whitespace-nowrap text-[11px] text-slate-500">
                          Áp định mức: {toNumber(item.norm_quantity).toLocaleString("en-US", { maximumFractionDigits: 8 })} × {item.norm_unit}
                        </div>
                      )}
                    </td>

                    {isState ? <td className="px-2 py-2.5 align-top" onClick={(e) => e.stopPropagation()}>
                      <input
                        aria-label="Mã định mức"
                        type="text"
                        list="norm-catalog-options"
                        value={draft.normCode}
                        onChange={(e) => updateDraft(item, { normCode: e.target.value })}
                        className="w-28 rounded border border-slate-300 bg-white px-1.5 py-1 font-mono text-[11px] focus:border-blue-500 focus:outline-none"
                      />
                      <div className="mt-1 flex flex-wrap items-center gap-1">
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                            SOURCE_BADGE[item.mapping_source]
                          }`}
                        >
                          {item.mapping_source}
                        </span>
                        {item.ai_confidence !== null && item.ai_confidence !== undefined && (
                          <span className="text-[10px] text-slate-500">
                            {Math.round(item.ai_confidence * 100)}%
                          </span>
                        )}
                      </div>
                      {item.ai_reason && (
                        <div className="mt-0.5 max-w-[170px] truncate text-[10px] text-slate-400" title={item.ai_reason}>
                          {item.ai_reason}
                        </div>
                      )}
                    </td> : (
                      <td className="space-y-1.5 px-2 py-2.5 align-top" onClick={(event) => event.stopPropagation()}>
                        <input aria-label="Quy cách" placeholder="Quy cách" value={draft.specification}
                          onChange={(event) => updateDraft(item, { specification: event.target.value })}
                          className="block w-36 rounded border border-slate-300 px-1.5 py-1" />
                        <input aria-label="Hãng hoặc xuất xứ" placeholder="Hãng / Xuất xứ" value={draft.brandOrigin} maxLength={255}
                          onChange={(event) => updateDraft(item, { brandOrigin: event.target.value })}
                          className="block w-36 rounded border border-slate-300 px-1.5 py-1" />
                      </td>
                    )}

                    <td className="px-2 py-2.5 text-right align-top" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="number"
                        aria-label={isState ? "Đơn giá vật liệu" : "Đơn giá vật tư"}
                        step="0.01"
                        min="0"
                        value={draft.matPrice}
                        onChange={(e) => updateDraft(item, { matPrice: e.target.value })}
                        className="w-24 rounded border border-slate-300 bg-white px-1.5 py-1 text-right text-slate-800 focus:border-blue-500 focus:outline-none"
                      />
                    </td>

                    <td className="px-2 py-2.5 text-right align-top" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="number"
                        aria-label="Đơn giá nhân công"
                        step="0.01"
                        min="0"
                        value={draft.labPrice}
                        onChange={(e) => updateDraft(item, { labPrice: e.target.value })}
                        className="w-24 rounded border border-slate-300 bg-white px-1.5 py-1 text-right text-slate-800 focus:border-blue-500 focus:outline-none"
                      />
                    </td>

                    {isState && (
                      <td className="whitespace-nowrap px-2 py-2.5 text-right align-top text-slate-700">{formatCurrencyVnd(machineRate)}</td>
                    )}
                    <td className="whitespace-nowrap px-3 py-2.5 text-right align-top font-semibold text-slate-900">
                      {isState && draft.normCode !== initial.normCode ? "—" : formatCurrencyVnd(displayedCost)}
                    </td>

                    <td className="whitespace-nowrap px-3 py-2.5 text-right align-top" onClick={(e) => e.stopPropagation()}>
                      <div className="flex flex-col items-end gap-1">
                        {item.cad_review_required && (
                          <span className="rounded bg-amber-100 px-2 py-1 text-[11px] font-semibold text-amber-800">
                            Cần kiểm tra
                          </span>
                        )}
                        {!!item.cad_review_reasons?.length && (
                          <span className="max-w-48 whitespace-normal text-[11px] text-amber-800">
                            {item.cad_review_reasons[0]}
                          </span>
                        )}
                        <div className="flex gap-1">
                          {draft.dirty && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => handleSave(item)}
                              className="rounded bg-slate-800 px-2 py-1 text-[11px] font-semibold text-white hover:bg-slate-900 disabled:opacity-50"
                            >
                              Lưu
                            </button>
                          )}
                          {isState && <button
                            type="button"
                            disabled={isBusy || !canApprove}
                            title={
                              !unitsConfirmed ? "Xác nhận đơn vị bản vẽ trước khi duyệt" : canApprove
                                ? "Duyệt & lưu vào MappingMemory"
                                : "Chọn mã định mức hợp lệ (không phải UNMAPPED) để duyệt"
                            }
                            onClick={() => handleApprove(item)}
                            className={`rounded px-2 py-1 text-[11px] font-semibold ${
                              item.is_approved
                                ? "bg-emerald-100 text-emerald-800 hover:bg-emerald-200"
                                : "bg-emerald-600 text-white hover:bg-emerald-700"
                            } disabled:opacity-40`}
                          >
                            {item.is_approved ? "✓ Đã duyệt" : "Duyệt"}
                          </button>}
                        </div>
                        <button
                          type="button"
                          onClick={() => onOpenKbForRow(item)}
                          className="rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 hover:bg-amber-100"
                        >
                          Lấy giá từ KB
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
