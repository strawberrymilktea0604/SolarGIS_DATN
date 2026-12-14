# ĐẶC TẢ HỆ THỐNG THIẾT KẾ, PHÂN CẤP THỊ GIÁC & KIẾN TRÚC FRONTEND (`DESIGN.md`)
## DỰ ÁN: HỆ THỐNG BẢN SAO SỐ (DIGITAL TWIN) & AI ĐA LUỒNG GIÁM SÁT NHÀ MÁY ĐIỆN MẶT TRỜI (`SOLARGIS_DATN`)

- **Phiên bản:** `V6.3 (Đồng bộ Hệ thống Phân cấp 4 Tầng, Chống "AI Slop", Hardening Tuần 6 & Triển khai Hybrid .id.vn / R2 Tuần 7–9)`
- **Phân hệ mục tiêu:** `modules/module3_digital_twin_app/crates/solar_frontend` (kết nối `solar_shared` & `solar_backend`)
- **Ngăn xếp công nghệ khóa cứng:** **100% Full-Stack Rust** — `Leptos 0.6 (CSR / wasm32-unknown-unknown)` + `Trunk` + Thin JS-Bridge `#[wasm_bindgen]` + `MapLibre GL JS v4.7+ (WebGL 60 FPS)` + `PMTiles v3.2+`
- **Tiêu chuẩn nghiệp vụ tham chiếu:** `IEC TS 62446-3:2017` (Outdoor Infrared Thermography of PV Plants) & `IEA PVPS Task 13`

---

## 1. TỔNG QUAN SẢN PHẨM, TRIẾT LÝ THIẾT KẾ & BỘ QUY TẮC CHỐNG "AI SLOP"

### 1.1. Định vị Giao diện: Trung tâm Điều hành SCADA Không gian Công nghiệp (Không phải Web SaaS Phổ thông)
`SolarGIS Digital Twin Portal` là phần mềm kỹ thuật chuyên sâu phục vụ vận hành và bảo trì (O&M) **145.979 tấm pin chuẩn V3** trên 04 nhà máy điện mặt trời quy mô công nghiệp tại Ninh Thuận (`TN19: 36.739`, `BIM2: 21.418`, `TNDL: 50.825`, `TT12: 36.997`).

Khi triển khai giao diện (dù viết tay hay dùng AI Agent sinh mã Rust/CSS), rủi ro lớn nhất là rơi vào tình trạng **"AI Slop"** — giao diện trông như bản mẫu dashboard SaaS đại trà: lạm dụng dải màu chuyển sắc tím/hồng/xanh neon, nhét icon emoji vào nút bấm, đóng khung thẻ chồng chéo (`box-in-box`), mọi chữ đều in đậm ngang nhau và các nút bấm tô đủ thứ màu tranh chấp trực tiếp với màu lỗi nhiệt của bản đồ.

### 1.2. Mười Điều Cấm Tuyệt Đối Để Triệt Tiêu 100% "AI Slop" (`Anti-Slop Commandments`)

> [!CAUTION]
> **BỘ LỌC KIỂM DUYỆT BẮT BUỘC KHI CODE UI:** Mọi đoạn code HTML/CSS/Leptos `view!` vi phạm bất kỳ điều nào trong 10 điều dưới đây đều bị coi là lỗi thiết kế và phải viết lại.

| STT | Biểu hiện "AI Slop" (TUYỆT ĐỐI CẤM) | Chuẩn Kỹ nghệ SCADA / GIS Bắt buộc Áp dụng (`SolarGIS Standard`) |
| :-: | :--- | :--- |
| **1** | **Dùng Emoji trong giao diện** (`🚀 Chạy AI`, `🔥 Lỗi nhiệt`, `✅ Đã kết nối`, `📊 Thống kê`, `⚡ Nhanh`). | **0% Emoji.** Chỉ dùng chấm trạng thái hình học (`6px–8px`) hoặc bộ SVG đơn sắc nét mảnh (`14px–16px`, `stroke-width: 1.5`, `stroke="currentColor"`) đặt trong `components/icons.rs`. |
| **2** | **Gradient màu mè, viền phát sáng (`glow`), bóng đổ loang lổ** (`linear-gradient(135deg, #6366f1, #a855f7)`, `box-shadow: 0 0 20px`). | **Bề mặt phẳng lì kỹ thuật (`Flat Tactical Slate`).** Phân tách độ sâu bằng chênh lệch độ sáng nền `2%–4%` và đường kẻ mảnh `1px solid #1e293b`. Chỉ dùng `box-shadow` đen mờ cho lớp nổi trên bản đồ. |
| **3** | **Hội chứng "Hộp lồng trong Hộp" (`Card-in-Card Nesting`)** — bên trong Sidebar đã có viền lại bọc từng mục vào một cái hộp bo góc có viền khác. | **Phân chia bằng Đường kẻ Ngang Toàn chiều rộng (`Full-bleed Hairline Divider`).** Bên trong Sidebar và Drawer, các mục phân tách bằng `border-bottom: 1px solid #1e293b` phẳng phiu (giống Figma Inspector / Linear). |
| **4** | **Ô nhiễm màu sắc nút bấm** — tô nút hành động màu nâu, cam, đỏ, xanh lá (như bản nháp Tuần 3) làm loạn mắt khi nhìn cạnh bản đồ lỗi nhiệt. | **Ngân sách màu `85 – 10 – 5`:** `85%` xám đá trung tính (`Slate`), `10%` xanh lam điều hướng (`#0284c7` — tối đa **01 nút Primary** mỗi khung nhìn), **`5%` màu Đỏ/Vàng/Xanh lá dành ĐỘC QUYỀN cho chuẩn `IEC TS 62446-3`**. |
| **5** | **Mọi dòng chữ đều to và đậm ngang nhau** — nhãn (`Label`) và giá trị (`Value`) cùng cỡ `12.5px`, cùng màu trắng nên mắt không quét nhanh được. | **Phân cấp chữ 4 bậc nghiêm ngặt:** Nhãn luôn nhỏ/mờ hơn (`#94a3b8`), giá trị số luôn dùng `--font-mono tabular-nums` sáng rõ (`#f8fafc`), đơn vị đo (`°C`, `W/m²`, `ms`) hạ độ sáng xuống `#64748b`. |
| **6** | **Số đo ma thuật tùy hứng (`Magic Numbers`)** — `padding: 9px 11px`, `gap: 13px`, `width: 395px`, nút cao thấp lệch nhau 2–3px. | **Khóa cứng lưới `4px` & chiều cao control cố định:** Mọi Button, Input, Select trên cùng hàng bắt buộc khóa cứng `height: 32px` (hoặc `28px` cho chip nhỏ), khoảng cách chỉ nhận bội số của `4px`. |
| **7** | **Nhảy bố cục (`Layout Jitter`) & Tràn chuỗi dài** khi đổi nhà máy hoặc nhận luồng SSE liên tục. | Cố định `font-variant-numeric: tabular-nums` cho mọi con số; đặt `min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap` cho mã `module_id` và `strip_id`. |
| **8** | **Văn phong "AI tán gẫu" dài dòng** (*"Chào mừng bạn! Hãy bấm vào tấm pin bất kỳ bên phải để khám phá dữ liệu nhé!"*). | **Văn phong kỹ thuật SCADA cô đọng, khách quan:** *"Chưa chọn tấm pin. Nhấp vào một đa giác trên bản đồ hoặc tra cứu mã `module_id` (`Ctrl+K`) để xem hồ sơ nhiệt."* |
| **9** | **Viết dồn `style="..."` nối chuỗi trực tiếp trong file `.rs`** gây rối mã Rust và lệch màu giữa các màn hình. | Tách 100% quy tắc trình bày sang class ngữ nghĩa trong `styles/design_system.css` và tái sử dụng qua tầng **`UI Primitives`** (`<DataRow />`, `<SectionHeader />`, `<CoaBadge />`). |
| **10** | **Bỏ quên trạng thái Rỗng / Đang tải / Lỗi** (để khung trắng trơ hoặc in chuỗi lỗi JSON thô). | Mọi vùng dữ liệu bất đồng bộ bắt buộc cài đặt đủ **04 trạng thái**: `Empty`, `Skeleton Loading` (xám nhấp nháy nhẹ, không dùng vòng xoay lớn giữa màn hình), `Loaded`, `Degraded/Error`. |

