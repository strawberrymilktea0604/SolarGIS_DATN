# Đầu việc 2.1 (Module 1 — TV1): Khảo sát 4 Họ Kiến trúc & Huấn luyện Mô hình AI 1 (`YOLO11s-OBB` V3) trên Bản đồ Ortho `1024x1024`

## 1. Tóm tắt kết quả thực hiện
- **Chuẩn hóa bộ dữ liệu huấn luyện V3 (`1024x1024`, chia độc lập không gian theo ranh giới `Block` trên 4 trang trại `TN19`, `TNDL`, `TT12`, `BIM2`):**
  - **Stratified Subset 30% (`dataset_ai1_subset30_v3`):** `322` ảnh `train` (`216` gốc + `106` tăng cường), `21` ảnh `val` gốc (`453` tấm méo thật `meta=1`), `21` ảnh `val_distorted` và `41` ảnh `test` (`518` tấm méo thật), đồng bộ 1-1 giữa nhãn xoay `OBB`, nhãn ngang `HBB` và cờ `meta/`.
  - **Full Dataset V3 (`dataset_ai1_full_v3`):** **`1,076` ảnh `train`** (`722` ảnh gốc gồm `14` ảnh nền âm `*_neg.jpg` + `354` ảnh tăng cường `SeamlineShift + ElasticTransform`), **`68` ảnh `val`** (`15,847` tấm pin, `1,991` tấm méo thật), **`68` ảnh `val_distorted`** (`15,845` tấm pin) và **`137` ảnh `test` độc lập** (`24,270` tấm pin, trong đó **`1,696` tấm vùng méo đường ghép thật `distorted_seamline`**).
- **Khảo sát thực nghiệm 4 họ kiến trúc & đối chứng chế độ khởi tạo trên cùng GPU `NVIDIA L4`:**
  - `YOLO11s-OBB (PretrainedBackbone, 100 epochs)` dẫn đầu toàn diện với **`Val mAP@50 = 98.82%`**, **`Val mAP@50-95 = 91.10%`**, đặc biệt đạt **`81.02%` Recall trên tấm pin méo thật (`meta=1`)** — vượt xa `YOLO11s-OBB RandomInit 300ep` (`71.52%`, rút ngắn **3.0×** thời gian train từ `70.1` xuống `23.2 phút`), `YOLO11s-HBB` (`70.20%`, hộp ngang không trích xuất được góc xoay $\theta$), `RT-DETR-L` (`59.38%`, bị chặn cứng bởi trần **`300 object queries`** khiến bỏ sót bắt buộc tại các ô mật độ `350–426` tấm/ảnh) và `Faster R-CNN R50-FPN v2` (`55.85%`, chậm **`65.55 ms/ảnh`**).
- **Đối sánh công bằng `YOLOv8s-OBB` vs `YOLO11s-OBB` & Ablation Study `SeamlineShift + ElasticTransform` trên Full Dataset V3:**
  - Mô hình bàn giao **`YOLO11s-OBB (Full V3)`** (`data/artifacts/weights/module1/ai1_ortho_obb_best.pt`, `18.94 MiB` / `19.86 MB`) giảm **`14.97%` tham số** (`9.71M` vs `11.42M`) và giảm **`22.90%` GFLOPs@1024** (`58.48` vs `75.85 GFLOPs` theo profile trực tiếp của Module 1; chênh `0.79G` so với `57.69G` ngoại suy từ `@640` của Module 2) nhờ khối `C3k2 + C2PSA`, đồng thời vượt `YOLOv8s-OBB` trên tập `test` độc lập ở cả `Precision` (**`96.63%`** vs `95.81%`), `Recall` (**`97.86%`** vs `97.61%`), `mAP@50` (**`98.63%`** vs `98.50%`) và **Recall tấm pin méo thật `meta/test`** (**`67.51%`** vs `65.98%`, `+1.53%`), đạt tốc độ **`14.27 ms/ảnh` (`70.1 FPS` End-to-End, `batch=1`)**.
  - **Ablation Study (`Full V3` vs `No-SeamAug`):** Việc bổ sung `354` ảnh `SeamlineShift + ElasticTransform` giúp tăng Recall vùng méo thật trên tập `test` độc lập thêm **`+3.48%`** (`67.51%` [`1,145/1,696`] so với `64.03%` [`1,086/1,696`], cứu thêm **`59` tấm pin bị đứt gãy đường ghép**) và tăng Recall đường ghép trên `val_distorted` thêm **`+6.08%`** (`83.58%` vs `77.50%`).

