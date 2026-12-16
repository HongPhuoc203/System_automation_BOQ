"use client";

import { useEffect, useRef } from "react";
import type { BoqItemRead, CadWarning, RenderJsonPayload } from "@/lib/types";

interface CadCanvasViewerProps {
  renderData: RenderJsonPayload | null;
  selectedItem: BoqItemRead | null;
  warningFocus?: Pick<CadWarning, "layer" | "block">;
  frameBounds?: RenderJsonPayload["bounds_m"];
  loading: boolean;
}

export function CadCanvasViewer({ renderData, selectedItem, warningFocus, frameBounds, loading }: CadCanvasViewerProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const activeLayer = warningFocus ? warningFocus.layer : selectedItem?.layer_name;
  const activeBlock = warningFocus ? warningFocus.block : selectedItem?.block_name;
  const focusUnavailable = warningFocus && renderData && !loading && !(
    (!activeBlock && renderData.polylines.some((poly) => poly.layer === activeLayer)) ||
    renderData.blocks.some((block) => (!activeLayer || block.layer === activeLayer) &&
      (!activeBlock || block.name === activeBlock))
  );

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !renderData) return;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const width = canvas.width;
    const height = canvas.height;
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = "#0f172a";
    ctx.fillRect(0, 0, width, height);

    const [minX, minY, maxX, maxY] = frameBounds ?? renderData.bounds_m;
    const spanX = Math.max(maxX - minX, 1);
    const spanY = Math.max(maxY - minY, 1);
    const pad = 28;
    const scale = Math.min((width - pad * 2) / spanX, (height - pad * 2) / spanY);

    const offsetX = (width - spanX * scale) / 2;
    const offsetY = (height - spanY * scale) / 2;

    const toPx = (x: number, y: number): [number, number] => [
      offsetX + (x - minX) * scale,
      height - (offsetY + (y - minY) * scale),
    ];

    // Draw polylines (base first, highlighted layer on top)
    for (const pass of ["base", "highlight"] as const) {
      for (const poly of renderData.polylines) {
        const isHighlighted = Boolean(activeLayer && poly.layer === activeLayer && !warningFocus?.block);
        if ((pass === "base" && isHighlighted) || (pass === "highlight" && !isHighlighted)) {
          continue;
        }
        if (poly.points.length < 2) continue;
        ctx.beginPath();
        const [x0, y0] = toPx(poly.points[0][0], poly.points[0][1]);
        ctx.moveTo(x0, y0);
        for (let i = 1; i < poly.points.length; i += 1) {
          const [xi, yi] = toPx(poly.points[i][0], poly.points[i][1]);
          ctx.lineTo(xi, yi);
        }
        ctx.strokeStyle = isHighlighted ? "#f59e0b" : "#475569";
        ctx.lineWidth = isHighlighted ? 3 : 1.25;
        ctx.stroke();
      }
    }

    // Draw blocks
    for (const blk of renderData.blocks) {
      const [px, py] = toPx(blk.x, blk.y);
      const isHighlighted = Boolean(
        (activeLayer || activeBlock) &&
          (!activeLayer || blk.layer === activeLayer) &&
          (!activeBlock || blk.name === activeBlock)
      );

      ctx.beginPath();
      ctx.arc(px, py, isHighlighted ? 6.5 : 3.5, 0, Math.PI * 2);
      ctx.fillStyle = isHighlighted ? "#38bdf8" : "#94a3b8";
      ctx.fill();
      if (isHighlighted) {
        ctx.lineWidth = 2;
        ctx.strokeStyle = "#facc15";
        ctx.stroke();
      }
    }

    // Draw sample texts
    ctx.font = "11px sans-serif";
    ctx.fillStyle = "#cbd5e1";
    for (const t of renderData.texts.slice(0, 120)) {
      const [tx, ty] = toPx(t.x, t.y);
      ctx.fillText(t.text, tx + 4, ty - 4);
    }
    if (frameBounds) {
      const [x, y] = toPx(minX, maxY);
      ctx.strokeStyle = "#38bdf8";
      ctx.lineWidth = 1;
      ctx.strokeRect(x, y, (maxX - minX) * scale, (maxY - minY) * scale);
    }
  }, [renderData, activeLayer, activeBlock, warningFocus, frameBounds, loading]);

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="font-semibold text-slate-800">
          Bản vẽ 2D Preview (render-json)
          {(activeLayer || activeBlock) && (
            <span className="ml-2 font-normal text-blue-700">
              Đang xem <span className="font-mono font-semibold">{[activeLayer, activeBlock].filter(Boolean).join(" · ")}</span>
            </span>
          )}
        </div>
        <div className="flex items-center gap-3 text-[11px] text-slate-500">
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-2.5 w-2.5 rounded-full bg-sky-400 ring-1 ring-yellow-400" />
            Block được chọn
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-0.5 w-3 bg-amber-500" />
            Tuyến ống/dây được chọn
          </span>
        </div>
      </div>
      {focusUnavailable && <p className="mb-2 text-xs text-amber-800">Lớp hoặc khối này không có trong hình học xem trước.</p>}

      {loading ? (
        <div className="flex h-64 items-center justify-center rounded bg-slate-900 text-xs text-slate-300">
          Đang tải dữ liệu hình học bản vẽ...
        </div>
      ) : !renderData ? (
        <div className="flex h-64 items-center justify-center rounded bg-slate-900 text-xs text-slate-400">
          Chưa có render-json cho bản vẽ này.
        </div>
      ) : (
        <canvas
          ref={canvasRef}
          width={920}
          height={300}
          className="h-64 w-full rounded border border-slate-800 bg-slate-900 object-contain"
        />
      )}
    </div>
  );
}