---

## 2. HỆ THỐNG PHÂN CẤP 5 CHIỀU (`THE 5 HIERARCHY PILLARS`)

Để người lập trình không phải "đoán" mức độ ưu tiên của từng thành phần, toàn bộ giao diện được khóa chặt theo **05 chiều phân cấp** từ ngoài vào trong:

### 2.1. Phân cấp Không gian & Độ sâu 4 Tầng (`4-Tier Spatial & Elevation Hierarchy`)

Hệ thống tuân thủ nguyên tắc: **Càng gần người dùng (tầng cao hơn), nền càng đặc hoặc có viền sáng hơn một bậc cực nhẹ — tuyệt đối không lồng quá 2 cấp khung viền.**

```mermaid
flowchart TD
    T0["Tầng 0 (Z-0): WebGL Map Canvas (#090d16) — Chiếm 72%-95% diện tích, 0% viền trang trí"] --> T1["Tầng 1 (Z-10): Structural App Chrome (#0b1120) — Top Command Bar (48px) & Left Icon Rail (48px)"]
    T1 --> T2["Tầng 2 (Z-20): Working Panels (#0f172a) — Left Context Panel (320px) & Right Inspector Drawer (384px)"]
    T2 --> T3["Tầng 3 (Z-30 / Z-50): Floating HUD (rgba 11,17,32,0.88 + blur 8px) & Modal Dialogs (#0f172a)"]
```

| Cấp độ | Tên Tầng Không gian | Mã Nền & Viền Khóa cứng | Quy tắc Chứa Phần tử Con (Chống Nested Slop) |
| :---: | :--- | :--- | :--- |
| **`Tier 0`** | **WebGL Canvas (`Z-0`)** | Nền `#090d16` (tiệp màu biên `--exclude` của PMTiles) | Chỉ chứa ảnh trực giao `.pmtiles` và đa giác `.mvt`. Không đặt khung chữ tĩnh đè bừa bãi. |
| **`Tier 1`** | **Structural Chrome (`Z-10`)** | Nền `#0b1120` (tối nhất trong khung UI)<br>Viền ngăn: `1px solid #1e293b` | Chứa `TopCommandBar` (`height: 48px`) và `LeftIconRail` (`width: 48px`). Phẳng tuyệt đối, `0` bóng đổ. |
| **`Tier 2`** | **Working Panels (`Z-20`)** | Nền `#0f172a`<br>Viền ngăn: `1px solid #1e293b` | Chứa `LeftContextPanel` (`width: 320px`) và `RightInspectorDrawer` (`width: 384px`). **Bên trong Panel chia khối bằng đường kẻ ngang `1px solid #1e293b` sát hai mép**; chỉ dùng ô nền phụ `#131c31` cho cụm số liệu KPI và khung ảnh kép. |
| **`Tier 3`** | **Floating HUD & Modal (`Z-30` / `Z-50`)** | HUD: `rgba(11, 17, 32, 0.88)` + `blur(8px)` + viền `rgba(148, 163, 184, 0.16)`<br>Modal: `#0f172a` + viền `#334155` | Trên bản đồ **chỉ cho phép tối đa 03 cụm HUD nổi** ở sát góc (Banner cảnh báo mép trên, Chú giải + Tọa độ góc dưới trái, Pill SLA góc dưới phải). |

---

### 2.2. Phân cấp Màu sắc & Cô lập Ngữ nghĩa (`85 – 10 – 5 Chromatic Hierarchy`)

1. **`85%` Bề mặt Trung tính (`Achromatic Slate`):**
   - Toàn bộ thanh công cụ, nền tab, viền khung, nút bấm phụ, biểu tượng điều hướng và nhãn văn bản đều thuộc thang xám lạnh `Slate` (`#090d16` $\rightarrow$ `#f8fafc`). Sự tĩnh lặng của `85%` diện tích xám đá giúp mắt kỹ sư bắt trúng ngay tấm pin bị lỗi trên bản đồ trong `< 0,2 giây`.
