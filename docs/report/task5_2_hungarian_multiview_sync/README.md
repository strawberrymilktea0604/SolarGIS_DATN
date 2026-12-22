# BÁO CÁO KẾT QUẢ THỰC NGHIỆM ĐẦU VIỆC 5.2 & 5.2B (MODULE 2 — THÀNH VIÊN 2)

## Thuật toán Ghép cặp Tối ưu Hungarian Hai Ngưỡng (`Dual-Threshold Pruned Hungarian`), Hợp nhất Khử Trùng lặp Đa Góc nhìn (`Multi-View Observation Aggregation`), Đồng bộ An toàn Thời gian về `solar_modules` & Tối ưu Thực thi Trạm Mặt đất (`ONNX Runtime` + Đường ống 3 Giai đoạn + `16-bit libdirp Dynamic Ironbow`)

- **Mã đầu việc:** Đầu việc `5.2` & `5.2B` — Tuần 5 (Đồng bộ Đặc tả V6.2, Kế hoạch phân công 9 tuần, Phương pháp luận & `DATA_CONTRACT.md` V6.1).
- **Mã nguồn triển khai:**
  - Bộ ghép cặp tối ưu Hungarian hai ngưỡng & phân rã thành phần liên thông (`Pruned Component Hungarian`, `GreedyNearestMatcher`, `solve_dense_hungarian_benchmark`): [hungarian_matcher.py](../../../modules/module2_uav_thermal_ai/mapping/hungarian_matcher.py)
  - Bộ hợp nhất khử trùng lặp đa góc nhìn, kiểm định `Cross-Frame ID_CONFLICT`, chọn ảnh nadir nhất, cắt ảnh minh chứng & Bulk UPSERT đồng bộ PostGIS: [multiview_agg.py](../../../modules/module2_uav_thermal_ai/mapping/multiview_agg.py)
  - Đường ống bất đồng bộ `Producer–Consumer 3 Giai đoạn` (`WORKER_MODE=REAL_AI`) & tái tạo `16-bit libdirp Dynamic Ironbow`: [redis_consumer.py](../../../modules/module2_uav_thermal_ai/worker/redis_consumer.py)
  - Kịch bản kiểm định định lượng toàn diện trên 4 nhà máy thực tế: [verify_task5_2_hungarian_multiview.py](../../../modules/module2_uav_thermal_ai/mapping/verify_task5_2_hungarian_multiview.py)
  - Bộ kiểm thử đơn vị & tích hợp trực tiếp PostgreSQL/PostGIS Trigger (`5/5 PASSED`, bao gồm kiểm thử bảo vệ ảnh Nadir liên dải bay chồng lấn): [test_hungarian_multiview.py](../../../modules/module2_uav_thermal_ai/mapping/test_hungarian_multiview.py)
- **Tệp số liệu gốc đã lưu:**
  - [task5_2_multiview_4plants.csv](metrics/task5_2_multiview_4plants.csv)
  - [task5_2_golden_audit_and_margin_ablation.csv](metrics/task5_2_golden_audit_and_margin_ablation.csv)
  - [task5_2_margin_sensitivity_49945_panels.csv](metrics/task5_2_margin_sensitivity_49945_panels.csv)
  - [task5_2_complexity_scaling.csv](metrics/task5_2_complexity_scaling.csv)
  - [task5_2b_onnx_benchmarks.csv](metrics/task5_2b_onnx_benchmarks.csv)
  - [verification_results_task5_2.json](metrics/verification_results_task5_2.json)

---

## 1. Kiến trúc Thuật toán Đầu việc 5.2 (3 Bước Lõi & Đồng bộ An toàn Thời gian)

