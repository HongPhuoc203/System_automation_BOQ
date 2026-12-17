import { useEffect, useState } from "react";
import { getProjectCadReview, saveProjectCadReview, updateDrawingDiscipline } from "@/lib/api";
import type { BoqItemRead, DrawingDiscipline, DrawingStatusRead, ProjectCadReview as Review } from "@/lib/types";

export const disciplineLabels: Record<DrawingDiscipline, string> = {
  electrical: "Điện", plumbing: "Cấp thoát nước", hvac: "Điều hòa thông gió", other: "Khác",
};

export function ProjectCadReview({ drawing, rows, onUpdated, trackSave }: {
  drawing: DrawingStatusRead;
  rows: BoqItemRead[];
  onUpdated: (drawing?: DrawingStatusRead) => Promise<void>;
  trackSave: (operation: () => Promise<void>) => Promise<void>;
}) {
  const [review, setReview] = useState<Review>();
  const [engineer, setEngineer] = useState("");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    getProjectCadReview(drawing.project_id).then((data) => { if (active) setReview(data); })
      .catch((error) => { if (active) setMessage(String(error)); });
    return () => { active = false; };
  }, [drawing.project_id, rows]);

  async function save(operation: () => Promise<DrawingStatusRead | void>) {
    setSaving(true);
    setMessage("");
    try {
      await trackSave(async () => {
        const next = await operation();
        await onUpdated(next || undefined);
      });
    } catch (error) {
      setMessage(String(error));
    } finally {
      setSaving(false);
    }
  }

  const input = "rounded border border-slate-300 bg-white px-2 py-1 text-xs";
  return (
    <section className="space-y-2 rounded-lg border border-slate-200 bg-white p-3 text-xs text-slate-800">
      <label className="flex flex-wrap items-center gap-2">
        <strong>Bộ môn bản vẽ</strong>
        <select className={input} value={drawing.discipline_confirmed ? drawing.discipline : ""} disabled={saving}
          onChange={(event) => { const value = event.target.value as DrawingDiscipline | "";
            void save(() => updateDrawingDiscipline(drawing.id, value || null)); }}>
          <option value="">{disciplineLabels[drawing.discipline ?? "other"]} (gợi ý, chưa xác nhận)</option>
          {Object.entries(disciplineLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </label>
      {review?.domain_warning && <p className="text-red-800">{review.domain_warning.message}</p>}
      {!!review?.repeats.length && (
        <details className="rounded border border-amber-300 bg-amber-50 p-2">
          <summary className="cursor-pointer font-semibold">Rà soát block giữa các bản vẽ ({review.repeats.length})</summary>
          {review.repeats.some((repeat) => repeat.id) && (
            <label className="mt-2 flex items-center gap-2">Người xác nhận
              <input className={input} value={engineer} maxLength={128} onChange={(event) => setEngineer(event.target.value)} />
            </label>
          )}
          {review.repeats.map((repeat) => (
            <div key={repeat.id ?? repeat.block} className="mt-2 border-t border-amber-200 pt-2">
              <p><strong>{repeat.block}</strong> {repeat.floor && `· Tầng ${repeat.floor}`} {repeat.workshop && `· ${repeat.workshop}`}</p>
              {repeat.id ? (
                <div className="mt-1 flex flex-wrap gap-1">
                  {repeat.members.map((member) => <button key={member.drawing_id} type="button" className={input}
                    disabled={!engineer.trim() || saving} onClick={() => void save(() => saveProjectCadReview(drawing.project_id, repeat.id!, member.drawing_id, engineer.trim()))}>
                    Giữ {member.filename} ({member.count})
                  </button>)}
                  <button type="button" className={input} disabled={!engineer.trim() || saving}
                    onClick={() => void save(() => saveProjectCadReview(drawing.project_id, repeat.id!, "keep_both", engineer.trim()))}>Giữ tất cả</button>
                </div>
              ) : <p>Cần tính lại các bản vẽ trong mục Tờ bản vẽ để đối chiếu vị trí. {repeat.members.map((member) => member.filename).join(", ")}</p>}
            </div>
          ))}
        </details>
      )}
      {message && <p role="status" className="text-red-800">{message}</p>}
    </section>
  );
}
