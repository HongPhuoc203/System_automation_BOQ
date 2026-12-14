import math
import ezdxf

doc = ezdxf.new("R2018")
doc.header["$INSUNITS"] = 4  # 4 = Millimeters (mm)
msp = doc.modelspace()

# ==========================================
# 1. KHAI BÁO LAYER (HỢP LỆ + NHIỄU + BẪY)
# ==========================================
# Layer M&E hợp lệ (phải bóc tách)
doc.layers.add("ME_CHIEU_SANG", color=2)        # Vàng
doc.layers.add("ME_O_CAM", color=1)             # Đỏ
doc.layers.add("ME_TU_DIEN", color=6)           # Tím
doc.layers.add("ME_ONG_PVC_D20", color=3)       # Xanh lá
doc.layers.add("ME_ONG_PVC_D25", color=4)       # Xanh lơ
doc.layers.add("ME_MANG_CAP_200X100", color=5)  # Xanh dương

# Layer Kiến trúc (nhiễu để test preferred_layer)
doc.layers.add("KT_TUONG", color=8)
doc.layers.add("KT_GHI_CHU", color=9)

# Layer BẪY (Parser BẮT BUỘC phải bỏ qua)
layer_off = doc.layers.add("ME_TEMP_OFF", color=1)
layer_off.off()

layer_frozen = doc.layers.add("ME_TEMP_FROZEN", color=1)
layer_frozen.freeze()

if "Defpoints" not in doc.layers:
    doc.layers.add("Defpoints", color=7)

# ==========================================
# 2. ĐỊNH NGHĨA CÁC BLOCK THIẾT BỊ M&E
# ==========================================
# Đèn Downlight 12W
b_dl = doc.blocks.new("DEN_DL_12W")
b_dl.add_circle((0, 0), radius=150)
b_dl.add_line((-106, -106), (106, 106))
b_dl.add_line((-106, 106), (106, -106))

# Đèn Panel 600x600 40W
b_panel = doc.blocks.new("DEN_PANEL_40W")
b_panel.add_lwpolyline([(-300, -300), (300, -300), (300, 300), (-300, 300)], close=True)
b_panel.add_line((-300, -300), (300, 300))

# Công tắc đôi
b_ct = doc.blocks.new("CONG_TAC_2")
b_ct.add_circle((0, 0), radius=100)
b_ct.add_line((0, 100), (150, 250))

# Ổ cắm đôi 16A
b_oc = doc.blocks.new("O_CAM_DOI_16A")
b_oc.add_lwpolyline([(-100, -100), (100, -100), (100, 100), (-100, 100)], close=True)

# Aptomat điều hòa 20A
b_ac = doc.blocks.new("AT_DIEU_HOA_20A")
b_ac.add_lwpolyline([(-120, -80), (120, -80), (120, 80), (-120, 80)], close=True)
b_ac.add_text("AC", dxfattribs={"height": 80}).set_placement((-60, -40))

# Tủ điện tầng 1 (có ATTRIB)
b_db = doc.blocks.new("TU_DIEN_T1")
b_db.add_lwpolyline([(-400, -150), (400, -150), (400, 150), (-400, 150)], close=True)
b_db.add_attdef("MA_TU", insert=(-350, 200), dxfattribs={"height": 150})
b_db.add_attdef("CONG_SUAT", insert=(-350, 400), dxfattribs={"height": 120})

# ==========================================
# 3. CHÈN BLOCK HỢP LỆ (CÓ XOAY GÓC & ATTRIB)
# ==========================================
# 24 Đèn Downlight (4 hàng x 6 cột)
for r in range(4):
    for c in range(6):
        msp.add_blockref("DEN_DL_12W", (2000 + c * 3000, 2000 + r * 2500),
                         dxfattribs={"layer": "ME_CHIEU_SANG"})

# 8 Đèn Panel 600x600 (2 hàng x 4 cột)
for r in range(2):
    for c in range(4):
        msp.add_blockref("DEN_PANEL_40W", (3500 + c * 4000, 3250 + r * 5000),
                         dxfattribs={"layer": "ME_CHIEU_SANG", "rotation": 90 if c % 2 else 0})

# 4 Công tắc đôi
for i, pos in enumerate([(500, 1000), (500, 6000), (11000, 1000), (11000, 6000)]):
    msp.add_blockref("CONG_TAC_2", pos, dxfattribs={"layer": "ME_CHIEU_SANG"})

# 12 Ổ cắm đôi 16A (xoay các góc 0, 90, 180)
for i in range(12):
    msp.add_blockref("O_CAM_DOI_16A", (1500 + i * 1600, 500),
                     dxfattribs={"layer": "ME_O_CAM", "rotation": (i % 3) * 90})

# 3 Aptomat điều hòa 20A
for x in (4000, 10000, 16000):
    msp.add_blockref("AT_DIEU_HOA_20A", (x, 11500), dxfattribs={"layer": "ME_O_CAM"})