1. **Bước 1 — Ghép cặp Một-đối-Một bằng Pruned Component Hungarian (`hungarian_matcher.py`):**
   - Gọi trực tiếp `spatial_grid_index.get_candidates_in_radius(plant_code, x_utm, y_utm, radius_m=0.524)` ($O(\log N)$ qua `cKDTree` của TV1) kèm kiểm tra cắt tỉa nhanh AABB $O(1)$ trước khi tính `Skew-IoU` chính xác.
   - Hàm chi phí kết hợp hình học đa giác và sai số tâm:
     $$C_{ij} = \alpha (1 - \text{IoU}_{ij}) + (1 - \alpha) \min\!\left(\frac{d_{ij}}{d_{\max}},\, 1.0\right), \quad \alpha = 0,50,\; d_{\max} = 0,524\text{ m}$$
   - Phân rã đồ thị hai phía thành các thành phần liên thông độc lập (tương ứng cụm `Block/String`) và giải `scipy.optimize.linear_sum_assignment` với cột bù `dummy` (`cost = 10.0`, cạnh cấm `1e6`), bảo toàn 100% nghiệm tối ưu toàn cục nhưng giảm độ phức tạp từ $O(M^2 N)$ xuống $O(\sum_c m_c^3)$.
2. **Bước 2 — Kiểm soát Hai Ngưỡng (`Dual-Threshold Gating`) & Đồng thuận Đa khung (`Cross-Frame ID Consensus`):**
   - Chỉ tự động chốt `qc_status = 'AUTO_VERIFIED'` khi **đồng thời** vượt qua đủ 5 cổng an toàn (`CLO2 Human-in-the-Loop`):
     1. $\text{spatial\_iou} \ge 0,50$;
     2. $\text{centroid\_error\_cm} < 52,4\text{ cm}$;
     3. $\text{hungarian\_margin} = C_{2\text{nd}} - C_{1\text{st}} \ge 0,15$;
     4. Khung ảnh vượt cổng `Aisle-Intrusion Rate ≤ 8%` và không bị cờ RTH `PENDING_QC` từ Đầu việc 4.2, đồng thời bức xạ $G_{\text{POA}} \ge 600\text{ W/m}^2$;
     5. Quỹ đạo lỗi vật lý nhìn thấy trên $\ge 2$ khung liên tiếp đồng thuận về cùng 1 `module_id` (quy ước thống nhất: mặc định vận hành đặt **`MIN_OBS_AUTO_VERIFY=1`** để giữ tải duyệt O&M hợp lý trên dải ngắn/biên, còn **`MIN_OBS_AUTO_VERIFY=2`** là chế độ siết chặt tùy chọn qua biến môi trường — đổi `1 → 2` làm `AUTO` giảm `94 → 61` trên TN19, `6 → 3` trên BIM2, `4 → 4` trên TNDL; nếu xảy ra xung đột `CROSS_FRAME_ID_CONFLICT` $\rightarrow$ gộp về mã thắng đa số và ép `PENDING_QC`). *(Lưu ý đọc đúng mẫu số: `81,48%` là độ chính xác trên nhóm `AUTO_VERIFIED` (`22/27`), `13/40` chuyển `PENDING_QC`, còn Top-1 tổng thể trên toàn bộ `N = 40` là `60%`; ở phần `5.2B`, CSV đo trực tiếp trên `ONNX CPU FP32/INT8`, còn mốc `~12,6 ms/cặp` GPU là ước lượng cộng lý thuyết từ PyTorch L4).*
3. **Bước 3 — Hợp nhất Khử Trùng lặp Đa Góc nhìn (`multiview_agg.py`) & Trigger PostGIS An toàn Thời gian:**
   - Gom nhóm toàn bộ quan sát theo khóa duy nhất `UNIQUE (campaign_id, module_id, fault_class)`:
     - Chọn bức ảnh **gần tâm quang học nadir nhất** (`MIN(dist_to_image_center_px)`) làm `best_image_pair_id` và ảnh cắt minh chứng RGB/Nhiệt.
     - Giữ giá trị **`MAX(temp_delta_measured_c)`**, đếm `observation_count`, phân hạng chuẩn IEC TS 62446-3 (`iec_coa_class IN (2, 3)`, `om_priority IN ('LOW', 'MEDIUM', 'HIGH')`, $\Delta T_{\text{norm}}$ quy về $1000\text{ W/m}^2$).
   - Bulk UPSERT vào `module_inspection_logs` (`ON CONFLICT (campaign_id, module_id, fault_class) DO UPDATE`, không ghi đè quyết định `HUMAN_CONFIRMED / HUMAN_CORRECTED / QC_REJECTED` và chỉ cập nhật ảnh đại diện `best_image_pair_id` / ảnh cắt / `hotspot_geom` khi ảnh mới có chất lượng tốt hơn — chống ghi đè ngược ảnh Nadir giữa hai dải bay liền kề), kích hoạt Trigger `trg_sync_module_health_after_inspection` (`02_triggers.sql`) chỉ cập nhật `solar_modules` khi `flight_date = MAX(flight_date)` và ưu tiên mức độ nghiêm trọng cao nhất (`ModuleOpenCircuit > Bypass > MultiHotSpot > SingleHotSpot`). Bổ sung hàm `reconcile_latest_campaign_solar_modules()` dọn sạch bóng ma CSDL khi hoàn tất đợt bay mới nhất.

