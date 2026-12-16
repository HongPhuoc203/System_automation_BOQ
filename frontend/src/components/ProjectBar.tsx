"use client";

import { useRef, useState, type FormEvent } from "react";
import type { ProjectCreate, ProjectModeUpdate, ProjectRead, QuoteType } from "@/lib/types";

const MODES = {
  STATE: {
    label: "Nhà nước",
    description: "Định mức TT 38/2026/TT-BXD, đơn giá theo tỉnh và ngày áp giá. Tính vật liệu, nhân công, máy thi công, chi phí gián tiếp và VAT.",
    exportLabel: "Xuất Dự toán Nhà nước (3 sheet)",
    selectedStyle: "border-blue-500 bg-blue-50 ring-1 ring-blue-500",
    primaryStyle: "bg-blue-700 hover:bg-blue-800",
  },
  PRIVATE: {
    label: "Tư nhân",
    description: "Đơn giá thị trường và kho báo giá cũ. Theo dõi quy cách, hãng, xuất xứ, đơn giá vật tư và nhân công.",
    exportLabel: "Xuất Báo giá Tư nhân (2 sheet)",
    selectedStyle: "border-emerald-600 bg-emerald-50 ring-1 ring-emerald-600",
    primaryStyle: "bg-emerald-700 hover:bg-emerald-800",
  },
} satisfies Record<QuoteType, Record<string, string>>;

const inputStyle = "mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none focus:ring-1 focus:ring-blue-600";
const secondaryButton = "rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50";

interface ProjectBarProps {
  projects: ProjectRead[];
  selectedProject: ProjectRead | null;
  onBackToHub?: () => void;
  onSelectProject: (projectId: string) => void;
  onCreateProject: (payload: ProjectCreate) => Promise<void>;
  onDeleteProject: (project: ProjectRead) => void;
  deletingProjectId: string | null;
  onUpdateProjectMode: (projectId: string, payload: ProjectModeUpdate) => Promise<void>;
  onSeedNorms: () => Promise<void>;
  onExportExcel: (outputType: QuoteType) => Promise<void>;
  onToggleKbDrawer: () => void;
  kbOpen: boolean;
  seedingNorms: boolean;
  exportDisabled?: boolean;
  exportingType: QuoteType | null;
}

