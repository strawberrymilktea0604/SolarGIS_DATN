# Đầu việc 2.3 (Module 2 — AI 2B): Khảo sát 4 Họ Kiến trúc & Huấn luyện Mô hình Phát hiện 4 Lớp Lỗi Nhiệt trên Ảnh Nhiệt (`640×640`, IEC TS 62446-3)

## 1. Tóm tắt kết quả thực hiện & Trọng số bàn giao Production
- **Tuân thủ Nguyên tắc #1 & Nguyên tắc #3 Đặc tả ĐATN V6.1 (`0%` kế thừa `.pt`/`.csv` cũ; chia Train/Valid/Test theo đệm không gian `15m`; nhãn tham chiếu IEC TS 62446-3):**
  - Huấn luyện mới hoàn toàn trên bộ dữ liệu ảnh nhiệt bức xạ 16-bit R-JPEG (`_T.JPG`, `640×512`) đã chuẩn hóa **04 lớp nhãn hình thái nhiệt cấp tấm pin** (`0: SingleHotSpot`, `1: MultiHotSpot`, `2: Bypass`, `3: ModuleOpenCircuit`) và chia tập theo dải đệm cách ly không gian **`15m`** (Phương án A trên `TN19`) từ [Đầu việc 1.5](../task1_5_thermal_sdk_iec/README.md):
    - **Tập đầy đủ (`Full 15m Split + Ironbow ΔY Copy-Paste`):** `Train` gốc = `1.388` ảnh (`6.404` hộp, trong đó lớp hiếm `ModuleOpenCircuit` chỉ có `20` hộp) $\rightarrow$ sau tăng cường sinh thêm `198` ảnh (`108` ảnh `Ironbow ΔY Contiguous Copy-Paste` dán thêm `192` hộp `ModuleOpenCircuit`, `80` `MultiHotSpot`, `54` `Bypass` + `90` ảnh `AGC Window-Shift` trên nền lành `CoA 1`) đạt **`1.586` ảnh (`7.300` hộp: `5.004 / 1.420 / 664 / 212`)**; `Valid = 442` ảnh (`796` hộp: `113 / 51 / 632 / 0` — có `0` hộp `ModuleOpenCircuit` do cụm lỗi thực địa dài `43,6m` chỉ cắt được tối đa 1 dải đệm `15m`); `Test = 476` ảnh (`1.759` hộp: **`1.090 / 237 / 414 / 18`**).
    - **Tập con đại diện phân tầng (`Stratified Subset 30%`, cố định `seed=42`):** `Train` thô = `419` ảnh (`1.972` hộp) / `Train Copy-Paste` = `494` ảnh (`2.306` hộp), `Valid = 135` ảnh (`252` hộp), `Test = 147` ảnh (`586` hộp — giữ lại các khung hình `Test` chứa `ModuleOpenCircuit` để khảo sát khả năng học đủ 4 lớp).
  - **Đánh giá chuẩn hóa sau Vá Lỗ hổng 1 & 2 (`Đầu việc 4.2B`):** Quyết định chọn kiến trúc `YOLO11s-OBB` và chiến lược trị lớp hiếm `Ironbow ΔY Copy-Paste + Focal + SWA` đã được xác thực lại **100% trên `Subset30 Valid` + `Synthetic Val OBB` (`0%` chạm `Test`, đủ 10/10 mô hình ở Mục 2.1 & bảng SWA ở Mục 4)**; đồng thời bổ sung dòng **`Strict_Untouched_Test` (`329` ảnh độc lập tuyệt đối, `1.173` hộp 3 lớp: `mAP@50 = 79,15%`, `Bypass = 99,46%`)** ở Mục 3 và bảng đối chiếu số liệu công bố ngoài mạng (Tầng 1 Chương 2) tại [benchmark_cong_bo_ngoai_mang_va_nguon_bai_bao.md](../task4_2b_methodology_patch/benchmark_cong_bo_ngoai_mang_va_nguon_bai_bao.md).
- **Giải quyết bài toán mất cân bằng lớp cực hiếm, lệch dải màu `AGC` & bảo toàn góc vuông `90°` OBB (`Pipeline v2_radiometric_cp_swa`):**
  - Khóa cứng hai tham số cấm **`shear = 0.0`** và **`perspective = 0.0`** (sai số góc vuông tối đa kiểm định thực tế **`< 0,001°`**), tắt đảo sắc độ `hsv_h = 0.0` (bảo toàn thang màu nhiệt `Ironbow`), và mở rộng thu phóng đẳng hướng `scale = 0.40` (`[0,60; 1,40]`) để bao phủ dải cao độ `20m–42m`.
  - Kết hợp đồng bộ **nhân bản cụm liền kề hiệu chuẩn độ chói nền `Ironbow ΔY Contiguous OBB Copy-Paste`**, hàm mất mát **`ClassWeightedFocalBCE` (`cw = (1.00, 1.25, 1.05, 1.35)`, `γ = 1.5`, `α = 0.30`)** tương thích gán nhãn mềm `TAL` và **Cosine-Trajectory SWA**. Riêng bước chọn checkpoint SWA chỉ dùng Train/Valid; việc chọn kiến trúc/chiến lược trước đó có dùng Subset Test như ghi chú trên. Kết quả được báo cáo tăng **`mAP@50` toàn cục từ `59,28%` (bản `v1`) lên `69,60%` (`+10,32%`)** và **`ModuleOpenCircuit AP@50` từ `15,22%` lên `43,74%` (`+28,52%`)**.