2. **`10%` Màu Tương tác Điều hướng Duy nhất (`Interactive Accent — Sky Blue`):**
   - `#0284c7` (nền nút chính) và `#38bdf8` (vạch chỉ báo Tab đang mở dày `2px`, viền ô Input đang focus, và đường viền mảnh `1.4px` của đa giác khôi phục vùng méo Ortho).
3. **`5%` Màu Ngữ nghĩa Nghiệp vụ Bất khả Xâm phạm (`IEC TS 62446-3 Semantic Lock`):**
   - **Cấm tuyệt đối** dùng 4 màu dưới đây cho nút thao tác hệ thống hay trang trí tiêu đề:
     - **Xanh lá (`#22c55e` / chữ `#4ade80`):** Độc quyền cho `CoA 1 (Normal)` và chấm trạng thái `Hệ thống Trực tuyến` (`6px` dot). Trên bản đồ đặt `fill-opacity: 0.35–0.38` để nhìn xuyên thấu rõ từng tế bào quang điện trên ảnh Ortho WebP.
     - **Vàng cam (`#f59e0b` / chữ `#fbbf24` / viền `#fef08a`):** Độc quyền cho `CoA 2 (Thermal Abnormality, ΔT ≤ 20°C)`, chế độ xem `Lịch sử (Historical View)` và cảnh báo môi trường $G_{\text{POA}} < 600\text{ W/m}^2$.
     - **Đỏ (`#ef4444` / chữ `#f87171` / viền `#fecaca`):** Độc quyền cho `CoA 3 (Safety-Relevant: Bypass, ModuleOpenCircuit, hoặc ΔT > 20°C)`, `OmPriority::HIGH` và lỗi mất kết nối Backend.
     - **Tím (`#a855f7` / chữ `#c084fc`):** Độc quyền cho trạng thái chờ con người hậu kiểm `PENDING_QC` (`UC05`).

---

### 2.3. Phân cấp Thông tin & Kiểu chữ 4 Bậc (`4-Level Typographic Ladder`)

> **Quy tắc Vàng:** Hai phần tử văn bản đặt cạnh nhau **không bao giờ** được có cùng cả 3 thuộc tính (`cỡ chữ`, `độ đậm`, `màu sắc`). Mắt đọc phải thấy ngay sự phân tầng `Chính -> Nhóm -> Cặp Khóa-Giá trị -> Phụ chú`.

| Bậc | Vai trò Thông tin | Font & Kích thước | Độ đậm | Màu sắc | Quy cách Bắt buộc |
| :-: | :--- | :--- | :---: | :---: | :--- |
| **`L1`** | **Tâm điểm Số liệu / Định danh Chính** (`KPI Value`, `ΔT_norm`, `module_id` ở đầu Drawer) | `--font-mono`<br>`18px` (KPI) / `14px` (ID) | `700` / `600` | `#f8fafc` *(Trắng sáng)* | `tabular-nums`, `letter-spacing: -0.02em`. Không dùng màu cầu vồng; chỉ tô màu ngữ nghĩa cho huy hiệu `CoA` đi kèm. |
| **`L2`** | **Tiêu đề Phân khu (`Section Header`)** | `--font-sans`<br>`11px / 16px` | `600` | `#64748b` *(Xám trầm)* | `text-transform: uppercase; letter-spacing: 0.06em`. Nhỏ gọn, đứng yên làm khung xương, **cấm tô màu vàng/xanh chói**. |
| **`L3`** | **Dòng Thông số Kỹ thuật (`Key-Value Telemetry Row`)** | Trái (`Key`): `--font-sans 12px`<br>Phải (`Val`): `--font-mono 12.5px` | Trái: `400`<br>Phải: `500` | Trái: `#94a3b8`<br>Phải: `#f1f5f9`<br>Đơn vị: `#64748b` | Căn 2 đầu `justify-content: space-between; height: 26px`. Đơn vị (`°C`, `W/m²`, `cm`, `ms`) tách màu mờ `#64748b` cách số `3px`. |
| **`L4`** | **Siêu dữ liệu Phụ (`Micro Metadata / Timestamp / Hint`)** | `--font-sans` hoặc `--font-mono`<br>`11px / 15px` | `400` | `#64748b` | Dùng cho thời gian cập nhật, công thức tham chiếu, gợi ý phím tắt (`Esc`, `Ctrl+K`). |

---

### 2.4. Phân cấp Điều khiển & Nút bấm (`4-Tier Action & Control Hierarchy`)

Trong mỗi khung nhìn (Top Bar, mỗi Tab của Sidebar, Right Drawer, Modal), **chỉ được phép có tối đa 01 nút `.btn-primary`**. Mọi nút còn lại bắt buộc hạ xuống bậc 2, 3 hoặc 4:

| Bậc Nút | Tên Class CSS | Chiều cao Chuẩn | Giao diện (`Default -> Hover`) | Phạm vi Sử dụng Độc quyền |
| :---: | :--- | :---: | :--- | :--- |
| **Bậc 1** | `.btn-primary` | `32px` (`Modal: 36px`) | Nền `#0284c7`, viền `#0ea5e9`, chữ `#ffffff`, `font-weight: 600` $\rightarrow$ Hover `#0369a1` | **Hành động chính duy nhất:** `+ Đợt bay mới` (Top Bar), `Tải lên & Chạy AI` (Modal `UC03`). |
| **Bậc 2** | `.btn-secondary` | `32px` (`Sm: 28px`) | Nền `#162033`, viền `1px solid #334155`, chữ `#e2e8f0`, `font-weight: 500` $\rightarrow$ Hover `#1e293b`, viền `#475569` | Hành động kỹ thuật chuẩn: `Xuất PDF IEC`, `Nạp mẫu setFeatureState`, `Xóa Ghost State`, `Chạy Mock 10 cặp`. |
| **Bậc 3** | `.btn-chip` *(Filter Pill)* | `28px` | Mặc định: Nền `#111827`, viền `#1e293b`, chữ `#94a3b8` (kèm chấm màu `6px` nếu là CoA)<br>Đang chọn (`is-active`): Nền `#1e293b`, viền `#38bdf8`, chữ `#f8fafc` | Bộ lọc WASM (`Tất cả`, `CoA 3`, `CoA 2`, `Bypass`, `OpenCircuit`, `Vùng méo PCA`). Không tô đặc cả nút bằng màu đỏ/vàng! |
| **Bậc 4** | `.btn-ghost` | `28px` / `24px` | Nền `transparent`, không viền, chữ `#94a3b8` $\rightarrow$ Hover nền `#1e293b`, chữ `#f8fafc` | Nút thu gọn Sidebar, nút đóng Drawer `[×]`, nút `Copy module_id`, nút mở rộng cây `Block/String`. |

