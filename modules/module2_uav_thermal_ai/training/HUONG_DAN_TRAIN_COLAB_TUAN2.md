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
  2. `Pure Scratch 300 epochs + OBB Copy-Paste (Row-Aligned & Ironbow-Gated) + Class-Weighted Focal Loss`.
  3. `Pretrained Backbone` trên tập gốc chưa Copy-Paste vs **`Pretrained Backbone + OBB Copy-Paste + Class-Weighted Focal Loss` (Đề xuất)**.
- **Nâng cấp kỹ thuật `Ironbow ΔY Contiguous OBB Copy-Paste` + `AGC Window-Shift` & cân bằng `ClassWeightedFocalBCE`:**
  - `01_prepare_colab_datasets.py` xây dựng bảng tra cứu thực nghiệm `Ironbow LUT` trực tiếp từ tập `Train` (tuyệt đối không chạm `Valid/Test`), hiệu chỉnh độ chênh nhiệt tương đối `ΔY` của mẫu nguồn sang độ chói nền tấm pin lành tại ảnh đích (khắc phục triệt để hiện tượng lệch dải màu tự động `AGC` giữa độ cao `42m` nền tím và `31m` nền cam), đồng thời dán theo **cụm liền kề `2–3` module dọc vector hàng pin** cho lớp `3: ModuleOpenCircuit` (khớp đúng hình thái vật lý chuỗi hở mạch ngoài thực địa) và bổ sung `Ironbow AGC Window-Shift` trên các ảnh rỗng `Normal (CoA 1)` để khử báo động giả trên vùng căng tương phản vàng sáng.
  - `ClassWeightedFocalBCE` giữ trọng số dương cơ sở `>= 1.0` (`cw * (1.0 + 0.30 * |target - p|^1.5)`, `cw = (1.00, 1.25, 1.05, 1.35)`) kết hợp hệ số `cls = 0.85` hài hòa với cơ chế gán nhãn động `TAL` của Ultralytics (không làm suy giảm độ tự tin của lớp đa số `SingleHotSpot`, đồng thời không gây overfit lớp hiếm).
- **Cơ chế Tổng hợp Trọng số Quỹ đạo Hội tụ Cosine (`Cosine-Trajectory SWA`):** bước chọn checkpoint SWA chỉ dùng Train/Valid; lưu ý ablation kiến trúc có chấm Subset Test, nên Full Test không còn là tập khóa độc lập với quá trình chọn cấu hình (xem README Đầu việc 2.3).
  - Do cụm lỗi `ModuleOpenCircuit` tại `TN19` sau khi cắt dải đệm `15m` có `20` hộp gốc ở `Train`, `18` hộp thật ở `Test` nhưng `0` hộp ở `Valid`, hàm `select_rare_class_aware_ai2b_checkpoint()` kết hợp trọng số EMA của `best.pt` (đỉnh 3 lớp trên `Valid`, `0.30`) + các checkpoint định kỳ chín muồi ở nửa sau chu kỳ Cosine (`0.40`) + `last.pt` (cuối pha tinh chỉnh không Mosaic `close_mosaic`, `0.30`) thành `swa_best.pt` (kiểm chứng trực tiếp trên `Valid`, hoàn toàn không nhìn tập `Test`), tự động gọi `strip_optimizer` xuất trọng số FP16 gọn nhẹ và ghi bảng kiểm toán minh bạch tại `reports_week2/task2_3_ai2b_checkpoint_selection_audit.csv`.
  - Bảng đánh giá đa độ cao `task2_3_ai2b_full_4class_altitude_metrics.csv` báo cáo đồng thời `Overall_Test_15m` (`476` ảnh), 3 tầng độ cao thuần cảm biến `DJI_ZH20T` (`Altitude_31M` `272` ảnh, `Altitude_35M` `65` ảnh, `Altitude_42M` `72` ảnh `TN19`) và 2 lát cắt điều kiện khác (`HardAGC_39M_TT12` `56` ảnh, `LowAlt_20M_BIM2_M2EA` `11` ảnh).