export function ProjectBar({
  projects,
  selectedProject,
  onBackToHub,
  onSelectProject,
  onCreateProject,
  onDeleteProject,
  deletingProjectId,
  onUpdateProjectMode,
  onSeedNorms,
  onExportExcel,
  onToggleKbDrawer,
  kbOpen,
  seedingNorms,
  exportDisabled = false,
  exportingType,
}: ProjectBarProps) {
  const [showCreate, setShowCreate] = useState(false);
  const [creating, setCreating] = useState(false);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [quoteType, setQuoteType] = useState<QuoteType>("STATE");
  const [provinceCode, setProvinceCode] = useState("");
  const [pricingDate, setPricingDate] = useState("");

  const modeDialog = useRef<HTMLDialogElement>(null);
  const [switchTarget, setSwitchTarget] = useState<QuoteType>("PRIVATE");
  const [switching, setSwitching] = useState(false);
  const [switchError, setSwitchError] = useState("");
  const [switchProvince, setSwitchProvince] = useState("");
  const [switchDate, setSwitchDate] = useState("");
  const activeMode = selectedProject?.quote_type;
  const otherMode = activeMode === "STATE" ? "PRIVATE" : "STATE";

  const handleCreate = async (event: FormEvent) => {
    event.preventDefault();
    const province = provinceCode.trim();
    if (!code.trim() || !name.trim() || (quoteType === "STATE" && (!province || !pricingDate))) return;
    setCreating(true);
    try {
      await onCreateProject({
        code: code.trim(),
        name: name.trim(),
        quote_type: quoteType,
        province_code: quoteType === "STATE" ? province : undefined,
        pricing_date: quoteType === "STATE" ? pricingDate : undefined,
      });
      setShowCreate(false);
      setCode("");
      setName("");
    } catch {
      // The workspace displays the API error.
    } finally {
      setCreating(false);
    }
  };

  const openModeDialog = () => {
    if (!selectedProject) return;
    setSwitchTarget(otherMode);
    setSwitchProvince(selectedProject.province_code);
    setSwitchDate(selectedProject.pricing_date);
    setSwitchError("");
    modeDialog.current?.showModal();
  };

  const handleSwitch = async (event: FormEvent) => {
    event.preventDefault();
    if (!selectedProject || switching) return;
    const province = switchProvince.trim();
    if (switchTarget === "STATE" && (!province || !switchDate)) return;
    setSwitching(true);
    setSwitchError("");
    try {
      await onUpdateProjectMode(selectedProject.id, {
        quote_type: switchTarget,
        province_code: switchTarget === "STATE" ? province : undefined,
        pricing_date: switchTarget === "STATE" ? switchDate : undefined,
      });
      modeDialog.current?.close();
    } catch (error) {
      setSwitchError(error instanceof Error ? error.message : "Không đổi được chế độ dự án.");
    } finally {
      setSwitching(false);
    }
  };

  return (
    <header className="border-b border-slate-200 bg-white px-4 py-4 shadow-sm sm:px-6">
      <div className="mx-auto max-w-[1680px] space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex flex-wrap items-end gap-3">
            <div className="flex items-center gap-3 pr-2">
              {onBackToHub && (
                <button
                  type="button"
                  onClick={onBackToHub}
                  className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                >
                  ← Danh sách dự án
                </button>
              )}
              <span aria-hidden="true" className="grid h-10 w-10 place-items-center rounded-xl bg-[#11253c] font-mono text-[10px] font-bold text-white">M&amp;E</span>
              <div>
                <p className="text-lg font-bold tracking-tight text-slate-900">ME-BOQ</p>
                <p className="text-xs text-slate-600">Dự toán cơ điện</p>
              </div>
            </div>
            <label className="block min-w-48 text-xs font-semibold text-slate-600">
              Dự án đang mở
              <select value={selectedProject?.id || ""} onChange={(event) => onSelectProject(event.target.value)}
                className={inputStyle + " max-w-xs"}>
                {!selectedProject && <option value="" disabled>Chọn dự án</option>}
                {projects.map((project) => (
                  <option key={project.id} value={project.id} disabled={deletingProjectId === project.id}>
                    {project.code} · {project.name}
                  </option>
                ))}
              </select>
            </label>
            <button type="button" aria-expanded={showCreate} aria-controls="create-project" onClick={() => setShowCreate(!showCreate)} className={secondaryButton}>
              {showCreate ? "Đóng biểu mẫu" : "+ Tạo dự án"}
            </button>
            {selectedProject && (
              <button type="button" onClick={() => onDeleteProject(selectedProject)} disabled={deletingProjectId !== null}
                className="rounded-lg border border-red-200 bg-white px-3 py-2 text-xs font-semibold text-red-700 hover:bg-red-50 disabled:opacity-50">
                {deletingProjectId === selectedProject.id ? "Đang xóa…" : "Xóa dự án"}
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {activeMode === "STATE" && (
              <button type="button" onClick={onSeedNorms} disabled={seedingNorms} className={secondaryButton}>
                {seedingNorms ? "Đang nạp…" : "Nạp định mức mẫu"}
              </button>
            )}
            <button type="button" onClick={onToggleKbDrawer} aria-expanded={kbOpen} className={secondaryButton}>
              {kbOpen ? "Đóng kho báo giá" : "Kho báo giá cũ"}
            </button>
            {activeMode && (
              <div className="flex items-stretch">
                <button type="button" onClick={() => onExportExcel(activeMode)} disabled={exportDisabled || exportingType !== null}
                  className={`rounded-l-lg px-3 py-2 text-xs font-semibold text-white disabled:opacity-50 ${MODES[activeMode].primaryStyle}`}>
                  {exportingType === activeMode ? "Đang xuất…" : MODES[activeMode].exportLabel}
                </button>
                <details className="relative">
                  <summary aria-label="Các định dạng Excel khác"
                    className={`flex h-full cursor-pointer list-none items-center rounded-r-lg border-l border-white/30 px-3 text-white ${MODES[activeMode].primaryStyle} ${exportDisabled ? "pointer-events-none opacity-50" : ""}`}>
                    <span aria-hidden="true">▾</span>
                  </summary>
                  <div className="absolute right-0 z-20 mt-2 w-64 rounded-lg border border-slate-200 bg-white p-1 shadow-lg">
                    <button type="button" disabled={exportDisabled || exportingType !== null}
                      onClick={(event) => {
                        event.currentTarget.closest("details")?.removeAttribute("open");
                        void onExportExcel(otherMode);
                      }}
                      className="w-full rounded-md px-3 py-2 text-left text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50">
                      {MODES[otherMode].exportLabel}
                    </button>
                  </div>
                </details>
              </div>
            )}
          </div>
        </div>

        {activeMode && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
              <span className="font-semibold">Chế độ dự toán</span>
              {activeMode === "STATE" && selectedProject && (
                <span>· Tỉnh {selectedProject.province_code} · Áp giá {selectedProject.pricing_date.split("-").reverse().join("/")}</span>
              )}
            </div>
            <div role="group" aria-label="Chế độ dự toán" className="flex gap-1 rounded-lg border border-slate-200 bg-white p-1">
              {(["STATE", "PRIVATE"] as const).map((mode) => (
                <button key={mode} type="button" aria-pressed={activeMode === mode}
                  onClick={activeMode === mode ? undefined : openModeDialog}
                  className={`rounded-md px-3 py-1.5 text-xs font-semibold ${activeMode === mode
                    ? `${MODES[mode].primaryStyle} text-white`
                    : "text-slate-600 hover:bg-slate-100"}`}>
                  {MODES[mode].label}
                </button>
              ))}
            </div>
          </div>
        )}

        {showCreate && (
          <form id="create-project" onSubmit={handleCreate} className="space-y-4 rounded-xl border border-slate-200 bg-slate-50 p-4">
            <fieldset>
              <legend className="mb-2 text-sm font-bold text-slate-900">Chọn hướng dự toán</legend>
              <div className="grid gap-3 sm:grid-cols-2">
                {(["STATE", "PRIVATE"] as const).map((mode) => (
                  <label key={mode} className={`flex cursor-pointer items-start gap-3 rounded-xl border p-4 transition-colors
                    ${quoteType === mode ? MODES[mode].selectedStyle : "border-slate-200 bg-white hover:border-slate-400"}`}>
                    <input type="radio" name="quote-type" checked={quoteType === mode} onChange={() => setQuoteType(mode)}
                      className={`mt-1 h-4 w-4 shrink-0 ${mode === "STATE" ? "accent-blue-700" : "accent-emerald-700"}`} />
                    <span>
                      <span className="block text-sm font-bold text-slate-900">Dự án {MODES[mode].label}</span>
                      <span className="mt-1 block text-xs leading-relaxed text-slate-600">{MODES[mode].description}</span>
                      <span className="mt-2 block text-xs font-semibold text-slate-800">Excel {mode === "STATE" ? "3" : "2"} sheet</span>
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <label className="text-xs font-semibold text-slate-700">Mã dự án
                <input required pattern=".*\S.*" value={code} onChange={(event) => setCode(event.target.value)} className={inputStyle} placeholder="PRJ-2026-001" />
              </label>
              <label className="text-xs font-semibold text-slate-700">Tên dự án
                <input required pattern=".*\S.*" value={name} onChange={(event) => setName(event.target.value)} className={inputStyle} placeholder="Tên công trình" />
              </label>
              {quoteType === "STATE" && (
                <PricingFields province={provinceCode} date={pricingDate} onProvince={setProvinceCode} onDate={setPricingDate} />
              )}
            </div>
            <button type="submit" disabled={creating}
              className={`rounded-lg px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 ${MODES[quoteType].primaryStyle}`}>
              {creating ? "Đang tạo…" : "Tạo dự án"}
            </button>
          </form>
        )}
      </div>

      <dialog ref={modeDialog} aria-labelledby="switch-mode-title"
        onCancel={(event) => { if (switching) event.preventDefault(); }}
        className="w-[calc(100%-2rem)] max-w-md rounded-xl border border-slate-200 p-0 shadow-xl backdrop:bg-slate-900/50">
        <form onSubmit={handleSwitch} className="space-y-4 p-5">
          <h2 id="switch-mode-title" className="text-lg font-bold text-slate-900">Chuyển sang chế độ {MODES[switchTarget].label}?</h2>
          <p className="text-sm leading-relaxed text-slate-600">
            Hệ thống sẽ tính lại thành tiền theo chế độ đã chọn và giữ nguyên khối lượng đã lưu trên các dòng BOQ.
          </p>
          {switchTarget === "PRIVATE" && (
            <p className="text-xs text-slate-600">Các dòng chưa có đơn giá thị trường sẽ hiện thành tiền bằng 0.</p>
          )}
          {switchTarget === "STATE" && (
            <div className="grid grid-cols-2 gap-3">
              <PricingFields province={switchProvince} date={switchDate} onProvince={setSwitchProvince} onDate={setSwitchDate} />
            </div>
          )}
          {switchError && <p role="alert" className="text-sm text-red-700">{switchError}</p>}
          <div className="flex justify-end gap-2">
            <button type="button" autoFocus disabled={switching} onClick={() => modeDialog.current?.close()} className={secondaryButton}>Hủy</button>
            <button type="submit" disabled={switching}
              className={`rounded-lg px-3 py-2 text-xs font-semibold text-white disabled:opacity-50 ${MODES[switchTarget].primaryStyle}`}>
              {switching ? "Đang tính lại…" : "Xác nhận chuyển"}
            </button>
          </div>
        </form>
      </dialog>
    </header>
  );
}

function PricingFields({ province, date, onProvince, onDate }: {
  province: string;
  date: string;
  onProvince: (value: string) => void;
  onDate: (value: string) => void;
}) {
  return (
    <>
      <label className="text-xs font-semibold text-slate-700">Mã tỉnh <span className="text-red-700">*</span>
        <input required pattern=".*\S.*" maxLength={16} value={province} onChange={(event) => onProvince(event.target.value)}
          className={inputStyle} placeholder="Ví dụ 79" />
      </label>
      <label className="text-xs font-semibold text-slate-700">Ngày áp giá <span className="text-red-700">*</span>
        <input type="date" required value={date} onChange={(event) => onDate(event.target.value)} className={inputStyle} />
      </label>
    </>
  );
}
