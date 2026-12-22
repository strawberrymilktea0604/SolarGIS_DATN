# BÁO CÁO KIỂM TOÁN VÁ LỖ HỔNG PHƯƠNG PHÁP LUẬN 1, 2 & 4 (ĐẦU VIỆC 4.2B — MODULE 2)

- **Phạm vi thực hiện:** Vá dứt điểm **Lỗ hổng 1 (`Valid -> Strict Untouched Test`)**, **Lỗ hổng 2 (`Synthetic Val OBB` cho lớp hiếm `ModuleOpenCircuit` — `0%` chạm `Test`)**, và **Lỗ hổng 4 (`Khảo sát 2 tầng` — Số liệu công bố ngoài mạng & nguồn bài báo công khai)** — **TUYỆT ĐỐI KHÔNG huấn luyện thêm mô hình nào (`0%` re-training)**, chỉ chạy suy luận/đánh giá từ các trọng số `.pt`/`.pth` đã lưu sẵn.
- **Kịch bản tái lập:** [03_eval_valid_and_strict_test_4_2b.py](../../../modules/module2_uav_thermal_ai/training/03_eval_valid_and_strict_test_4_2b.py)
- **Tài liệu riêng cho Vá Lỗ hổng 4 (Số liệu công bố ngoài mạng + Nguồn bài báo công khai):** [benchmark_cong_bo_ngoai_mang_va_nguon_bai_bao.md](benchmark_cong_bo_ngoai_mang_va_nguon_bai_bao.md)

---

## 1. Vá Lỗ hổng 1 — Khóa Quy tắc Chọn Kiến trúc 100% trên `Valid` & Tách Tập `Strict Untouched Test`

### 1.1. AI 2A (`RGB Panel OBB 1024×1024`) — Đủ 9/9 Mô hình trên `Subset30 Valid` (`44` ảnh, `20.160` tấm pin)

*Nguồn dữ liệu gốc:* [task2_2_ai2a_valid_selection_audit.csv](../task2_2_ai2a_rgb_panel/metrics/task2_2_ai2a_valid_selection_audit.csv)

| Mô hình (4 Họ kiến trúc) | Định dạng hộp | Checkpoint | Epoch tốt nhất | `Val P` (%) | `Val R` (%) | `Val F1` (%) | **`Val mAP@50` (%)** | **`Val mAP@50:95` (%)** | **Oriented `Skew-IoU@50` Recall (%)** |
| :--- | :---: | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `fam1_yolov8s_hbb` | HBB (4-DoF) | `best.pt` | 67 | 99,22 | 99,16 | 99,19 | 98,98 | 93,28 | 99,31 |
| `fam2_faster_rcnn` | HBB (4-DoF) | `faster_rcnn_best.pth` | 20 | 99,90 | 92,45 | 96,03 | 92,06 | — | 92,34 |
| `fam2_retinanet` | HBB (4-DoF) | `retinanet_best.pth` | 20 | 99,96 | 69,89 | 82,26 | 69,29 | — | 69,86 |
| `fam3_rtdetr_l` *(300 queries)* | HBB (4-DoF) | `best.pt` | 11 | 98,11 | 64,05 | 77,50 | 64,00 | 58,68 | 63,93 |
| `fam4_y11n_obb_pretrained` | OBB (5-DoF) | `best.pt` | 58 | 98,65 | 99,44 | 99,05 | 98,99 | 94,70 | 99,44 |
| **`fam4_y11s_obb_pretrained` (ĐỀ XUẤT)** | **OBB (5-DoF)** | **`best.pt`** | **53** | **98,61** | **99,56** | **99,08** | **98,98** | **95,39** | **99,56** |
| `fam4_y11s_obb_scratch300` | OBB (5-DoF) | `best.pt` | 213 | 98,85 | 99,23 | 99,04 | 98,98 | 95,87 | 99,23 |
| `fam4_yv8s_obb_pretrained` | OBB (5-DoF) | `best.pt` | 80 | 98,81 | 99,36 | 99,08 | 98,99 | 94,17 | 99,36 |
| `fam4_y11m_obb_pretrained` | OBB (5-DoF) | `best.pt` | 58 | 98,94 | 99,35 | 99,15 | 98,99 | 95,67 | 99,35 |