*(Riêng cụm 3 nút duyệt hậu kiểm QC trong `RightInspectorDrawer` dùng biến thể viền mảnh tinh tế `.btn-qc-confirm`, `.btn-qc-reassign`, `.btn-qc-reject`: nền tối `#131c31`, chỉ khi hover mới phủ lớp màu ngữ nghĩa trong suốt `14%` để giữ vẻ điềm tĩnh công nghiệp).*

---

### 2.5. Phân cấp Kiến trúc Component trong Mã nguồn Rust (`4-Layer Code Hierarchy`)

Để ngăn chặn lập trình viên hoặc AI sinh code tự vẽ lại giao diện mỗi nơi một kiểu trong `crates/solar_frontend/src/`, mã nguồn Leptos bắt buộc chia thành **04 tầng phụ thuộc một chiều** (`Tầng trên bắt buộc ghép từ Tầng dưới, cấm viết thẻ HTML thô lặp lại`):

```text
modules/module3_digital_twin_app/crates/solar_frontend/
├── index.html                        # Nạp MapLibre GL, PMTiles, Inter + JetBrains Mono & design_system.css
├── styles/
│   └── design_system.css             # Nguồn chân lý DUY NHẤT về màu, spacing, font, button, layout, scrollbar
├── js/
│   └── maplibre_bridge.js            # Thin JS-Bridge điều khiển WebGL (Bảo toàn 4 hàm FFI gốc + điều hướng)
└── src/
    ├── main.rs                       # Entrypoint mount_to_body
    ├── state.rs                      # [TẦNG STATE] AppSignals tập trung (provide_context / use_context)
    ├── api.rs                        # [TẦNG DATA] Gọi REST API gloo-net dùng trực tiếp DTO từ `solar_shared`
    ├── map_bridge.rs                 # [TẦNG FFI] #[wasm_bindgen] & lọc tuyến tính WASM Vec<f64>
    └── components/
        ├── mod.rs
        ├── icons.rs                  # [TẦNG 0 - ICONS] Các component SVG 16x16 thuần nét mảnh (0% Emoji)
        ├── primitives.rs             # [TẦNG 1 - PRIMITIVES] <SectionHeader/>, <DataRow/>, <KpiCell/>, <StatusPill/>, <EmptyState/>
        ├── domain/                   # [TẦNG 2 - DOMAIN WIDGETS]
        │   ├── coa_badge.rs          # Huy hiệu chuẩn CoA 1/2/3 & ThermalFaultClass đồng nhất toàn app
        │   ├── dual_crop_viewer.rs   # Khung đối chiếu song song ảnh cắt Nadir RGB (_W) & Nhiệt (_T + BBox)
        │   └── gsd_iec_badge.rs      # Máy tính tự động GSD nhiệt (5x5 px/cell) & cảnh báo G_POA < 600 W/m²
        └── layout/                   # [TẦNG 3 - WORKSPACE SHELL & PANELS]
            ├── top_command_bar.rs    # Thanh điều hành trên cùng (height: 48px)
            ├── left_sidebar.rs       # Thanh Icon Rail (48px) + Context Panel 4 Tabs (320px)
            ├── map_hud_overlays.rs   # 3 cụm HUD nổi tối giản trên bản đồ WebGL
            ├── inspector_drawer.rs   # Ngăn chẩn đoán chi tiết tấm pin bên phải (384px)
            └── campaign_modal.rs     # Hộp thoại tạo đợt bay & upload cặp ảnh (width: 640px)
```

---

## 3. CHUẨN HÓA FILE `styles/design_system.css` & MẪU PRIMITIVES CHỐNG SLOP

Khi bắt đầu code Frontend, tạo ngay tệp `styles/design_system.css` theo đúng khung biến khóa cứng dưới đây (tuyệt đối không phát sinh mã màu lẻ ngoài danh sách này):

```css
/* ==========================================================================
   SolarGIS Design System Tokens (styles/design_system.css)
   Strict Industrial Dark GIS — Zero Gradients, Zero Slop
   ========================================================================== */
:root {
  /* 1. Spatial Elevation Surfaces (4-Tier) */
  --bg-tier-0-canvas: #090d16;
  --bg-tier-1-chrome: #0b1120;
  --bg-tier-2-panel:  #0f172a;
  --bg-tier-2-inset:  #131c31;
  --bg-tier-2-hover:  #1e293b;
  --bg-tier-3-hud:    rgba(11, 17, 32, 0.88);

  /* 2. Hairline Technical Borders */
  --border-hairline:  #1e293b;
  --border-control:   #334155;
  --border-hover:     #475569;
  --border-focus:     #38bdf8;

  /* 3. 4-Level Text Contrast */
  --text-l1-primary:   #f8fafc;
  --text-l3-secondary: #94a3b8;
  --text-l2-muted:     #64748b;

  /* 4. Interactive Accent (10% Budget) */
  --accent-primary:       #0284c7;
  --accent-primary-hover: #0369a1;
  --accent-highlight:     #38bdf8;

  /* 5. Sacred IEC TS 62446-3 Semantics (5% Budget - DO NOT MISUSE) */
  --coa1-solid: #22c55e; --coa1-text: #4ade80; --coa1-tint: rgba(34, 197, 94, 0.12);
  --coa2-solid: #f59e0b; --coa2-text: #fbbf24; --coa2-tint: rgba(245, 158, 11, 0.14);
  --coa3-solid: #ef4444; --coa3-text: #f87171; --coa3-tint: rgba(239, 68, 68, 0.16);
  --qc-solid:   #a855f7; --qc-text:   #c084fc; --qc-tint:   rgba(168, 85, 247, 0.14);

  /* 6. Typography & Strict 4px Grid */
  --font-sans: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  --font-mono: "JetBrains Mono", "Cascadia Mono", Consolas, monospace;

  --h-topbar: 48px;
  --w-rail:   48px;
  --w-panel:  320px;
  --w-drawer: 384px;
  --h-ctrl-sm: 28px;
  --h-ctrl-md: 32px;
  --r-xs: 4px;
  --r-sm: 6px;
  --r-md: 8px;
}

/* Custom Dark Scrollbar — Xóa triệt để thanh cuộn trắng Windows */
* { box-sizing: border-box; scrollbar-width: thin; scrollbar-color: #334155 #0f172a; }
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: var(--bg-tier-2-panel); }
::-webkit-scrollbar-thumb { background: var(--border-control); border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: var(--border-hover); }

/* Chuẩn số học căn cột không nhảy chữ */
.tabular-mono {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
}

/* Phân tách mục phẳng kiểu Figma/Linear (Thay thế cho Card-in-Card) */
.panel-section {
  padding: 14px 16px;
  border-bottom: 1px solid var(--border-hairline);
}
.section-heading {
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--text-l2-muted);
  margin: 0 0 10px 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

/* Dòng Key-Value chuẩn mực L3 */
.kv-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  min-height: 26px;
  font-size: 12px;
}
.kv-key { color: var(--text-l3-secondary); white-space: nowrap; }
.kv-val {
  color: var(--text-l1-primary);
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-weight: 500;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.kv-unit { color: var(--text-l2-muted); font-size: 11px; margin-left: 3px; }
```

