export type QuoteType = "STATE" | "PRIVATE";

export type DrawingStatus =
  | "PENDING"
  | "CONVERTING"
  | "PARSING"
  | "PARSED"
  | "MAPPING"
  | "MAPPED"
  | "CALCULATED"
  | "FAILED";

export type MappingSource =
  | "MEMORY"
  | "AI_RAG"
  | "MANUAL"
  | "HISTORICAL_KB"
  | "UNMAPPED";

export type HistoricalQuoteStatus = "WON" | "REFERENCE";
export type QuoteIngestStatus = "PENDING" | "PROCESSING" | "COMPLETED" | "FAILED";

export type NumericValue = number | string;

export interface ProjectRead {
  id: string;
  code: string;
  name: string;
  description?: string | null;
  quote_type: QuoteType;
  province_code: string;
  pricing_date: string;
  default_ceiling_height_m: NumericValue;
  default_switch_height_m: NumericValue;
  default_switch_height?: NumericValue;
  default_socket_height_m: NumericValue;
  default_panel_height_m: NumericValue;
  created_at: string;
}

export interface ProjectCreate {
  code: string;
  name: string;
  description?: string;
  quote_type: QuoteType;
  province_code?: string;
  pricing_date?: string;
}

export type ProjectModeUpdate = Pick<ProjectCreate, "quote_type" | "province_code" | "pricing_date">;

export interface ElevationConfig {
  ceiling_height_m: NumericValue;
  fixture_mounting_height_m: NumericValue;
  switch_height_m: NumericValue;
  socket_height_m: NumericValue;
  panel_height_m: NumericValue;
}

export interface ElevationConfigUpdate {
  ceiling_height_m: number;
  fixture_mounting_height_m: number;
  switch_height_m: number;
  socket_height_m: number;
  panel_height_m: number;
  recalculate_immediately: boolean;
}

export type CadUnit = 1 | 2 | 4 | 5 | 6;

export interface CadWarning {
  code: string;
  severity: "info" | "warning" | "error";
  message: string;
  suggestion: string;
  layer?: string;
  block?: string;
  value?: Record<string, unknown>;
}

export interface DrawingStatusRead {
  id: string;
  project_id: string;
  floor_name: string;
  filename: string;
  file_format: "DWG" | "DXF";
  status: DrawingStatus;
  discipline: DrawingDiscipline;
  discipline_confirmed: boolean;
  celery_task_id?: string | null;
  error_message?: string | null;
  insunits?: number | null;
  units_confirmed: CadUnit | null;
  unit_scale_to_m: NumericValue;
  elevation_config: Partial<ElevationConfig>;
  parse_summary: Record<string, unknown>;
  warnings: CadWarning[];
  created_at: string;
  updated_at: string;
}

export type SheetType = "plan" | "detail" | "schematic" | "legend" | "index" | "unknown";

export interface CadSheet {
  id: string;
  label: string;
  caption: string;
  bounds: [number, number, number, number];
  type_guess: SheetType;
  discipline_guess: string | null;
  floor_guess: string | null;
  workshop_guess: string | null;
  scale_text: string | null;
  scale_denominator: number | null;
  detail_scale_denominators: number[];
  floor_inferred: boolean;
  included: boolean;
  confirmed: boolean;
}

export interface CadBlockRule {
  block_name: string;
  scope: "project" | "global";
  action: "default" | "map" | "ignore" | null;
  item_name: string | null;
  device_class?: "switch" | "socket" | "tray" | "lighting" | "plumbing" | "hvac" | "electrical" | null;
  allowed_disciplines?: DrawingDiscipline[] | null;
  deduplicate: boolean;
}

export type DrawingDiscipline = "electrical" | "plumbing" | "hvac" | "other";

export interface ProjectCadRepeat {
  id?: string;
  code: "REPEATED_ACROSS_DRAWINGS" | "CAD_RECOUNT_REQUIRED";
  block: string;
  floor?: string;
  workshop?: string;
  suggested_drawing_id?: string;
  members: { drawing_id: string; filename: string; count?: number }[];
}

export interface ProjectCadReview {
  repeats: ProjectCadRepeat[];
  domain_warning: CadWarning | null;
}

export interface CadOutlineRule {
  target_kind: "block" | "layer";
  name: string;
  scope: "project" | "global";
  enabled: boolean;
}

export interface CadScheduleCell {
  text: string;
  handle: string | null;
  source_key: string;
  position_m: [number, number];
  value?: string;
  unit?: string | null;
}

export interface CadSchedule {
  id: string;
  sheet_id: string;
  sheet: string;
  title: string | null;
  title_handle: string | null;
  header: CadScheduleCell[];
  numeric_columns: number[];
  rows: { id: string; cells: (CadScheduleCell | null)[] }[];
  raw_cells: CadScheduleCell[];
  confidence: "high" | "low";
}

export interface CadScheduleSelection {
  table_id?: string;
  row_id?: string;
  column?: number;
  use_schedule?: boolean;
  confirmed_by: string;
}

export interface CadScheduleComparison {
  table_id: string;
  row_id: string;
  column: number;
  sheet: string;
  title: string | null;
  handle: string | null;
  plan_value: string;
  value: string;
  source_value: string;
  unit: string;
  difference: string | null;
  difference_pct: string | null;
  threshold_pct: string;
  exceeds_threshold: boolean;
  applied: boolean;
  stale: boolean;
}

