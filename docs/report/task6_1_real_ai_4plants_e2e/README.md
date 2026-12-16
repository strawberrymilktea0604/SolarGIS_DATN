# BÁO CÁO THỰC NGHIỆM TOÀN TRÌNH `REAL_AI` TRÊN CẢ 4 TRANG TRẠI (ĐẦU VIỆC 6.1 — MỐC GIỮA KỲ M2)

- **Mã đầu việc:** Đầu việc `6.1` — Tuần 6 (chạy trên nền mã nguồn đã gia cố sạch lỗi ở `Đầu việc 6.0`).
- **Chế độ thực thi:** `WORKER_MODE=REAL_AI`, `USE_ONNX_RUNTIME=1` (suy luận YOLO11s-OBB thuần ONNX Runtime không phụ thuộc PyTorch), đường ống bất đồng bộ `Producer–Consumer 3 Giai đoạn`, đồng thuận đa khung **`stride = 1` (~80% chồng lấn)**, `Path Jail`, `psycopg_pool`, đọc ảnh thô 1 lần cắt Nadir crops.
- **Kiến trúc tích hợp kiểm chứng:** `Rust Axum Backend (8080)` $\leftrightarrow$ `PostGIS 16-3.4 (7 bảng + Trigger 02_triggers.sql)` $\leftrightarrow$ `Redis 7 Queue/PubSub` $\leftrightarrow$ `Python AI Worker (REAL_AI)` $\leftrightarrow$ `SSE (/api/events/stream)`.

---

## 1. Bảng Tổng hợp Kết quả Thực nghiệm Toàn trình `REAL_AI` trên 4 Nhà máy (`stride = 1`)

| Nhà máy | Cảm biến / Độ cao | Số cặp ảnh (`stride=1`) | Tổng thời gian (s) | Thông lượng (cặp/s) | Mode neo | `Aisle-Intr` (%) | `CF-ID Agree` (%) | Quan sát thô / Khớp | Bản ghi duy nhất | Khử trùng (`%`) | `AUTO` / `PEND_QC` | `CoA 2` / `CoA 3` | Ảnh cắt Nadir | Độ trễ SSE (ms) |
| :--- | :--- | ---: | ---: | ---: | :---: | ---: | ---: | :---: | ---: | ---: | :---: | :---: | ---: | ---: |
| **TN19** (Thuận Nam 19) | `DJI_ZH20T` (31m) | 44 | 69.38 | **0.63** | `BIDIRECTIONAL` | 2.04% | **92.90%** | 278 / 234 | **118** | 116 (49.6%) | `94 / 24` | `109 / 9` | 236 | **3.15** |
| **BIM2** (BIM 2) | `DJI_M2EA` (30m) | 42 | 63.42 | **0.66** | `BIDIRECTIONAL` | 0.94% | **81.03%** | 30 / 29 | **12** | 17 (58.6%) | `6 / 6` | `12 / 0` | 24 | **3.40** |
| **TNDL** (Thuận Nam Đức Long) | `DJI_ZH20T` (34m) | 56 | 64.55 | **0.87** | `BIDIRECTIONAL` | 4.23% | **75.83%** | 10 / 10 | **5** | 5 (50.0%) | `4 / 1` | `4 / 1` | 10 | **1.43** |
| **TT12** (Thiên Tân 1.2) | `DJI_ZH20T` (39m) | 29 | 35.95 | **0.81** | `BIDIRECTIONAL` | 11.63% | **73.30%** | 1 / 0 | **0** | 0 (0.0%) | `0 / 0` | `0 / 0` | 0 | **1.58** |
| **TỔNG CỘNG 4 NHÀ MÁY** | `ZH20T + M2EA` | **171** | **233.30** | **0.73** | `4/4 BIDIR` | — | — | 319 / 273 | **135** | **138** | `104 / 31` | `125 / 10` | **270** | Median **2.37** (Max 3.40) |

---

## 2. Kiểm chứng Toàn vẹn CSDL PostGIS, SLA SSE (`< 100 ms`) & Chống Ghost State

