# Đầu việc 2.2 (Module 2 — AI 2A): Khảo sát 4 Họ Kiến trúc & Huấn luyện Mô hình Nhận diện Tấm pin trên Ảnh lẻ RGB (`1024×1024`, `P=K`)

## 1. Tóm tắt kết quả thực hiện & Trọng số bàn giao Production
- **Tuân thủ Nguyên tắc #1 Đặc tả ĐATN V6.1 (`0%` kế thừa `.pt`/`.csv` cũ; chia Train/Valid/Test theo đệm không gian `15m`):**
  - Huấn luyện mới hoàn toàn trên bộ dữ liệu ảnh lẻ RGB đã kiểm chuẩn khử méo ống kính `DewarpData` (`(W/2, H/2)` + `cv2.undistortPoints(..., P=K)`) và chia tập theo dải đệm cách ly không gian **`15m`** từ [Đầu việc 1.4](../task1_4_rgb_split_dewarp/README.md):
    - **Tập đầy đủ (`Full 15m Split` — `966` ảnh):** `Train = 577` ảnh (`222.395` tấm pin hợp lệ sau lọc hộp suy biến `< 0,004`), `Valid = 145` ảnh (`66.654` tấm pin), `Test = 244` ảnh (`93.799` tấm pin trên 3 nhà máy `TN19`, `TNDL`, `BIM2`).
    - **Tập con đại diện phân tầng (`Stratified Subset 30%`, cố định `seed=42` — `290` ảnh):** `Train = 173` ảnh (`66.844` hộp gốc trong `colab_dataset_summary.json`, còn **`66.452` hộp hợp lệ** sau khi Ultralytics lọc hộp suy biến `< 0,004`), `Valid = 44` ảnh (`20.160` tấm pin), `Test = 73` ảnh (`28.082` tấm pin). Lưu ý phạm vi: bộ nhãn ảnh lẻ RGB (`Datasethaslabel`) hiện phủ **03 nhà máy (`TN19`, `TNDL`, `BIM2`)**, **chưa bao gồm `TT12`**.
  - **Đánh giá chuẩn hóa sau Vá Lỗ hổng 1 (`Đầu việc 4.2B`):** Quyết định chọn kiến trúc `YOLO11s-OBB` đã được xác thực lại **100% trên tập `Subset30 Valid` (`44` ảnh, `20.160` tấm — đủ 9/9 mô hình ở Mục 2.2)** không chạm `Test`, đồng thời bổ sung dòng **`Strict_Untouched_Test` (`171` ảnh độc lập tuyệt đối, `65.717` tấm)** ở Mục 3 (`F1 = 98,66%`, `mAP@50 = 99,46%`, `mAP@50:95 = 98,05%`) và bảng đối chiếu số liệu công bố ngoài mạng (Tầng 1 Chương 2) tại [benchmark_cong_bo_ngoai_mang_va_nguon_bai_bao.md](../task4_2b_methodology_patch/benchmark_cong_bo_ngoai_mang_va_nguon_bai_bao.md).
- **Giải quyết triệt để bài toán vật thể dày đặc (`~385–642` tấm pin/ảnh) & bảo toàn góc vuông `90°` OBB:**
  - Nâng trần hậu xử lý **`max_det = 1000`** (vì `100%` ảnh Valid Subset30 và `93,8%` ảnh Valid Full vượt ngưỡng mặc định `300` của YOLO; khi ghép `Mosaic` số hộp lên tới `~1.800` hộp/ảnh).
  - Khóa cứng hai tham số cấm **`shear = 0.0`** và **`perspective = 0.0`**, đảm bảo toàn bộ hộp dự đoán OBB giữ góc vuông chuẩn xác (sai số góc vuông tối đa kiểm định thực tế **`< 0,001°`**).
- **Trọng số bàn giao Production (`YOLO11s-OBB` + `ProbIoU Loss`):**
  - Đường dẫn: `data/artifacts/weights/module2/ai2a_rgb_panel_yolo11s_obb_best.pt` (`18,91 MiB` / `19,83 MB`, FP16, `9,71M` tham số, `22,53 GFLOPs @640` / **`57,69 GFLOPs @1024`** — ngoại suy `(1024/640)²` từ `22,53G`; chênh `0,79G` so với `58,48G` đo trực tiếp của AI 1 do khác phiên bản `Ultralytics`/`thop`).
  - Hội tụ tối ưu tại **Epoch `111 / 146`** (`val/angle_loss = 0,0013`), đạt trên Full Test theo split không gian (`244` ảnh, `93.799` tấm pin; có 73 ảnh đã dùng trong ablation): **`Precision = 98,67%`**, **`Recall = 98,99%`**, **`F1 = 98,83%`**, **`mAP@50 = 98,98%`**, **`mAP@50:95 = 96,85%`**, tốc độ suy luận **`8,64 ms/ảnh`** trên GPU `NVIDIA L4 (24GB)`.