---

## 2. CHUẨN BỊ THƯ MỤC `MyDrive/SolarGIS_Colab` TRÊN GOOGLE DRIVE

### Trường hợp chạy lại sạch từ đầu RIÊNG NHÁNH AI 2B (khi AI 2A đã hoàn tất và đã lưu ở máy local)
Chỉ cần upload ghi đè **03 tệp mới nhất** vào thư mục `MyDrive/SolarGIS_Colab/` (script có sẵn cơ chế tự động kiểm tra dấu phiên bản `.pipeline_rev` và cờ `--fresh-ai2b`, tự động dọn sạch các checkpoint AI 2B bản cũ và giải nén lại `.zip` mới mà **không đụng tới bất kỳ tệp nào của AI 2A**):
1. `modules/module2_uav_thermal_ai/training/02_colab_train_and_benchmark.py`
2. `data/artifacts/colab_module2_week2/ai2b_thermal_subset30.zip`
3. `data/artifacts/colab_module2_week2/ai2b_thermal_full_copypaste.zip`

*(Trường hợp chạy cả AI 2A + AI 2B từ đầu bằng `--stage all` mới cần upload thêm `ai2a_rgb_subset30.zip` `139.51 MB` và `ai2a_rgb_full.zip` `594.63 MB`).*

> **Lưu ý:** Không cần tạo lại `.zip` HBB vì `02_colab_train_and_benchmark.py` tự động sinh bản chiếu nhãn HBB trên ổ NVMe `/content/` của Colab Pro chỉ trong `0.3 giây` mà không tốn thêm dung lượng upload.

---

## 3. CẤU HÌNH RUNTIME & LỆNH CHẠY TRÊN GOOGLE COLAB PRO

Mở Google Colab Pro, vào **Runtime → Change runtime type**:
- **Hardware accelerator:** Chọn **`L4 GPU`** (khuyên dùng để tiết kiệm Compute Units, có `24 GB VRAM`) hoặc **`A100 GPU`** (`40 GB VRAM`, tốc độ nhanh nhất).
- **Runtime shape / High-RAM:** Khuyến nghị bật **`High-RAM`** (ổ NVMe `/content` đủ nhanh để chạy `cache='disk'` mà vẫn cố định kết quả giữa 4 họ mô hình).

> Script tự động nhận diện GPU Colab Pro của bạn và tinh chỉnh chống OOM / chống cắt trần vật thể dày đặc (`max=642 tấm pin/ảnh` ở AI 2A):
> - Trên **A100 (`40GB`)**: tự đặt `batch_ai2a = 16`, `batch_ai2b = 64`, `max_det = 1000` (AI 2A), `workers = 8`, `cache = 'disk'`, bật `TF32`.
> - Trên **L4 (`24GB`, ~22.5GB khả dụng)**: tự đặt `batch_ai2a = 8`, `batch_ai2b = 32`, `max_det = 1000` (AI 2A, trừ `RT-DETR` giữ trần kiến trúc `300 queries`), `workers = 8`, `cache = 'disk'`, bật `TF32`.

### Cell 1 — Kết nối Google Drive & Kiểm tra GPU Colab Pro
```python
from google.colab import drive
drive.mount('/content/drive')

!pip install -q "ultralytics>=8.3.0"
!nvidia-smi
```

### Lệnh chạy nhanh RIÊNG TRỌN BỘ AI 2B từ đầu (`Khảo sát 10 mô hình 4 họ + Train Full 150ep` bằng 1 lệnh duy nhất)
```python
!python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py \
    --stage ai2b_all \
    --ablation-epochs 80 \
    --scratch-epochs 300 \
    --rcnn-epochs 20 \
    --full-epochs 150 \
    --fresh-ai2b \
    --resume
```