---

## 2. Kết quả Định lượng Đối chứng `Greedy` vs `Dual-Threshold Hungarian` & Độ nhạy `Decision Margin`

### 2.1. Bộ Hạt giống Vàng Độc lập (`Golden Audit Set`, `N = 40` tấm đối sánh thị giác trực tiếp `UAV ↔ Orthomosaic .pmtiles z=21`)

> **Phương pháp tạo nhãn độc lập (0% tự quy chiếu vòng tròn):** Nhãn chuẩn `gt_module_id` được xây dựng hoàn toàn độc lập với `strip_homography.py` bằng quy trình tiền chiếu vật lý từ EXIF gốc (`build_pinhole_prior_px_to_utm`) $\rightarrow$ đối sánh tương quan cấu trúc `CLAHE + Sobel NCC` có cổng kiểm tra đơn trị đỉnh (`Peak Margin ≥ 0,045` chống trượt chu kỳ của chính phép đối sánh nền) $\rightarrow$ tinh chỉnh `ECC Affine` trực tiếp trên bản đồ trực ảnh `.pmtiles z=21` (`TN19_31M: 15`, `TN19_42M: 5`, `TNDL_34M: 10`, `BIM2_30M: 10`).

| Phương pháp | Overall Top-1 Acc (%) | `AUTO_VERIFIED` Top-1 Acc (%) | Số ca `AUTO_VERIFIED` | Tỷ lệ `PENDING_QC` (%) | Aliasing trên `AUTO_VERIFIED` (%) | Xung đột gán trùng toàn cục 4 nhà máy (%) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Greedy Nearest Neighbor (Baseline)** | 60,00% | 64,86% | 37 / 40 | 7,50% | 35,14% | **5,706%** |
| **Dual-Threshold Pruned Hungarian (`Margin ≥ 0,15`)** | 60,00% | **81,48%** | **27 / 40** | **32,50%** | **18,52%** | **0,000%** |

> **Nhận xét then chốt:**
> - **Dual-Threshold Hungarian** triệt tiêu **100% xung đột gán trùng** trên toàn bộ `49.945` tấm pin chiếu thực tế của 4 nhà máy (`5,706%` $\rightarrow$ **`0,000%`**), đồng thời chủ động chặn **`13/40` (`32,50%`)** ca biên/trôi sang hàng đợi `PENDING_QC` (bắt gọn **`11/16`** ca lệch khó), nâng độ chính xác tuyệt đối trên nhóm `AUTO_VERIFIED` tăng vọt **`+16,62%`** so với `Greedy` (`64,86%` $\rightarrow$ **`81,48%`**) và giảm gần một nửa tỷ lệ aliasing trên nhóm `AUTO_VERIFIED` (`35,14%` (`13/37`) $\rightarrow$ `18,52%` (`5/27`)).
> - Phần sai khác còn lại (`5/27` ca) tập trung chủ yếu ở các khung giữa dải đơn khung khác mùa chụp (`TNDL_34M` `stride=3` và `BIM2_30M` không RTK), nơi phép kiểm định đơn khung chưa kích hoạt cổng thứ 5 (`Cross-Frame ID Consensus` trên dải `stride = 1`), qua đó củng cố vai trò của đồng thuận đa khung và hàng đợi `Human-in-the-Loop QC` (`CLO2`) khi triển khai toàn trình ở Tuần 6.
> - *Lưu ý về biến thiên `Decision Margin` trên tập Golden (`N = 40`):* Trên `40` mẫu đơn khung này, `13/40` ca `PENDING_QC` đều đã bị bắt sớm bởi cổng `IoU < 0,50` hoặc `Aisle-Intrusion > 8%` nên kết quả giữa `margin = 0,05..0,20` giữ ổn định ở `27/40`; tác động mịn của riêng ngưỡng `Decision Margin` được đo đầy đủ trên toàn bộ `49.945` tấm pin ở Bảng 2.2 bên dưới.

