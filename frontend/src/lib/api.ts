import type {
  CadBlockRule,
  CadOutlineRule,
  CadSchedule,
  CadScheduleSelection,
  CadSheet,
  ApproveBoqRequest,
  BoqItemRead,
  BoqItemUpdate,
  CadUnit,
  DrawingDiscipline,
  DrawingStatusRead,
  ElevationConfigUpdate,
  HistoricalQuoteRead,
  HistoricalQuoteSearchItem,
  HistoricalQuoteStatus,
  NormCatalogRead,
  ParsePreviewResult,
  ProjectCreate,
  ProjectCadReview,
  ProjectModeUpdate,
  ProjectRead,
  QuoteType,
  RenderJsonPayload,
  SeedSampleResponse,
} from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export function updateDrawingDiscipline(drawingId: string, discipline: DrawingDiscipline | null) {
  return requestJson<DrawingStatusRead>(`/drawings/${drawingId}/discipline`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ discipline }),
  });
}

export function getProjectCadReview(projectId: string) {
  return requestJson<ProjectCadReview>(`/projects/${projectId}/cad-review`);
}

export function saveProjectCadReview(projectId: string, reviewId: string, keep: string, engineer: string) {
  return requestJson<void>(`/projects/${projectId}/cad-repeat-review`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ review_id: reviewId, keep, confirmed_by: engineer }),
  });
}

export function listCadSheets(drawingId: string) {
  return requestJson<CadSheet[]>(`/drawings/${drawingId}/sheets`);
}

export function saveCadSheets(drawingId: string, sheets: CadSheet[]) {
  return requestJson<DrawingStatusRead>(`/drawings/${drawingId}/sheets`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(sheets),
  });
}

export function confirmCadSheets(drawingId: string, sheetId?: string) {
  return requestJson<CadSheet[]>("/drawings/" + drawingId + "/sheets/confirm", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(sheetId ? { sheet_id: sheetId } : { all_included: true }),
  });
}

export function listCadBlockRules(projectId: string) {
  return requestJson<CadBlockRule[]>(`/projects/${projectId}/cad-block-rules`);
}

export function listCadRouteRules(projectId: string) {
  return requestJson<string[]>(`/projects/${projectId}/cad-route-rules`);
}

export function listCadOutlineRules(projectId: string) {
  return requestJson<CadOutlineRule[]>(`/projects/${projectId}/cad-outline-rules`);
}

export function saveCadOutlineRule(projectId: string, rule: CadOutlineRule, engineer: string) {
  return requestJson<DrawingStatusRead[]>(`/projects/${projectId}/cad-outline-rules`, {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...rule, confirmed_by: engineer }),
  });
}

export function saveCadRouteRule(projectId: string, layer: string, useMerged: boolean, engineer: string) {
  return requestJson<DrawingStatusRead[]>(`/projects/${projectId}/cad-route-rules`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ layer_name: layer, use_merged: useMerged, confirmed_by: engineer }),
  });
}

export function listCadSchedules(drawingId: string) {
  return requestJson<CadSchedule[]>(`/drawings/${drawingId}/cad-schedules`);
}

export function saveCadScheduleSelection(boqItemId: string, choice: CadScheduleSelection) {
  return requestJson<BoqItemRead>(`/boq/${boqItemId}/cad-schedule`, {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(choice),
  });
}

export function saveCadBlockRule(projectId: string, rule: CadBlockRule) {
  return requestJson<CadBlockRule>(`/projects/${projectId}/cad-block-rules`, {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(rule),
  });
}