- **Tổng số tấm pin trong PostGIS (`solar_modules`):** **`145,979`** tấm pin (`TN19: 36,739`, `BIM2: 21,418`, `TNDL: 50,825`, `TT12: 36,997`) — khớp 100% chuẩn V3 `145.979` tấm pin.
- **SLA Đẩy Sự kiện Thời gian thực (`Redis Pub/Sub -> Rust Axum SSE -> Client`):** Trung vị **`2.37 ms`**, cực đại **`3.40 ms`** — đạt chuẩn **`< 100 ms`** trên cả 4/4 nhà máy. *(Ghi chú tách pha: pha ghi lô `Bulk UPSERT + Trigger + Reconcile` trên `36k–50k` bản ghi PostGIS tốn `74.83 – 256.04 ms` tùy nhà máy trước khi phát sự kiện Pub/Sub; dữ liệu gốc nằm trong cột `db_upsert_trigger_ms` của CSV).*
- **Đồng bộ Trigger PostGIS (`solar_modules.current_coa_class IN (2, 3)`) & Tỷ lệ `PENDING_QC`:** Đã đồng bộ chính xác **`131`** tấm pin duy nhất có lỗi về bảng `solar_modules` (từ `135` bản ghi `(campaign_id, module_id, fault_class)` do có `4` tấm pin mang đồng thời `2` lớp lỗi: `3` tấm ở `TN19` và `1` tấm ở `BIM2`), khớp 100% với `GET /api/campaigns/{id}/fault_states`. Trong `135` bản ghi lỗi duy nhất này, có **`104/135` (`77,04%`)** đạt `AUTO_VERIFIED` và **`31/135` (`22,96%`)** được đẩy vào hàng đợi **`PENDING_QC`** *(mẫu số là tổng số bản ghi lỗi phát hiện được, không phải toàn bộ `145.979` tấm pin)*.
- **Lưu ý thực nghiệm `stride = 1` & kết quả âm trên `TT12_39M`:** Phiên chạy E2E 4 nhà máy sử dụng `min_observations_for_auto_verify = 1` cho các dải ngắn/đầu cuối biên; `Cross-Frame ID Agreement` đạt `73.30% – 92.90%` (`TN19: 92.90%`). Trên `TT12_39M` (`4,50 px/cell < 5×5` theo IEC Annex A.1), dù luồng `use_dynamic_ironbow = True` đã được kích hoạt, ở ngưỡng vận hành `ai2b_conf = 0.35` chỉ có `1` quan sát vượt ngưỡng và quan sát này rơi ngoài phạm vi đa giác `.gpkg` (`0` match, `0` bản ghi, `0` crop). Đây là **kết quả âm có ý nghĩa vật lý** (không phải bằng chứng AI phát hiện lỗi tại `TT12_39M`), khẳng định khuyến nghị cần bay thấp hơn (`31m–35m`) và kết hợp QC thủ công.
- **Kiểm chứng Tạo/Xóa Đợt bay Nháp & Chống Ghost State (`TN19`):**
  - Số tấm lỗi trên `solar_modules` trước khi tạo đợt bay nháp `PENDING`: `115`
  - Sau khi tạo đợt bay nháp mới hơn (0 lỗi) và xóa đợt bay nháp: `115`
  - Kết luận: **`PASSED — 0% Ghost State`**.

---

## 3. Biểu đồ Minh họa Kết quả Thực nghiệm Giữa kỳ M2

![Thông lượng và Phân bố lỗi 4 nhà máy](figures/fig1_e2e_4plants_throughput_and_faults.png)

![Độ trễ SSE và Khử trùng lặp đa góc nhìn](figures/fig2_sse_sla_and_multiview_dedup.png)

---

## 4. Tệp Số liệu Gốc
- [task6_1_e2e_4plants_summary.csv](metrics/task6_1_e2e_4plants_summary.csv)
- [task6_1_sse_sla_and_checks.json](metrics/task6_1_sse_sla_and_checks.json)