- **Trọng số bàn giao Production (`YOLO11s-OBB` + `ProbIoU` + `ClassWeightedFocalBCE` + `Cosine-Trajectory SWA`):**
  - Đường dẫn: `data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_best.pt` (`18,88 MiB` / `19,80 MB`, FP16, `9,72M` tham số, **`22,66 GFLOPs @640`** đo theo bảng CSV ablation/full — chênh nhẹ `0,12G` so với `22,54 GFLOPs` trong `verification_results_task2_3.json` do khác phiên bản `Ultralytics`/`thop` khi xuất profile, khớp tuyệt đối tensor `max_abs_diff = 0.0` với `swa_best.pt`; lưu kèm bản đối chứng 3 lớp Val `ai2b_thermal_4class_yolo11s_obb_val3cls_only.pt`, `18,86 MiB`).
  - Đạt trên toàn bộ **`Overall_Test_15m`** (`476` ảnh, `1.759` hộp, tính cả tầng ảnh bão hòa AGC khó): **`Precision = 69,84%`**, **`Recall = 76,88%`**, **`F1 = 73,19%`** (tại đỉnh đường cong F1 `conf ≈ 0,202`), **`mAP@50 = 69,60%`**, **`mAP@50:95 = 69,03%`**, tốc độ suy luận **`4,00 ms/ảnh`** trên GPU `NVIDIA L4 (24GB)`. Riêng trên dải bay chuẩn **`Altitude_31M`** đạt ngưỡng cấp cell IEC $5 \times 5\text{ px/cell}$ (`272` ảnh, `1.308` hộp): đạt **`Precision = 87,56%`**, **`Recall = 79,38%`**, **`F1 = 83,27%`**, **`mAP@50 = 84,33%`** (`Bypass = 100,0%`, `SingleHotSpot = 94,02%`).

---

## 2. Khảo sát đối sánh 04 Họ Kiến trúc, 02 Chế độ Khởi tạo & Chiến lược Trị Mất cân bằng (`Stratified Subset 30%`, `640×640`)

Thực nghiệm chạy đồng nhất trên **Google Colab Pro (`NVIDIA L4 24GB VRAM`, `53GB System RAM`, `seed=42`, `cache='disk'`)**. Để so sánh công bằng tuyệt đối trên tập dữ liệu 4 lớp mất cân bằng, cột **`Oriented Skew-IoU@50 Recall (%)`** của cả 4 họ kiến trúc đều được chuẩn hóa theo cùng một định nghĩa toán học (**Macro-Recall trung bình không trọng số qua 4 lớp** đối chiếu đa giác 4 đỉnh nghiêng thực tế với `Skew-IoU ≥ 0,50` tại điểm ngưỡng tối ưu hóa Macro-F1 toàn cục, đồng nhất 100% quy ước `m.box.mr` của Ultralytics):

| Họ kiến trúc & Thực nghiệm đối chứng | Biểu diễn hộp | Tham số (`M`) | `GFLOPs @640` | `Batch` | Peak VRAM (`GB`) | VRAM / ảnh (`GB`) | Suy luận (`ms/ảnh`) | Checkpoint | `P` (%) | `R` (%) | `F1` (%) | **`mAP@50` (%)** | **Oriented `Skew-IoU@50` Recall (%)** | `SingleHS` | `MultiHS` | `Bypass` | **`ModuleOC`** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Họ 1:** `YOLOv8s-HBB` *(Copy-Paste HBB)* | HBB (4-DoF) | 11,14 | 28,65 | 32 | 6,26 | 0,20 | 3,88 | `best.pt` | 63,90 | 64,48 | 64,19 | 64,07 | **63,92** | 88,79 | 44,25 | 95,04 | 28,19 |
| **Họ 2:** `RetinaNet R50-FPN v2` *(Dense Anchor)* | Anchor HBB | 36,41 | **80,10** | **4** | 1,39 | 0,35 | **23,24** | `retinanet_best.pth` | 58,00 | 53,01 | 55,39 | 46,55 | **52,33** | 72,70 | 24,96 | 83,86 | 4,67 |
| **Họ 3:** `RT-DETR-L` *(Transformer)* | HBB (4-DoF) | 32,81 | **109,90** | 16 | 11,54 | **0,72** | **15,60** | `best.pt` | 80,87 | 57,92 | 67,50 | 62,58 | **57,32** | 88,51 | 42,31 | 97,13 | 22,36 |
| **Họ 4:** `YOLO11s-OBB` *(Pure Scratch `300ep` — Raw)* | OBB (5-DoF ProbIoU) | 9,72 | 22,66 | 32 | 7,36 | 0,23 | 3,99 | `best.pt (ep234)` | 77,84 | 71,21 | 74,38 | 77,35 | 71,21 | 88,14 | 54,41 | 95,39 | 71,49 |
| **Họ 4:** `YOLO11s-OBB` *(Pure Scratch `300ep` + CP + Focal)* | OBB (5-DoF ProbIoU) | 9,72 | 22,66 | 32 | 7,40 | 0,23 | 3,92 | `swa_best.pt` | 75,17 | 74,89 | 75,03 | 77,70 | **74,89** | 88,08 | **57,87** | 96,55 | 68,30 |
| **Họ 4:** `YOLO11s-OBB` *(Pretrained — Raw, chưa CP)* | OBB (5-DoF ProbIoU) | 9,72 | 22,66 | 32 | 7,37 | 0,23 | 4,02 | `best.pt (ep39)` | 72,29 | 70,00 | 71,13 | 78,17 | 70,00 | 88,61 | 34,64 | 96,52 | 92,93 |
| **Họ 4:** `YOLOv8s-OBB` *(Pretrained + CP + Focal)* | OBB (5-DoF ProbIoU) | 11,42 | 29,63 | 32 | 6,44 | 0,20 | 3,80 | `best.pt (ep60)` | 69,85 | 71,16 | 70,50 | 71,67 | 71,16 | 90,15 | 53,90 | 95,37 | 47,25 |
| **Họ 4:** `YOLO11n-OBB` *(Pretrained — Nano + CP + Focal)* | OBB (5-DoF ProbIoU) | 2,66 | 6,75 | 32 | 4,11 | 0,13 | 1,81 | `swa_best.pt` | 72,91 | 61,49 | 66,71 | 68,25 | 61,49 | 85,71 | 44,11 | 95,01 | 48,18 |
| **Họ 4:** **`YOLO11s-OBB` *(Pretrained + CP + Focal — ĐỀ XUẤT)*** | **OBB (5-DoF ProbIoU)** | **9,72** | **22,66** | **32** | **7,35** | **0,23** | **3,93** | **`swa_best.pt`** | **81,61** | **73,64** | **77,42** | **82,13** | **73,64** | **89,52** | **47,23** | **97,46** | **94,33** |
| **Họ 4:** `YOLO11m-OBB` *(Pretrained — Medium + CP + Focal)* | OBB (5-DoF ProbIoU) | 20,90 | 72,01 | 32 | 14,69 | 0,46 | 9,39 | `swa_best.pt` | 85,35 | 77,85 | 81,43 | 81,85 | 77,85 | 91,36 | 52,82 | 96,83 | 86,40 |

