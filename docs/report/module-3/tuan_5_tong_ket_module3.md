# BÁO CÁO TỔNG KẾT KỸ THUẬT TUẦN 5 — MODULE 3 (`14/12/2026` – `20/12/2026`)
## ĐỀ TÀI: HỆ THỐNG BẢN SAO SỐ (DIGITAL TWIN) VÀ TRÍ TUỆ NHÂN TẠO ĐA LUỒNG TRONG GIÁM SÁT, ĐỊNH VỊ KHUYẾT TẬT NHÀ MÁY ĐIỆN MẶT TRỜI TỪ DỮ LIỆU UAV

- **Trường / Khoa / Bộ môn:** Trường Đại học Xây dựng Hà Nội (HUCE) — Khoa Công nghệ Thông tin — Bộ môn Khoa học Máy tính
- **Học phần:** Đồ án tốt nghiệp Khoa học Máy tính (`7724162` – `14` tín chỉ)
- **Phân hệ phụ trách:** **Module 3 (Tỷ trọng `34%` — Thành viên 3)**
- **Phạm vi báo cáo Tuần 5:** Hoàn thành **Đầu việc 5.3** (*Giao diện Chẩn đoán Chi tiết từng `module_id`, Hậu kiểm QC `PATCH /api/inspections/:log_id/qc` & Cơ chế Chuyển đổi Lịch sử các Lần bay bằng `removeFeatureState` + Bộ lọc tuyến tính WASM `['in', ['id'], ...]` Không Bị "Bóng ma Trạng thái"*) cùng toàn bộ bản vá khớp nối Tuần 5 giữa WebGL, `DualCropViewer`, SSE và PostGIS.
- **Liên kết báo cáo lân cận:** Xem API Upload & đối chứng Tuần 4 tại [tuan_4_tong_ket_module3.md](tuan_4_tong_ket_module3.md) và bản gia cố Runtime/Typst PDF Tuần 6 tại [tuan_6_tong_ket_module3.md](tuan_6_tong_ket_module3.md).

---

## 1. TỔNG QUAN CÁC HẠNG MỤC ĐÃ HOÀN THÀNH TRONG TUẦN 5