# 1 Tủ điện tầng 1 kèm ATTRIB
db_ref = msp.add_blockref("TU_DIEN_T1", (1000, 11500), dxfattribs={"layer": "ME_TU_DIEN"})
db_ref.add_auto_attribs({"MA_TU": "DB-T1", "CONG_SUAT": "25kW - 3P"})

# ==========================================
# 4. VẼ TUYẾN ỐNG & MÁNG CÁP (LWPOLYLINE + LINE + ARC)
# ==========================================
# ME_ONG_PVC_D20: Tổng ĐÚNG 60.0 m (60,000 mm)
msp.add_lwpolyline([(0, 0), (15000, 0), (15000, 6000)], dxfattribs={"layer": "ME_ONG_PVC_D20"})       # 21m
msp.add_lwpolyline([(0, 3000), (15000, 3000), (15000, 9000)], dxfattribs={"layer": "ME_ONG_PVC_D20"}) # 21m
msp.add_lwpolyline([(0, 6000), (10000, 6000)], dxfattribs={"layer": "ME_ONG_PVC_D20"})                # 10m
for x in (2000, 5000, 8000, 11000):
    msp.add_line((x, 0), (x, 2000), dxfattribs={"layer": "ME_ONG_PVC_D20"})                           # 4 x 2m = 8m

# ME_ONG_PVC_D25: Tổng ĐÚNG 40.0 m (40,000 mm)
msp.add_lwpolyline([(0, -2000), (20000, -2000), (20000, 5000)], dxfattribs={"layer": "ME_ONG_PVC_D25"}) # 27m
msp.add_lwpolyline([(0, -2000), (0, 6000), (5000, 6000)], dxfattribs={"layer": "ME_ONG_PVC_D25"})       # 13m

# ME_MANG_CAP_200X100: 18.0 m thẳng + 1 cung tròn R=1000mm góc 90 độ (~1.5708 m) = 19.57 m
msp.add_lwpolyline([(1000, 10000), (19000, 10000)], dxfattribs={"layer": "ME_MANG_CAP_200X100"})
msp.add_arc(center=(19000, 9000), radius=1000, start_angle=0, end_angle=90,
            dxfattribs={"layer": "ME_MANG_CAP_200X100"})

# ==========================================
# 5. GHI CHÚ MTEXT CÓ FORMAT & NHIỄU KIẾN TRÚC
# ==========================================
msp.add_mtext(r"{\fArial|b1;Ống PVC D20 luồn dây 2x1.5mm2}",
              dxfattribs={"layer": "ME_ONG_PVC_D20", "char_height": 250}).set_location((5000, 3200))
msp.add_mtext(r"{\fArial|b1;Ống PVC D25 luồn dây 3x2.5mm2}",
              dxfattribs={"layer": "ME_ONG_PVC_D25", "char_height": 250}).set_location((8000, -1800))
msp.add_mtext("Máng cáp sơn tĩnh điện 200x100 dày 1.2mm",
              dxfattribs={"layer": "ME_MANG_CAP_200X100", "char_height": 250}).set_location((9000, 10300))

# Tường & tên phòng Kiến trúc đặt sát thiết bị M&E
msp.add_lwpolyline([(0, 0), (22000, 0), (22000, 12000), (0, 12000)], close=True,
                   dxfattribs={"layer": "KT_TUONG"})
msp.add_text("PHÒNG HỌP LỚN", dxfattribs={"layer": "KT_GHI_CHU", "height": 400}).set_placement((4000, 3500))
msp.add_text("KHU LÀM VIỆC CHUNG", dxfattribs={"layer": "KT_GHI_CHU", "height": 400}).set_placement((12000, 3500))

# ==========================================
# 6. CHÈN CÁC BẪY (PARSER BẮT BUỘC PHẢI BỎ QUA)
# ==========================================
# Bẫy 1: Layer OFF (5 đèn + 30m ống)
for i in range(5):
    msp.add_blockref("DEN_DL_12W", (i * 1000, -5000), dxfattribs={"layer": "ME_TEMP_OFF"})
msp.add_lwpolyline([(0, -5000), (30000, -5000)], dxfattribs={"layer": "ME_TEMP_OFF"})

# Bẫy 2: Layer FROZEN (3 ổ cắm + 25m ống)
for i in range(3):
    msp.add_blockref("O_CAM_DOI_16A", (i * 1000, -6000), dxfattribs={"layer": "ME_TEMP_FROZEN"})
msp.add_lwpolyline([(0, -6000), (25000, -6000)], dxfattribs={"layer": "ME_TEMP_FROZEN"})

# Bẫy 3: Layer Defpoints (2 đèn panel + 10m đường thẳng)
msp.add_blockref("DEN_PANEL_40W", (0, -7000), dxfattribs={"layer": "Defpoints"})
msp.add_blockref("DEN_PANEL_40W", (2000, -7000), dxfattribs={"layer": "Defpoints"})
msp.add_line((0, -7000), (10000, -7000), dxfattribs={"layer": "Defpoints"})

doc.saveas("test_me_complex.dxf")
print("Đã tạo thành công file: test_me_complex.dxf")