---

## 2. Khảo sát đối sánh 04 Họ Kiến trúc & 02 Chế độ Khởi tạo (`Stratified Subset 30%`, `1024×1024`)

Thực nghiệm chạy đồng nhất trên **Google Colab Pro (`NVIDIA L4 24GB VRAM`, `53GB System RAM`, `seed=42`, `cache='disk'`)**. Để tránh ngộ nhận khi đối sánh mức ngốn VRAM giữa các kiến trúc có giới hạn bộ nhớ khác nhau trên mật độ `~400` vật thể/ảnh, bảng dưới đây ghi nhận đồng thời cả **Tổng VRAM đỉnh (`Peak VRAM`)** kèm **`batch_size`** và **VRAM quy chuẩn trên mỗi ảnh (`VRAM / ảnh`)**:

| Họ kiến trúc & Mô hình thực nghiệm | Biểu diễn hộp | Tham số (`M`) | `GFLOPs` `@640` / `@1024` | `Batch` | Peak VRAM (`GB`) | **VRAM / ảnh (`GB/ảnh`)** | Suy luận (`ms/ảnh`) | `P` (%) | `R` (%) | `F1` (%) | Native `mAP@50` (%) | **Oriented `Skew-IoU@50` Recall (%)** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Họ 1:** `YOLOv8s-HBB` *(Hộp ngang không xoay)* | HBB (4-DoF) | 11,14 | 28,65 / 73,34 | 8 | 9,21 | 1,15 | 8,21 | 99,12 | 99,20 | 99,16 | 98,98 | **96,96** *(Tụt -2,38%)* |
| **Họ 2:** `Faster R-CNN R50-FPN v2` *(2-Stage)* | Anchor HBB | 43,26 | 109,40 / **280,00** | **1** | 5,23 | **5,23** | **57,77** | 99,63 | 93,81 | 96,63 | 93,03 | **91,51** |
| **Họ 2:** `RetinaNet R50-FPN v2` *(Dense Anchor)* | Anchor HBB | 36,35 | 80,10 / **205,00** | **1** | 4,17 | **4,17** | **30,30** | 99,68 | 71,76 | 83,45 | 71,20 | **70,57** |
| **Họ 3:** `RT-DETR-L` *(Transformer — Trần 300 queries)* | HBB (4-DoF) | 32,81 | 107,99 / **271,10** | 4 | 6,78 | 1,70 | **34,74** | 93,63 | **70,69** | 80,56 | 69,34 | **68,18** *(Bão hòa trần 300)* |
| **Họ 4:** `YOLO11s-OBB` *(Pure Scratch `300ep` + Cosine LR)* | OBB (5-DoF ProbIoU) | 9,71 | 22,53 / 57,69 | 8 | 9,77 | 1,22 | 9,52 | 98,56 | 99,11 | 98,83 | **98,97** | **99,11** |
| **Họ 4:** `YOLOv8s-OBB` *(Pretrained Backbone)* | OBB (5-DoF ProbIoU) | 11,42 | 29,63 / 75,86 | 8 | 9,22 | 1,15 | 8,45 | 98,83 | 99,23 | 99,03 | 98,96 | 99,23 |
| **Họ 4:** `YOLO11n-OBB` *(Pretrained — Nano)* | OBB (5-DoF ProbIoU) | 2,66 | 6,69 / 17,12 | 8 | 7,73 | 0,97 | 4,34 | 98,79 | 98,92 | 98,85 | 98,96 | 98,92 |
| **Họ 4:** **`YOLO11s-OBB` *(Pretrained — ĐỀ XUẤT)*** | **OBB (5-DoF ProbIoU)** | **9,71** | **22,53 / 57,69** | **8** | **9,91** | **1,24** | **9,10** | **98,54** | **99,34** | **98,94** | **98,97** | **99,34** |
| **Họ 4:** `YOLO11m-OBB` *(Pretrained — Medium)* | OBB (5-DoF ProbIoU) | 20,90 | 71,88 / 184,02 | 8 | 14,69 | 1,84 | 21,86 | 98,54 | 99,47 | 99,00 | 98,98 | 99,47 |

