"use client";

import { useEffect, useState } from "react";
import {
  formatCurrencyVnd,
  type BoqItemRead,
  type HistoricalQuoteRead,
  type HistoricalQuoteSearchItem,
  type HistoricalQuoteStatus,
  type QuoteType,
} from "@/lib/types";

interface KbDrawerProps {
  open: boolean;
  onClose: () => void;
  selectedBoqItem: BoqItemRead | null;
  projectQuoteType: QuoteType;
  crossSearch: boolean;
  onCrossSearchChange: (value: boolean) => void;
  initialQuery: string;
  quotes: HistoricalQuoteRead[];
  searchResults: HistoricalQuoteSearchItem[];
  searching: boolean;
  uploadingQuote: boolean;
  applyingKbId: string | null;
  onSearch: (query: string, filterType: QuoteType | "ALL") => Promise<void>;
  onUploadQuote: (params: {
    projectName: string;
    provinceCode: string;
    quoteDate: string;
    status: HistoricalQuoteStatus;
    quoteType: QuoteType;
    file: File;
  }) => Promise<void>;
  onApplyKbItem: (boqItemId: string, kbItemId: string) => Promise<void>;
}

export function KbDrawer({
  open,
  onClose,
  selectedBoqItem,
  projectQuoteType,
  crossSearch,
  onCrossSearchChange,
  initialQuery,
  quotes,
  searchResults,
  searching,
  uploadingQuote,
  applyingKbId,
  onSearch,
  onUploadQuote,
  onApplyKbItem,
}: KbDrawerProps) {
  const [query, setQuery] = useState("");
  const [showUpload, setShowUpload] = useState(false);

  const [kbProjectName, setKbProjectName] = useState("Báo giá tham khảo M&E");
  const [kbProvinceCode, setKbProvinceCode] = useState("79");
  const [kbDate, setKbDate] = useState(new Date().toISOString().slice(0, 10));
  const [kbStatus, setKbStatus] = useState<HistoricalQuoteStatus>("REFERENCE");
  const [kbQuoteType, setKbQuoteType] = useState<QuoteType>(projectQuoteType);
  const [kbFile, setKbFile] = useState<File | null>(null);

  useEffect(() => {
    if (initialQuery) {
      setQuery(initialQuery);
    }
  }, [initialQuery]);

  useEffect(() => {
    setKbQuoteType(projectQuoteType);
  }, [projectQuoteType]);

  if (!open) return null;

  const filterType = crossSearch ? "ALL" : projectQuoteType;
  const visibleQuotes = quotes.filter((quote) => crossSearch || quote.quote_type === projectQuoteType);

  const handleSearchSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    await onSearch(query.trim(), filterType);
  };

  const handleUploadSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!kbFile || !kbProjectName.trim()) return;
    await onUploadQuote({
      projectName: kbProjectName.trim(),
      provinceCode: kbProvinceCode.trim() || "79",
      quoteDate: kbDate,
      status: kbStatus,
      quoteType: kbQuoteType,
      file: kbFile,
    });
    setKbFile(null);
    setShowUpload(false);
  };

  return (
    <aside className="flex h-full flex-col rounded-lg border border-slate-200 bg-white shadow-sm">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
        <div>
          <h2 className="text-sm font-bold text-slate-900">Kho báo giá cũ (KB)</h2>
          <p className="text-[11px] text-slate-500">Đối chiếu đơn giá lịch sử</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowUpload((v) => !v)}
            className="rounded border border-slate-300 bg-slate-50 px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
          >
            {showUpload ? "Đóng form" : "+ Upload Excel"}
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded px-2 py-1 text-xs text-slate-500 hover:bg-slate-100"
          >
            ✕
          </button>
        </div>
      </div>

      {selectedBoqItem ? (
        <div className="border-b border-amber-200 bg-amber-50/70 px-4 py-2.5 text-xs">
          <div className="text-[11px] font-semibold text-amber-900">Dòng BOQ đang chọn để áp giá:</div>
          <div className="mt-0.5 font-medium text-slate-900 line-clamp-2">{selectedBoqItem.description}</div>
          <div className="mt-0.5 text-[11px] text-slate-600">
            Layer: <span className="font-mono">{selectedBoqItem.layer_name}</span> · KL:{" "}
            <strong>{selectedBoqItem.total_qty}</strong> {selectedBoqItem.unit}
          </div>
        </div>
      ) : (
        <div className="border-b border-slate-100 bg-slate-50 px-4 py-2 text-[11px] text-slate-500">
          Chọn 1 dòng trong bảng BOQ (hoặc bấm <strong>Lấy giá từ KB</strong>) để áp dụng đơn giá.
        </div>
      )}

      {showUpload && (
        <form onSubmit={handleUploadSubmit} className="space-y-2.5 border-b border-slate-200 bg-slate-50 p-4 text-xs">
          <div className="font-semibold text-slate-800">Upload file Excel báo giá cũ (.xlsx / .xlsm / .xls)</div>
          <div>
            <label className="mb-1 block text-[11px] text-slate-600">Tên dự án nguồn</label>
            <input
              type="text"
              required
              value={kbProjectName}
              onChange={(e) => setKbProjectName(e.target.value)}
              className="w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block text-[11px] text-slate-600">Loại báo giá</label>
              <select
                value={kbQuoteType}
                onChange={(e) => setKbQuoteType(e.target.value as QuoteType)}
                className="w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
              >
                <option value="PRIVATE">Tư nhân</option>
                <option value="STATE">Nhà nước</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-600">Trạng thái thầu</label>
              <select
                value={kbStatus}
                onChange={(e) => setKbStatus(e.target.value as HistoricalQuoteStatus)}
                className="w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
              >
                <option value="WON">WON (Trúng thầu)</option>
                <option value="REFERENCE">REFERENCE (Tham khảo)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-600">Ngày báo giá</label>
              <input
                type="date"
                required
                value={kbDate}
                onChange={(e) => setKbDate(e.target.value)}
                className="w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-600">Mã tỉnh</label>
              <input
                type="text"
                value={kbProvinceCode}
                onChange={(e) => setKbProvinceCode(e.target.value)}
                className="w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
              />
            </div>
          </div>
          <div>
            <input
              type="file"
              accept=".xlsx,.xlsm,.xls"
              onChange={(e) => setKbFile(e.target.files?.[0] || null)}
              className="block w-full text-xs text-slate-700 file:mr-2 file:rounded file:border-0 file:bg-amber-100 file:px-2.5 file:py-1 file:text-xs file:font-semibold file:text-amber-800"
            />
          </div>
          <button
            type="submit"
            disabled={!kbFile || uploadingQuote}
            className="w-full rounded bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-50"
          >
            {uploadingQuote ? "Đang upload..." : "Tải lên & Index vào KB"}
          </button>
        </form>
      )}

      <div className="border-b border-slate-200 p-3">
        <form onSubmit={handleSearchSubmit} className="space-y-2">
          <div className="flex gap-1.5">
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Tìm đèn LED, ổ cắm, dây PVC..."
              className="flex-1 rounded border border-slate-300 px-2.5 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={!query.trim() || searching}
              className="rounded bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {searching ? "..." : "Tìm"}
            </button>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-medium text-slate-700">
              {crossSearch ? "Cả hai nguồn" : projectQuoteType === "STATE" ? "Nguồn Nhà nước" : "Nguồn Tư nhân"}
            </span>
            <label className="flex cursor-pointer items-center gap-1.5 text-slate-700">
              <input type="checkbox" checked={crossSearch} className="accent-blue-700" onChange={(event) => {
                const enabled = event.target.checked;
                onCrossSearchChange(enabled);
                const term = query.trim();
                if (term) void onSearch(term, enabled ? "ALL" : projectQuoteType);
              }} />
              Tra chéo
            </label>
          </div>
        </form>
      </div>

      <div className="flex-1 space-y-2.5 overflow-y-auto p-3">
        {searchResults.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-400">
            Nhập từ khóa để tìm đơn giá tương tự từ các báo giá cũ.
          </div>
        ) : (
          searchResults.map((kb) => (
            <div key={kb.id} className="rounded-md border border-slate-200 p-3 text-xs hover:border-blue-300">
              <div className="flex flex-wrap items-center justify-between gap-1">
                <div className="flex flex-wrap items-center gap-1">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                      kb.quote_type === "STATE"
                        ? "bg-blue-100 text-blue-800"
                        : "bg-emerald-100 text-emerald-800"
                    }`}
                  >
                    {kb.quote_type === "STATE" ? "Nhà nước" : "Tư nhân"}
                  </span>
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                    {kb.quote_status}
                  </span>
                  {kb.is_outdated && (
                    <span className="rounded bg-red-100 px-1.5 py-0.5 text-[10px] font-semibold text-red-700">
                      ⚠ Cũ &gt; 180 ngày
                    </span>
                  )}
                </div>
                <span className="text-[11px] font-semibold text-slate-500">
                  Khớp {Math.round(kb.similarity_score * 100)}%
                </span>
              </div>

              <div className="mt-1.5 font-semibold text-slate-900">{kb.item_name}</div>
              {(kb.specification || kb.brand_origin) && (
                <div className="mt-0.5 text-[11px] text-slate-600">
                  {[kb.specification, kb.brand_origin].filter(Boolean).join(" · ")}
                </div>
              )}
              <div className="mt-1 text-[11px] text-slate-500">
                Dự án: {kb.project_name} ({kb.quote_date}) · ĐVT: {kb.unit || "-"}
              </div>

              <div className="mt-2 flex items-center justify-between rounded bg-slate-50 px-2 py-1.5">
                <div className="text-[11px]">
                  <div>
                    VL: <strong>{formatCurrencyVnd(kb.material_unit_price)} đ</strong>
                  </div>
                  <div>
                    NC: <strong>{formatCurrencyVnd(kb.labor_unit_price)} đ</strong>
                  </div>
                </div>
                <button
                  type="button"
                  disabled={!selectedBoqItem || applyingKbId === kb.id}
                  onClick={() => selectedBoqItem && onApplyKbItem(selectedBoqItem.id, kb.id)}
                  className="rounded bg-amber-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-amber-700 disabled:opacity-40"
                >
                  {applyingKbId === kb.id ? "Đang áp..." : "Áp dụng giá"}
                </button>
              </div>
            </div>
          ))
        )}

        {visibleQuotes.length > 0 && (
          <div className="border-t border-slate-200 pt-3">
            <div className="mb-1.5 text-[11px] font-semibold text-slate-600">
              File báo giá đã nạp ({visibleQuotes.length})
            </div>
            <div className="space-y-1">
              {visibleQuotes.slice(0, 6).map((q) => (
                <div
                  key={q.id}
                  className="flex items-center justify-between rounded bg-slate-50 px-2 py-1 text-[11px]"
                >
                  <span className="truncate pr-2 text-slate-700">
                    {q.project_name} ({q.quote_type === "STATE" ? "Nhà nước" : "Tư nhân"})
                  </span>
                  <span
                    className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                      q.ingest_status === "COMPLETED"
                        ? "bg-emerald-100 text-emerald-700"
                        : q.ingest_status === "FAILED"
                        ? "bg-red-100 text-red-700"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {q.ingest_status}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