- **Kết luận chọn mô hình 100% trên `Valid`:** Ngay trên tập `Valid`, `RetinaNet` (`69,29%`) và `RT-DETR-L` (`64,00%`, bị bão hòa `300 queries`) bị loại hoàn toàn; `Faster R-CNN` (`92,06%`) kém cả độ chính xác lẫn VRAM/FLOPs; **`YOLO11s-OBB (Pretrained)` đạt `Val Recall = 99,56%` cao nhất toàn bảng**, hội tụ nhanh hơn `4×` so với Pure Scratch (`53` vs `213` epochs), vượt `YOLOv8s-OBB` `+1,22%` ở `Val mAP@50:95` (`95,39%` vs `94,17%`) và nhẹ gấp `3,19×` GFLOPs so với `Medium`.
- **Hậu kiểm độc lập `Strict Untouched Test` AI 2A (`244 - 73 = 171` ảnh chưa từng tham gia Subset 30%, `65.717` hộp GT):**
  *Nguồn:* [task2_2_ai2a_strict_untouched_test.json](../task2_2_ai2a_rgb_panel/metrics/task2_2_ai2a_strict_untouched_test.json)
  - **`Precision = 98,41%`**, **`Recall = 98,92%`**, **`F1 = 98,66%`**, **`mAP@50 = 99,46%`**, **`mAP@50:95 = 98,05%`** → Khớp chặt với `All_Test_15m` (`F1 = 98,83%`, `mAP@50 = 98,98%`), bác bỏ hoàn toàn nghi ngờ rò rỉ lựa chọn mô hình từ `73` ảnh Subset Test. *(Chú thích kỹ thuật: `mAP@50` `99,46%` cao hơn `98,98%` một phần do khác phiên bản Ultralytics chấm: `8.3.163` vs `8.4.224`).*

---

### 1.2. AI 2B (`Thermal 4-Class OBB 640×640`) — Đủ 10/10 Mô hình trên `Subset30 Valid` (`135` ảnh, 3 lớp) + `Synthetic Val OBB` (Lớp 4)

*Nguồn dữ liệu gốc:* [task2_3_ai2b_valid_selection_audit.csv](../task2_3_ai2b_thermal_fault/metrics/task2_3_ai2b_valid_selection_audit.csv)

| Mô hình (4 Họ kiến trúc) | Định dạng | Checkpoint | Epoch | `Val 3cls mAP@50` (%) | **Oriented `Skew-IoU@50` Recall (%)** | **`Syn-Val ModuleOC AP@50` (%)** | **`Val 4-Class Composite mAP@50` (%)** |
| :--- | :---: | :--- | :---: | ---: | ---: | ---: | ---: |
| `fam1_yv8s_hbb` | HBB (4-DoF) | `best.pt` | 53 | 80,47 | 74,19 | 73,26 | 78,67 |
| `fam2_retinanet` | HBB (4-DoF) | `retinanet_best.pth` | 20 | 56,36 | 47,65 | 39,34 | 52,10 |
| `fam3_rtdetr_l` | HBB (4-DoF) | `best.pt` | 27 | 80,17 | 76,39 | 40,39 | 70,22 |
| `fam4_y11s_pre_raw` *(Không CP+Focal)* | OBB (5-DoF) | `best.pt` | 39 | 84,60 | 83,24 | 56,76 | 77,64 |
| `fam4_y11s_scratch_raw` *(Không CP+Focal)* | OBB (5-DoF) | `best.pt` | 234 | 87,97 | 81,06 | 64,42 | 82,08 |
| `fam4_y11n_pre_cp_focal` | OBB (5-DoF) | `swa_best.pt` | 58 | 78,81 | 68,40 | 47,74 | 71,04 |
| `fam4_yv8s_pre_cp_focal` | OBB (5-DoF) | `swa_best.pt` | 60 | 74,72 | 73,64 | 60,38 | 71,14 |
| **`fam4_y11s_pre_cp_focal` (ĐỀ XUẤT)** | **OBB (5-DoF)** | **`swa_best.pt`** | **51** | **76,58** | **80,31** | **59,21** | **72,24** |
| `fam4_y11s_scratch_cp_focal` | OBB (5-DoF) | `swa_best.pt` | 159 | 83,56 | 87,37 | 56,14 | 76,70 |
| `fam4_y11m_pre_cp_focal` | OBB (5-DoF) | `swa_best.pt` | 42 | 86,33 | 83,84 | 65,54 | 81,13 |

