"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BoqTable } from "@/components/BoqTable";
import { CadCanvasViewer } from "@/components/CadCanvasViewer";
import { CadSheetsPanel } from "@/components/CadSheetsPanel";
import { CadSchedulesPanel } from "@/components/CadSchedulesPanel";
import { DrawingCadReview } from "@/components/CadWarningsPanel";
import { DrawingSidebar } from "@/components/DrawingSidebar";
import { KbDrawer } from "@/components/KbDrawer";
import { ProjectBar } from "@/components/ProjectBar";
import { ProjectHub } from "@/components/ProjectHub";
import { ProjectCadReview } from "@/components/ProjectCadReview";
import {
  approveBoqItem,
  confirmDrawingUnits,
  copyBoqFromKb,
  createProject,
  deleteProject,
  exportProjectExcel,
  getDrawingBoq,
  getDrawingRenderJson,
  getDrawingStatus,
  getHistoricalQuoteStatus,
  listHistoricalQuotes,
  listNorms,
  listProjectDrawings,
  listProjects,
  parsePreviewDxf,
  searchHistoricalQuotes,
  seedSampleNorms,
  updateBoqItem,
  updateDrawingElevations,
  updateProjectMode,
  uploadDrawing,
  uploadHistoricalQuote,
} from "@/lib/api";
import type {
  BoqItemRead,
  BoqItemUpdate,
  CadSheet,
  CadUnit,
  CadWarning,
  DrawingStatusRead,
  ElevationConfigUpdate,
  HistoricalQuoteRead,
  HistoricalQuoteSearchItem,
  HistoricalQuoteStatus,
  NormCatalogRead,
  ProjectCreate,
  ProjectModeUpdate,
  ProjectRead,
  QuoteType,
  RenderJsonPayload,
} from "@/lib/types";
import { WorkListPanel, type WorkListSummary } from "@/components/WorkListPanel";

type WorkflowStep = "intake" | "quote" | "export";

const EMPTY_WORK_LIST_SUMMARY: WorkListSummary = {
  loaded: false,
  totalRows: 0,
  sheets: [],
  pendingCount: 0,
  missingPriceCount: 0,
  doubleCountClusters: 0,
  hasDoubleCount: false,
};

interface ToastNotice {
  kind: "success" | "error" | "info";
  text: string;
}