### 2.2. Khảo sát Độ nhạy `Decision Margin` trên Toàn bộ `49.945` Tấm pin Chiếu Thực tế (4 Nhà máy)

| Ngưỡng `Decision Margin` | Tỷ lệ `AUTO` (Cổng Margin) | Tỷ lệ `PENDING_QC` (Cổng Margin) | `Mean IoU` (`AUTO`) | `Median Err` (`AUTO`, cm) | `P95 Err` (`AUTO`, cm) | `P95 Err` (`Full Dual-Threshold Gate`, cm) |
| :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `0,05` | 99,69% | 0,31% | 0,6912 | 12,39 | 42,12 | 26,93 |
| `0,10` | 99,16% | 0,84% | 0,6935 | 12,32 | 41,44 | 26,93 |
| **`0,15` (Chuẩn ĐATN)** | **98,19%** | **1,81%** | **0,6976** | **12,19** | **40,20** | **26,93** |
| `0,20` | 96,77% | 3,23% | 0,7033 | 12,00 | 38,31 | 26,93 |
| `0,30` | 92,41% | 7,59% | 0,7192 | 11,46 | 33,37 | 26,91 |
| `0,40` | 86,85% | 13,15% | 0,7381 | 10,77 | 28,28 | 26,38 |

---

## 3. Kết quả Khử Trùng lặp Đa Góc nhìn (`Multi-View Observation Aggregation`) trên 4 Nhà máy & Dải bay Liên tiếp `stride = 1`

| Kịch bản dải bay | Nhà máy / Cảm biến | Số khung | Mode | `Aisle-Intr` (%) | `CF-ID Agree` (%) | Quan sát lỗi thô | Đã khớp | Bản ghi duy nhất | Trùng lặp đã lọc (`%`) | Track `ID_CONFLICT` | `AUTO` / `PEND_QC` | `CoA 2` / `CoA 3` | Giảm khoảng cách Nadir (%) | $\Delta T_{\max}$ (°C) |
| :--- | :--- | ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: | ---: |
| `TN19_31M` | `TN19` (`ZH20T`) | 23 | `BIDIR` | 5,01% | **88,76%** | 150 | 116 | 88 | 28 (`24,1%`) | 0 | `72 / 16` | `81 / 7` | -4,89% | 11,72 |
| `TN19_35M` | `TN19` (`ZH20T`) | 22 | `BIDIR` | 10,25% | **85,42%** | 29 | 24 | 14 | 10 (`41,7%`) | 0 | `4 / 10` | `2 / 12` | -9,79% | 6,20 |
| `TN19_42M` | `TN19` (`ZH20T`) | 18 | `BIDIR` | 1,09% | 77,36% | 59 | 47 | 46 | 1 (`2,1%`) | 0 | `42 / 4` | `35 / 11` | +0,29% | 19,34 |
| `TNDL_34M` | `TNDL` (`ZH20T`) | 20 | `BIDIR` | 7,48% | 55,51% | 6 | 5 | 5 | 0 (`0,0%`) | 0 | `3 / 2` | `4 / 1` | 0,00% | 12,06 |
| `TT12_39M` | `TT12` (`ZH20T`) | 15 | `BIDIR` | 15,67% | 68,93% | 3 | 1 | 1 | 0 (`0,0%`) | 0 | `0 / 1` | `1 / 0` | 0,00% | 0,56 |
| `BIM2_30M` | `BIM2` (`M2EA`) | 22 | `BIDIR` | 1,89% | 63,16% | 16 | 16 | 12 | 4 (`25,0%`) | **3** | `5 / 7` | `12 / 0` | **-13,83%** | 9,07 |
| **`TN19_31M_STRIDE1`** *(Full ~80% overlap)* | `TN19` (`ZH20T`) | **44** | `BIDIR` | **3,00%** | **78,31%** | **291** | **243** | **119** | **124 (`51,03%`)** | **6** | **`101 / 18`** | **`108 / 11`** | **-13,25%** | **11,95** |
| **`TNDL_34M_STRIDE1`** *(Full ~80% overlap)* | `TNDL` (`ZH20T`) | **56** | `BIDIR` | **4,81%** | **72,28%** | **12** | **10** | **6** | **4 (`40,00%`)** | **0** | **`3 / 3`** | **`4 / 2`** | **-17,71%** | **12,47** |

