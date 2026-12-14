"use client";

import { useEffect, useState } from "react";
import { CadWarningsPanel } from "@/components/CadWarningsPanel";
import {
  toNumber,
  type DrawingStatus,
  type DrawingStatusRead,
  type ElevationConfigUpdate,
  type ParsePreviewResult,
  type ProjectRead,
} from "@/lib/types";

interface DrawingSidebarProps {
  project: ProjectRead | null;
  drawings: DrawingStatusRead[];
  activeDrawing: DrawingStatusRead | null;
  onSelectDrawing: (drawingId: string) => void;
  onUploadDrawing: (floorName: string, file: File) => Promise<void>;
  onUpdateElevations: (payload: ElevationConfigUpdate) => Promise<void>;
  onParsePreview: (file: File) => Promise<ParsePreviewResult>;
  uploading: boolean;
  updatingElevations: boolean;
}

const STATUS_BADGE_MAP: Record<DrawingStatus, string> = {
  PENDING: "bg-slate-100 text-slate-700",
  CONVERTING: "bg-amber-100 text-amber-800",
  PARSING: "bg-amber-100 text-amber-800",
  PARSED: "bg-sky-100 text-sky-800",
  MAPPING: "bg-indigo-100 text-indigo-800",
  MAPPED: "bg-indigo-100 text-indigo-800",
  CALCULATED: "bg-emerald-100 text-emerald-800",
  FAILED: "bg-red-100 text-red-700",
};

const STATUS_LABEL: Record<DrawingStatus, string> = {
  PENDING: "Đang chờ",
  CONVERTING: "Đang chuyển đổi",
  PARSING: "Đang bóc tách",
  PARSED: "Đã đọc CAD",
  MAPPING: "Đang ghép mã",
  MAPPED: "Đã ghép mã",
  CALCULATED: "Đã tính BOQ",
  FAILED: "Có lỗi",
};

