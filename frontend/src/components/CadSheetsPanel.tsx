"use client";

import { useEffect, useRef, useState } from "react";
import { confirmCadSheets, listCadBlockRules, listCadOutlineRules, listCadRouteRules, listCadSheets, saveCadBlockRule, saveCadOutlineRule, saveCadRouteRule, saveCadSheets } from "@/lib/api";
import type { CadBlockRule, CadOutlineRule, CadSheet, DrawingDiscipline, DrawingStatusRead, SheetType } from "@/lib/types";
import { disciplineLabels } from "@/components/ProjectCadReview";

const types: Record<SheetType, string> = {
  plan: "Mặt bằng", detail: "Chi tiết", schematic: "Sơ đồ", legend: "Chú giải / thống kê",
  index: "Danh mục", unknown: "Chưa xác định",
};
const input = "min-w-0 rounded border border-slate-300 bg-white px-2 py-1 text-xs";
const button = "rounded bg-slate-800 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50";
const emptyRule: CadBlockRule = { block_name: "", scope: "project", action: null, item_name: null, deduplicate: true };

export function CadSheetsPanel({ drawing, onFocus, onUpdated, onConfirmed, trackSave }: {
  drawing: DrawingStatusRead;
  onFocus: (sheet: CadSheet | null) => void;
  onUpdated: (drawing: DrawingStatusRead) => void;
  onConfirmed: () => void;
  trackSave: (operation: () => Promise<void>) => Promise<void>;
}) {
  const [sheets, setSheets] = useState<CadSheet[]>([]);
  const [dirty, setDirty] = useState(false);
  const [rules, setRules] = useState<CadBlockRule[]>([]);
  const [rule, setRule] = useState<CadBlockRule>(emptyRule);
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [message, setMessage] = useState("");
  const [mergedLayers, setMergedLayers] = useState<string[]>([]);
  const [routeLayer, setRouteLayer] = useState("");
  const [engineer, setEngineer] = useState("");
  const [outline, setOutline] = useState<CadOutlineRule>({ target_kind: "block", name: "", scope: "project", enabled: true });
  const [outlineRules, setOutlineRules] = useState<CadOutlineRule[]>([]);
  const routeOptions = Array.from(new Set([...mergedLayers, ...(drawing.warnings ?? [])
    .flatMap((warning) => warning.code === "OVERLAPPING_ROUTE_SEGMENTS" && warning.layer ? [warning.layer] : [])])).sort();
  const ready = loaded && !busy && (drawing.status === "CALCULATED" || drawing.status === "FAILED");
  const request = useRef<{ key: string; promise: Promise<[CadSheet[], CadBlockRule[], string[], CadOutlineRule[]]> }>();

  useEffect(() => {
    let active = true;
    setLoaded(false);
    const key = `${drawing.id}:${drawing.project_id}:${drawing.status}`;
    if (request.current?.key !== key) {
      request.current = { key, promise: Promise.all([listCadSheets(drawing.id), listCadBlockRules(drawing.project_id),
        listCadRouteRules(drawing.project_id), listCadOutlineRules(drawing.project_id)]) };
    }
    request.current.promise.then(([nextSheets, nextRules, routes, outlines]) => {
      if (!active) return;
      setSheets(nextSheets);
      setRules(nextRules);
      setMergedLayers(routes);
      setOutlineRules(outlines);
      setDirty(false);
      setLoaded(true);
    }).catch((error: unknown) => { if (active) setMessage(String(error)); });
    return () => { active = false; };
  }, [drawing.id, drawing.project_id, drawing.status]);

  function changeSheet(id: string, values: Partial<CadSheet>) {
    setSheets((current) => current.map((sheet) => sheet.id === id ? { ...sheet, ...values } : sheet));
    setDirty(true);
  }

  async function saveSheets() {
    setBusy(true);
    setMessage("");
    try {
      await trackSave(async () => {
        onUpdated(await saveCadSheets(drawing.id, dirty ? sheets : []));
        setDirty(false);
      });
    } catch (error) {
      setMessage(String(error));
    } finally {
      setBusy(false);
    }
  }

  async function saveRule() {
    setBusy(true);
    setMessage("");
    try {
      await trackSave(async () => {
        await saveCadBlockRule(drawing.project_id, rule);
        setRules(await listCadBlockRules(drawing.project_id));
        onConfirmed();
      });
      setMessage("Đã lưu quy tắc. Chọn Tính lại để cập nhật BOQ của bản vẽ này.");
    } catch (error) {
      setMessage(String(error));
    } finally {
      setBusy(false);
    }
  }

  async function confirmSheets(sheetId?: string) {
    setBusy(true);
    setMessage("");
    try {
      await trackSave(async () => {
        setSheets(await confirmCadSheets(drawing.id, sheetId));
        onConfirmed();
      });
    } catch (error) {
      setMessage(String(error));
    } finally {
      setBusy(false);
    }
  }

  async function changeRouteRule() {
    setBusy(true);
    setMessage("");
    try {
      await trackSave(async () => {
        const updated = await saveCadRouteRule(drawing.project_id, routeLayer, !mergedLayers.includes(routeLayer), engineer.trim());
        updated.forEach(onUpdated);
        setMergedLayers(await listCadRouteRules(drawing.project_id));
      });
    } catch (error) {
      setMessage(String(error));
    } finally {
      setBusy(false);
    }
  }

  async function changeOutlineRule() {
    setBusy(true);
    setMessage("");
    try {
      await trackSave(async () => {
        const updated = await saveCadOutlineRule(drawing.project_id, outline, engineer.trim());
        updated.filter((item) => item.project_id === drawing.project_id).forEach(onUpdated);
        setOutlineRules(await listCadOutlineRules(drawing.project_id));
      });
    } catch (error) {
      setMessage(String(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="rounded-lg border border-slate-200 bg-white p-3 text-slate-900">
      <summary className="cursor-pointer text-sm font-semibold">Tờ bản vẽ {loaded && `(${sheets.length})`}</summary>
      <div className="mt-2 space-y-2">
        {sheets.map((sheet) => (
          <div key={sheet.id} className="space-y-1.5 rounded border border-slate-200 p-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <input type="checkbox" aria-label={`Bóc tách ${sheet.label}`} checked={sheet.included}
                disabled={!ready} onChange={(event) => changeSheet(sheet.id, { included: event.target.checked })} />
              <button type="button" className="font-semibold text-blue-700" onClick={() => onFocus(sheet)}>{sheet.label}</button>
              <span>{sheet.caption}</span>
              {sheet.confirmed
                ? <span className="text-green-700">Đã xác nhận</span>
                : <button type="button" disabled={!ready || dirty || drawing.status !== "CALCULATED"}
                    className="text-blue-700 disabled:opacity-50" onClick={() => void confirmSheets(sheet.id)}>Xác nhận tờ</button>}
            </div>
            <div className="grid grid-cols-3 gap-1.5">
              <select className={input} aria-label="Loại tờ" disabled={!ready} value={sheet.type_guess}
                onChange={(event) => changeSheet(sheet.id, { type_guess: event.target.value as SheetType })}>
                {Object.entries(types).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
              <input className={input} aria-label="Bộ môn" placeholder="Bộ môn" disabled={!ready} value={sheet.discipline_guess ?? ""}
                onChange={(event) => changeSheet(sheet.id, { discipline_guess: event.target.value || null })} />
              <label className="grid gap-1">
                <input className={input} aria-label="Tầng" placeholder="Tầng" disabled={!ready} value={sheet.floor_guess ?? ""}
                  onChange={(event) => changeSheet(sheet.id, { floor_guess: event.target.value || null, floor_inferred: false })} />
                {sheet.floor_inferred && <span className="text-amber-800">Tầng đoán từ thiết bị lặp</span>}
              </label>
            </div>
            <details>
              <summary className="cursor-pointer text-slate-600">Thông tin khung</summary>
              <div className="mt-1 grid grid-cols-2 gap-1.5">
                <input className={input} aria-label="Mã tờ" value={sheet.label} disabled={!ready}
                  onChange={(event) => changeSheet(sheet.id, { label: event.target.value })} />
                <input className={input} aria-label="Tên tờ" value={sheet.caption} disabled={!ready}
                  onChange={(event) => changeSheet(sheet.id, { caption: event.target.value })} />
                <input className={input} aria-label="Xưởng" placeholder="Xưởng" value={sheet.workshop_guess ?? ""} disabled={!ready}
                  onChange={(event) => changeSheet(sheet.id, { workshop_guess: event.target.value || null })} />
                <input className={input} aria-label="Tỷ lệ" placeholder="1:100" value={sheet.scale_text ?? ""} disabled={!ready}
                  onChange={(event) => changeSheet(sheet.id, { scale_text: event.target.value || null })} />
                {sheet.bounds.map((coordinate, index) => (
                  <label key={index} className="grid gap-1 text-slate-600">
                    { ["X nhỏ nhất", "Y nhỏ nhất", "X lớn nhất", "Y lớn nhất"][index] }
                    <input className={input} type="number" step="any" value={coordinate} disabled={!ready} onChange={(event) => {
                      const bounds: CadSheet["bounds"] = [...sheet.bounds];
                      bounds[index] = Number(event.target.value);
                      changeSheet(sheet.id, { bounds });
                    }} />
                  </label>
                ))}
                {sheet.detail_scale_denominators.length > 0 && (
                  <span>Tỷ lệ chi tiết: {sheet.detail_scale_denominators.map((value) => "1:" + value).join(", ")}</span>
                )}
              </div>
            </details>
          </div>
        ))}
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={!ready} className={button} onClick={saveSheets}>
            {dirty ? "Lưu tờ và tính lại" : sheets.length ? "Tính lại" : "Phát hiện tờ và tính lại"}
          </button>
          {sheets.some((sheet) => sheet.included && !sheet.confirmed) && (
            <button type="button" disabled={!ready || dirty || drawing.status !== "CALCULATED"} className={button}
              onClick={() => void confirmSheets()}>Xác nhận tất cả tờ đang bóc tách</button>
          )}
          <button type="button" className="text-xs text-blue-700" onClick={() => onFocus(null)}>Xem toàn bản vẽ</button>
        </div>
        <details className="border-t border-slate-200 pt-2">
          <summary className="cursor-pointer text-xs font-medium">Quy tắc block</summary>
          <form className="mt-2 flex flex-wrap items-center gap-2" onSubmit={(event) => { event.preventDefault(); void saveRule(); }}>
            <input className={input} aria-label="Tên block" placeholder="Tên block" required value={rule.block_name}
              onChange={(event) => setRule({ ...rule, block_name: event.target.value })} />
            <select className={input} aria-label="Phạm vi" value={rule.scope}
              onChange={(event) => setRule({ ...rule, scope: event.target.value as CadBlockRule["scope"] })}>
              <option value="project">Dự án</option><option value="global">Toàn hệ thống</option>
            </select>
            <select className={input} aria-label="Xử lý block" value={rule.action ?? ""}
              onChange={(event) => setRule({ ...rule, action: (event.target.value || null) as CadBlockRule["action"] })}>
              <option value="">Chỉ đổi gộp trùng</option><option value="map">Ánh xạ hạng mục</option>
              <option value="ignore">Bỏ qua</option><option value="default">Đếm theo mặc định</option>
            </select>
            {rule.action === "map" && <input className={input} aria-label="Hạng mục BOQ" placeholder="Hạng mục BOQ"
              required value={rule.item_name ?? ""} onChange={(event) => setRule({ ...rule, item_name: event.target.value })} />}
            <select className={input} aria-label="Loại thiết bị để gộp trùng" value={rule.device_class ?? ""}
              onChange={(event) => setRule({ ...rule, device_class: (event.target.value || null) as CadBlockRule["device_class"] })}>
              <option value="">Suy ra từ hạng mục BOQ</option><option value="switch">Công tắc</option>
              <option value="socket">Ổ cắm</option><option value="lighting">Đèn</option><option value="tray">Máng cáp</option>
              <option value="electrical">Điện</option><option value="plumbing">Cấp thoát nước</option><option value="hvac">Điều hòa</option>
            </select>
            <fieldset className="flex flex-wrap gap-2 text-xs">
              <legend>Bộ môn được tính (mặc định theo loại thiết bị)</legend>
              {(Object.entries(disciplineLabels) as [DrawingDiscipline, string][]).map(([key, label]) => (
                <label key={key} className="flex gap-1">
                  <input type="checkbox" checked={rule.allowed_disciplines?.includes(key) ?? false}
                    onChange={(event) => {
                      const selected = rule.allowed_disciplines ?? [];
                      const allowed = event.target.checked ? [...selected, key] : selected.filter((value) => value !== key);
                      setRule({ ...rule, allowed_disciplines: allowed.length ? allowed : null });
                    }} />{label}
                </label>
              ))}
            </fieldset>
            <label className="flex gap-1 text-xs"><input type="checkbox" checked={rule.deduplicate}
              onChange={(event) => setRule({ ...rule, deduplicate: event.target.checked })} />Gộp trùng cùng tầng</label>
            <button className={button} disabled={busy}>Lưu quy tắc</button>
          </form>
          {rules.length > 0 && <div className="mt-2 flex flex-wrap gap-2 text-xs">
            {rules.map((saved) => <button key={`${saved.scope}:${saved.block_name}`} type="button" className="text-blue-700"
              onClick={() => setRule(saved)}>{saved.block_name} ({saved.scope === "global" ? "chung" : "dự án"})</button>)}
          </div>}
        </details>
        <details className="border-t border-slate-200 pt-2">
          <summary className="cursor-pointer text-xs font-medium">Đo trong block</summary>
          <p className="mt-1 text-xs">Chọn block hoặc lớp chứa block có đường viền tuyến. Phụ kiện và đoạn uốn chỉ được ước tính.</p>
          <form className="mt-2 flex flex-wrap items-center gap-2" onSubmit={(event) => { event.preventDefault(); void changeOutlineRule(); }}>
            <select className={input} aria-label="Đối tượng đo trong block" value={outline.target_kind}
              onChange={(event) => setOutline({ ...outline, target_kind: event.target.value as CadOutlineRule["target_kind"] })}>
              <option value="block">Tên block</option><option value="layer">Lớp chứa block</option>
            </select>
            <input className={input} aria-label="Tên block hoặc lớp cần đo" placeholder="Tên block hoặc lớp" required maxLength={255}
              value={outline.name} onChange={(event) => setOutline({ ...outline, name: event.target.value })} />
            <select className={input} aria-label="Phạm vi đo trong block" value={outline.scope}
              onChange={(event) => setOutline({ ...outline, scope: event.target.value as CadOutlineRule["scope"] })}>
              <option value="project">Dự án</option><option value="global">Toàn hệ thống</option>
            </select>
            <label className="flex gap-1 text-xs"><input type="checkbox" checked={outline.enabled}
              onChange={(event) => setOutline({ ...outline, enabled: event.target.checked })} />Bật đo</label>
            <input className={input} aria-label="Kỹ sư xác nhận đo trong block" placeholder="Kỹ sư xác nhận" required maxLength={128}
              value={engineer} onChange={(event) => setEngineer(event.target.value)} />
            <button className={button} disabled={!ready || dirty || !outline.name.trim() || !engineer.trim()}>Lưu và tính lại</button>
          </form>
          {outlineRules.map((rule) => <button key={`${rule.scope}:${rule.target_kind}:${rule.name}`} type="button" className="mr-2 text-xs text-blue-700"
            onClick={() => setOutline(rule)}>{rule.name} ({rule.scope === "global" ? "chung" : "dự án"}, {rule.enabled ? "bật" : "tắt"})</button>)}
        </details>
        {!!routeOptions.length && (
          <details className="border-t border-slate-200 pt-2">
            <summary className="cursor-pointer text-xs font-medium">Tuyến trùng vết</summary>
            <p className="mt-1 text-xs">Hai tuyến riêng có thể dùng chung vết. Chỉ chọn chiều dài gộp khi đã xác minh.</p>
            <form className="mt-2 flex flex-wrap items-center gap-2" onSubmit={(event) => { event.preventDefault(); void changeRouteRule(); }}>
              <select className={input} aria-label="Lớp tuyến" required value={routeLayer} onChange={(event) => setRouteLayer(event.target.value)}>
                <option value="">Chọn lớp tuyến</option>
                {routeOptions.map((layer) => <option key={layer} value={layer}>{layer} · {mergedLayers.includes(layer) ? "gộp" : "gốc"}</option>)}
              </select>
              <input className={input} aria-label="Kỹ sư xác nhận" placeholder="Kỹ sư xác nhận" required maxLength={128}
                value={engineer} onChange={(event) => setEngineer(event.target.value)} />
              <button className={button} disabled={!ready || dirty || !routeLayer || !engineer.trim()}>
                {mergedLayers.includes(routeLayer) ? "Dùng chiều dài gốc" : "Dùng chiều dài gộp"} và tính lại
              </button>
            </form>
          </details>
        )}
        {message && <p role="status" className="text-xs text-slate-700">{message}</p>}
      </div>
    </details>
  );
}
