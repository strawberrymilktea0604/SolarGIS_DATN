# BÁO CÁO THỰC NGHIỆM TOÀN TRÌNH `REAL_AI` TRÊN CẢ 4 TRANG TRẠI (ĐẦU VIỆC 6.1 — MỐC GIỮA KỲ M2)

- **Mã đầu việc:** Đầu việc `6.1` — Tuần 6 (chạy trực tiếp trên nhánh `main` `V6.3`, commit `37c77ba`, thời điểm hoàn tất `2026-12-23T10:26:28.265449+00:00`; *lưu ý phạm vi:* **`171` cặp ảnh là bộ 4 dải bay đại diện `stride = 1` — 1 strip mỗi nhà máy**, không phải toàn bộ hàng nghìn ảnh thô của 4 trang trại; mốc `M2` = `30%` theo Điều 27 QĐ `483/QĐ-ĐHXDHN`, tương ứng báo cáo giữa kỳ `10%` theo Đề cương HP `7724162`).
- **Quy tắc chuẩn hóa `V6.3` áp dụng:** `SingleHotSpot` dùng số mũ $x = 1,5$ (IEC TS 62446-3 Điều 7.4); mọi phát hiện có $\Delta T_{\text{measured}} < 2,0^\circ\text{C}$ bắt buộc gắn cờ `LOW_DELTA_T` và đẩy sang `PENDING_QC`.
- **Chế độ thực thi:** `WORKER_MODE=REAL_AI`, `USE_ONNX_RUNTIME=1` (suy luận YOLO11s-OBB thuần ONNX Runtime không phụ thuộc PyTorch), đường ống bất đồng bộ `Producer–Consumer 3 Giai đoạn`, đồng thuận đa khung **`stride = 1` (~80% chồng lấn)**, `Path Jail`, dùng chung kết nối IPv4 `127.0.0.1` (`ConnectionPool` / persistent connection ngoài cửa sổ đo), đọc ảnh thô 1 lần cắt Nadir crops.
- **Kiến trúc tích hợp kiểm chứng:** `Rust Axum Backend (8080)` $\leftrightarrow$ `PostGIS 16-3.4 (7 bảng + Trigger 02_triggers.sql)` $\leftrightarrow$ `Redis 7 Queue/PubSub` $\leftrightarrow$ `Python AI Worker (REAL_AI)` $\leftrightarrow$ `SSE (/api/events/stream)`.

---

## 1. Bảng Tổng hợp Kết quả Thực nghiệm Toàn trình `REAL_AI` trên 4 Nhà máy (`stride = 1`)

| Nhà máy | Cảm biến / Độ cao | Số cặp ảnh (`stride=1`) | Tổng thời gian (s) | Thông lượng (cặp/s) | Mode neo | `Aisle-Intr` (%) | `CF-ID Agree` (%) | Quan sát thô / Khớp | Bản ghi duy nhất | Khử trùng (`%`) | `AUTO` / `PEND_QC` | `CoA 2` / `CoA 3` | Ảnh cắt Nadir | Độ trễ SSE (ms) |
| :--- | :--- | ---: | ---: | ---: | :---: | ---: | ---: | :---: | ---: | ---: | :---: | :---: | ---: | ---: |
| **TN19** (Thuận Nam 19) | `DJI_ZH20T` (31m) | 44 | 66.59 | **0.66** | `BIDIRECTIONAL` | 2.04% | **92.90%** | 285 / 234 | **116** | 118 (50.4%) | `47 / 69` | `107 / 9` | 232 | **5.59** |
| **BIM2** (BIM 2) | `DJI_M2EA` (30m) | 42 | 75.64 | **0.56** | `BIDIRECTIONAL` | 0.94% | **81.03%** | 30 / 29 | **12** | 17 (58.6%) | `2 / 10` | `12 / 0` | 24 | **4.86** |
| **TNDL** (Thuận Nam Đức Long) | `DJI_ZH20T` (34m) | 56 | 64.90 | **0.86** | `BIDIRECTIONAL` | 4.23% | **75.83%** | 10 / 10 | **5** | 5 (50.0%) | `4 / 1` | `4 / 1` | 10 | **27.78** |
| **TT12** (Thiên Tân 1.2) | `DJI_ZH20T` (39m) | 29 | 38.95 | **0.74** | `BIDIRECTIONAL` | 11.63% | **73.30%** | 0 / 0 | **0** | 0 (0.0%) | `0 / 0` | `0 / 0` | 0 | **2.40** |
| **TỔNG CỘNG 4 NHÀ MÁY** | `ZH20T + M2EA` | **171** | **246.08** | **0.69** | `4/4 BIDIR` | — | — | 325 / 273 | **133** | **140** | `53 / 80` | `123 / 10` | **266** | Median **5.22** (Max 27.78) |

---

## 2. Kiểm chứng Toàn vẹn CSDL PostGIS, SLA SSE (`< 100 ms`) & Chống Ghost State

- **Tổng số tấm pin trong PostGIS (`solar_modules`):** **`145,979`** tấm pin (`TN19: 36,739`, `BIM2: 21,418`, `TNDL: 50,825`, `TT12: 36,997`) — khớp 100% chuẩn V3 `145.979` tấm pin.
- **SLA cập nhật `Worker -> Trigger -> Redis Pub/Sub -> Rust Axum SSE`:** Trung vị **`5.22 ms`**, cực đại **`27.78 ms`** — đạt chuẩn **`< 100 ms`** trên cả 4/4 nhà máy.
- **Đồng bộ Trigger PostGIS (`solar_modules.current_coa_class IN (2, 3)`) & Tỷ lệ `PENDING_QC` (`V6.3`):** Đã đồng bộ chính xác **`131`** tấm pin duy nhất có lỗi về bảng `solar_modules` (từ **`133`** bản ghi `(campaign_id, module_id, fault_class)` do có `2` tấm pin mang đồng thời `2` lớp lỗi), khớp 100% với `GET /api/campaigns/{id}/fault_states`. Sau khi áp dụng quy tắc `LOW_DELTA_T < 2,0°C -> PENDING_QC` của `V6.3`, có **`53/133` (`39.85%`)** đạt `AUTO_VERIFIED` và **`80/133` (`60.15%`)** được đẩy vào hàng đợi **`PENDING_QC`** *(mẫu số là tổng số bản ghi lỗi phát hiện được, tương ứng `80/145,979 = 0.055%` trên tổng quy mô 4 trạm)*.
- **Lưu ý thực nghiệm `stride = 1` & kết quả âm trên `TT12_39M`:** `Cross-Frame ID Agreement` đạt `73,30% – 92,90%` (`TN19: 92,90%`). Trên `TT12_39M` (`4,50 px/cell < 5×5` theo IEC Annex A.1), ở ngưỡng vận hành `ai2b_conf = 0,35` không có quan sát nào được ghép thành công lên `.gpkg` (`0` match, `0` bản ghi, `0` crop) kèm `Aisle-Intrusion = 11,63% > 8%`. Đây là **kết quả âm có ý nghĩa vật lý** (không phải bằng chứng AI xác nhận `TT12` không có lỗi), khẳng định khuyến nghị cần bay thấp hơn (`31m–35m`) và kết hợp QC thủ công.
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
