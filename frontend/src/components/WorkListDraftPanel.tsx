"use client";

import { useEffect, useState } from "react";
import { draftWorkListPath, exportWorkListDraft, requestJson } from "@/lib/api";
import { formatCurrencyVnd } from "@/lib/types";

interface DraftSummary {
  amount: string | null;
  billable: number;
  priced: number;
  pending_quantity: number;
  pending_price: number;
  review: number;
  drawings_pending: number;
  drawings_failed: number;
}

export function WorkListDraftPanel({ projectId, sheets, revision, cadRevision, defaultOpen = false }: {
  projectId: string;
  sheets: string[];
  revision: number;
  cadRevision: unknown;
  defaultOpen?: boolean;
}) {
  const [showSummary, setShowSummary] = useState(defaultOpen);
  const [summary, setSummary] = useState<DraftSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState("");
  const path = draftWorkListPath(projectId, sheets);
  const hasScope = sheets.length > 0;

  useEffect(() => {
    if (!showSummary || !hasScope) {
      setSummary(null);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setSummary(null);
    requestJson<{ summary: DraftSummary }>(path, { signal: controller.signal })
      .then((draft) => { if (!controller.signal.aborted) setSummary(draft.summary); })
      .catch((err) => {
        if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Không tính được bản nháp.");
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [path, hasScope, showSummary, revision, cadRevision]);

  async function download() {
    setDownloading(true);
    setError("");
    try {
      await exportWorkListDraft(projectId, sheets);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không tải được bản nháp.");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-slate-900">Nháp khối lượng và báo giá</h3>
          <p className="mt-1 text-xs text-slate-600">
            {hasScope ? `Phạm vi đang chọn · ${sheets.length} sheet. Dòng thiếu khối lượng hoặc giá được để trống.`
              : "Chọn sheet trong phần phạm vi bên dưới để lập nháp."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={!hasScope} onClick={() => setShowSummary(!showSummary)}
            className="rounded-md border border-blue-200 bg-white px-3 py-2 text-xs font-semibold text-blue-900 disabled:opacity-50">
            {showSummary ? "Ẩn tổng nháp" : "Xem tổng dự kiến"}
          </button>
          <button type="button" disabled={!hasScope || downloading} onClick={() => void download()}
            className="rounded-md bg-blue-700 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50">
            {downloading ? "Đang xuất…" : "Tải Excel nháp"}
          </button>
        </div>
      </div>
      {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}
      {loading && <p role="status" className="mt-2 text-xs text-slate-600">Đang tính bản nháp…</p>}
      {summary && (
        <div className="mt-3 rounded-lg bg-white p-3" role="status">
          <p className="text-sm text-slate-700">
            Tạm tính trước thuế và chi phí gián tiếp{" "}
            <strong className="ml-1 text-slate-900">
              {summary.amount === null ? "Chưa đủ dữ liệu" : `${formatCurrencyVnd(summary.amount)} đ`}
            </strong>
          </p>
          <p className="mt-1 text-xs text-slate-600">
            {summary.priced}/{summary.billable} dòng tính được tiền · {summary.pending_quantity} thiếu KL · {summary.pending_price} thiếu giá · {summary.review} cần kiểm tra
          </p>
          {(summary.drawings_pending > 0 || summary.drawings_failed > 0) && (
            <p className="mt-1 text-xs font-medium text-amber-800">
              {summary.drawings_pending} bản vẽ đang xử lý · {summary.drawings_failed} bản vẽ có lỗi
            </p>
          )}
        </div>
      )}
    </section>
  );
}