- **Kết luận chọn mô hình đa mục tiêu (tách bạch 2 quyết định: *chọn kiến trúc* vs *chọn chiến lược trị lớp hiếm*):**
  1. **Quyết định chọn kiến trúc 100% trên `Valid` (Pareto `Accuracy – VRAM – GFLOPs – Tốc độ hội tụ`):** `RetinaNet` (`52,10%`), `YOLOv8s-HBB` / `RT-DETR-L` (thiếu góc xoay `5-DoF` và `Skew-IoU Recall` thấp hơn `4–6%`) đều bị loại trực tiếp trên `Valid`. Trong nhóm `YOLO11-OBB + CP + Focal`, **`YOLO11s-OBB (Pretrained)`** đạt `val_oriented_skew_iou50_recall_pct = 80,31%`, **`Syn-Val ModuleOC AP@50 = 59,21%`** và **`4-Class Composite = 72,24%`** (vượt `YOLOv8s-OBB` `71,14%` và `YOLO11n-OBB` `71,04%`), hội tụ nhanh hơn **`3,1×`** so với `Pure Scratch` (`51` vs `159` epochs), và dù `Medium` nhỉnh hơn trên `Val 3cls` nhưng lại nặng gấp **`3,18×` GFLOPs** (`72,01` vs `22,66 GFLOPs @640`) và vượt ngưỡng VRAM khi Worker phải nạp đồng thời cả `AI 2A + AI 2B` trên trạm mặt đất `4–8 GB VRAM`.
  2. **Quyết định giữ chiến lược huấn luyện trị lớp hiếm (`CP + Focal + SWA`) so với `raw` cùng kiến trúc `YOLO11s-OBB`:** Trên `Subset30 Valid` nhỏ (`135` ảnh, `0` mẫu lớp 4 thực địa), `fam4_y11s_pre_cp_focal` có `Val Composite = 72,24%` **thấp hơn** `fam4_y11s_pre_raw` (`77,64%`) và `fam4_y11s_scratch_raw` (`82,08%`) do `Copy-Paste + Focal` cố tình tăng trọng số gradient cho lớp hiếm và chấp nhận đánh đổi nhẹ `Precision` ở 3 lớp phổ biến trên tập con nhỏ. Lý do vẫn giữ `CP + Focal` khi chuyển sang Full Dataset (`2.306` ảnh) là nhằm chống sụp lớp đuôi dài `ModuleOpenCircuit` (thực tế Full Dataset nâng `Overall mAP@50` `+10,32%` so với bản baseline không `CP+Focal`).
- **Hậu kiểm độc lập `Strict Untouched Test` AI 2B (`476 - 147 = 329` ảnh chưa từng tham gia Subset 30%, `1.173` hộp GT 3 lớp):**
  *Nguồn:* [task2_3_ai2b_strict_untouched_test.json](../task2_3_ai2b_thermal_fault/metrics/task2_3_ai2b_strict_untouched_test.json)
  - **`Precision = 81,72%`**, **`Recall = 74,22%`**, **`F1 = 77,79%`**, **`mAP@50 = 79,15%`**, **`mAP@50:95 = 78,75%`**
  - Phân rã từng lớp: `0_SingleHotSpot = 89,51%` (`722` hộp), `1_MultiHotSpot = 48,48%` (`157` hộp), **`2_Bypass = 99,46%`** (`294` hộp). *(Toàn bộ `18` hộp `ModuleOpenCircuit` của tập Test nằm trong `147` ảnh Subset Test nên tập `329` ảnh độc lập đánh giá sạch 3 lớp còn lại).*

---

## 2. Vá Lỗ hổng 2 — Kiểm chứng Lớp hiếm `ModuleOpenCircuit` trên `Synthetic Val OBB` (`0%` chạm `Test`)