export default function HomePage() {
  const [step, setStep] = useState<WorkflowStep>("intake");
  const [loadingProjects, setLoadingProjects] = useState(true);
  const [drawingsLoaded, setDrawingsLoaded] = useState(false);
  const [workListSummary, setWorkListSummary] = useState<WorkListSummary>(EMPTY_WORK_LIST_SUMMARY);
  const [showCadBoqInListMode, setShowCadBoqInListMode] = useState(false);
  const autoRouteProjectRef = useRef<string | null>(null);
  const kbDialogRef = useRef<HTMLDialogElement>(null);
  const [projects, setProjects] = useState<ProjectRead[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [deletingProjectId, setDeletingProjectId] = useState<string | null>(null);
  const [norms, setNorms] = useState<NormCatalogRead[]>([]);

  const [drawings, setDrawings] = useState<DrawingStatusRead[]>([]);
  const [activeDrawingId, setActiveDrawingId] = useState<string>("");
  const [sheetFocus, setSheetFocus] = useState<{ drawingId: string; bounds: CadSheet["bounds"] } | null>(null);
  const [boqItems, setBoqItems] = useState<BoqItemRead[]>([]);
  const [selectedBoqId, setSelectedBoqId] = useState<string | null>(null);

  const [showCanvas, setShowCanvas] = useState(false);
  const [warningFocus, setWarningFocus] = useState<{ drawingId: string; warning: CadWarning } | null>(null);
  const [renderData, setRenderData] = useState<RenderJsonPayload | null>(null);
  const [loadingRender, setLoadingRender] = useState(false);

  const [kbOpen, setKbOpen] = useState(false);
  const [kbInitialQuery, setKbInitialQuery] = useState("");
  const [kbCrossSearch, setKbCrossSearch] = useState(false);
  const [kbQuotes, setKbQuotes] = useState<HistoricalQuoteRead[]>([]);
  const [kbResults, setKbResults] = useState<HistoricalQuoteSearchItem[]>([]);
  const [searchingKb, setSearchingKb] = useState(false);
  const [uploadingKb, setUploadingKb] = useState(false);
  const [applyingKbId, setApplyingKbId] = useState<string | null>(null);

  const [seedingNorms, setSeedingNorms] = useState(false);
  const [uploadingDrawing, setUploadingDrawing] = useState(false);
  const [updatingElevations, setUpdatingElevations] = useState(false);
  const [confirmingUnits, setConfirmingUnits] = useState(false);
  const [loadingBoq, setLoadingBoq] = useState(false);
  const [exportingType, setExportingType] = useState<QuoteType | null>(null);
  const [savingSheets, setSavingSheets] = useState(false);
  const [notice, setNotice] = useState<ToastNotice | null>(null);

  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const kbPollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const kbSearchId = useRef(0);
  const drawingRequestId = useRef(0);
  const sheetSaves = useRef(new Set<Promise<void>>());
  const startingRecounts = useRef(new Map<string, string>());
  const activeDrawingRef = useRef(activeDrawingId);
  activeDrawingRef.current = activeDrawingId;

  const selectedProject = useMemo(
    () => projects.find((p) => p.id === selectedProjectId) || null,
    [projects, selectedProjectId]
  );

  const activeDrawing = useMemo(
    () => drawings.find((d) => d.id === activeDrawingId && d.project_id === selectedProjectId) || null,
    [drawings, activeDrawingId, selectedProjectId]
  );

  const selectedBoqItem = useMemo(
    () => boqItems.find((b) => b.id === selectedBoqId) || null,
    [boqItems, selectedBoqId]
  );

  const showToast = useCallback((kind: ToastNotice["kind"], text: string) => {
    setNotice({ kind, text });
  }, []);

  const refreshDrawingData = useCallback(async (drawingId: string) => {
    const requestId = ++drawingRequestId.current;
    setLoadingBoq(true);
    try {
      const rows = await getDrawingBoq(drawingId);
      if (requestId !== drawingRequestId.current || activeDrawingRef.current !== drawingId) return;
      setBoqItems(rows);
      setSelectedBoqId((prev) => (prev && rows.some((r) => r.id === prev) ? prev : rows[0]?.id || null));
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Không tải được bảng BOQ.");
    } finally {
      if (requestId === drawingRequestId.current) setLoadingBoq(false);
    }
  }, [showToast]);

  // Initial load: projects, norms, KB list (start at ProjectHub landing screen)
  useEffect(() => {
    (async () => {
      setLoadingProjects(true);
      try {
        const [projList, normList, quoteList] = await Promise.all([
          listProjects(),
          listNorms(),
          listHistoricalQuotes().catch(() => [] as HistoricalQuoteRead[]),
        ]);
        setProjects(projList);
        setNorms(normList);
        setKbQuotes(quoteList);
      } catch (err) {
        showToast("error", err instanceof Error ? err.message : "Không kết nối được Backend API.");
      } finally {
        setLoadingProjects(false);
      }
    })();
  }, [showToast]);

  // Load drawings when selectedProjectId changes
  useEffect(() => {
    let cancelled = false;
    setDrawingsLoaded(false);
    setWorkListSummary(EMPTY_WORK_LIST_SUMMARY);
    setShowCadBoqInListMode(false);
    if (!selectedProjectId) {
      setDrawings([]);
      setActiveDrawingId("");
      setBoqItems([]);
      setRenderData(null);
      return;
    }

    (async () => {
      try {
        const list = await listProjectDrawings(selectedProjectId);
        if (cancelled) return;
        for (const drawing of list) {
          if (!drawing.parse_summary?.sheet_recount_pending) startingRecounts.current.delete(drawing.id);
        }
        setDrawings(list);
        if (list.length > 0) {
          setActiveDrawingId(list[0].id);
        } else {
          setActiveDrawingId("");
          setBoqItems([]);
          setRenderData(null);
        }
      } catch (err) {
        if (!cancelled) showToast("error", err instanceof Error ? err.message : "Không tải được danh sách bản vẽ.");
      } finally {
        if (!cancelled) setDrawingsLoaded(true);
      }
    })();
    return () => { cancelled = true; };
  }, [selectedProjectId, showToast]);

  // Auto-route opened existing project: if it already has a list or drawings -> Step 2 (Quote), else Step 1 (Intake)
  useEffect(() => {
    if (!selectedProjectId || autoRouteProjectRef.current !== selectedProjectId) return;
    if (!drawingsLoaded || !workListSummary.loaded) return;
    autoRouteProjectRef.current = null;
    if (workListSummary.totalRows > 0 || drawings.length > 0) {
      setStep("quote");
    } else {
      setStep("intake");
    }
  }, [selectedProjectId, drawingsLoaded, workListSummary.loaded, workListSummary.totalRows, drawings.length]);

  const activeDrawingStatus = activeDrawing?.status;
  const canvasRequested = showCanvas;
  const recountPending = drawings.some((drawing) => drawing.parse_summary?.sheet_recount_pending);
  const finalExportDisabled = savingSheets || recountPending;
  const backgroundRecounts = drawings.filter((d) => d.id !== activeDrawingId
    && d.parse_summary?.sheet_recount_pending && d.status !== "FAILED").map((d) => d.id).join(",");

  useEffect(() => {
    if (!backgroundRecounts) return;
    let active = true;
    const handle = setInterval(async () => {
      const updates = await Promise.allSettled(backgroundRecounts.split(",").map(getDrawingStatus));
      if (!active) return;
      for (const result of updates) {
        if (result.status !== "fulfilled") continue;
        const updated = result.value;
        if (!updated.parse_summary?.sheet_recount_pending) startingRecounts.current.delete(updated.id);
        setDrawings((current) => current.map((d) => d.id === updated.id ? updated : d));
      }
    }, 2500);
    return () => { active = false; clearInterval(handle); };
  }, [backgroundRecounts]);

  useEffect(() => {
    const dialog = kbDialogRef.current;
    if (kbOpen && dialog && !dialog.open) dialog.showModal();
  }, [kbOpen]);

  // Load BOQ and poll status when activeDrawing changes
  useEffect(() => {
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
    if (!activeDrawingId || !activeDrawingStatus) return;

    if (activeDrawingStatus === "CALCULATED") {
      refreshDrawingData(activeDrawingId);
      return;
    }

    if (activeDrawingStatus === "FAILED") {
      setBoqItems([]);
      return;
    }

    // Poll every 2.5s until CALCULATED or FAILED
    pollTimerRef.current = setInterval(async () => {
      try {
        const updated = await getDrawingStatus(activeDrawingId);
        if (!updated.parse_summary?.sheet_recount_pending) startingRecounts.current.delete(updated.id);
        setDrawings((prev) => prev.map((d) => (d.id === updated.id ? updated : d)));

        if (updated.status === "CALCULATED") {
          if (pollTimerRef.current) {
            clearInterval(pollTimerRef.current);
            pollTimerRef.current = null;
          }
          await refreshDrawingData(updated.id);
          showToast("success", `Bản vẽ ${updated.filename} đã bóc tách & tính toán xong.`);
        } else if (updated.status === "FAILED") {
          if (pollTimerRef.current) {
            clearInterval(pollTimerRef.current);
            pollTimerRef.current = null;
          }
          showToast("error", updated.error_message || "Xử lý bản vẽ thất bại.");
        }
      } catch (err) {
        if (pollTimerRef.current) {
          clearInterval(pollTimerRef.current);
          pollTimerRef.current = null;
        }
        showToast("error", err instanceof Error ? err.message : "Lỗi kiểm tra trạng thái bản vẽ.");
      }
    }, 2500);

    return () => {
      if (pollTimerRef.current) {
        clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
    };
  }, [activeDrawingId, activeDrawingStatus, refreshDrawingData, showToast]);

  // Load render-json when canvas is toggled open
  useEffect(() => {
    if (!canvasRequested || !activeDrawing || ["PENDING", "CONVERTING", "PARSING"].includes(activeDrawing.status)) {
      return;
    }
    let cancelled = false;
    setLoadingRender(true);
    getDrawingRenderJson(activeDrawing.id)
      .then((payload) => {
        if (!cancelled) setRenderData(payload);
      })
      .catch(() => {
        if (!cancelled) setRenderData(null);
      })
      .finally(() => {
        if (!cancelled) setLoadingRender(false);
      });
    return () => {
      cancelled = true;
    };
  }, [canvasRequested, activeDrawing]);

  // Poll pending KB quote ingests
  useEffect(() => {
    const pendingIds = kbQuotes
      .filter((q) => q.ingest_status === "PENDING" || q.ingest_status === "PROCESSING")
      .map((q) => q.id);

    if (kbPollTimerRef.current) {
      clearInterval(kbPollTimerRef.current);
      kbPollTimerRef.current = null;
    }
    if (pendingIds.length === 0) return;

    kbPollTimerRef.current = setInterval(async () => {
      try {
        const updates = await Promise.all(pendingIds.map((id) => getHistoricalQuoteStatus(id)));
        setKbQuotes((prev) =>
          prev.map((item) => updates.find((u) => u.id === item.id) || item)
        );
      } catch {
        // ignore transient poll error
      }
    }, 2500);

    return () => {
      if (kbPollTimerRef.current) {
        clearInterval(kbPollTimerRef.current);
        kbPollTimerRef.current = null;
      }
    };
  }, [kbQuotes]);

  const openExistingProject = (projectId: string) => {
    autoRouteProjectRef.current = projectId;
    setSelectedProjectId(projectId);
    setStep("quote");
    setShowCanvas(false);
  };

  const handleCreateProject = async (payload: ProjectCreate) => {
    try {
      const created = await createProject(payload);
      setProjects((prev) => [created, ...prev]);
      autoRouteProjectRef.current = null;
      setSelectedProjectId(created.id);
      setStep("intake");
      setShowCanvas(false);
      showToast("success", `Đã tạo dự án ${created.code}. Hãy thêm bản vẽ và/hoặc list công việc.`);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Tạo dự án thất bại.");
      throw err;
    }
  };

  const handleDeleteProject = async (project: ProjectRead) => {
    if (deletingProjectId !== null) return;
    const confirmed = window.confirm(
      `Xóa dự án “${project.name}” (${project.code})?\nDanh mục công việc, bản ghi bản vẽ và kết quả BOQ của dự án sẽ bị xóa khỏi ứng dụng.`
    );
    if (!confirmed) return;

    setDeletingProjectId(project.id);
    try {
      await deleteProject(project.id);
      if (autoRouteProjectRef.current === project.id) autoRouteProjectRef.current = null;
      setSelectedProjectId((id) => id === project.id ? "" : id);
      setProjects((current) => current.filter((item) => item.id !== project.id));
      showToast("success", `Đã xóa dự án ${project.code}.`);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Không xóa được dự án.");
    } finally {
      setDeletingProjectId(null);
    }
  };

  const handleUpdateProjectMode = async (projectId: string, payload: ProjectModeUpdate) => {
    const updated = await updateProjectMode(projectId, payload);
    setProjects((prev) => prev.map((project) => project.id === projectId ? updated : project));
    kbSearchId.current++;
    setKbResults([]);
    setKbInitialQuery("");
    setKbCrossSearch(false);
    setSearchingKb(false);
    const drawingId = activeDrawingRef.current;
    await (drawingId ? refreshDrawingData(drawingId) : Promise.resolve());
    showToast("success", `Đã tính lại thành tiền theo chế độ ${updated.quote_type === "STATE" ? "Nhà nước" : "Tư nhân"}.`);
  };

  const handleSeedNorms = async () => {
    setSeedingNorms(true);
    try {
      const res = await seedSampleNorms();
      const updatedNorms = await listNorms();
      setNorms(updatedNorms);
      showToast(
        "success",
        `Đã nạp định mức mẫu: +${res.inserted_norms} định mức, +${res.inserted_unit_prices} đơn giá (Tỉnh ${res.province_code}).`
      );
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Nạp định mức mẫu thất bại.");
    } finally {
      setSeedingNorms(false);
    }
  };

  const handleUploadDrawing = async (floorName: string, file: File) => {
    if (!selectedProject) return;
    setUploadingDrawing(true);
    try {
      const created = await uploadDrawing(selectedProject.id, floorName, file);
      setDrawings((prev) => [created, ...prev]);
      setActiveDrawingId(created.id);
      setBoqItems([]);
      setRenderData(null);
      showToast("info", `Đã tải lên ${created.filename}. Đang chờ Celery xử lý...`);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Upload bản vẽ thất bại.");
    } finally {
      setUploadingDrawing(false);
    }
  };

  const handleUpdateElevations = async (payload: ElevationConfigUpdate) => {
    if (!activeDrawing) return;
    setUpdatingElevations(true);
    try {
      const updated = await updateDrawingElevations(activeDrawing.id, payload);
      setDrawings((prev) => prev.map((d) => (d.id === updated.id ? updated : d)));
      showToast("info", "Đã cập nhật cao độ — đang tính lại chiều dài đoạn đứng...");
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Cập nhật cao độ thất bại.");
    } finally {
      setUpdatingElevations(false);
    }
  };

  const handleConfirmUnits = async (units: CadUnit) => {
    if (!activeDrawing) return;
    setConfirmingUnits(true);
    try {
      const updated = await confirmDrawingUnits(activeDrawing.id, units);
      setDrawings((previous) => previous.map((drawing) => drawing.id === updated.id ? updated : drawing));
      if (activeDrawingRef.current === updated.id) {
        setWarningFocus(null);
        await refreshDrawingData(updated.id);
      }
      showToast("success", "Đã xác nhận đơn vị và tính lại chiều dài CAD.");
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Xác nhận đơn vị thất bại.");
    } finally {
      setConfirmingUnits(false);
    }
  };

  const handleSaveBoqRow = async (boqItemId: string, patch: BoqItemUpdate) => {
    try {
      const updated = await updateBoqItem(boqItemId, patch);
      if (activeDrawingRef.current === updated.drawing_id) await refreshDrawingData(updated.drawing_id);
      showToast("success", "Đã lưu thay đổi dòng BOQ.");
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Lưu dòng BOQ thất bại.");
      throw err;
    }
  };

  const handleApproveBoqRow = async (boqItemId: string, normCode: string) => {
    try {
      const updated = await approveBoqItem(boqItemId, {
        norm_code: normCode,
        approved_by: "QS_Engineer",
        save_to_memory: true,
        memory_scope_project_only: false,
      });
      if (activeDrawingRef.current === updated.drawing_id) await refreshDrawingData(updated.drawing_id);
      showToast("success", `Đã duyệt mã ${updated.norm_code} và lưu vào MappingMemory.`);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Duyệt dòng BOQ thất bại.");
    }
  };

  const handleOpenKbForRow = async (item: BoqItemRead) => {
    setSelectedBoqId(item.id);
    setKbOpen(true);
    const seedQuery = item.description || item.block_name || item.layer_name;
    setKbInitialQuery(seedQuery);
    setKbCrossSearch(false);
    await handleSearchKb(seedQuery, selectedProject?.quote_type || "PRIVATE");
  };

  const handleSearchKb = async (queryText: string, filterType: QuoteType | "ALL") => {
    const requestId = ++kbSearchId.current;
    setKbResults([]);
    setSearchingKb(true);
    try {
      const res = await searchHistoricalQuotes({
        q: queryText,
        quoteType: filterType === "ALL" ? null : filterType,
        topK: 12,
      });
      if (requestId === kbSearchId.current) setKbResults(res);
    } catch (err) {
      if (requestId === kbSearchId.current) {
        showToast("error", err instanceof Error ? err.message : "Tìm kiếm KB thất bại.");
      }
    } finally {
      if (requestId === kbSearchId.current) setSearchingKb(false);
    }
  };

  const handleUploadKbQuote = async (params: {
    projectName: string;
    provinceCode: string;
    quoteDate: string;
    status: HistoricalQuoteStatus;
    quoteType: QuoteType;
    file: File;
  }) => {
    setUploadingKb(true);
    try {
      const created = await uploadHistoricalQuote(params);
      setKbQuotes((prev) => [created, ...prev]);
      showToast("info", `Đã tải báo giá ${created.project_name} vào hàng đợi index KB.`);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Upload báo giá cũ thất bại.");
    } finally {
      setUploadingKb(false);
    }
  };

  const handleApplyKbItem = async (boqItemId: string, kbItemId: string) => {
    setApplyingKbId(kbItemId);
    try {
      const updated = await copyBoqFromKb(boqItemId, kbItemId);
      if (activeDrawingRef.current === updated.drawing_id) await refreshDrawingData(updated.drawing_id);
      showToast("success", "Đã áp dụng đơn giá từ Kho KB vào dòng BOQ.");
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Áp dụng đơn giá KB thất bại.");
    } finally {
      setApplyingKbId(null);
    }
  };

  const trackSheetSave = (operation: () => Promise<void>) => {
    const save = Promise.resolve().then(operation);
    sheetSaves.current.add(save);
    setSavingSheets(true);
    const complete = () => {
      sheetSaves.current.delete(save);
      setSavingSheets(sheetSaves.current.size > 0);
    };
    void save.then(complete, complete);
    return save;
  };

  const canStartFinalExport = async () => {
    if (sheetSaves.current.size) {
      await Promise.allSettled(Array.from(sheetSaves.current));
      return false;
    }
    return !recountPending && !Array.from(startingRecounts.current.values()).includes(selectedProjectId);
  };

  const handleExportExcel = async (outputType: QuoteType) => {
    if (!selectedProject || !await canStartFinalExport()) return;
    setExportingType(outputType);
    try {
      await exportProjectExcel(
        selectedProject.id,
        outputType,
        `BOQ_${outputType}_${selectedProject.code}.xlsx`
      );
      showToast("success", "Đã xuất file Excel.");
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Xuất Excel thất bại.");
    } finally {
      setExportingType(null);
    }
  };

  const selectDrawing = (drawingId: string) => {
    if (drawingId === activeDrawingId) return;
    setActiveDrawingId(drawingId);
    setBoqItems([]);
    setSelectedBoqId(null);
    setWarningFocus(null);
    setSheetFocus(null);
    setRenderData(null);
  };

  const selectBoqItem = (item: BoqItemRead) => {
    setWarningFocus(null);
    setSelectedBoqId(item.id);
  };

  const cadReview = activeDrawing && (
    <>
      <ProjectCadReview key={`discipline-${activeDrawing.id}`} drawing={activeDrawing} rows={boqItems} trackSave={trackSheetSave}
        onUpdated={async (updated) => {
          if (updated) setDrawings((previous) => previous.map((drawing) => drawing.id === updated.id ? updated : drawing));
          if (activeDrawingRef.current === activeDrawing.id) await refreshDrawingData(activeDrawing.id);
        }} />
      <DrawingCadReview key={`${activeDrawing.id}:${activeDrawing.units_confirmed}`} drawing={activeDrawing}
        confirming={confirmingUnits} onConfirm={handleConfirmUnits}
        onFocus={(warning) => { setSheetFocus(null); setWarningFocus({ drawingId: activeDrawing.id, warning }); setShowCanvas(true); }} />
      <CadSheetsPanel key={`sheets-${activeDrawing.id}`} drawing={activeDrawing}
        trackSave={trackSheetSave}
        onConfirmed={() => void refreshDrawingData(activeDrawing.id)}
        onFocus={(sheet) => {
          setSheetFocus(sheet ? { drawingId: activeDrawing.id, bounds: sheet.bounds } : null);
          setWarningFocus(null);
          setShowCanvas(true);
        }}
        onUpdated={(updated) => {
          if (updated.parse_summary?.sheet_recount_pending) startingRecounts.current.set(updated.id, updated.project_id);
          setDrawings((previous) => previous.map((drawing) => drawing.id === updated.id ? updated : drawing));
        }} />
      <CadSchedulesPanel key={`schedules-${activeDrawing.id}`} drawing={activeDrawing} selected={selectedBoqItem} trackSave={trackSheetSave}
        onSaved={() => { if (activeDrawingRef.current === activeDrawing.id) void refreshDrawingData(activeDrawing.id); }} />
    </>
  );
  const drawingScale = Number(activeDrawing?.unit_scale_to_m ?? 1);
  const frameBounds = sheetFocus?.drawingId === activeDrawingId
    ? sheetFocus.bounds.map((coordinate) => coordinate * drawingScale) as CadSheet["bounds"] : undefined;
  const cadViewer = <CadCanvasViewer renderData={renderData} selectedItem={selectedBoqItem} loading={loadingRender}
    frameBounds={frameBounds}
    warningFocus={warningFocus?.drawingId === activeDrawingId ? warningFocus.warning : undefined} />;

  const resetWorkspaceForProject = (id: string) => {
    setNotice(null);
    kbSearchId.current++;
    setSearchingKb(false);
    setKbResults([]);
    setKbInitialQuery("");
    setKbCrossSearch(false);
    setBoqItems([]);
    setSelectedBoqId(null);
    setActiveDrawingId("");
    setDrawings([]);
    setRenderData(null);
    openExistingProject(id);
  };

  const readyDrawingsCount = drawings.filter((d) => d.status === "CALCULATED").length;
  const processingDrawingsCount = drawings.filter((d) => !["CALCULATED", "FAILED"].includes(d.status)).length;
  const hasWorkList = workListSummary.totalRows > 0;
  const canProceedToQuote = hasWorkList || drawings.length > 0;

  const cadNeedConfirmCount = useMemo(() => {
    if (!selectedProject || boqItems.length === 0) return 0;
    if (selectedProject.quote_type === "PRIVATE") {
      return boqItems.filter(
        (item) => Number(item.market_material_price || 0) === 0 && Number(item.market_labor_price || 0) === 0
      ).length;
    }
    return boqItems.filter((item) => !item.norm_code || item.norm_code === "UNMAPPED" || !item.is_approved).length;
  }, [selectedProject, boqItems]);

  const listNeedConfirmCount =
    workListSummary.pendingCount + workListSummary.missingPriceCount + workListSummary.doubleCountClusters;
  const totalNeedConfirm = hasWorkList ? listNeedConfirmCount : cadNeedConfirmCount;

  const toastBanner = notice && (
    <div className="mx-auto mt-3 max-w-[1680px] px-4">
      <div
        role={notice.kind === "error" ? "alert" : "status"}
        className={`flex items-center justify-between rounded-md border px-3 py-2 text-xs ${
          notice.kind === "error"
            ? "border-red-200 bg-red-50 text-red-800"
            : notice.kind === "success"
            ? "border-emerald-200 bg-emerald-50 text-emerald-800"
            : "border-blue-200 bg-blue-50 text-blue-800"
        }`}
      >
        <span>{notice.text}</span>
        <button
          type="button"
          onClick={() => setNotice(null)}
          className="ml-4 font-semibold opacity-70 hover:opacity-100"
        >
          ✕
        </button>
      </div>
    </div>
  );

  const kbModal = kbOpen && (
    <dialog
      ref={kbDialogRef}
      aria-label="Kho báo giá cũ"
      onClose={() => setKbOpen(false)}
      onClick={(event) => {
        if (event.target === event.currentTarget) event.currentTarget.close();
      }}
      className="fixed inset-y-0 left-auto right-0 m-0 h-dvh max-h-none w-full max-w-[440px] overflow-y-auto bg-white p-0 shadow-2xl backdrop:bg-slate-900/45"
    >
      <KbDrawer
        key={`${selectedProjectId}:${selectedProject?.quote_type}`}
        open={kbOpen}
        onClose={() => kbDialogRef.current?.close()}
        selectedBoqItem={selectedBoqItem}
        projectQuoteType={selectedProject?.quote_type || "PRIVATE"}
        crossSearch={kbCrossSearch}
        onCrossSearchChange={setKbCrossSearch}
        initialQuery={kbInitialQuery}
        quotes={kbQuotes}
        searchResults={kbResults}
        searching={searchingKb}
        uploadingQuote={uploadingKb}
        applyingKbId={applyingKbId}
        onSearch={handleSearchKb}
        onUploadQuote={handleUploadKbQuote}
        onApplyKbItem={handleApplyKbItem}
      />
    </dialog>
  );

  if (!selectedProject) {
    return (
      <>
        {toastBanner}
        <ProjectHub
          projects={projects}
          loading={loadingProjects}
          onSelectProject={(project) => resetWorkspaceForProject(project.id)}
          onCreateProject={handleCreateProject}
          onDeleteProject={handleDeleteProject}
          deletingProjectId={deletingProjectId}
          onOpenKb={() => setKbOpen(true)}
        />
        {kbModal}
      </>
    );
  }

  const steps: { id: WorkflowStep; num: number; label: string; hint: string; badge?: string }[] = [
    {
      id: "intake",
      num: 1,
      label: "Thêm bản vẽ & List",
      hint: `${drawings.length} bản vẽ · ${hasWorkList ? `${workListSummary.sheets.length} sheet list` : "Không dùng list"}`,
    },
    {
      id: "quote",
      num: 2,
      label: "Báo giá & Xác nhận",
      hint: hasWorkList ? `${workListSummary.totalRows} công tác` : `${boqItems.length} dòng BOQ CAD`,
      badge: totalNeedConfirm > 0 ? `${totalNeedConfirm} cần xác nhận` : canProceedToQuote ? "✓ Đủ dữ liệu" : undefined,
    },
    {
      id: "export",
      num: 3,
      label: "Tải file Excel",
      hint: selectedProject.quote_type === "STATE" ? "Dự toán Nhà nước" : "Báo giá Tư nhân",
    },
  ];

  const isStateProject = selectedProject.quote_type === "STATE";

  return (
    <div className="min-h-screen bg-[#f3f6fa] text-slate-900">
      <ProjectBar
        projects={projects}
        selectedProject={selectedProject}
        onBackToHub={() => {
          autoRouteProjectRef.current = null;
          setNotice(null);
          setSelectedProjectId("");
        }}
        onSelectProject={resetWorkspaceForProject}
        onCreateProject={handleCreateProject}
        onDeleteProject={handleDeleteProject}
        deletingProjectId={deletingProjectId}
        onUpdateProjectMode={handleUpdateProjectMode}
        onSeedNorms={handleSeedNorms}
        onExportExcel={handleExportExcel}
        onToggleKbDrawer={() => setKbOpen((v) => !v)}
        kbOpen={kbOpen}
        seedingNorms={seedingNorms}
        exportDisabled={!canProceedToQuote || finalExportDisabled}
        exportingType={exportingType}
      />

      {toastBanner}

      <main className="mx-auto max-w-[1680px] px-4 py-5 sm:px-6 sm:py-7">
        {/* Project Banner + 3-Step Guided Stepper */}
        <header className="rounded-2xl border border-slate-800 bg-[#11253c] text-white shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-4 px-5 py-5 sm:px-7">
            <div>
              <p className="text-xs font-semibold tracking-wide text-blue-200">{selectedProject.code}</p>
              <h1 className="mt-1 break-words text-xl font-bold tracking-tight sm:text-2xl">{selectedProject.name}</h1>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span
                className={`rounded-full px-3 py-1 font-semibold ${
                  isStateProject ? "bg-blue-500/25 text-blue-100" : "bg-emerald-500/25 text-emerald-100"
                }`}
              >
                {isStateProject ? "Dự toán Nhà nước" : "Báo giá Tư nhân"}
              </span>
            </div>
          </div>

          <nav
            aria-label="Các bước lập báo giá"
            className="grid gap-2 rounded-b-2xl border-t border-white/10 bg-white/5 p-3 sm:grid-cols-3 sm:px-5"
          >
            {steps.map((s) => {
              const active = step === s.id;
              return (
                <button
                  key={s.id}
                  type="button"
                  aria-current={active ? "step" : undefined}
                  onClick={() => setStep(s.id)}
                  className={`flex items-center justify-between gap-3 rounded-xl px-4 py-3 text-left transition-colors ${
                    active
                      ? "bg-white text-[#11253c] shadow-sm"
                      : "text-slate-200 hover:bg-white/10 hover:text-white"
                  }`}
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <span
                      className={`grid h-7 w-7 shrink-0 place-items-center rounded-full text-xs font-bold ${
                        active ? "bg-[#11253c] text-white" : "bg-white/15 text-white"
                      }`}
                    >
                      {s.num}
                    </span>
                    <div className="min-w-0">
                      <div className="truncate text-sm font-bold">{s.label}</div>
                      <div className={`truncate text-[11px] ${active ? "text-slate-600" : "text-slate-300"}`}>
                        {s.hint}
                      </div>
                    </div>
                  </div>
                  {s.badge && (
                    <span
                      className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        totalNeedConfirm > 0
                          ? active
                            ? "bg-amber-100 text-amber-900"
                            : "bg-amber-400/20 text-amber-200"
                          : active
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-emerald-400/20 text-emerald-200"
                      }`}
                    >
                      {s.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </header>

        {/* Main Workspace Container — keeps WorkListPanel mounted at a stable tree position across all 3 steps */}
        <div className="mt-6 space-y-6">
          <div className={step === "intake" ? "grid items-start gap-6 lg:grid-cols-[400px_minmax(0,1fr)]" : "space-y-6"}>
            {/* Step 1 Left Column: CAD Drawings Upload */}
            <div hidden={step === "export" || (step === "quote" && hasWorkList && !showCadBoqInListMode)} className="min-w-0 space-y-4">
              <div hidden={step !== "intake"}>
                <DrawingSidebar
                  key={selectedProject.id}
                  project={selectedProject}
                  drawings={drawings}
                  activeDrawing={activeDrawing}
                  onSelectDrawing={selectDrawing}
                  onUploadDrawing={handleUploadDrawing}
                  onUpdateElevations={handleUpdateElevations}
                  onParsePreview={parsePreviewDxf}
                  uploading={uploadingDrawing}
                  updatingElevations={updatingElevations}
                />
              </div>
              {cadReview}
              {step === "intake" && activeDrawing && (
                <div className="rounded-2xl border border-slate-200 bg-white p-3 shadow-sm">
                  <button
                    type="button"
                    onClick={() => setShowCanvas((v) => !v)}
                    className="w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                  >
                    {showCanvas ? "Ẩn xem trước bản vẽ 2D" : "Xem trước bản vẽ 2D (Canvas)"}
                  </button>
                  {step === "intake" && showCanvas && (
                    <div className="mt-3">
                      {cadViewer}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Stable WorkListPanel across Step 1 (intake), Step 2 (review), Step 3 (export) */}
            <div className="min-w-0">
              <WorkListPanel
                key={selectedProject.id}
                projectId={selectedProject.id}
                quoteType={selectedProject.quote_type}
                cadRevision={boqItems}
                visible={step === "intake" || hasWorkList}
                section={step === "intake" ? "intake" : step === "quote" ? "review" : "export"}
                onSummaryChange={setWorkListSummary}
                onGoToExport={() => setStep("export")}
                finalExportDisabled={finalExportDisabled}
                canStartFinalExport={canStartFinalExport}
              />
            </div>
          </div>

          {/* Step 1 Bottom Action Bar */}
          {step === "intake" && (
            <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-blue-200 bg-white px-5 py-4 shadow-sm">
              <div className="text-xs text-slate-700">
                <span className="font-bold text-slate-900">Hồ sơ hiện có:</span>{" "}
                <strong>{drawings.length}</strong> bản vẽ CAD
                {readyDrawingsCount > 0 && ` (${readyDrawingsCount} đã bóc tách xong)`}
                {processingDrawingsCount > 0 && ` (${processingDrawingsCount} đang xử lý)`}
                {" · "}
                {hasWorkList ? (
                  <>
                    <strong>{workListSummary.sheets.length}</strong> sheet list ({workListSummary.totalRows} công tác)
                  </>
                ) : (
                  <span>Chưa nhập list (dùng trực tiếp kết quả CAD)</span>
                )}
              </div>
              <button
                type="button"
                disabled={!canProceedToQuote}
                onClick={() => setStep("quote")}
                className="rounded-xl bg-blue-700 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-blue-800 disabled:opacity-40"
              >
                Hoàn thành thêm &amp; Xem báo giá →
              </button>
            </div>
          )}

          {/* Step 2: CAD-only Quote & Confirmation View (or collapsible CAD BOQ when list also exists) */}
          {step === "quote" && !hasWorkList && (
            <div className="space-y-4">
              {drawings.length === 0 ? (
                <section className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center shadow-sm">
                  <h2 className="text-base font-bold text-slate-900">Chưa có dữ liệu để lập báo giá</h2>
                  <p className="mt-1 text-sm text-slate-600">
                    Hãy quay lại Bước 1 để tải bản vẽ CAD hoặc nhập file Excel danh mục công việc.
                  </p>
                  <button
                    type="button"
                    onClick={() => setStep("intake")}
                    className="mt-4 rounded-lg bg-blue-700 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-800"
                  >
                    ← Quay lại Bước 1: Thêm bản vẽ &amp; List
                  </button>
                </section>
              ) : (
                <>
                  {totalNeedConfirm > 0 ? (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4">
                      <div>
                        <h3 className="text-sm font-bold text-amber-950">
                          Cần bạn xác nhận ({totalNeedConfirm} dòng trong bảng BOQ CAD)
                        </h3>
                        <p className="mt-0.5 text-xs text-amber-900">
                          {isStateProject
                            ? "Các dòng chưa có mã định mức hợp lệ hoặc chưa bấm Duyệt. Hãy kiểm tra và duyệt ngay trong bảng bên dưới."
                            : "Các dòng chưa có đơn giá thị trường (0 đ). Hãy nhập đơn giá hoặc bấm Lấy giá từ KB cho từng dòng."}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setKbOpen(true)}
                        className="rounded-lg bg-amber-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-amber-800"
                      >
                        Mở Kho báo giá cũ (KB)
                      </button>
                    </div>
                  ) : boqItems.length > 0 ? (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4">
                      <div>
                        <h3 className="text-sm font-bold text-emerald-900">✓ Bảng báo giá CAD đã đủ thông tin</h3>
                        <p className="mt-0.5 text-xs text-emerald-800">
                          Bạn có thể rà soát lại các dòng bên dưới hoặc chuyển sang bước tải file Excel.
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setStep("export")}
                        className="rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800"
                      >
                        Tải file Excel báo giá →
                      </button>
                    </div>
                  ) : null}

                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
                    <label className="flex flex-wrap items-center gap-2 text-sm font-semibold text-slate-700">
                      Bản vẽ đang xem
                      <select
                        value={activeDrawing?.id || ""}
                        onChange={(event) => selectDrawing(event.target.value)}
                        className="max-w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm font-medium"
                      >
                        {drawings.map((drawing) => (
                          <option key={drawing.id} value={drawing.id}>
                            {drawing.floor_name} · {drawing.filename} ({drawing.status})
                          </option>
                        ))}
                      </select>
                    </label>
                    <button
                      type="button"
                      onClick={() => setStep("intake")}
                      className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      + Bổ sung bản vẽ / List công việc
                    </button>
                  </div>

                  {showCanvas && cadViewer}

                  <BoqTable
                    items={boqItems}
                    norms={norms}
                    quoteType={selectedProject.quote_type}
                    unitsConfirmed={activeDrawing?.units_confirmed != null}
                    selectedItemId={selectedBoqId}
                    onSelectItem={selectBoqItem}
                    onSaveItem={handleSaveBoqRow}
                    onApproveItem={handleApproveBoqRow}
                    onOpenKbForRow={handleOpenKbForRow}
                    showCanvas={showCanvas}
                    onToggleCanvas={() => setShowCanvas((v) => !v)}
                    loading={loadingBoq || (!!activeDrawing && !["CALCULATED", "FAILED"].includes(activeDrawing.status))}
                  />
                </>
              )}
            </div>
          )}

          {/* Step 2 optional collapsible raw CAD BOQ when project ALSO has a work list */}
          {step === "quote" && hasWorkList && drawings.length > 0 && (
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-sm font-bold text-slate-900">
                    Bảng bóc tách thô từ bản vẽ CAD ({drawings.length} bản vẽ)
                  </h3>
                  <p className="text-xs text-slate-600">
                    Mở nếu bạn muốn kiểm tra chi tiết từng đối tượng CAD hoặc xem bản vẽ 2D.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowCadBoqInListMode((v) => !v)}
                  className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                >
                  {showCadBoqInListMode ? "Ẩn bảng CAD" : "Xem bảng bóc tách CAD"}
                </button>
              </div>
              {showCadBoqInListMode && (
                <div className="mt-4 space-y-4">
                  <div className="flex flex-wrap items-center gap-3">
                    <label className="flex items-center gap-2 text-xs font-semibold text-slate-700">
                      Bản vẽ
                      <select
                        value={activeDrawing?.id || ""}
                        onChange={(event) => selectDrawing(event.target.value)}
                        className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                      >
                        {drawings.map((drawing) => (
                          <option key={drawing.id} value={drawing.id}>
                            {drawing.floor_name} · {drawing.filename}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  {showCanvas && cadViewer}
                  <BoqTable
                    items={boqItems}
                    norms={norms}
                    quoteType={selectedProject.quote_type}
                    unitsConfirmed={activeDrawing?.units_confirmed != null}
                    selectedItemId={selectedBoqId}
                    onSelectItem={selectBoqItem}
                    onSaveItem={handleSaveBoqRow}
                    onApproveItem={handleApproveBoqRow}
                    onOpenKbForRow={handleOpenKbForRow}
                    showCanvas={showCanvas}
                    onToggleCanvas={() => setShowCanvas((v) => !v)}
                    loading={loadingBoq || (!!activeDrawing && !["CALCULATED", "FAILED"].includes(activeDrawing.status))}
                  />
                </div>
              )}
            </div>
          )}

          {/* Step 2 Bottom Navigation */}
          {step === "quote" && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-5 py-4 shadow-sm">
              <button
                type="button"
                onClick={() => setStep("intake")}
                className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
              >
                ← Quay lại thêm bản vẽ / List
              </button>
              <button
                type="button"
                disabled={!canProceedToQuote}
                onClick={() => setStep("export")}
                className="rounded-xl bg-emerald-700 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-emerald-800 disabled:opacity-40"
              >
                Tiếp tục: Tải file Excel báo giá →
              </button>
            </div>
          )}

          {/* Step 3: Export Excel Summary & Standard BOQ Download Cards */}
          {step === "export" && (
            <div className="space-y-4">
              {totalNeedConfirm > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4">
                  <p className="text-xs text-amber-950">
                    <strong>Lưu ý:</strong> Hiện còn <strong>{totalNeedConfirm} mục cần xác nhận</strong>. Bạn vẫn có thể tải ngay <strong>Excel nháp</strong> bên trên, hoặc quay lại Bước 2 để xác nhận xong trước khi xuất bản gửi khách chính thức.
                  </p>
                  <button
                    type="button"
                    onClick={() => setStep("quote")}
                    className="rounded-lg border border-amber-400 bg-white px-3 py-1.5 text-xs font-semibold text-amber-950 hover:bg-amber-100"
                  >
                    ← Quay lại xác nhận
                  </button>
                </div>
              )}

              <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-base font-bold text-slate-900">Tải file Excel chuẩn theo chế độ dự án</h2>
                <p className="mt-1 text-xs text-slate-600">
                  Xuất trực tiếp bảng dự toán / báo giá có công thức Excel sống (<code>ROUND</code>, <code>SUM</code>, VAT) và sheet Diễn giải khối lượng.
                </p>
                <div className="mt-4 grid gap-4 sm:grid-cols-2">
                  <div
                    className={`rounded-xl border p-4 ${
                      !isStateProject ? "border-emerald-300 bg-emerald-50/40" : "border-slate-200 bg-slate-50/50"
                    }`}
                  >
                    <h3 className="text-sm font-bold text-slate-900">Báo giá Tư nhân (2 sheet)</h3>
                    <p className="mt-1 text-xs text-slate-600">
                      Gồm Bảng báo giá chào thầu (Vật tư, Nhân công, Thành tiền, VAT) và Diễn giải khối lượng.
                    </p>
                    <button
                      type="button"
                      disabled={exportingType !== null || !canProceedToQuote || finalExportDisabled}
                      onClick={() => void handleExportExcel("PRIVATE")}
                      className="mt-3 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-40"
                    >
                      {exportingType === "PRIVATE" ? "Đang xuất…" : "Tải Báo giá Tư nhân (.xlsx)"}
                    </button>
                  </div>

                  <div
                    className={`rounded-xl border p-4 ${
                      isStateProject ? "border-blue-300 bg-blue-50/40" : "border-slate-200 bg-slate-50/50"
                    }`}
                  >
                    <h3 className="text-sm font-bold text-slate-900">Dự toán Nhà nước (3 sheet)</h3>
                    <p className="mt-1 text-xs text-slate-600">
                      Gồm Dự toán chi tiết VL–NC–M theo TT 38/2026, Bảng tổng hợp kinh phí và Diễn giải khối lượng.
                    </p>
                    <button
                      type="button"
                      disabled={exportingType !== null || !canProceedToQuote || finalExportDisabled}
                      onClick={() => void handleExportExcel("STATE")}
                      className="mt-3 rounded-lg bg-blue-700 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-800 disabled:opacity-40"
                    >
                      {exportingType === "STATE" ? "Đang xuất…" : "Tải Dự toán Nhà nước (.xlsx)"}
                    </button>
                  </div>
                </div>
              </section>

              <div className="flex flex-wrap items-center justify-between gap-3">
                <button
                  type="button"
                  onClick={() => setStep("quote")}
                  className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                >
                  ← Quay lại xem báo giá &amp; xác nhận
                </button>
                <button
                  type="button"
                  onClick={() => {
                    autoRouteProjectRef.current = null;
                    setSelectedProjectId("");
                  }}
                  className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Về danh sách dự án
                </button>
              </div>
            </div>
          )}
        </div>

        {kbModal}
      </main>
    </div>
  );
}