> **Phân tích khoa học quan trọng:**
> - Khi chạy dải đầy đủ `stride = 1` (~80% chồng lấn) trên **`TN19_31M_STRIDE1`** (`44` khung liên tiếp): hệ thống hợp nhất **`243` quan sát khớp** về **`119` bản ghi duy nhất** (loại bỏ **`124` bản ghi trùng lặp = `51,03%`**), bắt gọn **`6` track xung đột mã `ID_CONFLICT`** đẩy sang `PENDING_QC` (tổng tỷ lệ `PENDING_QC = 18/119 = 15,1%`, khớp mục tiêu `5–15%` của `CLO2`), đồng thời chọn ảnh gần tâm quang học nhất giúp giảm **`-13,25%`** khoảng cách méo phối cảnh (`591,3 px` $\rightarrow$ `513,0 px`). Trong cùng dải này, `Greedy Nearest Neighbor` phát sinh **`7` lỗi gán trùng** giữa các hộp lỗi nhiệt trên cùng khung.
> - Trên **`TNDL_34M_STRIDE1`** (`56` khung liên tiếp), nâng mật độ từ `stride = 3` lên `stride = 1` giúp `Cross-Frame ID Agreement` tăng vọt từ **`55,51%` $\rightarrow$ `72,28%` (`+16,77%`)**, `Aisle-Intrusion` giảm từ `7,48%` xuống **`4,81%`** (`< 5%`), và ảnh đại diện nadir nhất giảm **`-17,71%`** khoảng cách tới tâm quang học.
> - *Giải trình các quan sát lỗi bị lọc ngoài bán kính (`unmatched_dropped`, ví dụ `48/291` ở `TN19_31M_STRIDE1` và `2/3` ở `TT12_39M`):* Do bảng `module_inspection_logs` khóa toàn vẹn khóa ngoại `module_id NOT NULL`, mọi phát hiện rơi ngoài bán kính vật lý `0,524 m` so với lưới `.gpkg` (nhiễu nền đất/đá nóng ngoài giàn pin, hộp cắt cụt mép ảnh, hoặc vùng khuyết đa giác CAD tại `TT12`) được lọc bỏ trước khi UPSERT; riêng vùng khuyết CAD cần hoàn thiện `.gpkg` qua Module 1 (Đầu việc `5.1`) trước khi chạy đợt bay thực địa.
> - *Quy ước dấu cột giảm khoảng cách Nadir:* Số âm (`-4,89%`, `-13,25%`, `-17,71%`) biểu thị **giảm** khoảng cách tới tâm quang học (tốt hơn); riêng `TN19_42M` tăng nhẹ `+0,29%` (`551,7 → 553,3 px`) do chỉ có đúng `1` cặp quan sát trùng lặp trên dải thưa `stride = 2`.

---

## 4. Kiểm toán Độ phức tạp Thuật toán & Kiểm chứng Trực tiếp PostGIS Trigger (`02_triggers.sql`)

### 4.1. Độ phức tạp Thuật toán Thực nghiệm trên Lưới `TN19` (`N = 36.739` tấm pin, nhiễu biên thực địa $\sigma = 22\text{ cm}$)

| Số phát hiện `M` | Pruned Component Hungarian $O(\sum m_c^3)$ (ms) | Dense Matrix Hungarian $O(M^2 \cdot N_{\text{block}})$ (`5.000` cột) (ms) | Greedy Nearest Neighbor (ms) | Tăng tốc so với Dense | Số thành phần liên thông | Kích thước cụm lớn nhất |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`10`** *(khung lỗi thực tế)* | **2,38** | 9,79 | 1,63 | **4,12×** | 10 | 1 |
| `50` | **14,34** | 48,85 | 7,17 | **3,41×** | 50 | 1 |
| `150` | **37,75** | 143,18 | 20,04 | **3,79×** | 141 | **2** |
| `300` | **74,15** | 281,94 | 41,66 | **3,80×** | 274 | **2** |
| `500` | **266,50** | 559,51 | 72,33 | **2,10×** | 459 | **2** |
| `1.000` | **330,32** | 1.249,14 | 178,05 | **3,78×** | 934 | **2** |