### Phương án A — Chạy toàn bộ cả AI 2A + AI 2B từ A-Z bằng 1 lệnh duy nhất (`--stage all`)
Nếu bạn bật tính năng **Background Execution** của Colab Pro (chạy xuyên đêm không cần mở trình duyệt). Luôn kèm sẵn `--resume`: lần đầu chưa có checkpoint sẽ tự train từ Epoch 1; nếu bị ngắt/bấm dừng ở bất kỳ mô hình nào, chạy lại đúng lệnh này sẽ nối tiếp ngay từ Epoch đang dở:
```python
!python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py \
    --stage all \
    --ablation-epochs 80 \
    --scratch-epochs 300 \
    --rcnn-epochs 20 \
    --full-epochs 150 \
    --resume
```

### Phương án B — Chạy tách từng Cell để theo dõi trực tiếp từng bảng kết quả
*(Mọi lệnh đều kèm sẵn `--resume` để nếu bấm dừng hoặc rớt mạng giữa chừng, chỉ cần bấm chạy lại đúng cell đó là nối tiếp ngay Epoch đang dở — có thể thêm `--skip-torchvision` ở Cell 2 / Cell 4 nếu muốn bỏ qua Faster R-CNN / RetinaNet để tiết kiệm Compute Units.)*

```python
# Cell 2: Khảo sát 4 Họ Kiến trúc + Pure Scratch 300ep cho AI 2A (Đầu việc 2.2)
!python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py \
    --stage ai2a_ablation \
    --ablation-epochs 80 \
    --scratch-epochs 300 \
    --rcnn-epochs 20 \
    --resume
```

```python
# Cell 3: Huấn luyện Full Dataset AI 2A (150 epochs, 1024x1024, ProbIoU) + Đo 3 tầng độ cao 31m/35m/42m
!python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py \
    --stage ai2a_full \
    --full-epochs 150 \
    --resume
```

```python
# Cell 4: Khảo sát 4 Họ Kiến trúc + Đối chứng Pure Scratch 300ep / Copy-Paste / Focal cho AI 2B (Đầu việc 2.3)
!python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py \
    --stage ai2b_ablation \
    --ablation-epochs 80 \
    --scratch-epochs 300 \
    --rcnn-epochs 20 \
    --resume
```

```python
# Cell 5: Huấn luyện Full Dataset AI 2B (150 epochs, 640x640, Copy-Paste + Class-Weighted Focal) + Xuất Confusion Matrix & 3 độ cao
!python /content/drive/MyDrive/SolarGIS_Colab/02_colab_train_and_benchmark.py \
    --stage ai2b_full \
    --full-epochs 150 \
    --resume
```

---

## 4. CƠ CHẾ TIẾT KIỆM COMPUTE UNITS & KHÔI PHỤC (`--resume`) TOÀN DIỆN TRÊN COLAB PRO

Script hỗ trợ **nối tiếp đúng Epoch đang dở (`--resume`) cho TẤT CẢ 4 GIAI ĐOẠN** (`ai2a_ablation`, `ai2a_full`, `ai2b_ablation`, `ai2b_full`), áp dụng cho cả Ultralytics (`YOLO-HBB`, `RT-DETR`, `YOLO-OBB`, `ClassWeightedFocalOBBTrainer`) lẫn TorchVision (`Faster R-CNN`, `RetinaNet`):