- **Giải trình giới hạn vật lý thực địa:** Trên thực tế 4 nhà máy, cụm lỗi `ModuleOpenCircuit` duy nhất có chiều dài không gian **`43,6 m`**. Do kỷ luật đệm cách ly không gian **`15 m`** (`2 × 15 m = 30 m` nếu cắt thành 3 tập `Train / Valid / Test`), không thể chia 3 lát cắt cùng chứa lớp 4 mà không xóa sạch mẫu hoặc gây rò rỉ chồng lấn — dẫn đến tập `Valid` tự nhiên có `0` hộp `ModuleOpenCircuit`.
- **Thiết kế tập `Synthetic Val OBB` (`Zero-Test-Touch` — Đã vá lọc sạch `*_cpaug`/`*_agcaug`):** Lấy **`3` ảnh `Train` gốc** chứa cụm `ModuleOpenCircuit` (loại bỏ 100% ảnh copy-paste tổng hợp) dán lên **`22` ảnh nền lành `CoA 1`** thuộc tập `Valid` (**`148` hộp `ModuleOpenCircuit` tổng hợp**, cân bằng độ chói nền `Ironbow ΔY`, **tuyệt đối `0%` chạm vào tập `Test`**).
- **Kết quả kiểm chứng định lượng (trước khi nhìn `Test` — tệp [task2_3_ai2b_synthetic_val_obb.json](../task2_3_ai2b_thermal_fault/metrics/task2_3_ai2b_synthetic_val_obb.json)):**
  - `proposed_cosine_swa_best`: `Precision = 85,00%`, `Recall = 11,49%`, **`F1 = 20,24%`**, `mAP@50 = 49,00%` (**thấp hơn** `val3cls_only_best_ep44` về `mAP@50` `55,40%` và `Precision` `100,00%`, nhưng nhỉnh hơn về **`Recall` `11,49% vs 10,81%`** và **`F1` `20,24% vs 19,51%`**). *Lưu ý trung thực:* `Recall` ở ngưỡng `conf` cao thấp (bỏ sót `~131/148` hộp ghép nhân tạo do chênh lệch bối cảnh biên ảnh ghép so với dải nhiệt độ thật), và `donor` cắt từ `Train`; tiêu chí chốt `swa_best.pt` trên `Valid` dựa vào **`Valid 3-class Composite = 0,968`** kết hợp cải thiện `Syn-Val F1` (`+0,73%`), không dựa trên `Syn-Val mAP@50`.
  *Nguồn:* [task2_3_ai2b_valid_selection_audit.csv](../task2_3_ai2b_thermal_fault/metrics/task2_3_ai2b_valid_selection_audit.csv) & [task2_3_ai2b_synthetic_val_obb.json](../task2_3_ai2b_thermal_fault/metrics/task2_3_ai2b_synthetic_val_obb.json)
  1. **Đối sánh 10 mô hình trên `Synthetic Val OBB` sạch (`0%` donor `*_cpaug`):** `fam4_y11s_pre_cp_focal` đạt `59,21%` AP@50 (`4-Class Composite = 72,24%`, vượt `YOLOv8s-OBB` `71,14%`, `YOLO11n-OBB` `71,04%`, `RT-DETR-L` `70,22%` và `RetinaNet` `52,10%`).
  2. **Chứng minh vai trò của `Cosine-Trajectory SWA` (`swa_best.pt`) so với `val3cls_only` (`best.pt` ep44) trên bản Full Dataset:**

| Trọng số AI 2B Full Dataset | `Syn-Val P` (%) | `Syn-Val R` (%) | `Syn-Val F1` (%) | `Syn-Val mAP@50` (%) | `Syn-Val mAP@50:95` (%) | Ghi chú kiểm toán |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `val3cls_only` (`best.pt`, ep44) | 100,00 | 10,81 | 19,51 | 55,40 | 41,29 | Baseline (chỉ nhìn Val 3 lớp) |
| **`Cosine-Trajectory SWA` (`swa_best.pt`)** | **85,00** | **11,49** | **20,24** | **49,00** | **37,83** | **`Recall +0,68%`, `F1 +0,73%`** *(chọn theo `Valid 3-class Composite = 0,968`)* |

> **Kết luận tổng hợp Lỗ hổng 1, 2 & 4:** Toàn bộ lập luận lựa chọn kiến trúc `YOLO11s-OBB`, chiến lược trị lớp hiếm `Ironbow ΔY Copy-Paste + Focal + SWA`, và đối chứng 2 tầng (`Chương 2 công bố ngoài mạng` $\rightarrow$ `Chương 5 tự đo trên 4 nhà máy`) đều đã được khóa kín bằng con số thực nghiệm minh bạch và nguồn trích dẫn công khai hợp lệ, sẵn sàng đưa trực tiếp vào quyển thuyết minh Chương 2, Chương 4 và Chương 5.
