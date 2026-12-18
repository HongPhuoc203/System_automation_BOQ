from __future__ import annotations

import io
import re
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional, Sequence
from uuid import UUID

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils.cell import quote_sheetname

from app.db.models import BoqItem, Drawing, Project, QuoteType
from app.schemas.boq import CommercialQuoteOptions
from app.services.calculator import BoqCalculatorService
from app.services.units import norm_quantity_divisor


def amount_in_vietnamese(value: int) -> str:
    digits = ("không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín")
    scales = ("", "nghìn", "triệu")
    if value == 0:
        return "Không đồng"
    parts = []
    rank = 0
    while value:
        value, group = divmod(value, 1000)
        if group:
            hundreds, tens, ones = group // 100, (group // 10) % 10, group % 10
            words = []
            if hundreds or value:
                words.extend([digits[hundreds], "trăm"])
            if tens == 1:
                words.append("mười")
            elif tens > 1:
                words.extend([digits[tens], "mươi"])
            elif ones and words:
                words.append("lẻ")
            if ones:
                words.append("mốt" if ones == 1 and tens > 1 else "lăm" if ones == 5 and tens else digits[ones])
            suffix = " ".join(filter(None, [scales[rank % 3], *["tỷ"] * (rank // 3)]))
            parts.append(" ".join(filter(None, [" ".join(words), suffix])))
        rank += 1
    return (" ".join(reversed(parts)) + " đồng").capitalize()


class ExcelExporterService:
    """
    Exports Vietnamese M&E BOQ workbooks supporting both output modes:
      - QuoteType.STATE:
          Sheet 1: Dự toán chi tiết VL/NC/M (có mã hiệu định mức)
          Sheet 2: Bảng tổng hợp kinh phí (trực tiếp, gián tiếp, VAT)
          Sheet 3: Diễn giải khối lượng bóc tách từ CAD
      - QuoteType.PRIVATE:
          Sheet 1: Bảng báo giá chào thầu (Mô tả, Hãng/XX, ĐVT, KL, ĐG Vật tư, ĐG Nhân công, Thành tiền, VAT)
          Sheet 2: Diễn giải khối lượng bóc tách từ CAD
    """

    def export_work_list_draft(self, project: Project, draft: dict) -> bytes:
        from app.services.work_list import safe_cell

        def number(value):
            return float(Decimal(value)) if value is not None else None

        def table(ws, title: str, headers: list[str]) -> None:
            ws.append([title])
            ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
            ws["A1"].font = styles["title_font"]
            ws.append(headers)
            self._style_header_row(ws, 2, len(headers), styles)
            ws.freeze_panes = "B3"

        quantity_sources = {
            "LIST": "List Excel", "CAD": "Bóc từ CAD", "ADJUSTED": "QS điều chỉnh", "RULE": "Suy diễn phụ kiện",
        }
        price_sources = {
            "EXCEL": "Excel", "MANUAL": "QS nhập", "CAD": "BOQ CAD", "KB": "Kho báo giá", "GROUP_RATE": "Tỷ lệ nhóm",
        }
        styles = self._styles()
        book = Workbook()
        summary = book.active
        summary.title = "Tong hop"
        table(summary, f"NHÁP KHỐI LƯỢNG VÀ BÁO GIÁ - {project.name}", [
            "Sheet", "Công tác tính tiền", "Đã tính tiền", "Thiếu KL", "Thiếu giá", "Cần kiểm tra", "Tạm tính trước thuế",
        ])
        for item in draft["sheets"]:
            summary.append([safe_cell(item["sheet"]), item["billable"], item["priced"], item["pending_quantity"],
                            item["pending_price"], item["review"], number(item["amount"])])
        info = draft["summary"]
        summary.append(["TỔNG PHẦN ĐÃ TÍNH", info["billable"], info["priced"], info["pending_quantity"],
                        info["pending_price"], info["review"], number(info["amount"])])
        for cell in summary["G"][2:]:
            cell.number_format = "#,##0.00"
        summary.append([])
        summary.append(["Tạm tính trước thuế và chi phí gián tiếp. Các ô trống chưa được cộng vào giá."])
        if info.get("drawings_pending") or info.get("drawings_failed"):
            summary.append([f"Bản vẽ đang xử lý: {info.get('drawings_pending', 0)} · Có lỗi: {info.get('drawings_failed', 0)}"])

        detail = book.create_sheet("Khoi luong va gia")
        table(detail, "DỰ THẢO KHỐI LƯỢNG VÀ ĐƠN GIÁ", [
            "Sheet", "Dòng Excel", "Nhóm", "Công tác", "Quy cách", "ĐVT", "KL list", "KL CAD đối chiếu",
            "KL đề xuất", "Nguồn KL", "ĐG Vật tư", "ĐG Nhân công", "ĐG Máy", "Thành tiền tạm tính", "Nguồn giá",
            "Trạng thái", "Bản vẽ / Layer", "Ghi chú", "ID giá KB",
        ])
        for row in draft["rows"]:
            raw_note = " · ".join(filter(None, (row["source_note"], row["decision_note"], row["draft_note"])))
            detail.append([
                safe_cell(row["sheet"]), row["row_number"], safe_cell(" › ".join(g["title"] for g in row["group_path"])),
                safe_cell(row["description"]), safe_cell(row["specification"]), safe_cell(row["unit"]),
                number(row["source_quantity"]), number(row["cad_quantity"]),
                number(row["quoted_quantity"]) if row["effective_role"] != "EXCLUDED" else None,
                quantity_sources.get(row["draft_quantity_source"], ""),
                number(row["quoted_material_price"]), number(row["quoted_labor_price"]), number(row["quoted_machine_price"]),
                number(row["draft_amount"]), price_sources.get(row["price_source"], ""), row["draft_status"],
                safe_cell(" · ".join(row["cad_links"])), safe_cell(raw_note), row["price_reference_id"],
            ])
            for cell in detail[detail.max_row][6:14]:
                cell.number_format = "#,##0.0000" if cell.column <= 9 else "#,##0.00"
                if cell.column == 9 or cell.column == 14:
                    cell.font = styles["bold_font"]
        detail.auto_filter.ref = detail.dimensions.replace("A1:", "A2:")
        if draft["unmatched_cad"]:
            unmatched = book.create_sheet("CAD chua ghep")
            table(unmatched, "KẾT QUẢ CAD CHƯA GHÉP VÀO PHẠM VI NHÁP", [
                "Bản vẽ / Tầng", "Layer", "Block", "Mô tả", "ĐVT", "Khối lượng",
            ])
            for item in draft["unmatched_cad"]:
                unmatched.append([*(safe_cell(item[k] or "") for k in ("floor", "layer", "block", "description", "unit")),
                                  number(item["quantity"])])
            unmatched.auto_filter.ref = unmatched.dimensions.replace("A1:", "A2:")
        self._auto_fit_columns(book.worksheets)
        buf = io.BytesIO()
        book.save(buf)
        return buf.getvalue()

    def export_boq(
        self,
        project: Project,
        boq_items: Sequence[BoqItem],
        output_type: QuoteType,
        drawings_by_id: Optional[dict[UUID, Drawing]] = None,
        indirect_cost_rates: Optional[dict[str, float]] = None,
        vat_rate: float = 0.08,
        grouped_private: bool = False,
        commercial: CommercialQuoteOptions | None = None,
    ) -> bytes:
        wb = Workbook()
        drawings_map = drawings_by_id or {}
        sources, cad_quantities = self._work_list_cad_sources(wb, boq_items, drawings_map)

        if output_type == QuoteType.STATE:
            self._build_state_workbook(wb, project, boq_items, drawings_map, indirect_cost_rates, cad_quantities)
        elif grouped_private or commercial:
            self._build_grouped_private_workbook(wb, project, boq_items, drawings_map, vat_rate, commercial, cad_quantities)
        else:
            self._build_private_workbook(wb, project, boq_items, drawings_map, vat_rate, cad_quantities)
        if sources is not None:
            wb.move_sheet(sources, len(wb.worksheets) - 1 - wb.index(sources))

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf.getvalue()

    def _work_list_cad_sources(self, wb, items, drawings):
        from app.services.work_list import safe_cell

        linked = [(item, link) for item in items if (link := getattr(item, "work_list_cad_link", None))]
        if not linked:
            return None, {}
        sheet = wb.create_sheet("Nguon CAD")
        sheet.append(["Công tác", "Bản vẽ", "Layer", "Block", "Tờ / ô thống kê", "ĐVT", "KL nguồn", "KL dùng", "Căn cứ", "Người xác nhận"])
        self._style_header_row(sheet, 1, 10, self._styles())
        sheet.freeze_panes = "B2"
        refs = {}
        for item, link in linked:
            first = sheet.max_row + 1
            for part in link["parts"]:
                source = drawings.get(UUID(part["drawing_id"]))
                labels = ", ".join(dict.fromkeys(row["label"] for row in part.get("contributing_sheets") or part["sheets"]))
                if part["basis"] == "SPLIT" and not part.get("contributing_sheets") and labels:
                    labels = f"Tham chiếu {labels}"
                if part["schedule"]:
                    labels = f"{part['schedule']['sheet']} · {part['schedule']['handle'] or 'bảng thống kê'}"
                sheet.append([item.description, safe_cell(source.filename if source else part["drawing_id"]),
                              safe_cell(part["layer"]), safe_cell(part["block"] or ""), safe_cell(labels), safe_cell(part["unit"]),
                              float(part["measured_quantity"]), float(part["quantity"]) if part["basis"] == "SPLIT" else f"=G{sheet.max_row + 1}",
                              part["basis"], safe_cell(link["confirmed_by"])])
            refs[item.id] = f"=SUM('Nguon CAD'!H{first}:H{sheet.max_row})"
        self._auto_fit_columns([sheet])
        return sheet, refs

    def export_boq_workbook(
        self,
        project: Project,
        drawing: Drawing,
        boq_items: Sequence[BoqItem],
        output_type: Optional[QuoteType] = None,
    ) -> bytes:
        """Convenience wrapper for single-drawing export."""
        resolved_type = output_type or project.quote_type
        return self.export_boq(
            project=project,
            boq_items=boq_items,
            output_type=resolved_type,
            drawings_by_id={drawing.id: drawing},
        )

    def _styles(self):
        return {
            "header_fill": PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid"),
            "sub_fill": PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid"),
            "header_font": Font(name="Arial", size=10, bold=True, color="FFFFFF"),
            "title_font": Font(name="Arial", size=12, bold=True),
            "bold_font": Font(name="Arial", size=10, bold=True),
            "regular_font": Font(name="Arial", size=10),
            "thin_border": Border(
                left=Side(style="thin"),
                right=Side(style="thin"),
                top=Side(style="thin"),
                bottom=Side(style="thin"),
            ),
        }

    def _build_state_workbook(
        self,
        wb: Workbook,
        project: Project,
        boq_items: Sequence[BoqItem],
        drawings_map: dict[UUID, Drawing],
        indirect_cost_rates: Optional[dict[str, float]],
        cad_quantities: dict,
    ) -> None:
        st = self._styles()

        # ======================================================================
        # Sheet 1: Dự toán chi tiết VL/NC/M (có mã hiệu định mức & công thức Excel)
        # ======================================================================
        ws1 = wb.active
        ws1.title = "Du toan chi tiet VL-NC-M"
        ws1["A1"] = f"DỰ ÁN NHÀ NƯỚC: {project.name} ({project.code}) - TỈNH/TP: {project.province_code}"
        ws1["A1"].font = st["title_font"]
        ws1.merge_cells("A1:L1")
        ws1["A2"] = "Căn cứ: Thông tư 38/2026/TT-BXD (Phụ lục III, IV, VII)"
        ws1["A2"].font = st["regular_font"]
        ws1.merge_cells("A2:L2")

        s1_headers = [
            "STT",
            "Mã hiệu định mức",
            "Tên công việc / Thành phần hao phí (VL/NC/M)",
            "Loại",
            "ĐVT",
            "Định mức",
            "Khối lượng",
            "Tổng hao phí",
            "Đơn giá (VNĐ)",
            "Thành tiền (VNĐ)",
            "ĐVT định mức",
            "KL áp định mức",
        ]
        ws1.append([])
        ws1.append(s1_headers)
        self._style_header_row(ws1, ws1.max_row, len(s1_headers), st)

        s1_data_start = ws1.max_row + 1
        has_breakdown = False

        for idx, item in enumerate(boq_items, start=1):
            vl_s = float(item.material_cost_state)
            nc_s = float(item.labor_cost_state)
            m_s = float(item.machine_cost_state)
            row_total = vl_s + nc_s + m_s
            norm_unit = item.norm_unit
            divisor = norm_quantity_divisor(norm_unit or item.unit)
            parent_r = ws1.max_row + 1

            ws1.append(
                [
                    idx,
                    item.norm_code,
                    item.description,
                    "CÔNG TÁC",
                    item.unit,
                    "",
                    cad_quantities.get(item.id, float(item.total_qty)),
                    "",
                    "",
                    row_total,
                    norm_unit or "",
                    f"=G{parent_r}/{divisor}" if norm_unit else None,
                ]
            )
            for c in range(1, 13):
                cell = ws1.cell(row=parent_r, column=c)
                cell.font = st["bold_font"]
                cell.fill = st["sub_fill"]
                cell.border = st["thin_border"]
                if c == 7:
                    cell.number_format = "#,##0.000"
                elif c == 10:
                    cell.number_format = "#,##0"
                elif c == 12:
                    cell.number_format = "#,##0.######"

            breakdown = item.resource_breakdown or {}
            first_sub_r: Optional[int] = None
            last_sub_r: Optional[int] = None

            for group_label, key in [("VL", "materials"), ("NC", "labor"), ("M", "machines")]:
                for res in breakdown.get(key, []):
                    has_breakdown = True
                    ws1.append(
                        [
                            "",
                            res.get("code", ""),
                            f"   - {res.get('name', '')}",
                            group_label,
                            res.get("unit", ""),
                            float(res.get("norm_qty", 0)),
                            f"=G{parent_r}",
                            float(res.get("consumed_qty", 0)),
                            float(res.get("unit_price", 0)),
                            float(res.get("amount", 0)),
                        ]
                    )
                    sub_r = ws1.max_row
                    if first_sub_r is None:
                        first_sub_r = sub_r
                    last_sub_r = sub_r

                    is_direct_rate = str(res.get("code", "")).startswith("KB-")
                    if is_direct_rate:
                        ws1.cell(row=sub_r, column=8).value = f"=ROUND(F{sub_r}*G{sub_r},4)"
                    elif norm_unit:
                        ws1.cell(row=sub_r, column=8).value = f"=ROUND(F{sub_r}*L{parent_r},4)"
                    else:
                        ws1.cell(row=sub_r, column=8).value = f"=ROUND(F{sub_r}*G{sub_r}/{divisor},4)"
                    ws1.cell(row=sub_r, column=10).value = f"=ROUND(H{sub_r}*I{sub_r},2)"

                    for c in range(1, 11):
                        cell = ws1.cell(row=sub_r, column=c)
                        cell.font = st["regular_font"]
                        cell.border = st["thin_border"]
                        if c in (6, 7, 8):
                            cell.number_format = "#,##0.000"
                        elif c in (9, 10):
                            cell.number_format = "#,##0"

            if first_sub_r is not None and last_sub_r is not None:
                ws1.cell(row=parent_r, column=10).value = f"=SUM(J{first_sub_r}:J{last_sub_r})"

        s1_data_end = ws1.max_row
        # Sheet 1 Grand Total row via SUMIF (scales to unlimited rows)
        if s1_data_end >= s1_data_start:
            s1_sum_formula = f'=SUMIF($D${s1_data_start}:$D${s1_data_end},"CÔNG TÁC",$J${s1_data_start}:$J${s1_data_end})'
            ws1.append(["", "", "TỔNG CỘNG CHI PHÍ TRỰC TIẾP (VL + NC + M)", "", "", "", "", "", "", s1_sum_formula])
            tot_r = ws1.max_row
            for c in range(1, 11):
                cell = ws1.cell(row=tot_r, column=c)
                cell.font = st["bold_font"]
                cell.fill = st["sub_fill"]
                cell.border = st["thin_border"]
                if c == 10:
                    cell.number_format = "#,##0"

        # ======================================================================
        # Sheet 2: Bảng tổng hợp kinh phí (Nhà nước) — dùng công thức Excel động
        # ======================================================================
        summary = BoqCalculatorService.calculate_state_boq(boq_items, indirect_cost_rates)
        ws2 = wb.create_sheet(title="Bang tong hop kinh phi")
        ws2["A1"] = f"BẢNG TỔNG HỢP KINH PHÍ XÂY DỰNG M&E - {project.name}"
        ws2["A1"].font = st["title_font"]
        ws2.merge_cells("A1:E1")

        s2_headers = ["STT", "Khoản mục chi phí", "Ký hiệu", "Cách tính / Tỷ lệ", "Thành tiền (VNĐ)"]
        ws2.append([])
        ws2.append(s2_headers)
        self._style_header_row(ws2, ws2.max_row, len(s2_headers), st)

        rates = summary.rates_applied
        r_start = ws2.max_row + 1  # Row 4: I (T)
        r_t = r_start
        r_vl = r_start + 1
        r_nc = r_start + 2
        r_m = r_start + 3
        r_gt = r_start + 4
        r_c = r_start + 5
        r_lt = r_start + 6
        r_tt = r_start + 7
        r_tl = r_start + 8
        r_g = r_start + 9
        r_vat = r_start + 10

        s1_ref = "'Du toan chi tiet VL-NC-M'"
        if has_breakdown and s1_data_end >= s1_data_start:
            vl_val: object = f'=SUMIF({s1_ref}!$D${s1_data_start}:$D${s1_data_end},"VL",{s1_ref}!$J${s1_data_start}:$J${s1_data_end})'
            nc_val: object = f'=SUMIF({s1_ref}!$D${s1_data_start}:$D${s1_data_end},"NC",{s1_ref}!$J${s1_data_start}:$J${s1_data_end})'
            m_val: object = f'=SUMIF({s1_ref}!$D${s1_data_start}:$D${s1_data_end},"M",{s1_ref}!$J${s1_data_start}:$J${s1_data_end})'
        else:
            vl_val = float(summary.direct_material_cost)
            nc_val = float(summary.direct_labor_cost)
            m_val = float(summary.direct_machine_cost)

        c_rate = float(rates["general_cost"])
        lt_rate = float(rates["temporary_housing"])
        tt_rate = float(rates["other_indirect"])
        tl_rate = float(rates["pre_tax_income"])
        vat_r = float(summary.vat_rate)

        cost_rows = [
            ("I", "Chi phí trực tiếp (VL + NC + M)", "T", "VL + NC + M", f"=SUM(E{r_vl}:E{r_m})", True),
            ("1", "   Chi phí Vật liệu", "VL", "Theo định mức & đơn giá", vl_val, False),
            ("2", "   Chi phí Nhân công", "NC", "Theo định mức & đơn giá", nc_val, False),
            ("3", "   Chi phí Máy thi công", "M", "Theo định mức & đơn giá", m_val, False),
            ("II", "Chi phí gián tiếp", "GT", "C + LT + TT", f"=SUM(E{r_c}:E{r_tt})", True),
            ("1", "   Chi phí chung", "C", f"T × {c_rate * 100:.2f}%", f"=ROUND(E{r_t}*{c_rate:g},0)", False),
            ("2", "   Chi phí nhà tạm & điều hành thi công", "LT", f"T × {lt_rate * 100:.2f}%", f"=ROUND(E{r_t}*{lt_rate:g},0)", False),
            ("3", "   Chi phí gián tiếp khác", "TT", f"T × {tt_rate * 100:.2f}%", f"=ROUND(E{r_t}*{tt_rate:g},0)", False),
            ("III", "Thu nhập chịu thuế tính trước", "TL", f"(T + GT) × {tl_rate * 100:.2f}%", f"=ROUND((E{r_t}+E{r_gt})*{tl_rate:g},0)", True),
            ("IV", "Chi phí xây dựng trước thuế", "G", "T + GT + TL", f"=E{r_t}+E{r_gt}+E{r_tl}", True),
            ("V", "Thuế giá trị gia tăng (VAT)", "GTGT", f"G × {vat_r * 100:.1f}%", f"=ROUND(E{r_g}*{vat_r:g},0)", False),
            ("VI", "TỔNG CỘNG CHI PHÍ XÂY DỰNG SAU THUẾ", "Gxd", "G + GTGT", f"=E{r_g}+E{r_vat}", True),
        ]
        for stt, name, sym, formula, val, is_bold in cost_rows:
            ws2.append([stt, name, sym, formula, val])
            r = ws2.max_row
            for c in range(1, 6):
                cell = ws2.cell(row=r, column=c)
                cell.font = st["bold_font"] if is_bold else st["regular_font"]
                cell.border = st["thin_border"]
                if c == 5:
                    cell.number_format = "#,##0"

        # ======================================================================
        # Sheet 3: Diễn giải khối lượng
        # ======================================================================
        ws3 = wb.create_sheet(title="Dien giai khoi luong")
        self._populate_quantity_explanation_sheet(ws3, project, boq_items, drawings_map, st, cad_quantities)

        self._auto_fit_columns([ws1, ws2, ws3])

    def _build_private_workbook(
        self,
        wb: Workbook,
        project: Project,
        boq_items: Sequence[BoqItem],
        drawings_map: dict[UUID, Drawing],
        vat_rate: float,
        cad_quantities: dict,
    ) -> None:
        st = self._styles()
        priv_summary = BoqCalculatorService.calculate_private_boq(boq_items, vat_rate=vat_rate)
        lines_by_id = {line.boq_item_id: line for line in priv_summary.lines}

        # ======================================================================
        # Sheet 1: Bảng báo giá chào thầu (Tư nhân) — công thức Excel động
        # ======================================================================
        ws1 = wb.active
        ws1.title = "Bang bao gia chao thau"
        ws1["A1"] = f"BẢNG BÁO GIÁ CHÀO THẦU CƠ ĐIỆN M&E - {project.name} ({project.code})"
        ws1["A1"].font = st["title_font"]
        ws1.merge_cells("A1:K1")
        ws1["A2"] = f"Hình thức: Dự án Tư nhân (Giá thương mại) | VAT: {float(priv_summary.vat_rate) * 100:.1f}%"
        ws1["A2"].font = st["regular_font"]
        ws1.merge_cells("A2:K2")

        s1_headers = [
            "STT",
            "Hệ thống",
            "Mô tả hạng mục & Quy cách kỹ thuật",
            "Hãng / Xuất xứ",
            "ĐVT",
            "Khối lượng",
            "ĐG Vật tư (VNĐ)",
            "ĐG Nhân công (VNĐ)",
            "Thành tiền Vật tư",
            "Thành tiền Nhân công",
            "Tổng thành tiền (VNĐ)",
        ]
        ws1.append([])
        ws1.append(s1_headers)
        self._style_header_row(ws1, ws1.max_row, len(s1_headers), st)

        data_start_row = ws1.max_row + 1
        for idx, item in enumerate(boq_items, start=1):
            line = lines_by_id.get(str(item.id))
            desc = item.description
            if item.specification:
                desc = f"{desc} ({item.specification})"

            r = ws1.max_row + 1
            ws1.append(
                [
                    idx,
                    item.system_category.value,
                    desc,
                    item.brand_origin or "-",
                    item.unit,
                    cad_quantities.get(item.id, float(item.total_qty)),
                    float(line.material_unit_price if line else 0),
                    float(line.labor_unit_price if line else 0),
                    f"=ROUND(F{r}*G{r},2)",
                    f"=ROUND(F{r}*H{r},2)",
                    f"=I{r}+J{r}",
                ]
            )
            for c in range(1, len(s1_headers) + 1):
                cell = ws1.cell(row=r, column=c)
                cell.font = st["regular_font"]
                cell.border = st["thin_border"]
                if c == 6:
                    cell.number_format = "#,##0.000"
                elif c >= 7:
                    cell.number_format = "#,##0"

        data_end_row = ws1.max_row
        sub_row = data_end_row + 1
        vat_row = data_end_row + 2
        vat_r = float(priv_summary.vat_rate)

        if data_end_row >= data_start_row:
            mat_sum_formula: object = f"=SUM(I{data_start_row}:I{data_end_row})"
            lab_sum_formula: object = f"=SUM(J{data_start_row}:J{data_end_row})"
            sub_sum_formula: object = f"=SUM(K{data_start_row}:K{data_end_row})"
        else:
            mat_sum_formula = 0
            lab_sum_formula = 0
            sub_sum_formula = 0

        totals_rows = [
            ("CỘNG TRƯỚC THUẾ (VNĐ)", mat_sum_formula, lab_sum_formula, sub_sum_formula),
            (f"THUẾ GTGT / VAT ({vat_r * 100:.1f}%)", "", "", f"=ROUND(K{sub_row}*{vat_r:g},0)"),
            ("TỔNG CỘNG BÁO GIÁ SAU THUẾ (VNĐ)", "", "", f"=K{sub_row}+K{vat_row}"),
        ]
        for label, mat_t, lab_t, grand in totals_rows:
            ws1.append(["", "", label, "", "", "", "", "", mat_t, lab_t, grand])
            r = ws1.max_row
            for c in range(1, len(s1_headers) + 1):
                cell = ws1.cell(row=r, column=c)
                cell.font = st["bold_font"]
                cell.border = st["thin_border"]
                if c >= 9 and cell.value != "":
                    cell.number_format = "#,##0"

        # ======================================================================
        # Sheet 2: Diễn giải khối lượng
        # ======================================================================
        ws2 = wb.create_sheet(title="Dien giai khoi luong")
        self._populate_quantity_explanation_sheet(ws2, project, boq_items, drawings_map, st, cad_quantities)

        self._auto_fit_columns([ws1, ws2])

    def _build_grouped_private_workbook(
        self, wb: Workbook, project: Project, boq_items: Sequence[BoqItem],
        drawings_map: dict[UUID, Drawing], vat_rate: float, commercial: CommercialQuoteOptions | None, cad_quantities: dict,
    ) -> None:
        from app.services.work_list import group_rate_bases, row_role, safe_cell

        if commercial is not None:
            vat_rate = float(commercial.vat_rate)
        styles = self._styles()
        summary = wb.active
        summary.title = "Tong hop"
        summary.append([f"BÁO GIÁ CƠ ĐIỆN M&E - {project.name} ({project.code})"])
        summary.merge_cells("A1:D1")
        summary["A1"].font = styles["title_font"]
        if commercial and commercial.customer.strip():
            summary.append(["Khách hàng", safe_cell(commercial.customer)])
        summary.append(["Hạng mục", "Vật tư", "Nhân công", "Trước thuế"])
        self._style_header_row(summary, summary.max_row, 4, styles)
        direct_start = summary.max_row + 1
        explanation = wb.create_sheet("Dien giai khoi luong") if commercial is None else None

        items = {str(item.id): item for item in boq_items}
        details = {}
        for row in project.work_list or []:
            if row_role(row) != "EXCLUDED" and (commercial is None or row["sheet"] in commercial.sheets):
                details.setdefault(row["sheet"], []).append(row)
        for name, rows in details.items():
            if not any(row["id"] in items for row in rows):
                continue
            title = re.sub(r"[:\\/?*\[\]]", "-", name).strip("' ") or "Chi tiet"
            ws = wb.create_sheet(title=title[:28])
            ws.append([f"BẢNG CHÀO GIÁ - {name}"])
            ws.merge_cells("A1:L1")
            ws["A1"].font = styles["title_font"]
            ws.append(["STT", "Công việc", "Quy cách", "Hãng / Xuất xứ", "ĐVT", "Khối lượng",
                       "ĐG Vật tư", "ĐG Nhân công", "Tiền vật tư", "Tiền nhân công", "Thành tiền", "Ghi chú"])
            self._style_header_row(ws, 2, 12, styles)
            ws.freeze_panes = "F3"
            prior_path = []
            line_numbers: dict[str, int] = {}
            for row in rows:
                path = row.get("group_path", [])
                for index, group in enumerate(path):
                    if prior_path[:index + 1] != path[:index + 1]:
                        ws.append([safe_cell(group["code"]), safe_cell(group["title"])])
                        for cell in ws[ws.max_row][:12]:
                            cell.fill = styles["sub_fill"]
                            cell.font = styles["bold_font"]
                prior_path = path
                item = items.get(row["id"])
                r = ws.max_row + 1
                note = safe_cell(row.get("source_note", ""))
                if item is None:
                    quantity = (row["decision"] or {}).get("confirmed_quantity") or row["list_quantity"]
                    ws.append([safe_cell(row.get("line_code", "")), "    " + row["description"],
                               safe_cell(row["specification"]), safe_cell(row.get("brand", "")),
                               safe_cell(row["unit"]), float(quantity) if quantity is not None else None,
                               None, None, None, None, None, "Chỉ diễn giải" + (f" · {note}" if note else "")])
                else:
                    line_numbers[row["id"]] = r
                    ws.append([safe_cell(row.get("line_code", "")), item.description, item.specification, item.brand_origin,
                               item.unit, cad_quantities.get(item.id, float(item.total_qty)),
                               float(item.market_material_price), float(item.market_labor_price),
                               f"=ROUND(F{r}*G{r},2)", f"=ROUND(F{r}*H{r},2)", f"=I{r}+J{r}", note])
                for cell in ws[r][5:11]:
                    cell.number_format = "#,##0.####" if cell.column == 6 else "#,##0.00"
            for row in rows:
                rule = row.get("group_rate")
                number = line_numbers.get(row["id"])
                if not rule or number is None:
                    continue
                column = "I" if rule["base"] == "MATERIAL" else "K"
                bases = group_rate_bases(row, rows, line_numbers)
                cells = "+".join(f"{column}{line_numbers[base]}" for base in bases)
                ws.cell(number, 7, f"=ROUND(({cells})*{rule['percent']}/100,2)")
                ws.cell(number, 12, f"{rule['percent']}% trên {'vật tư' if column == 'I' else 'chi phí trực tiếp'} của nhóm")
            end = ws.max_row
            ws.append([None, "CỘNG TRƯỚC THUẾ", None, None, None, None, None, None,
                       f"=SUM(I3:I{end})", f"=SUM(J3:J{end})", f"=SUM(K3:K{end})"])
            ref = quote_sheetname(ws.title)
            summary.append([safe_cell(name), *(f"={ref}!{column}{end + 1}" for column in "IJK")])
        direct_end = summary.max_row
        subtotal = direct_end + 1
        summary.append(["TỔNG TRỰC TIẾP", *(f"=SUM({col}{direct_start}:{col}{direct_end})" for col in "BCD")])
        if commercial and commercial.charges:
            for charge in commercial.charges:
                amount = float(charge.value)
                formula = f"=ROUND(D{subtotal}*{amount:.15g}/100,2)" if charge.kind == "PERCENT" else amount
                summary.append([safe_cell(charge.label), None, None, formula])
            before_tax = summary.max_row + 1
            summary.append(["TỔNG TRƯỚC THUẾ", None, None, f"=SUM(D{subtotal}:D{before_tax - 1})"])
            subtotal = before_tax
        summary.append([f"VAT ({vat_rate:.1%})", None, None, f"=ROUND(D{subtotal}*{vat_rate:g},0)"])
        summary.append(["TỔNG SAU THUẾ", None, None, f"=D{subtotal}+D{subtotal + 1}"])
        for row_cells in summary.iter_rows(min_row=direct_start, min_col=2, max_col=4):
            for cell in row_cells:
                cell.number_format = "#,##0.00"
        if commercial:
            calculated = BoqCalculatorService.calculate_private_boq(boq_items, vat_rate=0)
            direct = calculated.subtotal_before_tax
            before_tax = direct + sum((
                (direct * charge.value / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if charge.kind == "PERCENT" else charge.value
                for charge in commercial.charges
            ), Decimal(0))
            tax = (before_tax * commercial.vat_rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            amount = int((before_tax + tax).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            total_cell = summary.max_row
            words = amount_in_vietnamese(amount)
            words_formula = "&".join(f'"{words[start:start + 200]}"' for start in range(0, len(words), 200))
            summary.append(["Bằng chữ", f'=IF(ROUND(D{total_cell},0)={amount},{words_formula},"Tổng tiền đã thay đổi. Xuất lại để cập nhật bằng chữ.")'])
            words_row = summary.max_row
            summary.merge_cells(start_row=words_row, start_column=2, end_row=words_row, end_column=4)
            if commercial.validity:
                summary.append(["Hiệu lực báo giá", safe_cell(commercial.validity)])
            if commercial.payment:
                summary.append(["Điều kiện thanh toán", safe_cell(commercial.payment)])
            summary.append([])
            summary.append(["ĐẠI DIỆN KHÁCH HÀNG", None, None, "ĐẠI DIỆN ĐƠN VỊ CHÀO GIÁ"])
        if explanation is not None:
            self._populate_quantity_explanation_sheet(explanation, project, boq_items, drawings_map, styles, cad_quantities)
            work_rows = {row["id"]: row for row in project.work_list or []}
            for column, title in enumerate(("Nhóm công việc", "KL thiết kế gốc", "Thành tiền Excel nguồn"), start=11):
                explanation.cell(3, column, title)
            self._style_header_row(explanation, 3, 13, styles)
            for index, item in enumerate(boq_items, start=4):
                row = work_rows[str(item.id)]
                path = " › ".join(group["title"] for group in row.get("group_path", []))
                explanation.cell(index, 11, safe_cell(path))
                for column, key in ((12, "original_quantity"), (13, "source_amount")):
                    if row.get(key) is not None:
                        explanation.cell(index, column, float(row[key])).number_format = "#,##0.####"
            wb.move_sheet(explanation, offset=len(wb.worksheets) - 2)
        self._auto_fit_columns(wb.worksheets)

    def _populate_quantity_explanation_sheet(
        self,
        ws,
        project: Project,
        boq_items: Sequence[BoqItem],
        drawings_map: dict[UUID, Drawing],
        st: dict,
        cad_quantities: dict,
    ) -> None:
        ws["A1"] = f"BẢNG DIỄN GIẢI KHỐI LƯỢNG BÓC TÁCH TỪ BẢN VẼ CAD - {project.name}"
        ws["A1"].font = st["title_font"]
        ws.merge_cells("A1:J1")

        headers = [
            "STT",
            "Bản vẽ / Tầng",
            "Hệ thống",
            "Layer / Block",
            "Mô tả hạng mục",
            "ĐVT",
            "KL Ngang",
            "KL Đứng",
            "Tổng KL",
            "Diễn giải công thức tính toán",
        ]
        ws.append([])
        ws.append(headers)
        self._style_header_row(ws, ws.max_row, len(headers), st)

        for idx, item in enumerate(boq_items, start=1):
            drawing = drawings_map.get(item.drawing_id)
            floor_label = (
                f"{drawing.floor_name} ({drawing.filename})" if drawing else "—"
            )
            r = ws.max_row + 1
            ws.append(
                [
                    idx,
                    floor_label,
                    item.system_category.value,
                    f"{item.layer_name} / {item.block_name or '-'}",
                    item.description,
                    item.unit,
                    float(item.horizontal_qty),
                    float(item.vertical_qty),
                    cad_quantities.get(item.id, f"=G{r}+H{r}" if item.total_qty == item.horizontal_qty + item.vertical_qty else float(item.total_qty)),
                    item.calculation_formula or "",
                ]
            )
            for c in range(1, len(headers) + 1):
                cell = ws.cell(row=r, column=c)
                cell.font = st["regular_font"]
                cell.border = st["thin_border"]
                if c in (7, 8, 9):
                    cell.number_format = "#,##0.000"

    @staticmethod
    def _style_header_row(ws, row_idx: int, col_count: int, st: dict) -> None:
        for col_idx in range(1, col_count + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.fill = st["header_fill"]
            cell.font = st["header_font"]
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = st["thin_border"]

    @staticmethod
    def _auto_fit_columns(sheets: list) -> None:
        from openpyxl.utils import get_column_letter

        for ws in sheets:
            for col_idx in range(1, ws.max_column + 1):
                max_len = 8
                for row_idx in range(3, ws.max_row + 1):
                    val = ws.cell(row=row_idx, column=col_idx).value
                    if val is None:
                        continue
                    s = str(val)
                    # Formulas display shorter formatted numbers than formula text
                    if s.startswith("="):
                        max_len = max(max_len, 14)
                    else:
                        max_len = max(max_len, len(s))
                col_letter = get_column_letter(col_idx)
                ws.column_dimensions[col_letter].width = min(max(max_len + 4, 10), 48)


excel_exporter_service = ExcelExporterService()