---

## 4. BỐ CỤC KHÔNG GIAN LÀM VIỆC & CHI TIẾT CÁC KHUNG NHÌN (`UC01` – `UC07`)

### 4.1. Sơ đồ Bố cục Khung Màn hình (`100vw × 100vh — Zero Page Scroll`)

```text
+----------------------------------------------------------------------------------------------------------+
| SOLARGIS  | [TN19 • Thuận Nam 19 (36.739) v] [Đợt bay: 11/04/2026 • 31m [MỚI NHẤT] v] | [Tìm ID (Ctrl+K)] [+ Đợt bay] [Xuất PDF] [● Online] | <- Tier 1 (48px)
+----+-------------------------+-------------------------------------------------+-------------------------+
|    | TỔNG QUAN ĐỢT BAY       |   [Banner ngữ cảnh: Chỉ hiện khi Xem Lịch sử hoặc G_POA < 600 W/m²]   [+] | HỒ SƠ TẤM PIN          [×]|
|[T1]| +----------+----------+ |                                                                       [-] | tn19_block1_string4_00458 |
|Tổng| | Tổng pin | CoA 3    | |                                                                       [^] | #14829 • B1 / S04 / H1 #6 |
|quan| | 36.739   | 18 [●]   | |                                                                           | [CoA 3 • Mất an toàn]     |
|    | +----------+----------+ |                                                                           |---------------------------|
|[T2]| | CoA 2    | Vùng méo | |                                                                           | ĐO LƯỜNG BỨC XẠ (e=0.85)  |
|Đợt | | 42 [●]   | +195     | |                     BẢN ĐỒ SỐ WEBGIS 60 FPS                               | T_max            78.4 °C  |
|bay | +----------+----------+ |              (Tier 0: MapLibre GL JS + PMTiles z15-21                     | T_median         53.8 °C  |
|    |-------------------------|               + PostGIS Dynamic ST_AsMVT mvt_id)                          | ΔT đo thực      +24.6 °C  |
|[T3]| BỘ LỌC TRẠNG THÁI (WASM)|                                                                           | ΔT chuẩn 1000W  +29.1 °C  |
|QC  | [Tất cả]  [● CoA 3]     |                                                                           |---------------------------|
|(3) | [● CoA 2] [● Chờ QC]    |                                                                           | ĐỐI CHIẾU CẶP ẢNH NADIR  |
|    | [Bypass]  [OpenCircuit] |                                                                           | +-----------+-----------+ |
|[T4]| [HotSpot] [○ Méo PCA]   |                                                                           | | Ảnh RGB   | Ảnh Nhiệt | |
|SLA |-------------------------|                                                                           | | (_W.JPG)  | (_T.JPG)  | |
|    | PHÂN KHU (BLOCK/STRING) |                                                                           | +-----------+-----------+ |
|    | ▸ Block 01      6.120   |                                                                           | Đồng thuận: 4 ảnh • IoU.84|
|    | ▾ Block 02      6.080   |                                                                           |---------------------------|
|    |   String 04     [3 lỗi] |   +----------------------------------+   +-----------------------------+  | HẬU KIỂM QC (UC05)        |
|[«] |-------------------------|   | ■CoA1 ■CoA2 ■CoA3 □PCA | 20 m    |   | 60 FPS • WASM 0.48ms • 96%  |  | [Xác nhận] [Đổi tấm] [Bác]|
+----+-------------------------+---+----------------------------------+---+-----------------------------+--+---------------------------+
(48px)   (320px - Tier 2)                        (Flex: 1 — Tối đa diện tích hiển thị)                        (384px - Tier 2, Ẩn mặc định)
```

### 4.2. Đặc tả Phân cấp Bên trong Từng Khu vực Giao diện

#### Khu vực 1: `TopCommandBar` (`Tier 1`, `height: 48px`, `padding: 0 12px`)
Chia thành 3 cụm căn lề `Left – Center – Right`, mọi control bên trong đều khóa `height: 32px`:
- **Cụm Trái (`Ngữ cảnh Không gian & Thời gian`):**
  1. Tên định danh gọn `SOLARGIS` (`13px`, `font-weight: 700`, `letter-spacing: 0.08em`, `#f8fafc`) ngăn bởi vạch đứng `1px solid #1e293b`.
  2. `PlantSelector` (`UC01`): Chọn 1 trong 4 nhà máy (`TN19`, `BIM2`, `TNDL`, `TT12`).
  3. `CampaignTimelineSwitcher` (`UC06` — Đầu việc 5.3): Chọn đợt bay theo ngày. Đi kèm huy hiệu nhỏ cao `20px`:
     - Đợt mới nhất: `[● MỚI NHẤT]` (chữ `#4ade80`, nền `--coa1-tint`).
     - Đợt lịch sử: `[● LỊCH SỬ]` (chữ `#fbbf24`, nền `--coa2-tint`).