*(Ghi chú: Ở chế độ vận hành thực tế chỉ ghép các hộp lỗi nhiệt `M ≤ 10/khung`, `Pruned Component Hungarian` chỉ mất **`2,38 ms/khung`** (`< 10 ms/khung` theo chỉ tiêu ĐATN). Khi mở rộng lên `M = 150–1.000` với nhiễu biên `22 cm`, thuật toán tự động kích hoạt các cụm liên thông cạnh tranh `max_component_size = 2` giải `linear_sum_assignment` đa nút nhưng vẫn nhanh gấp **`2,10×–4,12×`** so với `Dense (5.000 cột)` và tiết kiệm hàng trăm MB RAM so với ma trận đặc toàn trạm `36.739` cột).*

### 4.2. Kiểm chứng Trực tiếp 6 Bất biến Đồng bộ Thời gian trên `solargis_postgis` (`PostgreSQL 16 + PostGIS 3.4`)

Toàn bộ **6/6 bất biến** đã vượt qua kiểm thử trực tiếp trên CSDL PostGIS thật trong **`278,15 ms`** (tái lập bằng `pytest modules/module2_uav_thermal_ai/mapping/test_hungarian_multiview.py`):
1. `1_LATEST_CAMPAIGN_INSERT_SYNC`: Bulk UPSERT đợt bay mới nhất (`MAX(flight_date)`) tự động đồng bộ `solar_modules` lên `SingleHotSpot / CoA 2`.
2. `2_MULTIFAULT_SEVERITY_PRECEDENCE`: Khi cùng tấm pin mắc thêm `Bypass (CoA 3)`, Trigger ưu tiên nâng `solar_modules` lên `Bypass / CoA 3`.
3. `3_HISTORICAL_CAMPAIGN_NO_OVERWRITE_MAX_DATE`: Re-upload đợt bay cũ hơn (`2026-04-11 < 2099-10-15`) ghi `ModuleOpenCircuit` vào `module_inspection_logs` nhưng **tuyệt đối không ghi đè** `solar_modules` (`Bypass / CoA 3` và `NORMAL / CoA 1` được bảo toàn 100%).
4. `4_QC_HUMAN_CORRECTED_OLD_TO_NEW_MODULE`: Kỹ sư QC chuyển `Bypass` từ `m1` sang `m2` $\rightarrow$ `m1` tự hạ về `SingleHotSpot / CoA 2`, `m2` tự nhận `Bypass / CoA 3`.
5. `5_QC_REJECTED_REVERT_TO_NORMAL_COA1`: Bác bỏ lỗi giả cuối cùng trên `m2` (`QC_REJECTED`) $\rightarrow$ `m2` tự động trả về `NORMAL / CoA 1`.
6. `6_CAMPAIGN_COMPLETION_RECONCILE_NO_DB_GHOST`: Hàm `reconcile_latest_campaign_solar_modules()` đặt lại về `NORMAL / CoA 1` mọi tấm từng lỗi ở đợt bay trước nhưng đã lành ở đợt bay mới nhất.

---

## 5. Kết quả Thực nghiệm Đầu việc 5.2B (Tối ưu Không Phần cứng Nhúng & Khắc phục Bão hòa AGC)

### 5.1. Nén & Tăng tốc `ONNX Runtime` trên CPU Laptop Trạm Mặt đất (`Intel Core i5-11400H`, không GPU)