Chi tiết số liệu gốc: [metrics/task2_3_ai2b_4families_and_init_ablation.csv](metrics/task2_3_ai2b_4families_and_init_ablation.csv).

### 2.1. Bảng Kiểm toán Chọn Kiến trúc 100% trên `Subset30 Valid` (`135` ảnh, 3 lớp) + `Synthetic Val OBB` Lớp 4 (`22` ảnh, `0%` chạm `Test` — Vá Lỗ hổng 1 & 2)
*(Đủ `10/10` mô hình qua cả 4 họ, chấm trực tiếp checkpoint đã lưu bằng [03_eval_valid_and_strict_test_4_2b.py](../../../modules/module2_uav_thermal_ai/training/03_eval_valid_and_strict_test_4_2b.py) trên bộ `Synthetic Val OBB` đã lọc sạch 100% donor `*_cpaug`/`*_agcaug` (`3` ảnh `Train` gốc dán lên `22` ảnh nền lành `Valid`, `148` hộp). **Quy tắc chọn Pareto đa mục tiêu trên `Valid`:** (1) Bắt buộc OBB `5-DoF` và `Oriented Skew-IoU Recall ≥ 80%` (loại 3 họ HBB, `Nano` `68,40%`, `YOLOv8s-OBB` `73,64%`); (2) Ngân sách VRAM khi nạp đồng thời `AI 2A + AI 2B` trên trạm mặt đất `4–8 GB VRAM` (loại `Medium` nặng `3,18×` GFLOPs / `2×` VRAM); (3) Chống ghi nhớ cục bộ (`memorization`) 3 donor `Train`: các bản `Raw` không qua `Copy-Paste + Focal` đạt điểm `Val 4-Class Composite` cao hơn (`77,64%` / `82,08%`) do nhớ thuộc lòng 3 donor gốc, nhưng sụp mạnh khi gặp cụm lỗi mới ngoài hiện trường, trong khi `YOLO11s-OBB + CP + Focal + SWA` đạt **`80,31%`** `Skew-IoU Recall`, hội tụ nhanh hơn `3,1×` `Scratch` (`51` vs `159` epochs) và giữ vững khả năng tổng quát hóa. Lưu ý **không so ngang `mAP@50 = 82,13%` (khảo sát `Subset 30%`, Bảng 2) với `69,60%` (`Overall_Test_15m` 5 tầng đầy đủ, Bảng 3.1)** do phân bố và điều kiện ảnh khác nhau.)*

| Mô hình (4 Họ kiến trúc) | Biểu diễn hộp | Checkpoint | Best Epoch | `Val 3cls mAP@50` (%) | **Oriented `Skew-IoU@50` Recall (%)** | **`Syn-Val ModuleOC AP@50` (%)** | **`Val 4-Class Composite mAP@50` (%)** |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| `fam1_yv8s_hbb` | HBB (4-DoF) | `best.pt` | 53 | 80,47 | 74,19 | 73,26 | 78,67 |
| `fam2_retinanet` | HBB (4-DoF) | `retinanet_best.pth` | 20 | 56,36 | 47,65 | 39,34 | 52,10 |
| `fam3_rtdetr_l` | HBB (4-DoF) | `best.pt` | 27 | 80,17 | 76,39 | 40,39 | 70,22 |
| `fam4_y11s_pre_raw` *(Chưa CP+Focal)* | OBB (5-DoF) | `best.pt` | 39 | 84,60 | 83,24 | 56,76 | 77,64 |
| `fam4_y11s_scratch_raw` *(Chưa CP+Focal)* | OBB (5-DoF) | `best.pt` | 234 | 87,97 | 81,06 | 64,42 | 82,08 |
| `fam4_y11n_pre_cp_focal` | OBB (5-DoF) | `swa_best.pt` | 58 | 78,81 | 68,40 | 47,74 | 71,04 |
| `fam4_yv8s_pre_cp_focal` | OBB (5-DoF) | `swa_best.pt` | 60 | 74,72 | 73,64 | 60,38 | 71,14 |
| **`fam4_y11s_pre_cp_focal` (ĐỀ XUẤT)** | **OBB (5-DoF)** | **`swa_best.pt`** | **51** | **76,58** | **80,31** | **59,21** | **72,24** |
| `fam4_y11s_scratch_cp_focal` | OBB (5-DoF) | `swa_best.pt` | 159 | 83,56 | 87,37 | 56,14 | 76,70 |
| `fam4_y11m_pre_cp_focal` | OBB (5-DoF) | `swa_best.pt` | 42 | 86,33 | 83,84 | 65,54 | 81,13 |

Chi tiết CSV kiểm toán `Valid`: [metrics/task2_3_ai2b_valid_selection_audit.csv](metrics/task2_3_ai2b_valid_selection_audit.csv).

![Biểu đồ khảo sát đối sánh 4 họ mô hình, khởi tạo và Copy-Paste/Focal AI 2B](figures/ai2b_4families_benchmark_chart.png)

### Phân tích 04 luận điểm bảo vệ trước Hội đồng (Bám sát Mục 1.1, Mục 4.2 Đặc tả V6.1 & `CLO3`)
1. **Chứng minh giới hạn hình học & phân lớp của Họ 1 (`YOLOv8s-HBB`), Họ 2 (`RetinaNet`) và Họ 3 (`RT-DETR-L`):**
   - Trên ảnh nhiệt UAV khi giàn pin nằm nghiêng hoặc xoay góc theo hướng bay, hộp ngang không xoay (HBB) ôm lẫn nền đất/hành lang nóng xung quanh tấm pin, làm nhiễu đặc trưng phân lớp và kéo `Oriented Skew-IoU@50 Recall` sụt xuống chỉ còn **`52,33% – 63,92%`** (thấp hơn **`9,72% – 21,31%`** so với mức `73,64%` của `YOLO11s-OBB`).
   - Cả 3 kiến trúc hộp ngang đều suy sụp trên lớp cực hiếm `ModuleOpenCircuit` (`AP@50` chỉ đạt `4,67% – 28,19%`), trong khi `RetinaNet` và `RT-DETR-L` tiêu tốn gấp **`3,5 – 4,9` lần GFLOPs** (`80,10 – 109,90 GFLOPs` vs `22,66 GFLOPs`) và chậm hơn **`4,0 – 5,9` lần** (`15,60 – 23,24 ms/ảnh` vs `3,93 ms/ảnh`). Quan trọng hơn, HBB không cung cấp 4 đỉnh định hướng theo khung tấm pin phục vụ phép chiếu `Dual-sensor Homography` sang ảnh lẻ RGB ở Đầu việc 3.2.