Chi tiết số liệu gốc: [metrics/task2_2_ai2a_4families_and_init_ablation.csv](metrics/task2_2_ai2a_4families_and_init_ablation.csv).

### 2.1. Bảng Kiểm toán Chọn Kiến trúc 100% trên Tập `Subset30 Valid` (`44` ảnh, `20.160` tấm — Vá Lỗ hổng 1)
*(Đủ `9/9` mô hình qua cả 4 họ, trích xuất/chấm trực tiếp từ các trọng số `.pt`/`.pth` đã lưu bằng [03_eval_valid_and_strict_test_4_2b.py](../../../modules/module2_uav_thermal_ai/training/03_eval_valid_and_strict_test_4_2b.py) — tuyệt đối không dùng tập `Test` để chọn mô hình).*

| Mô hình (4 Họ kiến trúc) | Biểu diễn hộp | Checkpoint | Best Epoch | `Val P` (%) | `Val R` (%) | `Val F1` (%) | **`Val mAP@50` (%)** | **`Val mAP@50:95` (%)** | **Oriented `Skew-IoU@50` Recall (%)** |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `fam1_yolov8s_hbb` | HBB (4-DoF) | `best.pt` | 67 | 99,22 | 99,16 | 99,19 | 98,98 | 93,28 | 99,31 |
| `fam2_faster_rcnn` | HBB (4-DoF) | `faster_rcnn_best.pth` | 20 | 99,90 | 92,45 | 96,03 | 92,06 | — | 92,34 |
| `fam2_retinanet` | HBB (4-DoF) | `retinanet_best.pth` | 20 | 99,96 | 69,89 | 82,26 | 69,29 | — | 69,86 |
| `fam3_rtdetr_l` *(Trần 300 queries)* | HBB (4-DoF) | `best.pt` | 11 | 98,11 | 64,05 | 77,50 | 64,00 | 58,68 | 63,93 |
| `fam4_y11n_obb_pretrained` | OBB (5-DoF) | `best.pt` | 58 | 98,65 | 99,44 | 99,05 | 98,99 | 94,70 | 99,44 |
| **`fam4_y11s_obb_pretrained` (ĐỀ XUẤT)** | **OBB (5-DoF)** | **`best.pt`** | **53** | **98,61** | **99,56** | **99,08** | **98,98** | **95,39** | **99,56** |
| `fam4_y11s_obb_scratch300` | OBB (5-DoF) | `best.pt` | 213 | 98,85 | 99,23 | 99,04 | 98,98 | 95,87 | 99,23 |
| `fam4_yv8s_obb_pretrained` | OBB (5-DoF) | `best.pt` | 80 | 98,81 | 99,36 | 99,08 | 98,99 | 94,17 | 99,36 |
| `fam4_y11m_obb_pretrained` | OBB (5-DoF) | `best.pt` | 58 | 98,94 | 99,35 | 99,15 | 98,99 | 95,67 | 99,35 |

Chi tiết CSV kiểm toán `Valid`: [metrics/task2_2_ai2a_valid_selection_audit.csv](metrics/task2_2_ai2a_valid_selection_audit.csv).

![Biểu đồ khảo sát đối sánh 4 họ mô hình và 2 chế độ khởi tạo AI 2A](figures/ai2a_4families_benchmark_chart.png)

