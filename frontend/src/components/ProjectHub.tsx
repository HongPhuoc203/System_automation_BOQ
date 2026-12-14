"use client";

import { useState, type FormEvent } from "react";
import type { ProjectCreate, ProjectRead, QuoteType } from "@/lib/types";

const MODES = {
  PRIVATE: {
    label: "Tư nhân",
    badge: "bg-emerald-50 text-emerald-800 border-emerald-200",
    selected: "border-emerald-600 bg-emerald-50/70 ring-1 ring-emerald-600",
    button: "bg-emerald-700 hover:bg-emerald-800",
    summary: "Báo giá thương mại theo thị trường & kho báo giá cũ (Vật tư, Nhân công, Hãng/Xuất xứ, gửi khách).",
  },
  STATE: {
    label: "Nhà nước",
    badge: "bg-blue-50 text-blue-800 border-blue-200",
    selected: "border-blue-600 bg-blue-50/70 ring-1 ring-blue-600",
    button: "bg-blue-700 hover:bg-blue-800",
    summary: "Dự toán theo định mức TT 38/2026/TT-BXD, đơn giá tỉnh và ngày áp giá (VL/NC/M, chi phí gián tiếp, 3 sheet).",
  },
} as const;

const inputClass =
  "mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none focus:ring-1 focus:ring-blue-600";

interface ProjectHubProps {
  projects: ProjectRead[];
  loading: boolean;
  onSelectProject: (project: ProjectRead) => void;
  onCreateProject: (payload: ProjectCreate) => Promise<void>;
  onDeleteProject: (project: ProjectRead) => void;
  deletingProjectId: string | null;
  onOpenKb: () => void;
}