- **Cụm Giữa (`Tra cứu Nhanh`):**
  - Ô tìm kiếm `QuickModuleSearch` (`width: 240px`): Placeholder `"Tìm module_id hoặc #mvt_id (Ctrl+K)"`. Nhấn `Enter` bay thẳng tới tấm pin (`z20.5`) và mở Drawer phải.
- **Cụm Phải (`Hành động Toàn cục & Trạng thái`):**
  - Nút `.btn-secondary`: `Xuất PDF IEC` (`UC07` — gọi `Typst`).
  - Nút `.btn-primary` (**Nút xanh duy nhất trên Top Bar**): `+ Đợt bay mới` (`UC03` — mở Modal).
  - `SystemHealthPill`: Chấm tròn `6px` (`#22c55e` khi PostGIS + Redis + SSE hoạt động bình thường) kèm nhãn gọn `Online • 0.8ms`.

#### Khu vực 2: `LeftIconRail` (`48px`) + `LeftContextPanel` (`320px`, thu gọn được bằng phím `[`)
Sử dụng cấu trúc **4 Tabs chuyên biệt** để không bao giờ phải nhồi nhét hàng chục nút vào một cột cuộn dài:
1. **Tab 1 — Tổng quan & Bộ lọc (`UC01, UC06`):**
   - **Mục 1 (`TỔNG QUAN ĐỢT BAY`):** Lưới `2 × 2` ô nền `#131c31` (`gap: 8px`), mỗi ô gồm nhãn `L2` nhỏ bên trên và con số `L1` (`18px tabular-mono`) bên dưới (`Tổng tấm pin`, `Nguy hiểm CoA 3`, `Cảnh báo CoA 2`, `Khôi phục vùng méo`).
   - **Mục 2 (`BỘ LỌC TRẠNG THÁI WASM`):** Các nút `.btn-chip` cao `28px` xếp lưới đều đặn (lọc theo `CoA 2/3`, `PENDING_QC`, `Vùng méo PCA` và 4 lớp lỗi nhiệt `SingleHotSpot`, `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`). Bên dưới có 1 dòng `L4` báo số lượng khớp và thời gian lọc WASM (`0.02 ms`).
   - **Mục 3 (`ĐIỀU HƯỚNG PHÂN KHU`):** Cây thu gọn `Block -> String` (chỉ hiện số lượng tấm và chấm đỏ/vàng nếu String đó có lỗi; bấm vào bay mượt camera tới String).
   - **Mục 4 (`LỚP HIỂN THỊ BẢN ĐỒ`):** Thanh trượt độ mờ ảnh nền Ortho (`0–100%`) và 2 công tắc bật/tắt lớp tô đa giác / lớp viền vùng méo.
2. **Tab 2 — Chiến dịch Bay & Đường ống AI (`UC02, UC03, UC04`):**
   - **Mục 1 (`TIẾN ĐỘ XỬ LÝ TRỰC TIẾP SSE`):** Chỉ mở nổi bật khi có dải bay đang xử lý (`processed_pairs / total_pairs`, thanh tiến độ mỏng `4px` màu `#38bdf8`, danh sách 5 tấm lỗi vừa phát hiện). Khi rảnh, hiển thị trạng thái tĩnh 1 dòng gọn gàng.
   - **Mục 2 (`DANH SÁCH CHIẾN DỊCH BAY`):** Các dòng lịch sử đợt bay của nhà máy hiện tại (`flight_date`, độ cao `31m/35m/42m`, $G_{\text{POA}}$, tổng lỗi).
   - **Mục 3 (`KHÔI PHỤC LƯỚI ORTHO — MODULE 1`):** Bảng số liệu đối chứng `Lưới gốc QGIS` vs `+Tấm vùng méo khôi phục` (`UC02`).
3. **Tab 3 — Hàng đợi Hậu kiểm QC (`UC05` — Minh chứng `CLO2`):**
   - Trên thanh `LeftIconRail`, biểu tượng Tab 3 gắn huy hiệu tím nhỏ đếm số ca `PENDING_QC`.
   - Danh sách phẳng phân cách bằng đường kẻ `1px`, mỗi dòng gồm: `module_id` (`L3 mono`), chip lý do chuyển QC (`Margin < 0.15` / `RTK Clamp` / `IoU thấp`) và $\Delta T_{\text{measured}}$. Nhấp vào dòng tự động zoom bản đồ tới `z21` và mở `RightInspectorDrawer`.
4. **Tab 4 — Kiểm chứng Kỹ thuật & Đo kiểm SLA (`Mốc M1 / M2 / M3 Sandbox`):**
   - Cô lập toàn bộ các nút kiểm thử kỹ thuật (`Nạp 120 mẫu setFeatureState`, `Xóa Ghost removeFeatureState`, `Chạy Mock E2E 10 cặp ảnh`) vào đúng Tab này với kiểu nút `.btn-secondary` đồng bộ (xóa bỏ nút màu nâu/xanh lộn xộn cũ!), kèm bảng `kv-row` hiển thị trực tiếp `MVT Requests`, `RAM Cache Hit %`, `WASM -> WebGL Latency (ms)` và `DB Ping (ms)`.

#### Khu vực 3: `MapHudOverlays` (`Tier 3` — Tối đa 03 Cụm Nổi trên Bản đồ)
1. **Top-Center Context Banner (Chỉ xuất hiện có điều kiện — mặc định ẩn 100%):**
   - Xuất hiện khi `!is_latest` (*"Chế độ Lịch sử ngày DD/MM/YYYY — Đã cô lập trạng thái qua `removeFeatureState` • [Về đợt mới nhất]"*), khi $G_{\text{POA}} < 600\text{ W/m}^2$, hoặc khi đang bật chế độ *"Chọn tấm pin kế cận trên bản đồ"* của `UC05`.
2. **Bottom-Left Compact Legend & Cursor Coordinates:**
   - Thanh ngang cao `28px` gọn nhẹ: `■ CoA 1` `■ CoA 2` `■ CoA 3` `□ Vùng méo` | Tọa độ chuột `UTM 49N: 268412.4, 1265890.1 m`.
3. **Bottom-Right Telemetry Pill:**
   - Thanh ngang cao `28px` chữ `--font-mono 11px`: `60 FPS • MVT Cache 96.4% • WASM 0.48 ms` (có thể ẩn nhanh bằng `Alt + P` khi chụp ảnh nghiệp vụ cho Slide Mở đầu).