### Phân tích 04 luận điểm bảo vệ trước Hội đồng (Bám sát Mục 4.2 Đặc tả V6.1 & `CLO3`)
1. **Chứng minh thực nghiệm sự bão hòa của Họ 3 (`RT-DETR-L` Transformer):** Kiến trúc DETR giới hạn cứng `300 object queries` ở tầng Decoder. Khi khung ảnh UAV `1024×1024` chứa trung bình `385–460` tấm pin (cực đại `634` tấm), `RT-DETR-L` bỏ sót hàng loạt tấm pin dù tốn tới **`271,10 GFLOPs`**, kéo `Recall` sụt thảm xuống **`70,69%`** (`Oriented Skew-IoU@50 Recall = 68,18%`) và chậm gấp `3,8` lần (`34,74 ms/ảnh`).
2. **Chứng minh chi phí phần cứng đắt đỏ của Họ 2 (`Faster R-CNN` & `RetinaNet`):** Trên mật độ dày đặc, tầng sinh vùng đề xuất RPN (`2.000` proposals) và mạng Anchor đặc ngốn **`4,17 – 5,23 GB VRAM` ngay ở `batch = 1`** (tức **`4,17 – 5,23 GB/ảnh`**, cao gấp **`3,4 – 4,2` lần** mức `1,24 GB/ảnh` ở `batch = 8` của `YOLO11s-OBB`; nếu chạy cùng `batch = 8` sẽ vượt quá `24 GB VRAM`), đồng thời chi phí tính toán vọt lên **`205 – 280 GFLOPs`** và độ trễ **`30,30 – 57,77 ms/ảnh`** (chậm hơn `3,3 – 6,3` lần).
3. **Chứng minh giới hạn hình học của Họ 1 (`YOLOv8s-HBB` không xoay):** Dù các dải bay tại `TN19` có hướng bay gần vuông góc trục Đông–Tây giúp hộp ngang vẫn khớp tạm trên dãy thẳng, khi đối chiếu `Skew-IoU ≥ 0.50` với đa giác nghiêng thật trên toàn tập Test (gồm cả các dải bay góc nghiêng tại `BIM2`), `Recall` của HBB sụt từ **`99,34%` xuống `96,96%`** (`-2,38%`, tương đương lệch/mất hơn `2.200` tấm pin trên tập Test). Quan trọng hơn, HBB hoàn toàn không cung cấp góc phương vị `θ` và thứ tự 4 đỉnh định hướng `(TL, TR, BR, BL)` cần thiết cho phép chiếu `8-DoF DLT Homography` ở Tuần 3–4.
4. **Đối chứng minh bạch `Pure Scratch (300 epochs)` vs `Pretrained Backbone` & Lựa chọn cỡ mạng `Small`:**
   - Khi khởi tạo ngẫu nhiên hoàn toàn (`weights=None`, `300 epochs` + `Cosine Annealing LR` + `Warm-up 5ep`), `YOLO11s-OBB` tự hội tụ ở Epoch `213` và đạt **`98,97%` mAP@50** (`Recall = 99,11%`), cho thấy mô hình có thể học từ bộ dữ liệu tự xây dựng mà không cần khởi tạo từ backbone pretrained. *(Lưu ý phạm vi: đối chứng `Random Init vs Pretrained` hiện chỉ chạy trên cỡ mạng **`YOLO11s-OBB`**, chưa chạy cặp tương ứng cho `Nano` và `Medium`.)*
   - Khi khởi tạo từ `Pretrained Backbone` công khai của Ultralytics, mô hình hội tụ nhanh gấp **4 lần** (đạt đỉnh ở Epoch `53`, tốn `0,25h` thay vì `0,88h`) và nâng `Recall` lên **`99,34%`**.
   - So với `YOLOv8s-OBB` (`75,86 GFLOPs`) và `YOLO11m-OBB` (`184,02 GFLOPs`, `21,86 ms/ảnh`, `14,69 GB VRAM`), **`YOLO11s-OBB`** (`57,69 GFLOPs`, `9,10 ms/ảnh`, `9,91 GB VRAM`) giảm **24% GFLOPs** so với thế hệ `v8` và nhẹ hơn **3,19 lần** so với bản `Medium` trong khi chỉ số `mAP@50` chênh lệch vỏn vẹn `0,01%`.

---

## 3. Kết quả Huấn luyện Full Dataset (`1024×1024`) & Đánh giá Đa Tầng Độ cao (`31m / 35m / 42m`)

| Tầng đánh giá (`Eval Tier`) | Số ảnh | Số hộp GT | `GFLOPs @1024` | Train VRAM (`batch=8`) | Suy luận (`ms/ảnh`) | `Precision` (%) | `Recall` (%) | `F1` (%) | **`mAP@50` (%)** | **`mAP@50:95` (%)** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`All_Test_15m`** *(Thực địa gộp 3 nhà máy)* | **244** | **93.799** | **57,69** | **10,20 GB** (`1,28G/ảnh`) | **8,64** | **98,67** | **98,99** | **98,83** | **98,98** | **96,85** |
| **`Tier_31m_Real`** *(Thực địa `TN19` / `TNDL` / `BIM2`)* | 185 | 68.669 | 57,69 | 10,20 GB (`1,28G/ảnh`) | 8,90 | **99,06** | **99,15** | **99,10** | **98,99** | **97,13** |
| **`Tier_35m_Real`** *(Thực địa `TNDL` 35m)* | 59 | 25.130 | 57,69 | 10,20 GB (`1,28G/ảnh`) | 9,02 | 97,61 | 98,54 | 98,07 | **98,93** | **95,70** |
| **`Tier_42m_GSD_Scaled`** *(Mô phỏng `scale=31/42`)* | 47 | 15.280 | 57,69 | 10,20 GB (`1,28G/ảnh`) | 8,84 | **99,35** | **98,55** | **98,95** | **98,98** | **96,39** |
| **`Strict_Untouched_Test`** *(Đầu việc `4.2B` — `244 - 73` ảnh chưa từng tham gia Subset 30%)*\* | **171** | **65.717** | 57,69 | 10,20 GB (`1,28G/ảnh`) | CPU `8.3` | **98,41** | **98,92** | **98,66** | **99,46**\* | **98,05**\* |