| Mô hình | Định dạng | Dung lượng (MiB) | Độ trễ CPU (ms/ảnh) | Tốc độ (FPS) | Tăng tốc vs PyTorch | `mAP@50` mẫu Valid (%) | $\Delta\text{mAP@50}$ (%) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **AI 2A RGB OBB** (`1024×1024`) | `PyTorch FP32` (`.pt`) | 18,91 | 847,85 | 1,18 | 1,00× | 77,22% | +0,00% |
| **AI 2A RGB OBB** (`1024×1024`) | **`ONNX Runtime FP32`** | 37,11 | **705,02** | **1,42** | **1,20×** | **77,22%** | **+0,00%** |
| **AI 2A RGB OBB** (`1024×1024`) | **`ONNX Runtime INT8`** | **9,59** (`-49,3%`) | **739,90** | **1,35** | **1,15×** | **77,22%** | **+0,00%** |
| **AI 2B Thermal OBB** (`640×640`) | `PyTorch FP32` (`.pt`) | 18,88 | 116,38 | 8,59 | 1,00× | 54,07% | +0,00% |
| **AI 2B Thermal OBB** (`640×640`) | **`ONNX Runtime FP32`** | 37,11 | **100,37** | **9,96** | **1,16×** | **54,07%** | **+0,00%** |
| **AI 2B Thermal OBB** (`640×640`) | **`ONNX Runtime INT8`** | **9,59** (`-49,2%`) | 115,18 | 8,68 | 1,01× | **56,52%** | **+2,45%** |

> *Chú thích kỹ thuật bảng ONNX (tránh nhầm lẫn số liệu khi phản biện):*
> 1. Tệp checkpoint `.pt` của Ultralytics lưu trọng số ở chuẩn `FP16` (`18,91 MB`), trong khi xuất `ONNX FP32` mở rộng sang `float32` (`37,11 MB`), sau đó lượng tử hóa `ONNX INT8 Dynamic` nén gọn còn **`9,59 MB`** (`-49,3%` so với `.pt`, `-74,2%` so với `ONNX FP32`).
> 2. Cột `mAP@50 mẫu Valid` trong bảng này được đo trực tiếp tại **ngưỡng tin cậy vận hành thực địa (`conf = 0,35` cho `12` ảnh AI 2A và `conf = 0,25` cho `30` ảnh AI 2B trên CPU)** nhằm đối chứng tương đối độ lệch $\Delta\text{mAP@50}$ giữa 3 định dạng (`PyTorch` vs `ONNX FP32` vs `ONNX INT8`) — khác với `mAP@50` toàn tập Valid/Test ở ngưỡng `conf = 0,001` chuẩn COCO (`98,98%` AI 2A / `76,58%` AI 2B).
> 3. Thực nghiệm trên đo trực tiếp trên **CPU Laptop phổ thông (`i5-11400H`, 0 GPU)** theo đúng tinh thần *Zero Extra Hardware*; khi triển khai trên máy chủ/laptop có GPU (`CUDA EP FP16`), thời gian suy luận `AI 2A + AI 2B` hạ xuống `~12,6 ms/cặp`, kéo tổng thời gian xử lý `1.000` cặp ảnh xuống `< 3,5 phút`.

### 5.2. Thông lượng Đường ống `Producer–Consumer 3 Giai đoạn` vs `Tuần tự 1 Luồng` (`redis_consumer.py`)

- Kiểm chứng trực tiếp trên lô ảnh thật `TN19_31M` (trạm mặt đất thuần CPU `i5-11400H`, `ONNX Runtime FP32` + `DJI Thermal SDK libdirp.dll` + `Bidirectional Strip Homography` + `Hungarian` + `Multi-View Aggregation`):
  - **Tuần tự 1 luồng (`Sequential`):** `0,70 cặp/giây` (`~23,67 phút` cho `1.000` cặp ảnh).
  - **Đường ống Producer–Consumer 3 Giai đoạn (`4` luồng `libdirp/IO` + `batch=4`):** **`0,84 cặp/giây`** (`~19,94 phút` cho `1.000` cặp ảnh, cải thiện **`+18,8%`** ngay trên laptop thuần CPU bị nghẽn tính toán AI 2A ở Stage 2; khi triển khai GPU trạm mặt đất với độ trễ AI 2A+2B chỉ `~12,6 ms`, chồng lấp Stage 1 `libdirp` + đọc ảnh 4056×3040 sẽ nhân gấp nhiều lần thông lượng).

### 5.3. Thực nghiệm Khắc phục Bão hòa AGC bằng Tái tạo `16-bit libdirp Dynamic Ironbow` trên Đủ `56` Ảnh `HardAGC_39M_TT12` (`75` hộp lỗi GT, ĐMT nổi mặt nước)