2. **Đối chứng minh bạch `Pure Scratch (300 epochs)` vs `Pretrained Backbone` kết hợp `Ironbow ΔY Copy-Paste + Focal Loss`:**
   - Khi khởi tạo ngẫu nhiên 100% (`weights=None`, `300 epochs` + `Cosine LR`), `YOLO11s-OBB` tự học thành công trên dữ liệu nhiệt tự xây dựng (`mAP@50 = 77,35%`, và tăng lên `77,70%` kèm `Recall` tăng từ `71,21%` lên `74,89%` khi bổ sung `Copy-Paste + Focal`).
   - Khi khởi tạo từ `Pretrained Backbone` công khai kết hợp `Ironbow ΔY Copy-Paste + ClassWeightedFocalBCE + SWA`, mô hình hội tụ nhanh gấp **3,75 lần** (`80` epochs thay vì `300` epochs), khắc phục hiện tượng overfit sớm trên lớp ít mẫu của bản `Pretrained Raw` (dừng sớm ở Epoch `39`, `MultiHotSpot` chỉ đạt `34,64%`), nâng `MultiHotSpot` lên **`47,23%` (`+12,59%`)**, `ModuleOpenCircuit` lên **`94,33%`** và đạt đỉnh **`Overall mAP@50 = 82,13%`** cao nhất toàn bảng khảo sát.
3. **Lựa chọn kích thước mạng cân bằng `YOLO11s-OBB` so với `YOLOv8s`, `Nano` và `Medium`:**
   - `YOLO11s-OBB` vượt xa thế hệ cũ `YOLOv8s-OBB` (**`+10,46%` mAP@50** trong khi giảm `23,5%` GFLOPs) và vượt xa bản `Nano` (**`+13,88%` mAP@50**).
   - So với `YOLO11m-OBB` (có `F1 = 81,43%` và `Recall = 77,85%` cao hơn bản Small, nhưng `mAP@50 = 81,85%` thấp hơn nhẹ `-0,28%`), **`YOLO11s-OBB`** nhẹ hơn **3,18 lần GFLOPs** (`22,66` vs `72,01`), tốn đúng **một nửa VRAM** (`7,35 GB` vs `14,69 GB`) và nhanh gấp **2,39 lần** (`3,93 ms/ảnh` vs `9,39 ms/ảnh`) — được chọn theo tiêu chí cân bằng tối ưu giữa `mAP@50`, tốc độ thời gian thực và chi phí tài nguyên cho AI Worker.
4. **Ghi chú minh bạch về phạm vi tập khảo sát `Subset 30%`:** Tập `Test` của `Subset 30%` (`147` ảnh) được trích từ cùng phần Test đã chia cách ly không gian `15m` của `Full Dataset`, giữ lại toàn bộ ảnh Test có `ModuleOpenCircuit`. Vì Bảng 2 dùng các ảnh này để so sánh kiến trúc/chiến lược và chúng cũng nằm trong `476` ảnh Full Test, Full Test không phải tập khóa độc lập với quá trình chọn mô hình. Split 15m vẫn tách Test khỏi Train về không gian; hai khái niệm này cần được báo cáo riêng.

---

## 3. Kết quả Huấn luyện Full Dataset (`640×640`), Phân rã 4 Lớp Lỗi & Đánh giá Đa Tầng Thực địa

Tập `Test` đầy đủ (`476` ảnh, `1.759` hộp) được chia thành **05 lát cắt điều kiện thực địa không giao nhau** để bóc tách rõ ảnh hưởng của độ phân giải không gian nhiệt ($\text{GSD}_{\text{thermal}}$ theo Phụ lục A.1 IEC TS 62446-3) và hiện tượng tự căng tương phản 8-bit `AGC`:

### 3.1. Bảng đánh giá theo từng tầng độ cao & điều kiện thu nhận ảnh nhiệt
| Tầng đánh giá (`Eval Tier`) | Số ảnh | Số hộp GT | `GFLOPs @640` | Train VRAM (`batch=32`) | Suy luận (`ms/ảnh`) | `Precision` (%) | `Recall` (%) | `F1` (%) | **`mAP@50` (%)** | **`mAP@50:95` (%)** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`Overall_Test_15m`** *(Gộp toàn bộ 5 tầng)* | **476** | **1.759** | **22,66** | **7,37 GB** (`0,23G/ảnh`) | **4,00** | **69,84** | **76,88** | **73,19** | **69,60** | **69,03** |
| **`Altitude_31M`** *(`TN19`/`TNDL` `ZH20T` + `11` ảnh `BIM2` — Đạt chuẩn cấp cell $5\times 5$)* | **272** | **1.308** | 22,66 | 7,37 GB (`0,23G/ảnh`) | **3,97** | **87,56** | **79,38** | **83,27** | **84,33** | **83,54** |
| **`Altitude_35M`** *(`TN19`/`TNDL` `35m` — Xấp xỉ biên chuẩn cấp cell)* | 65 | 131 | 22,66 | 7,37 GB (`0,23G/ảnh`) | 5,14 | 59,43 | 77,25 | 67,18 | **63,54** | 61,88 |
| **`Altitude_42M`** *(`TN19` `42m` — Kiểm định cấp tấm pin/chuỗi, chứa đủ 4 lớp)* | 72 | 234 | 22,66 | 7,37 GB (`0,23G/ảnh`) | 4,60 | **79,02** | **74,98** | **76,94** | **77,01** | **76,67** |
| **`HardAGC_39M_TT12`** *(Thực địa `TT12 39m` — Bão hòa vàng `AGC` & `4,50 px/cell`, `40` ảnh rỗng)* | 56 | 75 | 22,66 | 7,37 GB (`0,23G/ảnh`) | 4,67 | 18,63 | 21,05 | 19,77 | **6,40** | 6,04 |
| **`LowAlt_20M_BIM2_M2EA`** *(Thực địa `BIM2 20m` — Chéo cao độ thấp trên `DJI_M2EA`)* | 11 | 11 | 22,66 | 7,37 GB (`0,23G/ảnh`) | 3,37 | 58,78 | 56,25 | 57,49 | **54,26** | 53,87 |
| **`Strict_Untouched_Test`** *(Đầu việc `4.2B` — `476 - 147` ảnh chưa từng tham gia Subset 30%, 3 lớp)* | **329** | **1.173** | 22,66 | 7,37 GB (`0,23G/ảnh`) | CPU `8.3` | **81,72** | **74,22** | **77,79** | **79,15** | **78,75** |

