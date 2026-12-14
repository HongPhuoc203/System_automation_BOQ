import type { DrawingStatusRead, ProjectRead } from "@/lib/types";

export type WorkspaceView = "overview" | "work-list" | "drawings" | "boq";

export const WORKSPACE_VIEWS: { id: WorkspaceView; label: string }[] = [
  { id: "overview", label: "Tổng quan" },
  { id: "work-list", label: "Danh mục công việc" },
  { id: "drawings", label: "Bản vẽ CAD" },
  { id: "boq", label: "Bảng BOQ" },
];

interface WorkspaceOverviewProps {
  project: ProjectRead;
  drawings: DrawingStatusRead[];
  onNavigate: (view: WorkspaceView) => void;
  onSelectDrawing: (drawingId: string) => void;
}

export function WorkspaceOverview({ project, drawings, onNavigate, onSelectDrawing }: WorkspaceOverviewProps) {
  const readyCount = drawings.filter((drawing) => drawing.status === "CALCULATED").length;
  const processingCount = drawings.filter((drawing) => !["CALCULATED", "FAILED"].includes(drawing.status)).length;
  const failedCount = drawings.length - readyCount - processingCount;
  return (
    <div className="space-y-7">
      <section aria-labelledby="intake-heading">
        <h2 id="intake-heading" className="text-xl font-bold tracking-tight text-slate-900">Bắt đầu lập BOQ</h2>
        <div className="mt-3 grid gap-4 md:grid-cols-2">
          <article className="flex flex-col rounded-2xl border border-blue-200 bg-white p-5 shadow-sm sm:p-6">
            <div className="flex items-start gap-4">
              <span aria-hidden="true" className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-blue-100 font-mono text-[11px] font-bold text-blue-800">XLS</span>
              <div>
                <h3 className="text-base font-bold text-slate-900">Đã có danh mục công việc</h3>
                <p className="mt-1 text-sm leading-6 text-slate-600">Nhập list Excel, sau đó ghép khối lượng từ bản vẽ vào từng công tác.</p>
              </div>
            </div>
            <button type="button" onClick={() => onNavigate("work-list")}
              className="mt-5 self-start rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800">
              Mở danh mục công việc <span aria-hidden="true">→</span>
            </button>
          </article>
          <article className="flex flex-col rounded-2xl border border-teal-200 bg-white p-5 shadow-sm sm:p-6">
            <div className="flex items-start gap-4">
              <span aria-hidden="true" className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-teal-100 font-mono text-[11px] font-bold text-teal-900">CAD</span>
              <div>
                <h3 className="text-base font-bold text-slate-900">Chưa có danh mục công việc</h3>
                <p className="mt-1 text-sm leading-6 text-slate-600">Tải DWG hoặc DXF để bóc khối lượng và tạo bảng BOQ nháp.</p>
              </div>
            </div>
            <button type="button" onClick={() => onNavigate("drawings")}
              className="mt-5 self-start rounded-lg border border-teal-300 bg-teal-50 px-4 py-2.5 text-sm font-semibold text-teal-900 hover:bg-teal-100">
              Mở bản vẽ CAD <span aria-hidden="true">→</span>
            </button>
          </article>
        </div>
      </section>

      <section aria-labelledby="drawing-progress" className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <div>
            <h2 id="drawing-progress" className="text-base font-bold text-slate-900">Bản vẽ trong dự án</h2>
            <p className="mt-1 text-xs text-slate-600">
              {readyCount}/{drawings.length} đã bóc tách
              {processingCount > 0 && ` · ${processingCount} đang xử lý`}
              {failedCount > 0 && ` · ${failedCount} lỗi`}
            </p>
          </div>
          {drawings.length > 0 && <button type="button" onClick={() => onNavigate("drawings")}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50">
            Quản lý bản vẽ
          </button>}
        </div>
        {drawings.length ? (
          <ul className="divide-y divide-slate-100">
            {drawings.slice(0, 5).map((drawing) => (
              <li key={drawing.id}>
                <button type="button" onClick={() => onSelectDrawing(drawing.id)}
                  className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3 text-left hover:bg-slate-50">
                  <span className="max-w-full break-all text-sm font-semibold text-slate-800">{drawing.filename}</span>
                  <span className="text-xs text-slate-500">{drawing.floor_name}</span>
                  <span className="ml-auto text-xs font-medium text-slate-600">
                    {drawing.status === "CALCULATED" ? "Mở BOQ" : drawing.status === "FAILED" ? "Xem lỗi" : "Xem tiến độ"}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="px-5 py-5 text-sm text-slate-600">Dự án {project.code} chưa có bản vẽ. Bạn có thể nhập list trước hoặc tải CAD để bắt đầu bóc tách.</p>
        )}
      </section>
    </div>
  );
}