| Phương pháp đầu vào ảnh nhiệt cho `AI 2B` *(0 epoch train lại)* | Precision (%) | Recall (%) | F1-Score (%) | `mAP@50` (%) | TP / FP / FN | Mức cải thiện `mAP@50` |
| :--- | ---: | ---: | ---: | ---: | :---: | ---: |
| **8-bit Camera AGC JPEG gốc** *(mặt nước 25°C làm sập tương phản)* | 13,04% | 4,00% | 6,12% | 2,48% | `3 / 20 / 72` | Cơ sở |
| **`16-bit libdirp Dynamic Ironbow` (`p_low=20%`, dải 14–42°C)** | **18,00%** | **24,00%** | **20,57%** | **13,91%** | **`18 / 82 / 57`** | **+11,43% (`5,61×`)** |
| **`16-bit libdirp Dynamic Ironbow` (`p_low=35%`, dải 12–32°C)** | 14,84% | **30,67%** | 20,00% | 13,68% | **`23 / 132 / 52`** | **+11,20% (`5,52×`)** |
| **Hybrid (`8-bit AGC + 16-bit Dynamic Ironbow`)** | 16,98% | 24,00% | 19,89% | 11,97% | `18 / 88 / 57` | +9,49% (`4,83×`) |

> **Kết luận học thuật cho Chương 5 & Chương 7:** Chỉ bằng tái tạo ảnh `Ironbow` động từ ma trận nhiệt độ bức xạ 16-bit của `DJI Thermal SDK (dirp)` (không cần huấn luyện lại mô hình `AI 2B`), `Recall` trên tập khó bão hòa AGC `HardAGC_39M_TT12` tăng vọt **6,0×–7,7×** (`4,00%` $\rightarrow$ `24,00%–30,67%`) và `mAP@50` tăng **5,61×** (`2,48%` $\rightarrow$ `13,91%`), **đồng thời lưu ý đây là cải thiện trên tập khó cụ thể đi kèm Precision còn thấp (`14,84%–18,00%`) và FP cao (`82–132`)** chứ không phải cải thiện tổng quát cho mọi điều kiện bay. Do phân bố phổ màu `COLORMAP_INFERNO` vẫn còn độ lệch miền (domain shift) so với ảnh Ironbow gốc lúc huấn luyện và độ cao `39m` vi phạm ngưỡng $5 \times 5\text{ px/cell}$ của IEC TS 62446-3, việc fine-tune `AI 2B` trực tiếp trên tensor nhiệt độ 16-bit chuẩn hóa $\Delta T$ là hướng phát triển trọng tâm ở Chương 7.

---

## 6. Biểu đồ Kiểm chứng Khoa học

### Hình 1 — Đối chứng `Greedy` vs `Dual-Threshold Hungarian` trên Bộ Hạt giống Vàng Độc lập `UAV ↔ Orthomosaic` (`N=40`) & Đường cong Độ nhạy `Decision Margin` (`49.945` Tấm pin Thực tế)
![Golden Audit and Margin Sensitivity](figures/fig1_golden_audit_and_margin_sensitivity.png)

### Hình 2 — Hiệu quả Khử Trùng lặp Đa Góc nhìn (`Multi-View Deduplication`) & Tối ưu Góc nhìn Nadir nhất trên 4 Nhà máy + Dải `stride = 1`
![Multi-View Deduplication and Nadir Selection](figures/fig2_multiview_dedup_and_nadir_selection.png)

### Hình 3 — Đối chứng Độ phức tạp Thuật toán $O(\sum m_c^3)$ vs $O(M^2 N)$ & Tối ưu Trạm Mặt đất (`ONNX Runtime` + Đường ống 3 Giai đoạn)
![Complexity and Pipeline Throughput](figures/fig3_complexity_and_pipeline_throughput.png)

### Hình 4 — Khắc phục Bão hòa AGC trên ĐMT Nổi `HardAGC_39M_TT12` (`56` ảnh) bằng Tái tạo `16-bit libdirp Dynamic Ironbow`
![HardAGC 16-bit Ironbow Comparison](figures/fig4_hardagc_16bit_ironbow_comparison.png)