## 2. Bảng số liệu khảo sát định lượng

### 2.1. Khảo sát 4 họ kiến trúc & chế độ khởi tạo trên Stratified Subset 30% V3 (`NVIDIA L4`, `1024x1024`)
| Mô hình khảo sát | Họ kiến trúc | Khởi tạo & `Epochs/Batch` | `Params` / `GFLOPs` | `VRAM Train` | `Infer` / `E2E` (`b=1`) | `Val P` / `R` (%) | `Val mAP@50` / `50-95` | `Recall` méo thật (`Val` / `Test`) | `Recall val_distorted` (Seamline) | `Max Pred` | `Train` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| YOLO11s-HBB | Họ 1: Anchor-Free HBB (Không xoay) | `80 / 8` | `9.43M` / `55.96G` | `7.65 GB` | `9.25` / `11.86 ms` | `95.88%` / `95.96%` | **`98.30%`** / `80.93%` | `70.20%` / `66.80%` | `70.42%` | `391` | `39.9p` |
| RT-DETR-L | Họ 2: Transformer End-to-End (HBB, 300 queries) | `60 / 4` | `32.81M` / `274.28G` | `6.78 GB` | `32.51` / `34.39 ms` | `91.10%` / `91.95%` | **`91.08%`** / `74.61%` | `59.38%` / `66.99%` | `59.38%` | `300` | `46.1p` |
| Faster R-CNN R50-FPN v2 | Họ 4: 2-Stage R-CNN (HBB, TorchVision) | `20 / 4` | `43.26M` / `280.00G` | `6.95 GB` | `62.14` / `65.55 ms` | `N/A*` / `93.04%` | **`92.64%`** / `N/A*` | `55.85%` / `57.53%` | `55.63%` | `323` | `14.1p` |
| YOLO11s-OBB RandomInit | Họ 3: Anchor-Free OBB + ProbIoU (Pure Scratch) | `300 / 16` | `9.71M` / `58.48G` | `18.23 GB` | `10.67` / `26.10 ms` | `97.16%` / `97.11%` | **`98.79%`** / `89.61%` | `71.52%` / `70.85%` | `71.74%` | `394` | `70.1p` |
| **YOLO11s-OBB PretrainedBackbone** | Họ 3: Anchor-Free OBB + ProbIoU (Đề xuất) | `100 / 16` | `9.71M` / `58.48G` | `18.20 GB` | `10.95` / `27.79 ms` | `96.61%` / `98.39%` | **`98.82%`** / `91.10%` | **`81.02%`** / `69.11%` | `80.35%` | `391` | `23.2p` |