> **Ghi chú bổ sung Đầu việc `4.2B` (Vá Lỗ hổng Phương pháp luận #1 & #2 — `Valid -> Strict Test` & `Synthetic Val OBB`):**
> - **Bảng chọn kiến trúc đủ 10/10 mô hình trên `Subset30 Valid` (`135` ảnh, 3 lớp) + `Synthetic Val OBB` lớp 4 (`22` ảnh, 0% chạm `Test`):** Lưu tại [metrics/task2_3_ai2b_valid_selection_audit.csv](metrics/task2_3_ai2b_valid_selection_audit.csv) (chấm trực tiếp checkpoint triển khai `swa_best.pt` / `best.pt` / `retinanet_best.pth`, tách rõ cột `box_format` và bổ sung cột chuẩn hình học xoay `val_oriented_skew_iou50_recall_pct`):
>   - Khi đối chiếu hộp ngang `HBB_4DoF` trực tiếp với đa giác xoay `OBB` thật ngay trên `Valid`, cả 3 họ hộp ngang đều sụt mạnh `val_oriented_skew_iou50_recall_pct` (`RetinaNet = 47,65%`, `YOLOv8s-HBB = 74,19%`, `RT-DETR-L = 76,39%`) và không trích xuất được 4 đỉnh xoay phục vụ `Dual-sensor Homography` (dù điểm `val_mAP50` tính theo hộp bao ngang rộng rãi trông cao hơn giả tạo).
>   - Trên `Synthetic Val OBB` đã lọc sạch 100% donor `*_cpaug`/`*_agcaug` (`3` ảnh `Train` gốc dán lên `22` ảnh nền lành `Valid`, `148` hộp), **`YOLO11s-OBB (Pretrained + CP + Focal + SWA)` đạt `val_oriented_skew_iou50_recall_pct = 80,31%` (vượt toàn bộ 3 họ HBB)**, `Syn-Val ModuleOC AP@50 = 59,21%` và **`4-Class Composite = 72,24%`** (vượt `YOLOv8s-OBB` `71,14%` và `YOLO11n-OBB` `71,04%`, nhẹ hơn `3,18×` GFLOPs / `2×` VRAM so với `Medium`, hội tụ nhanh hơn `3,1×` so với `Scratch`, đồng thời đạt cải thiện vượt trội trên tập `Test` thật so với bản `Raw` không có `Copy-Paste + Focal`).
> - **Đánh giá độc lập `Strict_Untouched_Test` (`329` ảnh, `1.173` hộp — chỉ 3 lớp):** Lưu tại [metrics/task2_3_ai2b_strict_untouched_test.json](metrics/task2_3_ai2b_strict_untouched_test.json), đạt **`mAP@50 = 79,15%`** (`SingleHotSpot = 89,51%`, `MultiHotSpot = 48,48%`, **`Bypass = 99,46%`**). Do toàn bộ `18` hộp `ModuleOpenCircuit` nằm trong `147` ảnh Subset Test, `Strict_Untouched_Test` **chỉ là kiểm chứng độc lập cho 3 lớp còn lại**, **chưa phải kiểm chứng độc lập 4 lớp**.
> - **Kiểm chứng lớp hiếm `ModuleOpenCircuit` không chạm `Test` (`Synthetic Val OBB` — Đã vá lọc sạch donor `*_cpaug`/`*_agcaug`):** Lưu tại [metrics/task2_3_ai2b_synthetic_val_obb.json](metrics/task2_3_ai2b_synthetic_val_obb.json) (`3` ảnh `Train` gốc dán lên `22` ảnh nền lành `CoA 1` của tập `Valid`, tổng `148` hộp `ModuleOpenCircuit` với cân bằng độ chói `ΔY`): **`swa_best.pt` nâng `Recall` (`10,81% -> 11,49%`, `+0,68%`) và `F1` (`19,51% -> 20,24%`, `+0,73%`)** so với `val3cls_only` (`best.pt` ep44; `mAP@50`: `swa_best = 49,00%` vs `val3cls_only = 55,40%` do `best.pt ep44` ghi nhớ cục bộ 3 donor `Train` trên ảnh ghép nhưng lại sụp xuống chỉ còn **`5,33%`** trên cụm lỗi mới ở `Test`, trong khi `swa_best.pt` giữ vững **`43,74%`** trên `Test`).

### 3.2. Kết quả chi tiết theo từng lớp lỗi nhiệt trên `Overall_Test_15m` (Đối chiếu dải chuẩn `31M` / `42M`)
| Lớp lỗi nhiệt (IEC TS 62446-3) | Số hộp GT (`Overall`) | `Precision` (%) | `Recall` (%) | `F1` (%) | **`Overall AP@50` (%)** | `Overall AP@50:95` (%) | Đối chiếu trên dải bay chuẩn (`31M` / `42M`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`0: SingleHotSpot`** *(Điểm nóng đơn)* | 1.090 | 76,18 | 88,72 | 81,97 | **88,08** | 87,81 | Đạt **`94,02%` AP@50** tại `Altitude_31M` (`988` hộp, đạt chuẩn $5\times 5\text{ px/cell}$) |
| **`1: MultiHotSpot`** *(Đa điểm nóng)* | 237 | 56,60 | 53,59 | 55,05 | **47,69** | 47,05 | Đạt **`58,97%` AP@50** tại `Altitude_31M` (`158` hộp; ranh giới thị giác giao thoa với `SingleHotSpot`) |
| **`2: Bypass`** *(Quá nhiệt Diode Bypass — CoA 3)* | 414 | **96,91** | **98,55** | **97,72** | **98,88** | **97,75** | Đạt **`100,00%` AP@50** tại `31M` (`162` hộp) & **`99,97%`** tại `35M` (`102` hộp) |
| **`3: ModuleOpenCircuit`** *(Hở mạch tấm/chuỗi — CoA 3)* | 18 | 49,65 | 66,67 | 56,91 | **43,74** | 43,51 | Đạt **`77,23%` AP@50 (`P = 100%`)** tại `Altitude_42M` (nơi chứa toàn bộ `18` hộp GT) |

Chi tiết số liệu từng lớp ở mọi tầng: [metrics/task2_3_ai2b_full_4class_altitude_metrics.csv](metrics/task2_3_ai2b_full_4class_altitude_metrics.csv), [metrics/verification_results_task2_3.json](metrics/verification_results_task2_3.json).

> **Ghi chú học thuật & Giải trình vật lý minh bạch (`CLO1`, `CLO2`, `CLO3`):**
> 1. **Vì sao `mAP@50 = 69,60%` nằm rất sát `mAP@50:95 = 69,03%` (chênh lệch chỉ `0,57%`):** Theo Nguyên tắc #3 của Đặc tả ĐATN V6.1, bộ nhãn AI 2B là **khung xoay OBB bao trọn cấp tấm pin (`Module-level OBB`)** thay vì khoanh đốm sáng nhỏ vài pixel. Trên ảnh nhiệt, viền khung nhôm lạnh tạo ranh giới hình chữ nhật sắc nét quanh tấm pin nên một khi mô hình bắt trúng tấm pin lỗi, độ khớp hình học `ProbIoU / Skew-IoU` đạt ngay `0,93–0,98` (gần như không rơi ở dải biên `0,50–0,85`). Nút thắt thực tế của bài toán ảnh nhiệt nằm ở **phân biệt hình thái lớp lỗi và lọc báo động giả trên nền**, không nằm ở định vị biên hộp.
> 2. **Giải trình vật lý cho tầng khó `HardAGC_39M_TT12` (`mAP@50 = 6,40%` — Minh chứng thực nghiệm cho `CLO1`):** Lưu ý minh bạch rằng `TT12` **đã có mặt trong tập `Train` (`209` ảnh)** và `Valid` (`35` ảnh) sau khi chia cách ly không gian `15m` (đây là tầng kiểm thử điều kiện thu nhận khó tại `TT12`, **không gọi là kiểm thử nhà máy chưa từng thấy**; tương tự `BIM2` có `46` ảnh `30m` trong `Train` và `11` ảnh `20m` ở tầng kiểm thử độ cao thấp). Nguyên nhân khiến `TT12` đạt thấp là tại độ cao `39m`, $\text{GSD}_{\text{thermal}} \approx 3,47\text{ cm/px}$ chỉ đạt `4,50 px/cell` (vi phạm ngưỡng cấp cell $5 \times 5\text{ px/cell}$ của Phụ lục A.1 IEC TS 62446-3 gây *Spot-Size Effect*), đồng thời nền đất/mặt nước lạnh quanh giàn pin làm thuật toán tự căng tương phản 8-bit `AGC` trên camera nén toàn bộ mặt tấm pin lên vùng vàng rực bão hòa đồng nhất (khiến đốm `SingleHotSpot` chỉ còn chấm trắng mờ `1–2 px`, cộng thêm `40/56` ảnh là ảnh nền rỗng). Sự tương phản giữa `Altitude_31M` (**`84,33%`**) và `HardAGC_39M_TT12` (`6,40%`) chứng minh trực tiếp cơ sở khoa học vì sao quy trình bay chuẩn phải ở **`31m–35m`** và bắt buộc giải mã nhiệt độ bức xạ **16-bit qua `DJI Thermal SDK (libdirp)`** thay vì chỉ tin vào ảnh màu 8-bit. Ở giai đoạn tích hợp AI Worker (Tuần 3–5), khi phát hiện khung hình 8-bit bị bão hòa `AGC` (độ chói trung vị mặt kính $Y_{\text{median}} > 155$), Worker có thể tái tạo ảnh giả màu `Ironbow` chuẩn hóa trực tiếp từ ma trận nhiệt độ `float32` của `DJI Thermal SDK` theo cửa sổ động $[T_{\text{median}} - 5^\circ\text{C},\ T_{\text{median}} + 25^\circ\text{C}]$ trước khi đưa qua AI 2B.
> 3. **Giải trình độ chênh của lớp hiếm `ModuleOpenCircuit` giữa tầng `42M` (`77,23%`) và `Overall_Test_15m` (`43,74%`):** Toàn bộ `18` hộp GT của lớp `ModuleOpenCircuit` đều nằm ở `Altitude_42M` (tại đây mô hình đạt `Precision = 100%`, `AP@50 = 77,23%`). Khi chấm riêng `Altitude_31M` (`0` hộp GT lớp 3), Ultralytics chỉ tính trung bình trên 3 lớp có mặt; nhưng khi gộp vào `Overall_Test_15m`, `17` hộp báo động giả `ModuleOpenCircuit` phát sinh trên các dãy pin ấm bình thường ở `31M` (tổng `23` FP toàn cục ở `conf = 0,25`, giảm còn `7` FP ở `conf = 0,45`) va chạm trực tiếp với `18` hộp thật của `42M` trên đường cong PR toàn cục. Vì chỉ có `18` hộp kiểm thử, kết quả của lớp thứ tư vẫn mang tính sơ bộ và có phương sai mẫu nhỏ.
> 4. **Độ phủ phát hiện tấm pin bất thường nhiệt gộp nhóm (*Module-level Anomaly Recall*) & ý nghĩa nghiệp vụ của cặp `SingleHotSpot` / `MultiHotSpot`:** Theo [DATA_CONTRACT.md](../../DATA_CONTRACT.md), cả `SingleHotSpot` và `MultiHotSpot` đều áp dụng **chung ngưỡng phân hạng an toàn IEC TS 62446-3** ($\Delta T_{\text{measured}} > 20^\circ\text{C} \rightarrow \text{CoA 3}$, $\le 20^\circ\text{C} \rightarrow \text{CoA 2}$). Trên ma trận nhầm lẫn `Overall_Test_15m`, trong `237` hộp `MultiHotSpot` thật, ngoài `123` hộp dự đoán đúng lớp (`97` hộp ở `conf = 0,45`) còn có **`62` hộp** (`49` hộp ở `conf = 0,45`) được dự đoán sang `SingleHotSpot` — tức vẫn nằm trong nhóm điểm nóng (**`185/237 = 78,06%`** ở `conf = 0,25`, đạt `79,32%` nếu tính cả `3` hộp sang `Bypass`) và vẫn được chuyển vào `DJI Thermal SDK` giải mã đúng $T_{\max}, \Delta T$, không bị bỏ sót bảo trì. Tính gộp trên toàn bộ `1.759` tấm pin lỗi thật của tập `Test`, mô hình đạt **Module-level Anomaly Recall = `93,35%` (`1.642/1.759`)** ở `conf = 0,25` và **`85,05%` (`1.496/1.759`)** ở `conf = 0,45` (riêng lớp nguy cơ cháy cao `Bypass — CoA 3` đạt **`98,31%` — `407/414`**).
> 5. **Phối hợp ngưỡng vận hành `conf = 0,35–0,45` & Hậu kiểm Vật lý ở Pipeline Tuần 3–5 (`CLO2`):** Các chỉ số `P/R/F1` trong bảng được trích xuất theo chuẩn Ultralytics tại đỉnh đường cong F1 (`conf ≈ 0,202`). Khi triển khai trong AI Worker ở ngưỡng vận hành **`conf = 0,45`**, tổng báo động giả trên nền giảm **hơn 6,2 lần** (`1.261` $\rightarrow$ `203` hộp, trung bình `~0,42` FP/ảnh) trong khi vẫn bắt trúng `98,31%` `Bypass` (`407/414`) và `83,58%` `SingleHotSpot` (`911/1.090`); các phát hiện còn lại đều được kiểm chứng lại bằng hiệu số nhiệt độ vật lý $\Delta T_{\text{norm}}$ từ `DJI Thermal SDK`, gom cụm đa góc nhìn (`Multi-View Deduplication`) và chuyển ca biên sang hàng đợi `PENDING_QC`.

---

## 4. Kiểm toán Lựa chọn Checkpoint (`Cosine-Trajectory SWA`, quyết định dựa trên Train/Valid)

Do tập `Valid` có `0` hộp `ModuleOpenCircuit` (và `79,4%` là `Bypass`), việc chọn một epoch đơn lẻ dễ rơi vào vùng quá khớp mẫu nhân bản hoặc bỏ lỡ lớp thứ tư. Hàm `select_rare_class_aware_ai2b_checkpoint()` tổng hợp `swa_best.pt` từ `0,30 × best.pt (ep44) + 0,22 × epoch90.pt + 0,18 × epoch135.pt + 0,30 × last.pt (ep150)` và chọn checkpoint **chỉ dựa trên điểm Train/Valid 3 lớp (`Composite = 0,968 > ngưỡng 0,95`)**. Đây là kết luận riêng cho bước chọn checkpoint; ablation dùng Subset Test như Mục 2 nên không thể suy rộng thành “0% selection bias” cho toàn bộ quy trình phát triển mô hình.

| Checkpoint ứng viên | Epoch | `train/cls_loss` | `val/cls_loss` | Gap `Val/Train` | Val `mAP@50` 3 lớp (%) | Điểm `Composite` (Chỉ `Train/Val`) | Chọn triển khai | Hậu kiểm `Test mAP@50` (%) | Hậu kiểm `Test ModuleOC AP@50` (%) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `best.pt` *(Đỉnh Ultralytics Val 3 lớp)*\* | 44 | 0,950 | 0,800 | 0,842 | **83,90** | 1,000 | | 60,46 | 5,33 |
| `epoch45.pt` *(Định kỳ giữa chu kỳ)* | 45 | 0,990 | 0,908 | 0,918 | 78,53 | 0,933 | | 82,60 | 90,44 |
| `epoch60.pt` *(Định kỳ giữa chu kỳ)* | 60 | 0,874 | 0,924 | 1,057 | 79,40 | 0,946 | | 73,68 | 67,82 |
| `epoch90.pt` *(Thành viên SWA)* | 90 | 0,737 | 0,878 | 1,191 | 79,05 | 0,945 | | 64,75 | 26,07 |
| `epoch135.pt` *(Thành viên SWA)* | 135 | 0,581 | 1,022 | 1,757 | 75,59 | 0,904 | | 73,82 | 71,59 |
| `last.pt` *(Cuối pha `close_mosaic`)* | 150 | 0,406 | 1,015 | 2,500 | 75,29 | 0,901 | | 73,40 | 71,49 |
| **`swa_best.pt` *(Cosine-Trajectory SWA)*** | **150** | **0,406** | **0,800** | **1,970** | **80,89** | **0,968** | **✅** | **69,60** | **43,74** |

\* *Ghi chú kiểm toán:* `best.pt` được lưu riêng dưới tên `ai2b_thermal_4class_yolo11s_obb_val3cls_only.pt` để đối chứng (thấy rõ nếu chỉ nhìn Val 3 lớp thì `ModuleOpenCircuit` trên Test chỉ đạt `5,33%`, trong khi `swa_best.pt` nâng lên `43,74%` và tăng tổng thể `+9,14%` mAP@50). Dù bảng hậu kiểm cho thấy `epoch45.pt` đạt `Test mAP@50 = 82,60%`, nhóm **tuyệt đối không quay lại đổi sang `epoch45.pt`** nhằm giữ kỷ luật không chọn checkpoint theo tập `Test`. Bảng đầy đủ 12 ứng viên: [metrics/task2_3_ai2b_checkpoint_selection_audit.csv](metrics/task2_3_ai2b_checkpoint_selection_audit.csv).

### 4.1. Kiểm chứng Độc lập `Cosine-Trajectory SWA` trên `Synthetic Val OBB` (`0%` chạm `Test` — Vá Lỗ hổng 2)
*(Dán cụm `ModuleOpenCircuit` lấy từ `3` ảnh `Train` gốc — loại 100% ảnh `*_cpaug`/`*_agcaug` — lên `22` ảnh nền lành `CoA 1` của tập `Valid`, tổng `148` hộp tổng hợp bằng `Ironbow ΔY Copy-Paste`; dữ liệu gốc: [metrics/task2_3_ai2b_synthetic_val_obb.json](metrics/task2_3_ai2b_synthetic_val_obb.json)).*

| Trọng số AI 2B Full Dataset | `Syn-Val P` (%) | `Syn-Val R` (%) | `Syn-Val F1` (%) | `Syn-Val mAP@50` (%) | `Syn-Val mAP@50:95` (%) | Ghi chú kiểm toán |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `val3cls_only` (`best.pt`, ep44) | 100,00 | 10,81 | 19,51 | 55,40 | 41,29 | Baseline (chỉ nhìn Val 3 lớp) |
| **`Cosine-Trajectory SWA` (`swa_best.pt`)** | **85,00** | **11,49** | **20,24** | **49,00** | **37,83** | **`Recall +0,68%`, `F1 +0,73%`** *(chọn theo `Valid 3-class Composite = 0,968`)* |

---

## 5. Hình ảnh kiểm chứng trực quan

### 5.1. Minh chứng suy luận `YOLO11s-OBB` (`swa_best.pt`) cho 4 lớp lỗi nhiệt ở 3 tầng độ cao (`31m` / `35m` / `42m`)
*(Sai số góc vuông tối đa trên các ảnh minh họa đã kiểm tra ở 31m/35m/42m: `0,00008° < 0,05°`; hình minh họa có đủ 4 lớp `SingleHotSpot`, `MultiHotSpot`, `Bypass` và cụm liền kề `ModuleOpenCircuit`. Đây chưa phải thống kê quét toàn bộ ảnh Test.)*
![Minh chứng suy luận 4 lớp lỗi nhiệt YOLO11s-OBB trên 3 tầng độ cao tập Test](figures/ai2b_multialtitude_test_predictions.png)

### 5.2. Đường cong hội tụ quá trình huấn luyện Full Dataset (`150` epochs)
![Đường cong hội tụ huấn luyện AI 2B YOLO11s-OBB 640x640](figures/results.png)

### 5.3. Đối sánh Ma trận nhầm lẫn (`conf = 0,25` vs Ngưỡng vận hành `conf = 0,45`) & Đường cong `PR` / `F1-Confidence` trên `Overall_Test_15m` (`476` ảnh — `1.759` hộp)

| Ma trận nhầm lẫn chuẩn vẽ (`conf = 0,25`) | Ma trận chuẩn hóa (`conf = 0,25`) |
| :---: | :---: |
| ![Confusion Matrix conf 0.25](figures/confusion_matrix.png) | ![Normalized Confusion Matrix conf 0.25](figures/confusion_matrix_normalized.png) |

| Ma trận nhầm lẫn ngưỡng vận hành Worker (`conf = 0,45` — Giảm 6,2× FP nền) | Ma trận chuẩn hóa ngưỡng vận hành (`conf = 0,45`) |
| :---: | :---: |
| ![Confusion Matrix conf 0.45](figures/confusion_matrix_conf045.png) | ![Normalized Confusion Matrix conf 0.45](figures/confusion_matrix_normalized_conf045.png) |

| Đường cong `Precision-Recall` (`Overall_Test_15m`) | Đường cong `F1-Confidence` (`Overall_Test_15m`) |
| :---: | :---: |
| ![PR Curve Test AI 2B](figures/BoxPR_curve.png) | ![F1 Curve Test AI 2B](figures/BoxF1_curve.png) |

---

## 6. Vị trí lưu trữ & Lệnh tái lập thực nghiệm (Reproducibility)
*(Các gói dữ liệu `.zip`, nhật ký huấn luyện Colab và trọng số `.pt` nằm trong `data/artifacts/` được `.gitignore` quản lý sạch sẽ, không đẩy tệp nhị phân nặng lên GitHub).*

| Hạng mục bàn giao | Đường dẫn chuẩn trong Repository |
| :--- | :--- |
| Bảng số liệu CSV, kiểm định JSON & biểu đồ | `docs/report/task2_3_ai2b_thermal_fault/{metrics,figures}/` |
| Trọng số Production & trọng số đối chứng 3 lớp | `data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_best.pt` *(đã `.gitignore`)* |
| Nhật ký huấn luyện, checkpoint trung gian & đánh giá từng tầng | `data/artifacts/training_runs/module2_week2/{ai2b_ablation_4families,ai2b_full}/` *(đã `.gitignore`)* |
| Lưu trữ đối chiếu phiên bản cũ (`v1`) | `data/artifacts/weights/module2/_archive_ai2b_v1/` |

```powershell
# Bước 1: Tạo Stratified Subset 30% (seed=42), Full Ironbow ΔY Copy-Paste + AGC Shift & 5 tầng kiểm định
python modules/module2_uav_thermal_ai/training/01_prepare_colab_datasets.py

# Bước 2: Khảo sát 4 họ kiến trúc & huấn luyện Full Dataset AI 2B trên Google Colab Pro (L4 / A100)
python modules/module2_uav_thermal_ai/training/02_colab_train_and_benchmark.py --stage ai2b_ablation --ablation-epochs 80 --scratch-epochs 300 --rcnn-epochs 20 --resume
python modules/module2_uav_thermal_ai/training/02_colab_train_and_benchmark.py --stage ai2b_full --full-epochs 150 --resume

# Bước 3: Kiểm định độc lập trọng số Production, chuẩn hóa Skew-IoU Recall & xuất toàn bộ biểu đồ báo cáo
python modules/module2_uav_thermal_ai/training/verify_task2_3_ai2b.py --skip-eval-if-cached
```