1. **Cách hoạt động tự động khi truyền `--resume`:**
   - **Mô hình đã hoàn tất trọn vẹn** (có `weights/best.pt` + tệp cờ `.completed`, hoặc `*_best.pth` với TorchVision): tự động in `[SKIP DONE]` và bỏ qua ngay.
   - **Mô hình bị dừng / rớt Colab giữa chừng ở Epoch `k`:**
     - **Ultralytics (`YOLO` / `RT-DETR`):** Tự động kiểm tra `weights/last.pt` trên Google Drive; nếu còn trạng thái `optimizer` (`epoch >= 0`), nạp `last.pt` và chạy tiếp `resume=True` từ **Epoch `k + 1`** (trước đó script tự giải nén lại bộ dữ liệu lên `/content/` và chuẩn hóa OBB nên ngay cả khi Colab cấp runtime mới tinh vẫn nối tiếp trơn tru). Nếu `last.pt` thực chất đã chạy xong hết epochs nhưng thiếu `.completed`, script tự nhận diện (`[RESUME->DONE]`) và không train lại.
     - **TorchVision (`Faster R-CNN` / `RetinaNet`):** Tự động lưu nguyên tử file trạng thái `*_last_state.pth` (gồm `epoch`, `model`, `optimizer`, `scheduler`, `scaler`) lên Google Drive sau **mỗi epoch** $\rightarrow$ khi chạy lại với `--resume` sẽ nối tiếp ngay từ **Epoch `k + 1`** và tự dọn `*_last_state.pth` sau khi hoàn tất.
   - **Lần chạy đầu tiên chưa có checkpoint:** Truyền sẵn `--resume` vẫn hoàn toàn bình thường (tự động train mới từ Epoch 1).
2. **Khi nào muốn ép train lại từ Epoch 1 (không nối tiếp)?**
   - Chỉ cần **bỏ cờ `--resume`** khỏi lệnh chạy (nếu mô hình đã có `.completed` mà vẫn muốn train đè lại, xóa thêm thư mục run tương ứng trong `MyDrive/SolarGIS_Colab/runs_week2/...`).

---

## 5. DANH SÁCH ĐẦU RA TRÊN GOOGLE DRIVE SAU KHI CHẠY XONG

Toàn bộ sản phẩm chuẩn bị cho **Báo cáo Mốc M1 (20%)** và tích hợp **Tuần 3–5** nằm gọn trong `MyDrive/SolarGIS_Colab/`:
- `weights_final/ai2a_rgb_panel_yolo11s_obb_best.pt` *(nạp vào nhánh AI 2A của Pipeline Module 2)*
- `weights_final/ai2b_thermal_4class_yolo11s_obb_best.pt` *(nạp vào nhánh AI 2B của Pipeline Module 2)*
- `reports_week2/task2_2_ai2a_4families_and_init_ablation.csv`
- `reports_week2/task2_2_ai2a_full_altitude_metrics.csv`
- `reports_week2/figures_ai2a/` (`results.png`, `confusion_matrix.png`, `confusion_matrix_normalized.png`, `BoxPR_curve.png`, `BoxF1_curve.png`)
- `reports_week2/task2_3_ai2b_4families_and_init_ablation.csv`
- `reports_week2/task2_3_ai2b_checkpoint_selection_audit.csv`
- `reports_week2/task2_3_ai2b_full_4class_altitude_metrics.csv`
- `reports_week2/figures_ai2b/` (`results.png`, `confusion_matrix.png`, `confusion_matrix_normalized.png`, `BoxPR_curve.png`, `BoxF1_curve.png`)


### 5.1. Nơi đặt đầu ra sau khi tải từ Drive về repo (KHÔNG để trong thư mục `training/`)

| Thư mục tải từ Drive | Đặt vào repo | Ghi chú |
| :--- | :--- | :--- |
| `runs_week2/<stage>/` | `data/artifacts/training_runs/module2_week2/<stage>/` | Checkpoint & log Colab, đã `.gitignore` |
| `weights_final/*.pt` | `data/artifacts/weights/module2/` | Trọng số Production cho AI Worker, đã `.gitignore` |
| `reports_week2/task2_2_*.csv`, `figures_ai2a/*` | `docs/report/task2_2_ai2a_rgb_panel/{metrics,figures}/` | Được commit làm minh chứng |
| `reports_week2/task2_3_*.csv`, `figures_ai2b/*` | `docs/report/task2_3_ai2b_thermal_fault/{metrics,figures}/` | Được commit làm minh chứng |

Kết quả của phiên bản pipeline cũ nên chuyển vào `_archive_<stage>_v<N>/` thay vì ghi đè trực tiếp.