export interface BoqItemRead {
  id: string;
  drawing_id: string;
  sheet_id?: string | null;
  schedule_comparison?: CadScheduleComparison | null;
  sheet_breakdown?: { sheet_id: string | null; label: string; count?: number; saved_count?: number; length_m?: number;
    project_suppressed_count?: number;
    unclassified_plan_count?: number; unclassified_retained_handles?: string[];
    raw_length_m?: number; merged_length_m?: number; overlapped_length_m?: number; length_rule?: "raw" | "merged" | "block_outline_area_width";
    outline_source_block?: string;
    outline_widths?: { width_mm: number; raw_outline_count: number; retained_outline_count: number; estimated_length_m: number;
      sources: { path: string; depth: number; width_mm: number; estimated_length_m: number; retained: boolean; duplicate_of?: string }[] }[];
    dedup_decisions?: { source_handle: string; winner_handle: string; winner_sheet: string;
      device_class: string | null; rule: string; retained: boolean }[] }[] | null;
  system_category:
    | "LIGHTING"
    | "POWER_SOCKET"
    | "ELECTRICAL_POWER"
    | "HVAC"
    | "PLUMBING"
    | "UNKNOWN";
  layer_name: string;
  block_name?: string | null;
  description: string;
  specification?: string | null;
  brand_origin?: string | null;
  norm_code: string;
  norm_unit?: string | null;
  norm_quantity?: NumericValue | null;
  unit_mapping_needs_review?: boolean;
  cad_review_required?: boolean;
  cad_review_reasons?: string[];
  project_suppressions?: { sheet_id: string | null; label: string; count: number; reason: "discipline" | "repeat" | "recount_required" }[];
  source_kb_item_id?: string | null;
  mapping_source: MappingSource;
  ai_confidence?: number | null;
  ai_reason?: string | null;
  unit: string;
  horizontal_qty: NumericValue;
  vertical_qty: NumericValue;
  total_qty: NumericValue;
  calculation_formula?: string | null;
  material_unit_price?: NumericValue | null;
  labor_unit_price?: NumericValue | null;
  market_material_price: NumericValue;
  market_labor_price: NumericValue;
  material_cost_state: NumericValue;
  labor_cost_state: NumericValue;
  machine_cost_state: NumericValue;
  material_cost: NumericValue;
  labor_cost: NumericValue;
  machine_cost: NumericValue;
  total_cost: NumericValue;
  is_approved: boolean;
  approved_by?: string | null;
}

export interface BoqItemUpdate {
  description?: string;
  specification?: string;
  brand_origin?: string;
  unit?: string;
  norm_code?: string;
  total_qty?: number;
  material_unit_price?: number;
  labor_unit_price?: number;
}

export interface ApproveBoqRequest {
  norm_code: string;
  approved_by?: string;
  save_to_memory?: boolean;
  memory_scope_project_only?: boolean;
}

export interface NormCatalogRead {
  id: string;
  norm_code: string;
  name: string;
  unit: string;
  appendix_ref: string;
  category: string;
  effective_from: string;
  effective_to?: string | null;
  province_code?: string | null;
}

export interface SeedSampleResponse {
  inserted_norms: number;
  inserted_unit_prices: number;
  province_code: string;
  effective_from: string;
}

export interface HistoricalQuoteRead {
  id: string;
  project_name: string;
  province_code: string;
  quote_date: string;
  status: HistoricalQuoteStatus;
  quote_type: QuoteType;
  file_path: string;
  ingest_status: QuoteIngestStatus;
  celery_task_id?: string | null;
  error_message?: string | null;
  created_at: string;
}

export interface HistoricalQuoteSearchItem {
  id: string;
  quote_id: string;
  project_name: string;
  province_code: string;
  quote_date: string;
  quote_status: HistoricalQuoteStatus;
  quote_type: QuoteType;
  is_outdated: boolean;
  similarity_score: number;
  system_type?: string | null;
  norm_code?: string | null;
  item_name: string;
  specification?: string | null;
  brand_origin?: string | null;
  unit?: string | null;
  material_unit_price: NumericValue;
  labor_unit_price: NumericValue;
  machine_unit_price: NumericValue;
}

export interface PreviewBlock {
  layer_name: string;
  block_name: string;
  quantity_count: number;
  nearest_text: string | null;
}

export interface PreviewPolyline {
  layer_name: string;
  segment_count: number;
  total_length_m: number;
  nearest_text: string | null;
}

export interface ParsePreviewResult {
  filename: string;
  unit_scale_to_m: number;
  blocks: PreviewBlock[];
  polylines: PreviewPolyline[];
  warnings: CadWarning[];
}

export interface RenderJsonPayload {
  units: string;
  insunits: number;
  scale_to_m: number;
  bounds_m: [number, number, number, number];
  layers: string[];
  blocks: Array<{
    layer: string;
    name: string;
    x: number;
    y: number;
    attribs?: Record<string, string>;
  }>;
  polylines: Array<{
    layer: string;
    type: string;
    length_m: number;
    points: Array<[number, number]>;
  }>;
  texts: Array<{
    text: string;
    x: number;
    y: number;
    layer: string;
  }>;
}

export function toNumber(val: NumericValue | null | undefined): number {
  if (val === null || val === undefined || val === "") return 0;
  const parsed = typeof val === "number" ? val : Number(val);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function formatCurrencyVnd(val: NumericValue | null | undefined): string {
  return new Intl.NumberFormat("vi-VN", {
    style: "decimal",
    maximumFractionDigits: 0,
  }).format(toNumber(val));
}

export function formatQty(val: NumericValue | null | undefined): string {
  const num = toNumber(val);
  return Number.isInteger(num)
    ? num.toString()
    : num.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 3 });
}