export function ProjectHub({
  projects,
  loading,
  onSelectProject,
  onCreateProject,
  onDeleteProject,
  deletingProjectId,
  onOpenKb,
}: ProjectHubProps) {
  const [quoteType, setQuoteType] = useState<QuoteType>("PRIVATE");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [provinceCode, setProvinceCode] = useState("79");
  const [pricingDate, setPricingDate] = useState(new Date().toISOString().slice(0, 10));
  const [creating, setCreating] = useState(false);

  const [search, setSearch] = useState("");
  const [modeFilter, setModeFilter] = useState<"ALL" | QuoteType>("ALL");

  const handleCreate = async (event: FormEvent) => {
    event.preventDefault();
    const trimmedCode = code.trim();
    const trimmedName = name.trim();
    const province = provinceCode.trim();
    if (!trimmedCode || !trimmedName) return;
    if (quoteType === "STATE" && (!province || !pricingDate)) return;

    setCreating(true);
    try {
      await onCreateProject({
        code: trimmedCode,
        name: trimmedName,
        quote_type: quoteType,
        province_code: quoteType === "STATE" ? province : undefined,
        pricing_date: quoteType === "STATE" ? pricingDate : undefined,
      });
      setCode("");
      setName("");
    } catch {
      // Page toast displays the API error.
    } finally {
      setCreating(false);
    }
  };

  const needle = search.trim().toLocaleLowerCase("vi");
  const filteredProjects = projects.filter((project) => {
    if (modeFilter !== "ALL" && project.quote_type !== modeFilter) return false;
    if (!needle) return true;
    return `${project.code} ${project.name} ${project.province_code}`
      .toLocaleLowerCase("vi")
      .includes(needle);
  });

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900">
      <header className="border-b border-slate-200 bg-white px-4 py-4 shadow-sm sm:px-6">
        <div className="mx-auto flex max-w-[1360px] flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <span
              aria-hidden="true"
              className="grid h-10 w-10 place-items-center rounded-xl bg-[#11253c] font-mono text-[10px] font-bold text-white"
            >
              M&amp;E
            </span>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-slate-900">ME-BOQ</h1>
              <p className="text-xs text-slate-600">Lập dự toán &amp; báo giá cơ điện từ bản vẽ CAD và danh mục công việc</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onOpenKb}
            className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Kho báo giá cũ (KB)
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-[1360px] px-4 py-6 sm:px-6 sm:py-8">
        <section className="rounded-2xl border border-slate-800 bg-[#11253c] px-6 py-6 text-white shadow-sm">
          <h2 className="text-xl font-bold tracking-tight sm:text-2xl">Bắt đầu lập báo giá M&amp;E</h2>
          <p className="mt-1.5 text-sm text-blue-100">
            Chọn tạo dự án mới hoặc mở lại dự án cũ. Trong mỗi dự án, bạn chỉ cần đi qua 3 bước gọn:
          </p>
          <ol className="mt-4 grid gap-2 text-xs font-medium text-slate-100 sm:grid-cols-3">
            <li className="rounded-lg bg-white/10 px-3 py-2">
              <strong className="text-white">Bước 1:</strong> Thêm bản vẽ CAD &amp; list công việc (hoặc không có list)
            </li>
            <li className="rounded-lg bg-white/10 px-3 py-2">
              <strong className="text-white">Bước 2:</strong> Xem báo giá trên hệ thống &amp; xác nhận các mục cần duyệt
            </li>
            <li className="rounded-lg bg-white/10 px-3 py-2">
              <strong className="text-white">Bước 3:</strong> Tải file Excel báo giá về máy
            </li>
          </ol>
        </section>

        <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,460px)_minmax(0,1fr)]">
          {/* Card 1: Create New Project */}
          <section
            aria-labelledby="create-project-heading"
            className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6"
          >
            <div className="flex items-center justify-between gap-2">
              <div>
                <h3 id="create-project-heading" className="text-base font-bold text-slate-900">
                  + Tạo dự án mới
                </h3>
                <p className="mt-0.5 text-xs text-slate-600">
                  Khởi tạo nhanh và chuyển thẳng vào bước thêm bản vẽ &amp; list công việc.
                </p>
              </div>
            </div>

            <form onSubmit={handleCreate} className="mt-4 space-y-4">
              <fieldset className="space-y-2">
                <legend className="text-xs font-semibold text-slate-700">Loại báo giá / dự toán</legend>
                <div className="grid gap-2.5">
                  {(["PRIVATE", "STATE"] as const).map((mode) => (
                    <label
                      key={mode}
                      className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3.5 transition-colors ${
                        quoteType === mode
                          ? MODES[mode].selected
                          : "border-slate-200 bg-white hover:border-slate-400"
                      }`}
                    >
                      <input
                        type="radio"
                        name="hub-quote-type"
                        checked={quoteType === mode}
                        onChange={() => setQuoteType(mode)}
                        className={`mt-1 h-4 w-4 shrink-0 ${
                          mode === "STATE" ? "accent-blue-700" : "accent-emerald-700"
                        }`}
                      />
                      <span>
                        <span className="block text-sm font-bold text-slate-900">
                          Dự án {MODES[mode].label}
                        </span>
                        <span className="mt-0.5 block text-xs leading-relaxed text-slate-600">
                          {MODES[mode].summary}
                        </span>
                      </span>
                    </label>
                  ))}
                </div>
              </fieldset>

              <div className="grid gap-3 sm:grid-cols-2">
                <label className="text-xs font-semibold text-slate-700">
                  Mã dự án *
                  <input
                    required
                    pattern=".*\S.*"
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    placeholder="VD: PRJ-BN-2026"
                    className={inputClass}
                  />
                </label>
                <label className="text-xs font-semibold text-slate-700">
                  Tên dự án *
                  <input
                    required
                    pattern=".*\S.*"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="VD: Công trình Bắc Ninh"
                    className={inputClass}
                  />
                </label>
              </div>

              {quoteType === "STATE" && (
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="text-xs font-semibold text-slate-700">
                    Mã tỉnh *
                    <input
                      required
                      pattern=".*\S.*"
                      value={provinceCode}
                      onChange={(e) => setProvinceCode(e.target.value)}
                      placeholder="79"
                      className={inputClass}
                    />
                  </label>
                  <label className="text-xs font-semibold text-slate-700">
                    Ngày áp giá *
                    <input
                      type="date"
                      required
                      value={pricingDate}
                      onChange={(e) => setPricingDate(e.target.value)}
                      className={inputClass}
                    />
                  </label>
                </div>
              )}

              <button
                type="submit"
                disabled={creating}
                className={`w-full rounded-xl px-4 py-2.5 text-sm font-semibold text-white shadow-sm disabled:opacity-50 ${MODES[quoteType].button}`}
              >
                {creating ? "Đang tạo dự án…" : "Tạo dự án mới & Thêm hồ sơ →"}
              </button>
            </form>
          </section>

          {/* Card 2: Existing Projects */}
          <section
            aria-labelledby="existing-projects-heading"
            className="flex flex-col rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 id="existing-projects-heading" className="text-base font-bold text-slate-900">
                  Mở dự án đã có ({projects.length})
                </h3>
                <p className="mt-0.5 text-xs text-slate-600">
                  Chọn dự án cũ để tiếp tục xem báo giá, xác nhận khối lượng hoặc tải Excel.
                </p>
              </div>
              <div className="flex gap-1 rounded-lg border border-slate-200 bg-slate-50 p-1 text-xs">
                {(["ALL", "PRIVATE", "STATE"] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setModeFilter(m)}
                    className={`rounded-md px-2.5 py-1 font-semibold ${
                      modeFilter === m ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    {m === "ALL" ? "Tất cả" : MODES[m].label}
                  </button>
                ))}
              </div>
            </div>

            <div className="mt-4">
              <input
                type="search"
                aria-label="Tìm dự án cũ"
                placeholder="Tìm theo mã dự án hoặc tên công trình…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none focus:ring-1 focus:ring-blue-600"
              />
            </div>

            <div className="mt-4 flex-1 overflow-y-auto">
              {loading ? (
                <div className="py-12 text-center text-sm text-slate-500">Đang tải danh sách dự án…</div>
              ) : filteredProjects.length === 0 ? (
                <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 py-10 text-center text-sm text-slate-500">
                  {projects.length === 0
                    ? "Chưa có dự án nào. Hãy tạo dự án mới ở bên trái để bắt đầu."
                    : "Không tìm thấy dự án phù hợp."}
                </div>
              ) : (
                <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200">
                  {filteredProjects.map((project) => {
                    const mode = MODES[project.quote_type];
                    return (
                      <li key={project.id} className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => onSelectProject(project)}
                          disabled={deletingProjectId === project.id}
                          className="flex min-w-0 flex-1 items-center justify-between gap-3 px-4 py-3.5 text-left transition-colors hover:bg-blue-50/50 disabled:opacity-50"
                        >
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-mono text-xs font-bold text-slate-700">{project.code}</span>
                              <span
                                className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${mode.badge}`}
                              >
                                {mode.label}
                              </span>
                              {project.quote_type === "STATE" && (
                                <span className="text-[11px] text-slate-500">
                                  Tỉnh {project.province_code} · {project.pricing_date.split("-").reverse().join("/")}
                                </span>
                              )}
                            </div>
                            <div className="mt-1 truncate text-sm font-semibold text-slate-900">
                              {project.name}
                            </div>
                          </div>
                          <span className="shrink-0 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800">
                            Mở →
                          </span>
                        </button>
                        <button
                          type="button"
                          aria-label={`Xóa dự án ${project.code}`}
                          onClick={() => onDeleteProject(project)}
                          disabled={deletingProjectId !== null}
                          className="mr-2 shrink-0 rounded-md px-2 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50 disabled:opacity-50"
                        >
                          {deletingProjectId === project.id ? "Đang xóa…" : "Xóa"}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </section>
        </div>
      </main>
    </div>
  );
}