#### Khu vực 4: `RightInspectorDrawer` (`Tier 2`, `width: 384px`, `UC05 & UC06`)
- **Mặc định đóng hoàn toàn (`width: 0`)** khi chưa chọn tấm pin để nhường không gian cho bản đồ (khắc phục khoảng trống chết của hộp Inspector cũ khi chưa bấm gì).
- Khi chọn tấm pin, trình bày phẳng từ trên xuống qua 5 phân đoạn `.panel-section`:
  1. **Định danh & Tô-pô (`L1` + `L4`):** Mã `module_id` + nút Copy `Ghost`, dòng phụ `Block • String • Hàng • Tấm # • mvt_id`, kèm huy hiệu `CoA 1 / 2 / 3` và `OmPriority`.
  2. **Thông số Nhiệt học Bức xạ 16-bit (`DJI SDK ε = 0.85`):** Lưới `2 × 2` hiển thị rõ $T_{\max}$, $T_{\text{median}}$, $\Delta T_{\text{measured}}$ và làm nổi bật ô **$\Delta T_{\text{norm}} \text{ (@1000 W/m}^2\text{)}$**.
  3. **Đối chiếu Cặp Ảnh Nadir (`DualCropViewer`):** Khung 2 cột tỷ lệ `4:3` cạnh nhau (`Ảnh quang học _W.JPG` và `Ảnh nhiệt _T.JPG` có bật/tắt `bbox_thermal_px`), ghi chú số góc nhìn đồng thuận `observation_count` và nút phóng to Lightbox.
  4. **Độ tin cậy Hình học:** 3 dòng `.kv-row` gọn gàng (`Spatial IoU`, `Sai số tâm (cm)`, `Biên quyết định Hungarian`, `Chế độ neo dải bay`).
  5. **Thanh Duyệt Hậu kiểm QC (`UC05`):** 3 nút ngang cao `30px` (`Xác nhận`, `Gán tấm kế cận`, `Bác bỏ`) + ô ghi chú `reviewer_note` 1 dòng.

#### Khu vực 5: `CreateCampaignModal` (`Tier 3 Modal`, `width: 640px`, `UC03` — Đầu việc 4.3)
- Bố cục form 2 cột chuẩn kỹ thuật (`height: 32px` mọi ô nhập):
  - **Cột thông số bay:** Tên đợt bay, Ngày giờ bay, Loại camera (`DJI_ZH20T`, `DJI_M2EA`, `DJI_P1`), Độ cao bay (tự động tính ngay bên dưới $\text{GSD}_{\text{thermal}}$ và kiểm chuẩn $5 \times 5\text{ px/cell}$ theo Phụ lục A.1 `IEC TS 62446-3`).
  - **Cột 4 tham số vật lý `DJI SDK` & Môi trường:** $G_{\text{POA}}$ (`irradiance_wm2` — tự bật cảnh báo viền vàng nếu `< 600 W/m²`), $\varepsilon = 0.85$, Độ ẩm (`70%`), Nhiệt độ phản xạ (`5.0°C`), Gió & Nhiệt độ môi trường.
  - **Vùng kéo-thả cặp ảnh `_W.JPG / _T.JPG`:** Viền nét đứt `1px dashed #334155`, tự động kiểm khớp cặp theo tiền tố tên file và hiển thị thanh tiến độ tải lên mượt mà.

---

## 5. RÀNG BUỘC KỸ THUẬT BẤT BIẾN WASM $\leftrightarrow$ WEBGL (`HARD INVARIANTS`)

Mọi thay đổi giao diện **tuyệt đối không được phá vỡ 05 hợp đồng kỹ thuật cốt lõi** đã khóa trong `DATA_CONTRACT.md`:

1. **Khóa nguyên `mvt_id` (`uint64` / `f64` 53-bit safe):** Cấm khai báo `promoteId: "module_id"` trên MapLibre GL JS; mọi thao tác đổi màu `setFeatureState` đi qua khóa nguyên `mvt_id` với độ phức tạp $O(1)$.
2. **Quy trình 3 bước Chống "Bóng ma trạng thái" (`Ghost State`) khi đổi đợt bay:**
   - Gọi `activeMap.removeFeatureState({ source: "solar_modules", sourceLayer: "solar_modules_layer" })`.
   - Áp `activeMap.setFeatureState` cho mảng `faults` của đợt bay đang chọn.
   - Đổi đồng bộ cả 4 thuộc tính Paint (`fill-color`, `fill-opacity`, `line-color`, `line-width`): dùng `["coalesce", ["feature-state", "coa_class"], ["get", "current_coa_class"]]` khi `is_latest == true`, và **bắt buộc dùng `["coalesce", ["feature-state", "coa_class"], 1]`** khi `is_latest == false`.
3. **Lọc Tuyến tính trên Bộ nhớ WASM (`Vec<f64>`) lách `MapLibre Issue #6213`:** Mọi bộ lọc theo `CoA`, `ThermalFaultClass` hoặc `QcStatus` đều lọc trực tiếp trên mảng Rust WASM rồi truyền danh sách ID sang `["in", ["id"], ["literal", Array.from(matchedMvtIds)]]`.
4. **Quản lý Vòng đời Bộ nhớ WASM (`Zero Memory Leak`):** Toàn bộ `Closure<dyn FnMut(...)>` và `web_sys::EventSource` bắt buộc lưu trong `StoredValue` của Leptos và dọn sạch trong `on_cleanup` (cấm dùng `std::mem::forget`).
5. **Bảo toàn 4 Hàm FFI Gốc trong `maplibre_bridge.js`:** Giữ nguyên chữ ký `init_solargis_map`, `apply_campaign_fault_states`, `apply_coa_or_fault_filter`, `upsert_single_module_state`; chỉ mở rộng thêm các hàm điều hướng độc lập (`fly_to_lng_lat`, `set_selected_module_highlight`, `set_ortho_layer_opacity`, `set_neighbor_pick_cursor`).

---

## 6. ĐỒNG BỘ REST API, CHẾ ĐỘ BẢO VỆ HỘI ĐỒNG & LỘ TRÌNH HOÀN THIỆN (`TUẦN 4 -> TUẦN 9`)