| Mã hạng mục | Hạng mục công việc | Tệp mã nguồn trong Repo | Trạng thái |
| :---: | :--- | :--- | :---: |
| **`5.3A`** | **API Chi tiết Tấm pin & Hậu kiểm QC (`GET /api/modules/:module_id/detail`, `PATCH /api/inspections/:log_id/qc`):** Trả hồ sơ 5 phần theo đúng `campaign_id` (hoặc khóa về đợt bay mới nhất khi `campaign_id=NULL`), trả kèm lịch sử 10 đợt gần nhất để tính diễn tiến $\Delta(\Delta T_{\text{norm}})$; khi sửa/gán lại `corrected_module_id` hoặc `QC_REJECTED`, cập nhật PostGIS + xóa cache MVT + trả mảng `affected_modules` (gồm cả `old_module_id` và `new_module_id`). | - [solar_backend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs) | **Hoàn thành `100%`** |
| **`5.3B`** | **Giao diện Chẩn đoán Chi tiết (`RightInspectorDrawer`) & `DualCropViewer` chuẩn `pad_ratio = 0.35`:** Bố cục Drawer 384 px (ẩn mặc định, mở khi click tấm pin trên WebGL) hiển thị đầy đủ 5 phần thông tin XAI/QC; chuẩn hóa khung viền lỗi `hotspot-bbox-overlay` tại `20.6% / 58.8%` theo tỷ lệ cắt Nadir thực tế của `multiview_agg.py` (thay vì clamp tọa độ pixel gốc `640×512`); hiển thị bảng Online QC Precision & chênh lệch $\Delta(\Delta T_{\text{norm}})$ giữa 2 đợt bay gần nhất. | - [inspector_drawer.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/inspector_drawer.rs)<br>- [dual_crop_viewer.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/domain/dual_crop_viewer.rs)<br>- [coa_badge.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/domain/coa_badge.rs) | **Hoàn thành `100%`** |
| **`5.3C`** | **Chống "Bóng ma Trạng thái" (Ghost State) & Ghost Heatmap 3 Lớp:** Triển khai `apply_campaign_fault_states` (`removeFeatureState` $\rightarrow$ `effectiveCoaExpression` cô lập `is_latest` $\rightarrow$ `applyFaultFeatureStates` + `syncHeatmapLayer`); đồng bộ `is_latest` từ `MAX(flight_date)` và `DISTINCT ON (m.mvt_id)` ở API `/fault_states`; hoàn thiện Bước 3 nạp sẵn `fault_cache` của đợt mới nhất trước khi nhận SSE để tránh mất lỗi cũ khi bật overlay. | - [maplibre_bridge.js](../../../modules/module3_digital_twin_app/crates/solar_frontend/js/maplibre_bridge.js)<br>- [solar_frontend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/main.rs)<br>- [map_hud_overlays.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/map_hud_overlays.rs) | **Hoàn thành `100%`** |
| **`5.3D`** | **Bộ lọc Tuyến tính WASM Linear Memory (Lách MapLibre Issue #6213):** Lọc toàn bộ mảng `ModuleFaultStateItem` ngay trong RAM WASM (`filter_modules_on_webgl`) tạo `Vec<f64>` đẩy qua `['in', ['id'], ['literal', ...]]`, hỗ trợ 11 chế độ lọc (`ALL`, `FAULTS_ONLY`, `COA_3`, `COA_2`, `COA_1` dùng `WASM_EXCLUDE_IDS`, `PENDING_QC`, `DISTORTED_PCA`, và 4 lớp lỗi hình thái nhiệt). | - [map_bridge.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/map_bridge.rs)<br>- [left_sidebar.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/left_sidebar.rs) | **Hoàn thành `100%`** |

---

## 2. ĐÓNG GÓP KHOA HỌC MÁY TÍNH & HUMAN-IN-THE-LOOP AI (TUẦN 5)

**Đầu việc 5.3** chuyển hóa kết quả của các thuật toán gán mã `Hungarian` và `Multi-View Aggregation` (Module 2) thành quy trình **Trí tuệ nhân tạo có khả năng giải thích (Explainable AI — XAI)** và **Học chủ động có con người tham gia (Human-in-the-Loop — HITL)** trên `145.979` tấm pin:

1. **Giải thích Quyết định & Sàng lọc Độ bất định (*Uncertainty Triage*):**
   - Trong vận hành công nghiệp có rủi ro cháy nổ (`CoA 3`), kỹ sư O&M không thể chấp nhận nhãn phân loại "hộp đen". `RightInspectorDrawer` phơi bày trực tiếp toàn bộ chuỗi bằng chứng hình học và độ bất định do AI sinh ra: `confidence`, `spatial_iou`, `centroid_error_cm`, `hungarian_margin`, `anchoring_mode` (`BIDIRECTIONAL` / `UNIDIRECTIONAL_RTK_CLAMPED`), và `observation_count`.
   - Ảnh cắt song song **Dual-Crop Thermal IR vs RGB Visual** giúp kỹ sư loại bỏ nhanh báo động giả do bóng mây, lá cây hoặc phân chim trước khi ký lệnh bảo trì.
2. **Học Chủ động (*HITL*) & Nhất quán Thời gian (*Temporal AI Consistency*):**
   - Mỗi thao tác hậu kiểm (`HUMAN_CONFIRMED`, `HUMAN_CORRECTED` với `corrected_module_id`, `QC_REJECTED`) không chỉ cập nhật tức thì một nút trên WebGL qua `upsert_single_module_state` và đồng bộ lại bảng gốc `solar_modules` qua Trigger PostGIS, mà còn tạo thành kho nhãn hiệu chỉnh thực địa chuẩn bị cho vòng tái huấn luyện.
   - Khi xem 1 `module_id`, hệ thống tự tính chênh lệch $\Delta(\Delta T_{\text{norm}}) = \Delta T_{\text{norm}}^{(t)} - \Delta T_{\text{norm}}^{(t-1)}$ giữa 2 đợt bay gần nhất để cảnh báo sớm các lỗi đang leo thang nhiệt ($\ge +2,0^\circ\text{C}$).

---

## 3. KIẾN TRÚC KỸ THUẬT CHI TIẾT ĐẦU VIỆC 5.3

### 3.1. Hồ sơ Chẩn đoán 5 Phần (`RightInspectorDrawer`) & Chuẩn Khung Lỗi `DualCropViewer`
Khi người dùng nhấp vào 1 tấm pin trên WebGL (hoặc chọn từ kết quả tìm kiếm `Ctrl+K`), `RightInspectorDrawer` gọi `GET /api/modules/{module_id}/detail?campaign_id=...` và tổ chức dữ liệu thành 5 khối nhất quán:

1. **Khối 1 — Định vị & Phân hạng IEC:** Mã `module_id`, `mvt_id`, phân cấp `block_code / string_code / row_id / pin_index`, huy hiệu `CoaBadge` (`CoA 1/2/3`), `QcStatusBadge`, trạng thái `is_distorted_recovered` (tấm khôi phục từ vùng méo PCA) và nút bay tới tâm / sao chép mã.
2. **Khối 2 — Đối chứng Hình ảnh `DualCropViewer` (`pad_ratio = 0,35`):**
   - Trong pipeline Module 2 (`save_nadir_fault_crops()` ở `multiview_agg.py`), ảnh cắt được mở rộng mỗi biên thêm $0,35\times$ kích thước hộp lỗi (`pad_ratio = 0.35`), nên khung ảnh cắt có tổng kích thước bằng $1 + 2 \times 0,35 = 1,70\times$ hộp lỗi.
   - Nếu gán trực tiếp tọa độ pixel trên ảnh `640×512` (ví dụ `x=310, y=240`) thành `%` CSS thì khung đỏ sẽ bị văng khỏi ảnh. Do đó [dual_crop_viewer.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/domain/dual_crop_viewer.rs#L13-L41) chuẩn hóa khung `hotspot-bbox-overlay` về chính tâm vùng cắt theo tỷ lệ bất biến:
     $$\text{left} = \text{top} = \frac{0,35}{1,70} \approx 20,6\%, \qquad \text{width} = \text{height} = \frac{1,0}{1,70} \approx 58,8\%$$
     *(đồng thời vẫn hỗ trợ cờ `normalized_pct = true` nếu Backend/Worker trả phần trăm đã quy chuẩn).*
3. **Khối 3 — Đo lường Nhiệt chuẩn hóa IEC:** Hiển thị $T_{\max}$, $T_{\text{median,ref}}$, $\Delta T_{\text{measured}}$, $\Delta T_{\text{norm}}(1000\text{ W/m}^2)$, cùng 4 tham số môi trường lúc bay ($G_{\text{POA}}, \varepsilon$, tốc độ gió, độ ẩm, $T_{\text{ambient}}, T_{\text{reflected}}$).
4. **Khối 4 — Chỉ số Hình học & Độ tin cậy AI:** Hiển thị `observation_count`, `spatial_iou`, `centroid_error_cm`, `hungarian_margin`, `anchoring_mode`.
5. **Khối 5 — Điều khiển Hậu kiểm QC & Lịch sử Đa đợt bay:** Cho phép chọn `HUMAN_CONFIRMED`, `HUMAN_CORRECTED` (nhập `corrected_module_id` để chuyển lỗi sang đúng tấm pin lân cận — API tự tính lại trạng thái cả tấm cũ lẫn tấm mới và trả mảng `affected_modules` cho WebGL), hoặc `QC_REJECTED` (loại bỏ báo động giả), kèm danh sách lịch sử 10 đợt bay có nút bấm chuyển nhanh sang xem bản đồ của từng đợt lịch sử.

### 3.2. Kiến trúc Chống "Bóng ma Trạng thái" (Ghost State) & Ghost Heatmap 3 Lớp
Khi người dùng chuyển từ đợt bay mới nhất (ví dụ tháng 10) sang xem đợt bay lịch sử (ví dụ tháng 4), nguy cơ lớn nhất của Vector Tiles MVT là **tấm pin đã lành ở tháng 4 vẫn bị tô đỏ theo thuộc tính `current_coa_class` của đợt mới nhất** hoặc bị giữ `feature-state` cũ. Tuần 5 khóa chặt lỗi này bằng 3 lớp:

1. **Lớp 1 — Xóa sạch `feature-state` cũ (`clearAllFeatureStates`):**
   - Gọi `mapInstance.removeFeatureState({ source: 'solargis-mvt', sourceLayer: 'solar_modules_layer' })` (có fallback duyệt `activeFeatureStateIds` khi cần), làm rỗng `activeFeatureStateIds`, sau đó khôi phục riêng khóa `{ selected: true }` cho `selectedModuleMvtId` đang mở.
2. **Lớp 2 — Cô lập Biểu thức Tô màu `effectiveCoaExpression` & Lớp Heatmap (`syncHeatmapLayer`):**
   - Trong [maplibre_bridge.js](../../../modules/module3_digital_twin_app/crates/solar_frontend/js/maplibre_bridge.js#L47-L58):
     - Khi `is_latest == true`: `['coalesce', ['feature-state', 'coa_class'], ['get', 'current_coa_class'], 1]` (tận dụng sẵn thuộc tính nhúng trong `.mvt` cho hiệu năng tối đa).
     - Khi `is_latest == false` (đợt lịch sử): **`['coalesce', ['feature-state', 'coa_class'], 1]`** — cắt đứt hoàn toàn đường đọc `['get', 'current_coa_class']` từ MVT, đảm bảo 100% tấm khỏe ở đợt lịch sử mang giá trị `1` (`CoA 1`) cả ở lớp nền `modules-coa-fill`, lớp viền `modules-outline`, lẫn lớp `modules-coa3-heatmap` (`syncHeatmapLayer` dùng `['in', ['id'], ['literal', faultHeatmapIds]]`).
3. **Lớp 3 — Backend & PostGIS (`get_campaign_fault_states` + `DISTINCT ON`):**
   - API `GET /api/campaigns/{campaign_id}/fault_states` tính tường minh cờ `is_latest`, loại bỏ `qc_status = 'QC_REJECTED'`, và dùng `DISTINCT ON (m.mvt_id)` sắp theo `iec_coa_class DESC`, thứ tự mức độ nặng `fault_class` (`ModuleOpenCircuit > Bypass > MultiHotSpot > SingleHotSpot`), `temp_delta_measured_c DESC` để 1 tấm mắc đa lỗi không bao giờ bị ghi đè màu thấp hơn.
   - Ở phía Frontend (`fetch_plant_campaigns_and_blocks` trong [solar_frontend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/main.rs#L346-L376)), ngay khi mở trang ở chế độ mặc định (`selected_campaign_id == None`), hệ thống tự động nạp đầy đủ `fault_states` của đợt bay mới nhất vào `fault_cache` trước khi ghép các gói SSE lẻ qua `upsert_single_module_state`, tránh lỗi bộ lọc bỏ sót tấm pin lỗi cũ.

### 3.3. Bộ lọc Tuyến tính WASM Linear Memory (`filter_modules_on_webgl`)
Theo [MapLibre GL JS Issue #6213](https://github.com/maplibre/maplibre-gl-js/issues/6213), `map.setFilter(...)` không hỗ trợ biểu thức `['feature-state', ...]`. Để khắc phục dứt điểm trên kiến trúc WebAssembly:

- Rust WASM duyệt tuyến tính mảng `all_faults: &[ModuleFaultStateItem]` nằm ngay trong Linear Memory ([map_bridge.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/map_bridge.rs#L119-L194)), trích `Vec<f64>` (`mvt_id` số nguyên an toàn 53-bit) và gọi `apply_coa_or_fault_filter` xuống 2 layer `['modules-coa-fill', 'modules-outline']` theo bảng cơ chế sau:

| Nhóm bộ lọc trên `LeftSidebar` (`ExplorerTab::Filters`) | Cơ chế ánh xạ trong `filter_modules_on_webgl` | Biểu thức `map.setFilter` truyền xuống WebGL |
| :--- | :--- | :--- |
| **`ALL`** *(Tất cả CoA 1–3)* | Gỡ filter (`show_all = true`) | `null` |
| **`FAULTS_ONLY`**, **`COA_3`**, **`COA_2`**, **`PENDING_QC`** | Gom `matched: Vec<f64>` từ `fault_cache` (fallback `DB_COA` nếu cache rỗng ở đợt mới nhất) | `['in', ['id'], ['literal', idArr]]` |
| **`ModuleOpenCircuit`**, **`Bypass`**, **`MultiHotSpot`**, **`SingleHotSpot`** | Gom `matched: Vec<f64>` khớp đúng `ThermalFaultClass` | `['in', ['id'], ['literal', idArr]]` |
| **`COA_1`** *(Chỉ tấm bình thường)* | Lọc nghịch đảo trên tập lỗi đang nằm trong RAM (`iec_coa_class >= 2`) để không phải đẩy hàng trăm nghìn ID lành vào JS | `['!', ['in', ['id'], ['literal', faultIds]]]` (`WASM_EXCLUDE_IDS`) |
| **`DISTORTED_PCA`** *(Vùng méo PCA khôi phục)* | Lọc trực tiếp trên thuộc tính MVT đã đóng gói từ PostGIS | `['==', ['boolean', ['get', 'is_distorted_recovered'], false], true]` |

---

## 4. KẾT QUẢ KIỂM THỬ CHỐNG GHOST STATE & GHI NHẬN KỸ THUẬT TUẦN 5

### 4.1. Kết quả Kiểm chứng Thực nghiệm Lịch sử Đợt bay (`08/12/2026`)
Trích từ [week4_upload_and_history_benchmark.json](metrics/week4_upload_and_history_benchmark.json) (mục `historical_ghost_state_verification`, thực thi bằng [benchmark_week4_upload_and_history.py](../../../modules/module3_digital_twin_app/scripts/benchmark_week4_upload_and_history.py)):

| Kịch bản kiểm chứng | Dữ liệu thử nghiệm | Kết quả đo / Xác nhận thực tế | Trạng thái |
| :--- | :--- | :--- | :---: |
| **1. Cô lập thứ tự thời gian Trigger PostGIS (`MAX(flight_date)`)** | Tạo đợt `T2` (`2027-01-15`, `5` module `CoA 3`) **trước**, sau đó chèn ngược đợt cũ `T1` (`2026-04-15`, `5` module khác `CoA 2`) | - `T1` bị chặn không ghi đè `solar_modules` (`t1_blocked_from_overwriting_master = true`)<br>- `T2` giữ nguyên trạng thái `CoA 3` trên bảng gốc | **ĐẠT `100%`** |
| **2. Chuyển đổi lịch sử không Ghost State trên `/fault_states`** | Gọi `GET /api/campaigns/{id}/fault_states` cho `T1` và `T2` | - `t1_is_latest_flag = false`, `t2_is_latest_flag = true`<br>- Thời gian truy vấn: **`29,91 ms`**<br>- Tập `mvt_id` của `T1` và `T2` hoàn toàn rời nhau (`t1_t2_mvt_ids_disjoint = true`, **`0%` Ghost State**) | **ĐẠT `100%`** |
| **3. Hoàn trả trạng thái `CoA 1` khi xóa bản ghi kiểm tra** | Xóa các bản ghi lỗi trong `module_inspection_logs` rồi xóa đợt bay test | `after_delete_trigger_restored_coa1 = true` (`solar_modules` tự trả về `NORMAL` / `CoA 1`) | **ĐẠT `100%`** |

### 4.1B. Kết quả Kiểm chứng Trình duyệt Thật Tuần 5 (`http://localhost`, `1440×900`, commit `55be6bb`)
Trích từ [step4_ui53_browser_verification.json](../week5_verification/metrics/step4_ui53_browser_verification.json):
- **Tải trang & ổn định:** `TN19 · 36.739 tấm`, `DB 0,6 ms`, `SSE Live`, **`0` lỗi console JS**.
- **Chuyển đợt bay (tách rõ 2 chỉ số):** HTTP `/fault_states` **`49 ms` / `40 ms`**; **lát đồng bộ WebGL = `1,20 ms` (`< 16 ms`)**; **tổng thời gian cập nhật UI = `83 ms` / `102 ms`**; hiện nhãn `LỊCH SỬ · Ghost-Free`, **`0` Ghost State**.
- **Bộ lọc tuyến tính WASM:** `CoA 3 (9 tấm)` **`2,0 ms`**, `CoA 2 (106 tấm)` **`0,0 ms`**, `Tất cả CoA 1–3` **`0,0 ms`**.
- **Ghi nhận ảnh crop:** Các campaign cũ đã seed sẵn trả `HTTP 404` do tệp ảnh không còn trên đĩa, trong khi lô lỗi mới sinh ở Bước 3 trả `4/4 HTTP 200`.

### 4.2. Ghi nhận Edge Case để chuyển sang Gia cố Đầu việc 6.0 (Tuần 6)
Trong quá trình kiểm thử xóa chiến dịch ở cuối Tuần 5, nhóm phát hiện một điểm biên quan trọng tại tầng PostgreSQL:
- **Hiện tượng:** Nếu thực hiện lệnh `DELETE FROM flight_campaigns WHERE id = ...` trực tiếp khi chiến dịch vẫn còn bản ghi trong `module_inspection_logs`, ràng buộc khóa ngoại `ON DELETE CASCADE` xóa dòng cha trong `flight_campaigns` **trước** khi Trigger `AFTER DELETE` trên `module_inspection_logs` chạy. Do đó, câu lệnh `SELECT plant_id, flight_date FROM flight_campaigns WHERE id = p_campaign_id` trong `fn_recompute_single_module_health` trả về `NULL` và không tự trả `solar_modules` về `CoA 1`.
- **Hướng khắc phục tạm thời tại Tuần 5:** Luôn xóa `module_inspection_logs` trước khi xóa `flight_campaigns` (còn nút `Dọn đợt bay test trống` trên UI chỉ xóa đợt không có log nên an toàn).
- **Giải pháp triệt để tại Tuần 6 (`Đầu việc 6.0`):** Đã được vá dứt điểm trong [02_triggers.sql](../../../infra/postgres/init/02_triggers.sql) bằng cơ chế fallback lấy `plant_id` từ `solar_modules`, lọc bỏ đợt `'PENDING'`/`'FAILED'` rỗng, và bổ sung trigger `trg_reconcile_plant_after_campaign_delete` (`AFTER DELETE ON flight_campaigns`) — xem chi tiết tại [tuan_6_tong_ket_module3.md](tuan_6_tong_ket_module3.md).