> **Ghi chú bổ sung Đầu việc `4.2B` (Vá Lỗ hổng Phương pháp luận #1 — `Valid -> Strict Test`):**
> - **Xác thực chọn kiến trúc trên tập `Subset30 Valid` (`44` ảnh, `20.160` tấm — đủ 9/9 mô hình qua cả 4 họ):** Bảng tại [metrics/task2_2_ai2a_valid_selection_audit.csv](metrics/task2_2_ai2a_valid_selection_audit.csv) (gồm cả chấm trực tiếp checkpoint TorchVision `.pth` và đối chiếu `val_oriented_skew_iou50_recall_pct`) khẳng định ngay trên `Valid`, `RetinaNet` chỉ đạt `Val mAP@50 = 69,29%`, `RT-DETR-L` sụt `Val Recall = 64,05%` (`mAP@50 = 64,00%`), `Faster R-CNN` đạt `92,06%`, trong khi **`YOLO11s-OBB (Pretrained)` đạt `Val Recall = 99,56%` cao nhất toàn bảng** (`Val mAP@50 = 98,98%`, `Val mAP@50:95 = 95,39%`, hội tụ tại Epoch `53` so với `213` của Scratch và nhẹ hơn `3,19×` so với bản `Medium`).
> - **Hậu kiểm độc lập `Strict_Untouched_Test` (`171` ảnh, `65.717` tấm):** Lưu tại [metrics/task2_2_ai2a_strict_untouched_test.json](metrics/task2_2_ai2a_strict_untouched_test.json), đạt `Precision = 98,41%`, `Recall = 98,92%`, `F1 = 98,66%` (`*`chấm cục bộ trên `Ultralytics 8.3.163` theo quy ước nối mút `R=1.0` như Ghi chú #2 bên dưới), chứng minh không có hiện tượng ảo hóa hiệu năng do 73 ảnh Subset Test.

> **Ghi chú học thuật minh bạch:**
> 1. **Về tầng `Tier_42m_GSD_Scaled` (Mô phỏng — không phải bay thật 42m):** Do bộ nhãn OBB ảnh lẻ RGB gốc (`Datasethaslabel`) chỉ thu thập trên **3 nhà máy (`TN19`, `TNDL`, `BIM2` — thiếu `TT12`)** ở hai dải bay thật `30–31m` và `35m` (trong khi bộ ảnh nhiệt ở Đầu việc 2.3 có đủ ảnh thực tế ở `31m`, `35m`, `42m`), kịch bản [01_prepare_colab_datasets.py](../../../modules/module2_uav_thermal_ai/training/01_prepare_colab_datasets.py) đã sinh tập kiểm thử tương đương độ phân giải `42m` bằng phép thu phóng đẳng hướng `scale = 31 / 42 = 0,7381` (giữ nguyên tỉ lệ khung hình và ma trận `P=K`) từ `47` ảnh chụp thẳng đứng Nadir tại `TN19 31m` thuộc tập `Test` (`15.280` tấm pin). Vì đây là tầng mô phỏng scale, **không gọi bảng này là kiểm thử đủ 3 độ cao bay thực địa**. Ngay cả khi chưa từng nhìn thấy tỷ lệ thu nhỏ tương đương `42m` lúc train (`scale = 0,25` chỉ quét `[0,75; 1,25]`), `YOLO11s-OBB` vẫn bảo toàn **`Precision = 99,35%`**, **`Recall = 98,55%`** và **`mAP@50 = 98,98%`** (`mAP@50:95 = 96,39%`).
> 2. **Về quy ước tích phân AP 101 điểm giữa hai phiên bản Ultralytics:** Các chỉ số `All_Test_15m` (`mAP@50 = 98,98%`) trong bảng CSV được trích xuất trực tiếp từ phiên chạy GPU trên Google Colab (`Ultralytics 8.4.224`, chuẩn hóa trần tích phân recall `98,98%`); khi kết xuất lại đồ thị đường cong PR và chấm `Strict_Untouched_Test` (`171` ảnh) trên máy cục bộ (`Ultralytics 8.3.163`), `Precision` và `Recall` khớp rất sát (`98,41% / 98,92%`), còn diện tích dưới đường cong PR hiển thị cao hơn (`99,46%` / `0.995`) theo quy ước nối mút `R=1.0` của bản `8.3` — **không so sánh trực tiếp con số `99,46%` (`8.3.163`) với `98,98%` (`8.4.224`)**.

Chi tiết số liệu: [metrics/task2_2_ai2a_full_altitude_metrics.csv](metrics/task2_2_ai2a_full_altitude_metrics.csv), [metrics/verification_results_task2_2.json](metrics/verification_results_task2_2.json).

---

## 4. Hình ảnh kiểm chứng trực quan

### 4.1. Minh chứng suy luận `YOLO11s-OBB` trên tập `Test` ở cả 3 tầng độ cao (`31m` / `35m` / `42m`)
*(Sai số góc vuông tối đa trên toàn bộ đa giác dự đoán: `0,00056° < 0,05°`; tại rìa ảnh mô hình nhận diện được cả các tấm pin khuất một phần ở mép khung hình mà người gán nhãn bỏ qua).*
![Minh chứng suy luận YOLO11s-OBB trên 3 tầng độ cao tập Test](figures/ai2a_multialtitude_test_predictions.png)

### 4.2. Đường cong hội tụ quá trình huấn luyện Full Dataset (`146` epochs, hội tụ đỉnh tại Epoch `111`)
![Đường cong hội tụ huấn luyện AI 2A YOLO11s-OBB 1024x1024](figures/results.png)

### 4.3. Ma trận nhầm lẫn & Đường cong `PR` / `F1-Confidence` trên Full Test theo split không gian (`244` ảnh — `93.799` tấm pin; gồm 73 ảnh đã dùng trong ablation)
*(Bắt trúng **`93.579 / 93.799` tấm pin = `99,77%`**, chỉ bỏ sót `220` tấm `= 0,23%` trên toàn bộ `244` khung hình mật độ cao; đường cong F1 phẳng rộng đạt `0,99` quanh ngưỡng tối ưu `conf = 0,532`. Lưu ý cột `True = background` (`5.730`) xuất hiện do Ultralytics mặc định vẽ ma trận nhầm lẫn ở ngưỡng thấp `conf = 0,25` và mô hình phát hiện đúng cả các tấm pin bị cắt dở ở mép khung hình chưa được gán nhãn trong GT).*

| Ma trận nhầm lẫn tuyệt đối (`Test Set`: `93.799` tấm) | Đường cong `Precision-Recall` (`Test Set`) | Đường cong `F1-Confidence` (`Test Set`) |
| :---: | :---: | :---: |
| ![Confusion Matrix Test AI 2A](figures/confusion_matrix.png) | ![PR Curve Test AI 2A](figures/BoxPR_curve.png) | ![F1 Curve Test AI 2A](figures/BoxF1_curve.png) |

---

## 5. Lệnh tái lập thực nghiệm (Reproducibility)
*(Bộ ảnh đóng gói `.zip` và trọng số `.pt` nằm trong `data/artifacts/` được `.gitignore` quản lý sạch sẽ, không đẩy tệp nhị phân nặng lên GitHub).*

```powershell
# Bước 1: Chuẩn bị bộ dữ liệu Stratified Subset 30% (seed=42) & Full 15m Split (kèm tập kiểm định 31m/35m/42m)
python modules/module2_uav_thermal_ai/training/01_prepare_colab_datasets.py

# Bước 2: Chạy khảo sát 4 họ kiến trúc & huấn luyện Full Dataset trên Google Colab Pro (L4 / A100)
python modules/module2_uav_thermal_ai/training/02_colab_train_and_benchmark.py --stage ai2a_ablation --ablation-epochs 80 --scratch-epochs 300 --rcnn-epochs 20 --resume
python modules/module2_uav_thermal_ai/training/02_colab_train_and_benchmark.py --stage ai2a_full --full-epochs 150 --resume

# Bước 3: Chạy kiểm định độc lập trọng số Production, chuẩn hóa bảng CSV & xuất toàn bộ biểu đồ tập Test
python modules/module2_uav_thermal_ai/training/verify_task2_2_ai2a.py --skip-val-if-cached
```