### 6.1. Bảng Đối chiếu Endpoint Backend (`crates/solar_backend`) & Lộ trình Khóa Mã nguồn
- **Đã chạy thật 100% (Sẵn sàng ghép UI ngay):** `GET /api/health`, `GET /api/metrics`, `GET /api/plants`, `GET /api/tiles/:plant/:z/:x/:y.mvt`, `GET /tiles/{code}_ortho.pmtiles`, `GET /api/events/stream` (SSE), `POST /api/campaigns/mock_run_10pairs`, `GET /api/campaigns/:id/fault_states`.
- **Lộ trình hoàn thiện & gia cố từ Tuần 4 đến Tuần 9:**
  - **Tuần 4 (`4.3`):** `GET /api/plants/:plant/campaigns`, `POST /api/campaigns`, `POST /api/campaigns/:id/upload`.
  - **Tuần 5 (`5.3`):** `GET /api/campaigns/:id/inspections`, `GET /api/modules/:module_id/detail`.
  - **Tuần 6 (`6.0 & 6.3` — Pre-M2 Hardening & Hoàn thiện `UC07`):**
    1. Tách 2 CTE độc lập trong SQL `get_blocks_summary` (triệt tiêu Tích Đề-các sai số liệu ~25×), đồng bộ `capacity_mwp` của 4 nhà máy động từ `GET /api/plants`, vô hiệu hóa `tile_cache` theo `plant_id` kèm `ETag`, streaming upload kiểm tra chữ ký JPEG (`0xFF 0xD8 0xFF`) và chia lô upload trên UI `5–8 cặp ảnh/request` (`< 50 MB`, tương thích trần `100 MB` của Cloudflare Proxy).
    2. Trên `maplibre_bridge.js` & `solar_frontend`: bổ sung hàng đợi chờ `map.isStyleLoaded()`, gộp sự kiện `mousemove` qua `requestAnimationFrame`, gắn `request_epoch` chống ghi đè phản hồi cũ và debounce ô tìm kiếm `250 ms`.
    3. Hoàn thiện SQL trả `affected_modules` trong `PATCH /api/inspections/:log_id/qc`, biên dịch thật `templates/iec_62446_3_report.typ` trong `POST /api/campaigns/:id/report.pdf` (`tokio::task::spawn_blocking`) và kích hoạt tải tệp `Blob` `.pdf` thật trên trình duyệt.
  - **Tuần 7 (`7.0` — Đóng gói Single-Origin & Hybrid Cloud `.id.vn` / `Cloudflare R2`):** Đóng gói `solar_frontend` (`trunk build --release`) vào `infra/Dockerfile.frontend` (`nginx:alpine`) phục vụ `/` và reverse proxy `/api/*` sang `backend:8080` (`proxy_buffering off` cho SSE, tắt `CorsLayer::permissive()`), đọc 4 gói `.pmtiles` trực tiếp từ **Cloudflare R2 (`https://cdn.<ten-mien>.id.vn`)** qua giao thức `HTTP 206 Range Requests` và phát hành tự động qua `GitHub Actions -> ghcr.io -> VPS (.id.vn + Cloudflare Origin CA Full Strict)`.
  - **Tuần 8 – Tuần 9 (`8.1 & 9.1` — Kiểm thử Chéo & Bảo vệ Hội đồng):** Kiểm thử chéo giao diện trên cả Local Docker và cổng trực tuyến `https://solargis.<ten-mien>.id.vn`; gắn **Mã QR trực tiếp** lên Slide 39–40 song hành cùng Local Docker 60 FPS tại bục giảng.

### 6.2. Công tắc `Clean Presentation Mode` (`Alt + P`) Phục vụ Kiểm duyệt Slide Bảo vệ
- **Chế độ Mặc định (`Engineering Telemetry Mode`):** Hiển thị đầy đủ các chỉ số kỹ thuật (`WASM -> WebGL ms`, `MVT Cache %`, `GSD cm/px`, `Spatial IoU`, `Hungarian Margin`) phục vụ Demo trực tiếp trước Hội đồng và chụp hình cho **Chương 5–6** quyển thuyết minh + **Slide 39–40**.
- **Chế độ Trình bày Nghiệp vụ (`Clean Business Mode` — nhấn `Alt + P`):** Tạm ẩn toàn bộ thuật ngữ giải thuật/công nghệ (`PCA`, `DBSCAN`, `WASM`, `PostGIS`, `MVT`, `Hungarian`), chỉ hiển thị ngôn ngữ nghiệp vụ điện mặt trời thuần túy để chụp ảnh minh họa **Đầu ra hệ thống** đưa vào **Slide 4–5 (Phần Mở đầu)**, đảm bảo tuân thủ 100% quy định *"Mở đầu 0% tên thuật toán"* của Bộ môn KHMT.

### 6.3. Checklist Kiểm tra Chống "AI Slop" Trước Khi Commit Mỗi Component (`Definition of Done`)
Trước khi hoàn thành bất kỳ PR hay đầu việc Frontend nào trong Tuần 4–6, kiểm tra đủ 6 gạch đầu dòng sau:
- [ ] **0% Emoji** trong mã nguồn `.rs` và `.js`; mọi icon đều là SVG nét mảnh `1.5px` đồng bộ kích thước.
- [ ] **Không quá 01 nút `.btn-primary`** xuất hiện đồng thời trong cùng một Panel/Modal; không có nút bấm thường nào tự ý tô màu Đỏ, Vàng hoặc Xanh lá.
- [ ] **Không lồng Card trong Card** bên trong Sidebar và Inspector Drawer; các mục chia tách bằng `.panel-section` (`border-bottom: 1px solid #1e293b`).
- [ ] Mọi con số nhiệt độ, bức xạ, tọa độ, số lượng tấm pin và độ trễ `ms` đều gắn class `.tabular-mono` và tách màu mờ `.kv-unit` cho đơn vị đo.
- [ ] Thanh cuộn tối mảnh `6px` hoạt động đồng nhất, không có thanh cuộn ngang hay tràn chữ khi mã `module_id` dài `30+` ký tự.
- [ ] Giữ vững tốc độ khung hình `60 FPS` khi cuộn/phóng bản đồ `50.825` tấm pin của nhà máy Thuận Nam Đức Long (`TNDL`).