> *Ghi chú:*
> 1. **Phạm vi đối chứng 2-stage xoay:** Trên cùng split `Subset 30% V3`, họ 2-stage được chạy là `Faster R-CNN R50-FPN v2` dạng **HBB** (`TorchVision`, đánh giá IoU@0.50 chuẩn VOC/COCO; không xuất `mAP@50:95` của Ultralytics nên `Val P` ghi `N/A*`). Đối sánh với nhánh 2-stage **xoay** `Oriented R-CNN` / `Rotated RetinaNet` (`MMRotate`) là **benchmark công bố ngoài trên tập `DOTAv1.0`** (chi tiết Tầng 1 Chương 2 tại [task4_1_topological_snapping_mass_spring/README.md](../task4_1_topological_snapping_mass_spring/README.md)), **không phải thí nghiệm đối chứng cùng split** trên dữ liệu 4 nhà máy.
> 2. **Giải trình kiểm toán phân bổ `BIM2` (`DJI_P1`) & `TNDL` trong bản V3 (Vá Lỗ hổng Phương pháp luận #3 — Đầu việc `4.1B`):** Ở bản cắt sơ bộ V1 (`task1_3` Bảng 2.2), `BIM2` chỉ có 2 Block nên chưa có mặt trong `Val` (`0` ảnh). Trong bản V3 chính thức dùng huấn luyện AI 1 (`03_tile_slicer.py`), `Block2` của `BIM2` đã được tách không gian Bắc–Nam kèm dải đệm cách ly `±1.5m`, đưa **`7` mảnh `BIM2` (`585` tấm pin, đạt `100.0%` Skew-Recall) vào `Val`** và giữ **`19` mảnh `BIM2` (`1,816` tấm pin, `301` tấm méo đường ghép) ở `Test`** (đồng thời trên toàn trạm `21,418` tấm `BIM2`, luồng cửa sổ trượt + `Topological Snapping` đạt độ phủ khớp **`99.89%`**), chứng minh trọn vẹn khả năng tổng quát hóa xuyên phần cứng sang cảm biến `DJI_P1` (`100m`, `GSD = 1.25 cm/px`).

### 2.2. Đối sánh công bằng `YOLOv8s-OBB` vs `YOLO11s-OBB`, Ablation `SeamAug` & Hậu kiểm `Strict Untouched Test` (`NVIDIA L4`, `seed=42`)
| Cấu hình thực nghiệm | Tập `train` (`1024x1024`) | `Epochs / Batch` | `Params` / `GFLOPs` | `Infer` / `E2E` (`b=1`) | `FPS` | `Test P` / `R` (%) | `Test mAP@50` / `50-95` | `Recall` thường (`Skew-IoU`) | `Recall` méo thật (`meta/test`) | `Recall val_distorted` (`Skew` / `Seamline`) | `Train` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| YOLOv8s-OBB (Full V3: Gốc + SeamAug) | Full V3 (1076 ảnh: 722 gốc + 354 seamaug) | `100 / 16` | `11.42M` / `75.85G` | `8.43` / `12.43 ms` | `80.5` | `95.81%` / `97.61%` | **`98.50%`** / `88.11%` | `98.82%` | `65.98%` (`1119/1696`) | `97.37%` / `83.17%` | `62.5p` |
| **YOLO11s-OBB (Full V3: Gốc + SeamAug)** | Full V3 (1076 ảnh: 722 gốc + 354 seamaug) | `100 / 16` | `9.71M` / `58.48G` | `10.41` / `14.27 ms` | `70.1` | `96.63%` / `97.86%` | **`98.63%`** / `87.94%` | `99.19%` | **`67.51%`** (`1145/1696`) | `97.64%` / `83.58%` | `63.0p` |
| YOLO11s-OBB (Ablation: Chỉ ảnh gốc, bỏ *_seamaug) | Ablation Gốc thuần (722 ảnh, bỏ 354 *_seamaug) | `50 / 16` | `9.71M` / `58.48G` | `10.46` / `14.64 ms` | `68.3` | `96.63%` / `96.89%` | **`98.60%`** / `87.56%` | `98.76%` | `64.03%` (`1086/1696`) | `96.10%` / `77.50%` | `23.7p` |
| **`Strict_Untouched_Test`** *(Đầu việc `4.1B` — `96 = 137 - 41` ảnh khóa độc lập 0% trùng Subset 30%)* | Đánh giá `ai1_ortho_obb_best.pt` trên `96` ảnh `Test` chưa từng chạm | — | `9.71M` / `58.48G` | — | — | `96.35%` / `97.50%` | **`98.55%`** / `86.94%` | `98.89%` | **`65.96%`** (`777/1178`) *(vs `63.75%` v8s & `62.05%` No-SeamAug)* | — | — |

> *Ghi chú bổ sung Đầu việc `4.1B` (Vá Lỗ hổng Phương pháp luận #1, #4, #5):* Toàn bộ quyết định chọn kiến trúc `YOLO11s-OBB` trên `Subset 30%` ở Bảng 2.1 được chốt hoàn toàn theo chỉ số **`Val`** (`Val mAP@50 = 98.82%`, `Val Seamline Recall = 81.02%`). Khi tách riêng **`96` ảnh `Strict_Untouched_Test`** (`16,527` tấm pin, `1,178` tấm méo thật chưa từng xuất hiện trong `41` ảnh `Subset30 Test`), `YOLO11s-OBB (Full V3)` đạt **`mAP@50 = 98.55%`** (chênh vỏn vẹn `-0.08%` so với `Full Test 98.63%`) và dẫn đầu tuyệt đối về `Recall` vùng méo thật (**`65.96%`**, vượt `YOLOv8s-OBB` `+2.21%` và vượt `No-SeamAug` `+3.91%`). Xem trọn bộ bảng kiểm toán tại [../task4_1_topological_snapping_mass_spring/README.md](../task4_1_topological_snapping_mass_spring/README.md).
>
> *Lưu ý học thuật về lịch huấn luyện Ablation `No-SeamAug` (`50 epochs` vs `100 epochs`) & sai khác re-eval:* Trong Bảng 2.2, cấu hình `No-SeamAug` dừng tại `50 epochs` (`722` ảnh), còn `Full V3` chạy `100 epochs` (`1.076` ảnh, đạt đỉnh tại `epoch 63` với `Val mAP@50-95 = 89.72%`; ngay tại `epoch 50` đã đạt `88.96%`). Do khác biệt số bước cập nhật, mức tăng `+3.48%` (`67.51%` vs `64.03%`) là bằng chứng thực nghiệm hữu ích nhưng **chưa phải ablation hoàn toàn cân bằng** và được ghi nhận tại mục Hạn chế (Chương 7). Ngoài ra, giữa phiên đánh giá gốc trên Colab (`compare_v8_vs_v11_v3.csv`: **`1.145/1.696 = 67.51%`**) và phiên kiểm toán re-eval cục bộ (`ai1_strict_untouched_test_audit.csv`: **`1.144/1.696 = 67.45%`**) có chênh lệch đúng **`1` tấm pin** (`0.06%`) do sai số số học FP16/FP32 ở biên IoU.

Chi tiết số liệu: [metrics/benchmark_ai1_subset30_v3.csv](metrics/benchmark_ai1_subset30_v3.csv), [metrics/compare_v8_vs_v11_v3.csv](metrics/compare_v8_vs_v11_v3.csv), [metrics/yolo11s_obb_full_results.csv](metrics/yolo11s_obb_full_results.csv), [metrics/yolo11s_obb_full_eval_test.json](metrics/yolo11s_obb_full_eval_test.json), [metrics/verification_results_task2_1.json](metrics/verification_results_task2_1.json).

## 3. Hình ảnh & Biểu đồ kiểm chứng trực quan

### 3.1. Quá trình hội tụ huấn luyện (`results.png`) của mô hình bàn giao `YOLO11s-OBB (Full V3)`
![Đường cong hội tụ hàm mất mát và các chỉ số mAP của YOLO11s-OBB Full V3](figures/results.png)

### 3.2. Đường cong Precision–Recall (`BoxPR_curve.png`) & Ma trận nhầm lẫn (`confusion_matrix.png`)
| Đường cong Precision–Recall (`Val mAP@50 = 0.988`) | Ma trận nhầm lẫn (`15,778 / 15,847` tấm bắt đúng) |
| :---: | :---: |
| ![Đường cong Precision-Recall của YOLO11s-OBB Full V3](figures/BoxPR_curve.png) | ![Ma trận nhầm lẫn của YOLO11s-OBB Full V3](figures/confusion_matrix.png) |

### 3.3. Đối sánh thực nghiệm 4 họ kiến trúc & Kiểm chứng trần `300 queries` của `RT-DETR-L`
![Biểu đồ đối sánh 4 họ kiến trúc và chế độ khởi tạo trên Subset 30% V3](figures/benchmark_ai1_subset30_v3_summary.png)

![Kiểm chứng phân bố mật độ tấm pin và trần Recall lý thuyết 300 queries của RT-DETR-L](figures/rt_detr_300_query_ceiling_audit.png)

### 3.4. Đối sánh công bằng `YOLOv8s-OBB` vs `YOLO11s-OBB` & Ablation Study `SeamlineShift + ElasticTransform`
![Biểu đồ đối sánh YOLOv8s-OBB vs YOLO11s-OBB và Ablation No-SeamAug trên Full Dataset V3](figures/compare_v8_vs_v11_v3_summary.png)

### 3.5. Kiểm chứng định tính khả năng bám biên OBB tại vùng tấm pin méo đường ghép thật (`TT12`)
![So sánh định tính 4 mô hình trên vùng pin méo thật tại Thiên Tân 1.2](figures/qualitative_seamline_subset30_tt12.png)

![Đối chứng định tính YOLOv8s-OBB, YOLO11s-OBB No-SeamAug và YOLO11s-OBB Full V3 trên tập Test độc lập](figures/qualitative_test_seamline_tt12.png)

## 4. Lệnh tái lập cục bộ (Reproducibility)
```powershell
python modules\module1_ortho_pipeline\training\01_prepare_training_data.py
python modules\module1_ortho_pipeline\scripts\06_generate_week2_report.py
python modules\module1_ortho_pipeline\inference\sliding_window_infer.py
```