export async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") {
        detail = body.detail;
      } else if (Array.isArray(body?.detail)) {
        detail = body.detail.map((d: { msg?: string }) => d.msg || JSON.stringify(d)).join("; ");
      } else if (typeof body?.detail?.message === "string") {
        detail = body.detail.message;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(detail);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

// Projects
export function listProjects(): Promise<ProjectRead[]> {
  return requestJson<ProjectRead[]>("/projects");
}

export function createProject(payload: ProjectCreate): Promise<ProjectRead> {
  return requestJson<ProjectRead>("/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function deleteProject(projectId: string): Promise<void> {
  return requestJson<void>(`/projects/${projectId}`, { method: "DELETE" });
}

export function listProjectDrawings(projectId: string): Promise<DrawingStatusRead[]> {
  return requestJson<DrawingStatusRead[]>(`/projects/${projectId}/drawings`);
}

export function updateProjectMode(projectId: string, payload: ProjectModeUpdate): Promise<ProjectRead> {
  return requestJson<ProjectRead>(`/projects/${projectId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

// Norms
export function seedSampleNorms(): Promise<SeedSampleResponse> {
  return requestJson<SeedSampleResponse>("/norms/seed-sample", {
    method: "POST",
  });
}

export function listNorms(q?: string): Promise<NormCatalogRead[]> {
  const params = new URLSearchParams({ limit: "200" });
  if (q) params.set("q", q);
  return requestJson<NormCatalogRead[]>(`/norms?${params.toString()}`);
}

// Drawings
export function parsePreviewDxf(file: File): Promise<ParsePreviewResult> {
  const form = new FormData();
  form.append("file", file);
  return requestJson<ParsePreviewResult>("/drawings/parse-preview", {
    method: "POST",
    body: form,
  });
}

export function uploadDrawing(
  projectId: string,
  floorName: string,
  file: File
): Promise<DrawingStatusRead> {
  const form = new FormData();
  form.append("project_id", projectId);
  form.append("floor_name", floorName || "Tầng 1");
  form.append("file", file);
  return requestJson<DrawingStatusRead>("/drawings/upload", {
    method: "POST",
    body: form,
  });
}

export function getDrawingStatus(drawingId: string): Promise<DrawingStatusRead> {
  return requestJson<DrawingStatusRead>(`/drawings/${drawingId}/status`);
}

export function confirmDrawingUnits(drawingId: string, units: CadUnit): Promise<DrawingStatusRead> {
  return requestJson<DrawingStatusRead>(`/drawings/${drawingId}/units`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ units_confirmed: units }),
  });
}

export function updateDrawingElevations(
  drawingId: string,
  payload: ElevationConfigUpdate
): Promise<DrawingStatusRead> {
  return requestJson<DrawingStatusRead>(`/drawings/${drawingId}/elevations`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getDrawingRenderJson(drawingId: string): Promise<RenderJsonPayload> {
  return requestJson<RenderJsonPayload>(`/drawings/${drawingId}/render-json`);
}

// BOQ
export function getDrawingBoq(drawingId: string): Promise<BoqItemRead[]> {
  return requestJson<BoqItemRead[]>(`/drawings/${drawingId}/boq`);
}

export function updateBoqItem(
  boqItemId: string,
  payload: BoqItemUpdate
): Promise<BoqItemRead> {
  return requestJson<BoqItemRead>(`/boq/${boqItemId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function approveBoqItem(
  boqItemId: string,
  payload: ApproveBoqRequest
): Promise<BoqItemRead> {
  return requestJson<BoqItemRead>(`/boq/${boqItemId}/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function copyBoqFromKb(boqItemId: string, kbItemId: string): Promise<BoqItemRead> {
  return requestJson<BoqItemRead>(`/boq/${boqItemId}/copy-from-kb/${kbItemId}`, {
    method: "POST",
  });
}

export async function exportProjectExcel(
  projectId: string,
  outputType: QuoteType,
  fallbackFilename?: string
): Promise<string> {
  return downloadExcel(`/projects/${projectId}/export?output_type=${outputType}`,
    fallbackFilename || `BOQ_${outputType}.xlsx`, undefined, true);
}

export function exportCommercialQuote(projectId: string, options: {
  sheets: string[];
  vat_rate: string;
  customer: string;
  validity: string;
  payment: string;
  charges: { label: string; kind: "FIXED" | "PERCENT"; value: string }[];
}): Promise<string> {
  return downloadExcel(`/projects/${projectId}/commercial-export`, "CHAO_GIA.xlsx", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(options),
  }, true);
}

export function draftWorkListPath(projectId: string, sheets: string[], excel = false): string {
  const query = new URLSearchParams();
  sheets.forEach((sheet) => query.append("sheets", sheet));
  return `/projects/${projectId}/work-list/${excel ? "draft-excel" : "draft"}?${query}`;
}

export function exportWorkListDraft(projectId: string, sheets: string[]): Promise<string> {
  return downloadExcel(draftWorkListPath(projectId, sheets, true), "BOQ_NHAP.xlsx");
}

async function downloadExcel(path: string, fallbackFilename: string, init?: RequestInit, finalQuote = false): Promise<string> {
  let res = await fetch(`${API_BASE}${path}`, init);
  if (finalQuote && res.status === 409) {
    const detail = (await res.clone().json().catch(() => null))?.detail;
    if (detail?.code === "CAD_WARNINGS_UNRESOLVED" || detail?.code === "CAD_REVIEW_PENDING") {
      const drawings = ((detail.drawings ?? []) as { filename: string; warnings: { code: string }[] }[])
        .map((drawing) => `${drawing.filename} · ${Array.from(new Set(drawing.warnings.map((warning) => warning.code))).join(", ")}`);
      const rows = ((detail.rows ?? []) as { filename: string; description: string; reasons: string[] }[])
        .map((row) => [row.filename, row.description, ...row.reasons].join(" · "));
      const confirmedBy = window.prompt(
        [detail.message, ...drawings, ...rows, "", "Nhập tên của bạn để xác nhận vẫn xuất và ghi nhật ký."].join("\n"),
      )?.trim();
      if (!confirmedBy) throw new Error("Đã hủy xuất báo giá.");
      if (confirmedBy.length > 128) throw new Error("Tên xác nhận tối đa 128 ký tự.");
      const headers = new Headers(init?.headers);
      headers.set("X-CAD-Warning-Override", encodeURIComponent(confirmedBy));
      res = await fetch(`${API_BASE}${path}`, { ...init, headers });
    }
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail
      : body?.detail?.message || `Xuất Excel thất bại (HTTP ${res.status})`);
  }

  const disposition = res.headers.get("Content-Disposition") || "";
  const match = disposition.match(/filename="?([^";]+)"?/i);
  const filename = match?.[1] || fallbackFilename;

  const blob = await res.blob();
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);

  return filename;
}

// Knowledge Base (KB)
export function uploadHistoricalQuote(params: {
  projectName: string;
  provinceCode: string;
  quoteDate: string;
  status: HistoricalQuoteStatus;
  quoteType: QuoteType;
  file: File;
}): Promise<HistoricalQuoteRead> {
  const form = new FormData();
  form.append("project_name", params.projectName);
  form.append("province_code", params.provinceCode);
  form.append("quote_date", params.quoteDate);
  form.append("status", params.status);
  form.append("quote_type", params.quoteType);
  form.append("file", params.file);
  return requestJson<HistoricalQuoteRead>("/kb/quotes/upload", {
    method: "POST",
    body: form,
  });
}

export function listHistoricalQuotes(quoteType?: QuoteType): Promise<HistoricalQuoteRead[]> {
  const params = new URLSearchParams({ limit: "30" });
  if (quoteType) params.set("quote_type", quoteType);
  return requestJson<HistoricalQuoteRead[]>(`/kb/quotes?${params.toString()}`);
}

export function getHistoricalQuoteStatus(quoteId: string): Promise<HistoricalQuoteRead> {
  return requestJson<HistoricalQuoteRead>(`/kb/quotes/${quoteId}`);
}

export function searchHistoricalQuotes(params: {
  q: string;
  quoteType?: QuoteType | null;
  projectId?: string;
  topK?: number;
}): Promise<HistoricalQuoteSearchItem[]> {
  const qs = new URLSearchParams({
    q: params.q,
    top_k: String(params.topK ?? 10),
  });
  if (params.quoteType) {
    qs.set("quote_type", params.quoteType);
  } else if (params.projectId) {
    qs.set("project_id", params.projectId);
  }
  return requestJson<HistoricalQuoteSearchItem[]>(`/kb/quotes/search?${qs.toString()}`);
}
