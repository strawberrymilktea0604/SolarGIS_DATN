# HƯỚNG DẪN HUẤN LUYỆN & KHẢO SÁT MODULE 2 TRÊN GOOGLE COLAB PRO (TUẦN 2: ĐẦU VIỆC 2.2 & 2.3)

Tài liệu này được tối ưu riêng cho **Google Colab Pro (`NVIDIA L4 24GB` hoặc `NVIDIA A100 40GB/80GB` + `High-RAM`)**, tuân thủ tuyệt đối:
1. **Kiến trúc Cách 1 (Khuyến nghị 100%):** Huấn luyện độc lập **AI 2A** (trên ảnh lẻ RGB `_W.JPG`) và **AI 2B** (trên ảnh nhiệt `_T.JPG`), sau đó ở khâu suy luận nối thành **01 Pipeline thống nhất** (`(_W.JPG, _T.JPG)` $\rightarrow$ **AI 2B** bắt hộp lỗi nhiệt & đọc nhiệt độ qua `DJI Thermal SDK` $\rightarrow$ chiếu sang `_W.JPG` bằng `Dual-sensor Homography` khớp `Skew-IoU` với khung tấm pin của **AI 2A** $\rightarrow$ chiếu tiếp bằng `Bidirectional Strip Homography + Hungarian` xuống `.gpkg` ra đúng mã `module_id`).
2. **Đầy đủ Bảng Khảo sát 04 Họ Mô hình & 02 Chế độ Khởi tạo** theo đúng Mục 1.1 (Nguyên tắc #1), Mục 4.2 và `CLO3` trong [Đặc tả Tổng quan ĐATN V6.1](../../../docs/dac_ta_tong_quan_datn_solargis.md).

---

## 1. DANH MỤC CÁC MÔ HÌNH & CHẾ ĐỘ ĐỐI CHỨNG ĐƯỢC CHẠY TỰ ĐỘNG

### 1.1. Bảng khảo sát Đầu việc 2.2 — Nhánh AI 2A (`Stratified Subset 30%`, `1024×1024`, ~385 tấm pin/ảnh)
Xuất tự động ra file `task2_2_ai2a_4families_and_init_ablation.csv`:

| Họ kiến trúc trong Đặc tả V6.1 | Mô hình chạy thực nghiệm | Ý nghĩa học thuật chứng minh trước Hội đồng |
| :--- | :--- | :--- |
| **Họ 1: HBB không xoay** | `YOLOv8s-HBB` | Hộp ngang chứa 35–50% nền thừa, đè lên tấm bên cạnh $\rightarrow$ `Oriented Skew-IoU@50 Recall` với đa giác xoay thật sụt giảm mạnh. |
| **Họ 2: R-CNN 2 giai đoạn & Dense Anchor** | `Faster R-CNN R50-FPN v2`<br>`RetinaNet R50-FPN v2` | Tầng RPN / Anchor đặc trên mật độ `~385 tấm pin/ảnh` làm tốn `> 12–16 GB VRAM` và tốc độ chậm `~90–180 ms/ảnh` (chậm gấp 8–12 lần). |
| **Họ 3: Transformer** | `RT-DETR-L` | Self-Attention bậc hai nặng ở `1024×1024` và **bị chặn trần cứng `300 object queries`** khi ảnh thực tế có tới `~385 tấm pin/ảnh`. |
| **Họ 4: `YOLO-OBB` (`ProbIoU`) — Chế độ 1 (`Pure Scratch`)** | `YOLO11s-OBB` (`weights=None`, **`300 epochs`** + `Cosine LR` + `Warm-up 5ep`) | Chứng minh năng lực tự huấn luyện từ con số 0 (`Random Init`) không phụ thuộc bất kỳ `.pt` cũ nào. |
| **Họ 4: `YOLO-OBB` (`ProbIoU`) — Chế độ 2 (`Pretrained Backbone`)** | `YOLOv8s-OBB`, `YOLO11n-OBB`, **`YOLO11s-OBB` (Đề xuất)**, `YOLO11m-OBB` | Đối sánh thế hệ (`v8` vs `v11`) và kích thước (`Nano / Small / Medium`) $\rightarrow$ chốt **`YOLO11s-OBB`** cân bằng tối ưu giữa VRAM, tốc độ và `mAP@50`. |

### 1.2. Bảng khảo sát Đầu việc 2.3 — Nhánh AI 2B (`Stratified Subset 30%`, `640×640`, 4 lớp lỗi nhiệt)
Xuất tự động ra file `task2_3_ai2b_4families_and_init_ablation.csv`:
- Đối sánh đủ **4 họ kiến trúc**: `YOLOv8s-HBB`, `RetinaNet R50-FPN v2`, `RT-DETR-L`, và `YOLOv8s / YOLO11n / YOLO11s / YOLO11m-OBB`.
- Đối chứng trực tiếp **3 kịch bản trị mất cân bằng lớp hiếm (`2: Bypass`, `3: ModuleOpenCircuit`)**:
  1. `Pure Scratch 300 epochs` trên tập gốc chưa Copy-Paste (dễ overfit ở lớp chỉ có `20` hộp).
  2. `Pure Scratch 300 epochs + OBB Copy-Paste + Class-Weighted Focal Loss`.
  3. `Pretrained Backbone` trên tập gốc chưa Copy-Paste vs **`Pretrained Backbone + OBB Copy-Paste + Class-Weighted Focal Loss` (Đề xuất)**.
- **Cơ chế chọn Checkpoint nhận biết lớp hiếm `3: ModuleOpenCircuit` (`0% Test Leakage`):**
  - Do cụm lỗi `ModuleOpenCircuit` tại `TN19` sau khi cắt dải đệm `15m` có `20` hộp gốc ở `Train` (`512` hộp sau `OBB Copy-Paste`), `18` hộp thật ở `Test` nhưng `0` hộp ở `Valid`, hàm `select_rare_class_aware_ai2b_checkpoint()` tự động lưu định kỳ `save_period=25`, nới `patience=75` và kết hợp `Val Fitness (3 lớp)` với mức độ hội tụ của `train/cls_loss` & `val/cls_loss` (`ClassWeightedFocalBCE` `3.50x`) trên `results.csv` (hoàn toàn không nhìn tập `Test` lúc chọn model), sau đó xuất bảng đối chứng minh bạch tại `reports_week2/task2_3_ai2b_checkpoint_selection_audit.csv`.

---

## 2. TẢI 5 TỆP LÊN GOOGLE DRIVE (`MyDrive/SolarGIS_Colab`)

Tạo thư mục `SolarGIS_Colab` trên Google Drive và tải lên **05 tệp** sau (các file `.zip` đã được sinh sẵn tại `data/artifacts/colab_module2_week2/`):
1. `modules/module2_uav_thermal_ai/training/02_colab_train_and_benchmark.py` *(nhớ upload bản mới nhất vừa cập nhật)*
2. `data/artifacts/colab_module2_week2/ai2a_rgb_subset30.zip` (`139.51 MB`)
3. `data/artifacts/colab_module2_week2/ai2a_rgb_full.zip` (`594.63 MB`)
4. `data/artifacts/colab_module2_week2/ai2b_thermal_subset30.zip` (`242.62 MB`)
5. `data/artifacts/colab_module2_week2/ai2b_thermal_full_copypaste.zip` (`617.61 MB`)

> **Lưu ý:** Không cần tạo lại `.zip` vì `02_colab_train_and_benchmark.py` tự động sinh bản chiếu nhãn HBB trên ổ NVMe `/content/` của Colab Pro chỉ trong `0.3 giây` mà không tốn thêm dung lượng upload.

---

## 3. CẤU HÌNH RUNTIME & LỆNH CHẠY TRÊN GOOGLE COLAB PRO

Mở Google Colab Pro, vào **Runtime → Change runtime type**:
- **Hardware accelerator:** Chọn **`L4 GPU`** (khuyên dùng để tiết kiệm Compute Units, có `24 GB VRAM`) hoặc **`A100 GPU`** (`40 GB VRAM`, tốc độ nhanh nhất).
- **Runtime shape / High-RAM:** Khuyến nghị bật **`High-RAM`** (ổ NVMe `/content` đủ nhanh để chạy `cache='disk'` mà vẫn cố định kết quả giữa 4 họ mô hình).

> Script tự động nhận diện GPU Colab Pro của bạn và tinh chỉnh chống OOM / chống cắt trần vật thể dày đặc (`max=642 tấm pin/ảnh` ở AI 2A):
> - Trên **A100 (`40GB`)**: tự đặt `batch_ai2a = 16`, `batch_ai2b = 64`, `max_det = 1000` (AI 2A), `workers = 8`, `cache = 'disk'`, bật `TF32`.
> - Trên **L4 (`24GB`, ~22.5GB khả dụng)**: tự đặt `batch_ai2a = 8` (tránh OOM khi `TaskAlignedAssigner` xử lý Mosaic ~1.800 hộp; Ultralytics tự giữ nguyên effective batch = 64 nhờ `nbs=64`), `batch_ai2b = 32`, `max_det = 1000` (AI 2A, trừ `RT-DETR` giữ trần kiến trúc `300 queries`), `workers = 8`, `cache = 'disk'`, bật `TF32`.

### Cell 1 — Kết nối Google Drive & Kiểm tra GPU Colab Pro
```python
from google.colab import drive
drive.mount('/content/drive')

!pip install -q "ultralytics>=8.3.0"
!nvidia-smi
```

### Phương án A (Khuyên dùng cho Colab Pro — Chạy nền tự động từ A-Z bằng 1 lệnh duy nhất)
Nếu bạn bật tính năng **Background Execution** của Colab Pro (chạy xuyên đêm không cần mở trình duyệt):
```python
!python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py \
    --stage all \
    --ablation-epochs 80 \
    --scratch-epochs 300 \
    --rcnn-epochs 20 \
    --full-epochs 150
```

### Phương án B — Chạy tách từng Cell để theo dõi trực tiếp từng bảng kết quả

```python
# Cell 2: Khảo sát 4 Họ Kiến trúc + Pure Scratch 300ep cho AI 2A (Đầu việc 2.2)
!python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py \
    --stage ai2a_ablation \
    --ablation-epochs 80 \
    --scratch-epochs 300 \
    --rcnn-epochs 20
```

```python
# Cell 3: Huấn luyện Full Dataset AI 2A (150 epochs, 1024x1024, ProbIoU) + Đo 3 tầng độ cao 31m/35m/42m
!python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py \
    --stage ai2a_full \
    --full-epochs 150
```

```python
# Cell 4: Khảo sát 4 Họ Kiến trúc + Đối chứng Pure Scratch 300ep / Copy-Paste / Focal cho AI 2B (Đầu việc 2.3)
!python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py \
    --stage ai2b_ablation \
    --ablation-epochs 80 \
    --scratch-epochs 300 \
    --rcnn-epochs 20
```

```python
# Cell 5: Huấn luyện Full Dataset AI 2B (150 epochs, 640x640, Copy-Paste + Class-Weighted Focal) + Xuất Confusion Matrix & 3 độ cao
!python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py \
    --stage ai2b_full \
    --full-epochs 150
```

---

## 4. CƠ CHẾ TIẾT KIỆM COMPUTE UNITS & KHÔI PHỤC (`RESUME`) TRÊN COLAB PRO

1. **Tự động bỏ qua các mô hình đã train xong trong bảng khảo sát (`ai2a_ablation` / `ai2b_ablation`):**  
   Mỗi mô hình con sau khi chạy xong trọn vẹn sẽ lưu `best.pt` kèm tệp cờ `.completed` vào `MyDrive/SolarGIS_Colab/runs_week2/...`. Nếu bạn ngắt phiên giữa chừng ở Epoch 2 rồi chạy lại, mô hình dở dang (chưa có `.completed`) sẽ tự động được train lại từ đầu, còn các mô hình đã hoàn tất sẽ được bỏ qua để tiết kiệm Compute Units!
2. **Khôi phục giữa chừng khi đang train Full (`ai2a_full` / `ai2b_full`):**
   ```python
   !python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py --stage ai2a_full --resume
   !python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py --stage ai2b_full --resume
   ```

---

## 5. DANH SÁCH ĐẦU RA TRÊN GOOGLE DRIVE SAU KHI CHẠY XONG

Toàn bộ sản phẩm chuẩn bị cho **Báo cáo Mốc M1 (20%)** và tích hợp **Tuần 3–5** nằm gọn trong `MyDrive/SolarGIS_Colab/`:
- `weights_final/ai2a_rgb_panel_yolo11s_obb_best.pt` *(nạp vào nhánh AI 2A của Pipeline Module 2)*
- `weights_final/ai2b_thermal_4class_yolo11s_obb_best.pt` *(nạp vào nhánh AI 2B của Pipeline Module 2)*
- `reports_week2/task2_2_ai2a_4families_and_init_ablation.csv`
- `reports_week2/task2_2_ai2a_full_altitude_metrics.csv`
- `reports_week2/task2_3_ai2b_4families_and_init_ablation.csv`
- `reports_week2/task2_3_ai2b_full_4class_altitude_metrics.csv`
- `reports_week2/figures_ai2b/` (`confusion_matrix.png`, `confusion_matrix_normalized.png`, `BoxPR_curve.png`, `BoxF1_curve.png`)