export function DrawingSidebar({
  project,
  drawings,
  activeDrawing,
  onSelectDrawing,
  onUploadDrawing,
  onUpdateElevations,
  onParsePreview,
  uploading,
  updatingElevations,
}: DrawingSidebarProps) {
  const [floorName, setFloorName] = useState("Tầng 1");
  const [cadFile, setCadFile] = useState<File | null>(null);

  const [ceilingHeight, setCeilingHeight] = useState("3.2");
  const [fixtureHeight, setFixtureHeight] = useState("2.8");
  const [switchHeight, setSwitchHeight] = useState("1.4");
  const [socketHeight, setSocketHeight] = useState("0.4");
  const [panelHeight, setPanelHeight] = useState("1.6");

  const [previewing, setPreviewing] = useState(false);
  const [previewResult, setPreviewResult] = useState<ParsePreviewResult | null>(null);
  const [previewError, setPreviewError] = useState("");

  useEffect(() => {
    if (activeDrawing?.elevation_config) {
      const cfg = activeDrawing.elevation_config;
      if (cfg.ceiling_height_m !== undefined) setCeilingHeight(String(toNumber(cfg.ceiling_height_m)));
      if (cfg.fixture_mounting_height_m !== undefined) {
        setFixtureHeight(String(toNumber(cfg.fixture_mounting_height_m)));
      }
      if (cfg.switch_height_m !== undefined) setSwitchHeight(String(toNumber(cfg.switch_height_m)));
      if (cfg.socket_height_m !== undefined) setSocketHeight(String(toNumber(cfg.socket_height_m)));
      if (cfg.panel_height_m !== undefined) setPanelHeight(String(toNumber(cfg.panel_height_m)));
    } else if (project) {
      setCeilingHeight(String(toNumber(project.default_ceiling_height_m) || 3.2));
      setSwitchHeight(String(toNumber(project.default_switch_height_m) || 1.4));
      setSocketHeight(String(toNumber(project.default_socket_height_m) || 0.4));
      setPanelHeight(String(toNumber(project.default_panel_height_m) || 1.6));
    }
  }, [activeDrawing, project]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cadFile || !project) return;
    await onUploadDrawing(floorName.trim() || "Tầng 1", cadFile);
  };

  const handleQuickPreview = async () => {
    if (!cadFile) return;
    setPreviewing(true);
    setPreviewError("");
    setPreviewResult(null);
    try {
      const res = await onParsePreview(cadFile);
      setPreviewResult(res);
    } catch (err) {
      setPreviewError(err instanceof Error ? err.message : "Kiểm tra bản vẽ thất bại.");
    } finally {
      setPreviewing(false);
    }
  };

  const handleSaveElevations = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeDrawing) return;
    await onUpdateElevations({
      ceiling_height_m: Number(ceilingHeight) || 3.2,
      fixture_mounting_height_m: Number(fixtureHeight) || 2.8,
      switch_height_m: Number(switchHeight) || 1.4,
      socket_height_m: Number(socketHeight) || 0.4,
      panel_height_m: Number(panelHeight) || 1.6,
      recalculate_immediately: true,
    });
  };

  return (
    <aside className="space-y-4">
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="mb-3 text-base font-bold text-slate-900">Bản vẽ CAD</h2>

        <form onSubmit={handleUpload} className="space-y-3">
          <div>
            <label htmlFor="drawing-floor" className="mb-1 block text-xs font-medium text-slate-600">Tầng hoặc khu vực</label>
            <input
              id="drawing-floor"
              type="text"
              value={floorName}
              onChange={(e) => setFloorName(e.target.value)}
              placeholder="Tầng 1"
              className="w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="drawing-file" className="mb-1 block text-xs font-medium text-slate-600">File bản vẽ (.dxf hoặc .dwg)</label>
            <input
              id="drawing-file"
              type="file"
              accept=".dxf,.dwg"
              onChange={(e) => setCadFile(e.target.files?.[0] || null)}
              className="block w-full text-xs text-slate-700 file:mr-3 file:rounded file:border-0 file:bg-blue-50 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-blue-700 hover:file:bg-blue-100"
            />
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="submit"
              disabled={!project || !cadFile || uploading}
              className="flex-1 rounded-md bg-blue-600 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {uploading ? "Đang tải lên…" : "Tải lên và bóc BOQ"}
            </button>
            <button
              type="button"
              onClick={handleQuickPreview}
              disabled={!cadFile || previewing}
              title="Kiểm tra nhanh bản vẽ trước khi lưu"
              className="rounded-md border border-slate-300 bg-slate-50 px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
            >
              {previewing ? "Đang đọc…" : "Kiểm tra CAD"}
            </button>
          </div>
        </form>

        {drawings.length > 0 && (
          <div className="mt-4 border-t border-slate-100 pt-3">
            <label htmlFor="drawing-select" className="mb-1 block text-xs font-medium text-slate-600">
              Bản vẽ trong dự án
            </label>
            <select
              id="drawing-select"
              value={activeDrawing?.id || ""}
              onChange={(e) => onSelectDrawing(e.target.value)}
              className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
            >
              {drawings.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.floor_name} · {d.filename}
                </option>
              ))}
            </select>
          </div>
        )}

        {activeDrawing && (
          <div className="mt-3 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-slate-700 truncate">{activeDrawing.filename}</span>
              <span
                className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                  STATUS_BADGE_MAP[activeDrawing.status]
                }`}
              >
                {STATUS_LABEL[activeDrawing.status]}
              </span>
            </div>
            <p className="mt-1 text-slate-500">
              Tầng: <span className="font-medium text-slate-700">{activeDrawing.floor_name}</span> · Scale:{" "}
              <span className="font-mono">{toNumber(activeDrawing.unit_scale_to_m)}</span>
            </p>
            {activeDrawing.status !== "CALCULATED" && activeDrawing.status !== "FAILED" && (
              <p className="mt-1.5 text-[11px] text-blue-600 animate-pulse">
                Trạng thái sẽ tự cập nhật khi xử lý xong.
              </p>
            )}
            {activeDrawing.error_message && (
              <p className="mt-1.5 rounded bg-red-50 p-2 text-[11px] text-red-700">
                {activeDrawing.error_message}
              </p>
            )}
          </div>
        )}
      </section>

      {activeDrawing && <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="mb-3 text-base font-bold text-slate-900">Cao độ tính đoạn đứng (m)</h2>
        <form onSubmit={handleSaveElevations} className="space-y-2.5">
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-600">Cao độ trần</label>
              <input
                type="number"
                step="0.1"
                min="0"
                max="20"
                value={ceilingHeight}
                onChange={(e) => setCeilingHeight(e.target.value)}
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-600">Cao độ đèn</label>
              <input
                type="number"
                step="0.1"
                min="0"
                max="20"
                value={fixtureHeight}
                onChange={(e) => setFixtureHeight(e.target.value)}
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-600">Công tắc</label>
              <input
                type="number"
                step="0.1"
                min="0"
                max="5"
                value={switchHeight}
                onChange={(e) => setSwitchHeight(e.target.value)}
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-600">Ổ cắm</label>
              <input
                type="number"
                step="0.1"
                min="0"
                max="5"
                value={socketHeight}
                onChange={(e) => setSocketHeight(e.target.value)}
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
            </div>
            <div className="col-span-2">
              <label className="mb-1 block text-[11px] font-medium text-slate-600">Tủ điện (Panel)</label>
              <input
                type="number"
                step="0.1"
                min="0"
                max="5"
                value={panelHeight}
                onChange={(e) => setPanelHeight(e.target.value)}
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={!activeDrawing || updatingElevations}
            className="w-full rounded-md bg-slate-800 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-900 disabled:opacity-50"
          >
            {updatingElevations ? "Đang cập nhật..." : "Cập nhật & Tính lại đoạn đứng"}
          </button>
        </form>
      </section>}

      {previewError && <p role="alert" className="rounded-md bg-red-50 p-3 text-xs text-red-800">{previewError}</p>}
      {previewResult && (
        <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-xs font-bold text-slate-800">
              Preview nhanh: {previewResult.filename}
            </h3>
            <button
              type="button"
              onClick={() => setPreviewResult(null)}
              className="text-[11px] text-slate-500 hover:text-slate-700"
            >
              Đóng
            </button>
          </div>
          <div className="space-y-2 text-xs">
            <CadWarningsPanel warnings={previewResult.warnings ?? []} />
            <div className="font-semibold text-slate-600">
              Blocks ({previewResult.blocks.length})
            </div>
            {previewResult.blocks.map((b, i) => (
              <div key={i} className="flex justify-between rounded bg-slate-50 px-2 py-1">
                <span className="truncate font-mono text-[11px]">{b.block_name}</span>
                <span className="font-semibold">{b.quantity_count}</span>
              </div>
            ))}
            <div className="pt-1 font-semibold text-slate-600">
              Polylines ({previewResult.polylines.length})
            </div>
            {previewResult.polylines.map((p, i) => (
              <div key={i} className="flex justify-between rounded bg-slate-50 px-2 py-1">
                <span className="truncate font-mono text-[11px]">{p.layer_name}</span>
                <span className="font-semibold">{p.total_length_m.toFixed(2)}m</span>
              </div>
            ))}
          </div>
        </section>
      )}
    </aside>
  );
}
