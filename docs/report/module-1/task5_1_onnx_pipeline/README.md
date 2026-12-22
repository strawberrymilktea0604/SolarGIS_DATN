# Đầu việc 5.1 (Module 1 — TV1): Tối ưu hóa Mô hình AI 1 sang `ONNX Runtime` & Đóng gói Pipeline Hoàn thiện `.gpkg` $\rightarrow$ PostGIS Tự động

## 1. Tóm tắt kết quả thực hiện

1. **Xuất & kiểm chứng mô hình AI 1 sang `ONNX` (Opset `17`, `1024×1024`):**
   - Xuất trọng số gốc `ai1_ortho_obb_best.pt` (`18.936 MiB`) sang `ONNX FP32`, `ONNX FP16` (và `INT8 QDQ` nếu có) bằng [09_export_ai1_onnx.py](../../../../modules/module1_ortho_pipeline/scripts/09_export_ai1_onnx.py); xác thực toàn bộ đồ thị qua `onnx.checker` và đối chiếu độ lệch tensor thô trực tiếp với PyTorch FP32.
2. **Suy luận thuần `ONNX Runtime` không phụ thuộc PyTorch/Ultralytics:**
   - Xây dựng [onnx_obb_infer.py](../../../../modules/module1_ortho_pipeline/inference/onnx_obb_infer.py) (`OnnxObbDetector` + `letterbox_bgr` + `cv2.dnn.NMSBoxesRotated` + `xywhr_to_xyxyxyxy`) chạy trực tiếp trên cả GPU (`CUDAExecutionProvider`) lẫn CPU Laptop trạm mặt đất (`CPUExecutionProvider`).
   - Trên **GPU**: `ONNX GPU FP32` giảm **`54.0%` GPU VRAM** (`1247 MiB` $\rightarrow$ `573 MiB`) với **`ΔmAP@50 = +0.0000%`**; `ONNX GPU FP16` giảm **`74.4%` GPU VRAM** (`319 MiB`) và giảm một nửa dung lượng tệp ONNX (`37.36 MiB` $\rightarrow$ `18.74 MiB`) với **`ΔmAP@50 = -0.0050%`**.
   - Trên **CPU Laptop**: `ONNX CPU FP32` giảm **`45.1%` Peak RAM** (`1276.2 MiB` $\rightarrow$ `700.6 MiB`) với **`ΔmAP@50 = +0.0000%`**, đồng thời tách hoàn toàn phụ thuộc `torch`/`ultralytics`.
   - **Lượng tử hóa Mixed-Precision `ONNX CPU INT8 (QDQ Static)`** *(giữ FP32 cho stem `/model.0/`, `C2PSA` `/model.10/`, 3 nhánh FPN và đầu dò OBB `/model.23/`; hàm `quantize_int8_dynamic` trong `09_export_ai1_onnx.py` thực thi `quantize_static` QDQ)*: giảm **`42.7%`** dung lượng (`37.36 MiB` $\rightarrow$ **`21.42 MiB`**), giảm **`51.9%` Peak RAM** (`1276.2 MiB` $\rightarrow$ **`614.3 MiB`**), tăng tốc nhanh nhất trên CPU (**`422.81 ms/ảnh` / `2.37 FPS`**, nhanh hơn `24.4%` so với ONNX CPU FP32 và `9.9%` so với PyTorch CPU; hạ `P95` đi **`23.8%`** từ `728.38 ms` xuống **`555.26 ms`**) với **`mAP@50 = 97.3177%`** (**`ΔmAP@50 = +0.0062%`**).
3. **Đóng gói Pipeline hoàn thiện `.gpkg` tự động + đồng bộ PostGIS & Redis Queue:**
   - [ortho_gpkg_pipeline.py](../../../../modules/module1_ortho_pipeline/inference/ortho_gpkg_pipeline.py) & [11_run_ai1_onnx_gpkg_pipeline.py](../../../../modules/module1_ortho_pipeline/scripts/11_run_ai1_onnx_gpkg_pipeline.py): Nạp `(Ortho .tif, .gpkg)` $\rightarrow$ suy luận trượt cửa sổ ONNX `1024×1024` (overlap `20%`) + Global Rotational NMS (`IoU=0.45 / IoS=0.50`) $\rightarrow$ nắn lưới `SpatialGridIndex` (`Mass-Spring Sparse CG` + `Topological Snapping` + khớp hành lang vùng khuyết `allow_gap_corridor_match=True`) $\rightarrow$ điền khuyết tấm pin vùng méo và đánh dấu **`is_distorted_recovered = TRUE`**.
   - [postgis_sync.py](../../../../modules/module1_ortho_pipeline/inference/postgis_sync.py) & [ortho_redis_worker.py](../../../../modules/module1_ortho_pipeline/worker/ortho_redis_worker.py): Đồng bộ an toàn `Incremental Upsert` trực tiếp qua `psycopg` vào `solar_plants`, `solar_blocks`, `solar_strings`, `solar_modules` (bảo toàn `mvt_id`, `current_health_status`, `current_coa_class` và `module_inspection_logs`) và lắng nghe hàng đợi `queue:solargis:ortho_jobs` theo [DATA_CONTRACT.md](../../../DATA_CONTRACT.md).
   - Nâng cấp `SpatialGridIndex._load_plant_from_postgis()` hỗ trợ gốc **`psycopg` v3** (`ST_AsBinary` + `shapely.from_wkb`) đồng bộ hoàn toàn với môi trường `Dockerfile.worker`.

---

## 2. Kết quả xuất & kiểm chứng đồ thị ONNX

| Biến thể ONNX | Tệp xuất | Dung lượng (MiB) | Kiểu Tensor In/Out | Execution Providers | Max Abs Diff vs PyTorch | Mean Abs Diff vs PyTorch |
| :--- | :--- | :---: | :---: | :--- | :---: | :---: |
| `onnx_fp32` | `ai1_ortho_obb_fp32.onnx` | `37.359` | `tensor(float)` | `CUDAExecutionProvider, CPUExecutionProvider` | `0.000101` | `4.267981e-06` |
| `onnx_fp16` | `ai1_ortho_obb_fp16.onnx` | `18.736` | `tensor(float16)` | `CUDAExecutionProvider, CPUExecutionProvider` | `0.305176` | `3.183660e-02` |
| `onnx_int8_qdq_static` | `ai1_ortho_obb_int8.onnx` | `21.415` | `tensor(float)` | `CPUExecutionProvider` | `4.451941` | `1.735782e-01` |

Chi tiết: [metrics/ai1_onnx_export_manifest.json](metrics/ai1_onnx_export_manifest.json).

---

## 3. Bảng Benchmark đối chứng `PyTorch FP32` vs `ONNX Runtime` (Tập `Test`, `1024×1024`)

| Cấu hình suy luận | Dung lượng (MiB) | Mean Latency (ms/ảnh) | P95 Latency (ms/ảnh) | FPS | Peak RAM (MiB) | GPU VRAM (MiB) | mAP@50 (%) | mAP@50:95 (%) | ΔmAP@50 (%) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **PyTorch GPU FP32** | `18.936` | `107.56` | `155.74` | `9.30` | `1262.75` | `1247.0` | `97.3115` | `86.7796` | `+0.0000%` |
| **ONNX GPU FP32** | `37.359` | `154.04` | `246.18` | `6.49` | `1009.47` | `573.0` | `97.3115` | `86.7796` | `+0.0000%` |
| **ONNX GPU FP16** | `18.736` | `280.29` | `368.03` | `3.57` | `1020.41` | `319.0` | `97.3065` | `86.6888` | `-0.0050%` |
| **ONNX CPU FP32 (Laptop)** | `37.359` | `559.44` | `782.89` | `1.79` | `700.61` | `0.0` | `97.3115` | `86.7796` | `+0.0000%` |
| **PyTorch CPU FP32 (Laptop)** | `18.936` | `469.39` | `728.38` | `2.13` | `1276.16` | `0.0` | `97.3115` | `86.7796` | `+0.0000%` |
| **ONNX CPU INT8 (QDQ)** | `21.415` | `422.81` | `555.26` | `2.37` | `614.31` | `0.0` | `97.3177` | `86.7519` | `+0.0062%` |

Chi tiết: [metrics/ai1_onnx_benchmark.csv](metrics/ai1_onnx_benchmark.csv), [metrics/ai1_onnx_benchmark.json](metrics/ai1_onnx_benchmark.json).

> *Giải trình kỹ thuật Bảng 3:*
> 1. *Vì sao `ONNX GPU FP16` (`280.29 ms`) chậm hơn `PyTorch GPU FP32` (`107.56 ms`):* Máy đo cục bộ dùng GPU **`NVIDIA Quadro P1000`** (kiến trúc Pascal `sm_61` không có nhân Tensor Cores, thông lượng FP16 phần cứng chỉ bằng `1/64` FP32). Do đó trên phần cứng đã đo, **lợi ích của `FP16` là tiết kiệm bộ nhớ VRAM (`-74.4%`, từ `1247 MiB` xuống `319 MiB`)**, không phải tăng tốc suy luận; khi triển khai trên GPU có Tensor Cores (Turing/Ampere/Ada như `RTX 3060 / L4`), tốc độ FP16 có thể tăng tốc ngược lại `1.8×–2.5×`.
> 2. *Vì sao `mAP@50` ở Bảng 3 (`97.31%`, `batch=1, rect=False, max_det=600`) thấp hơn nhẹ so với Bảng 2.2 Task 2.1 (`98.63%`, `batch=16, rect=True` trên Colab):* Do giao thức benchmark ONNX bắt buộc cố định đầu vào vuông `1024×1024` (`rect=False`) để đồng nhất công bằng giữa cả 6 backend `PyTorch / ONNX FP32 / FP16 / INT8`, đảm bảo **`ΔmAP@50 = 0.0000%`** giữa PyTorch và ONNX trên cùng cấu hình.

![So sánh hiệu năng và độ chính xác PyTorch FP32 vs ONNX Runtime](figures/ai1_onnx_benchmark_comparison.png)

---

## 4. Kết quả Pipeline Hoàn thiện `.gpkg` Tự động & Đồng bộ PostGIS (`is_distorted_recovered = TRUE`)

| Mã nhà máy | Ô cắt hợp lệ | Hộp ONNX trong AOI | Đầu vào (`.gpkg`) | Khôi phục mới (`is_distorted_recovered=TRUE`) | Tổng sau hoàn thiện | `Collinearity RMS` (Thô $\rightarrow$ `MS` $\rightarrow$ `Snapped`, cm) | Infer / NMS / Snap (s) | PostGIS Sync (ms) |
| :---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: |
| **TN19** | `261` | `36,644` | `36,544` | **`+158`** | **`36,702`** | `3.20` $\rightarrow$ `2.94` $\rightarrow$ **`0.00`** | `66.0 / 6.0 / 5.6` | `2801.4` |
| **BIM2** | `1,473` | `21,422` | `21,136` | **`+265`** | **`21,401`** | `5.29` $\rightarrow$ `5.21` $\rightarrow$ **`0.00`** | `292.8 / 21.7 / 3.2` | `1771.3` |
| **TNDL** | `440` | `50,828` | `50,566` | **`+249`** | **`50,815`** | `4.67` $\rightarrow$ `4.36` $\rightarrow$ **`0.00`** | `114.9 / 9.9 / 7.5` | `3998.5` |
| **TT12** | `537` | `37,664` | `31,778` | **`+5,544`** | **`37,322`** | `7.39` $\rightarrow$ `6.89` $\rightarrow$ **`0.00`** | `139.4 / 9.9 / 10.5` | `2860.4` |

Chi tiết:
- **Full-Inference GPU `CUDA ONNX FP32` (Bảng 4 trên đây):** [metrics/ai1_onnx_autocomplete_summary.csv](metrics/ai1_onnx_autocomplete_summary.csv), [metrics/ai1_onnx_autocomplete_summary.json](metrics/ai1_onnx_autocomplete_summary.json).
- **Đối soát minh bạch `postgis_sync_ms` (trước vs sau tối ưu WKB):**
  - *Trước tối ưu giải mã WKB* (lưu trong cột `postgis_sync_ms` của bản ghi CSV gốc `ai1_onnx_autocomplete_summary.csv`): tổng `61.784,43 ms` (`61,78 s` = `6.577,16 + 5.758,18 + 7.918,34 + 41.530,75 ms`, nghẽn chủ yếu ở `TT12` do giải mã WKB lặp lại trong vòng lặp kiểm tra `ST_DWithin`).
  - *Sau tối ưu giải mã WKB 1 lần trong `postgis_sync.py` + lọc `ST_DWithin(..., 0.524)`* (ghi nhận tại Bảng 4 trên, [metrics/ai1_postgis_sync_post_wkb_opt.json](metrics/ai1_postgis_sync_post_wkb_opt.json) và Task `6.1`): tổng **`11.431,6 ms` (`11,43 s`** = `2.801,4 + 1.771,3 + 3.998,5 + 2.860,4 ms`, nhanh gấp **`5,4×`**; dao động `11,32–11,43 s` giữa lượt full và lượt cached do biến thiên nhẹ I/O đĩa).
- **Nguồn lưới PostGIS chuẩn duy nhất toàn hệ thống:** Bộ V3 (`145.979` tấm = `140.024` tấm QGIS gốc + `5.955` tấm khôi phục PCA V3). Trong CSV `dry-run` cached đối chiếu trên DB V3, `postgis_updated_existing = 142.596` là số bản ghi khớp `module_id` trên toàn bộ DB V3, không phải chỉ `140.024` tấm QGIS gốc.
- **Đối chiếu `module_id` giữa `*_onnx_completed.gpkg` (`146,240`) và Bộ chuẩn V3 Task 1.2 (`145,979`, chênh `+261` tấm):** [metrics/task5_1_gpkg_diff_vs_v3.csv](metrics/task5_1_gpkg_diff_vs_v3.csv).
  - **Kết quả kiểm chứng toàn vẹn:** `100%` các tấm QGIS gốc (`140,024` tấm) khớp tuyệt đối; toàn bộ chênh lệch (`TN19 -37`, `BIM2 -17`, `TNDL -10`, `TT12 +325`) chỉ nằm trên tập tấm được gắn cờ `is_distorted_recovered = TRUE` giữa hai phương pháp độc lập (**PCA hình học Task 1.2: `+5,955` tấm** vs **AI 1 ONNX tự động Task 5.1: `+6,216` tấm**). Tại `TT12`, có `2,777 / 3,534` ứng viên AI 1 nằm trùng vị trí vật lý `≤ 0.524 m` với tấm PCA nhưng mang `module_id` khác chỉ số hàng/cột.
  - **Kiểm toán trực quan độc lập trên mẫu phân tầng `TT12` (`17_audit_tt12_pca_vs_onnx_sample.py`):** Trên `80` tấm PCA V3 lấy mẫu phân tầng 8 Block, **Visual Precision đạt `79/80 = 98,75%`** (95% Wilson CI: `93,25%–99,78%`); trong khi trên `20` ứng viên **ONNX-only dư** (không khớp PCA trong `0,524 m`, ảnh [figures/tt12_onnx_only_20sample_audit_sheet.png](figures/tt12_onnx_only_20sample_audit_sheet.png)), **Visual Precision chỉ đạt `16/20 = 80,0%`** (`4/20` ca FP là bóng đổ/mép đất/vũng nước `#O01–#O04`). Kết quả này xác nhận định lượng quyết định giữ **PCA V3 (`145,979`)** làm nguồn chuẩn PostGIS và đặt ONNX ở vai trò lớp ứng viên hỗ trợ.
  - **Quy ước vận hành & bảo vệ PostGIS:** Bộ `data/gpkg/*_completed.gpkg` (**`145,979` tấm chuẩn V3**) tiếp tục là **nguồn chân lý duy nhất (Single Source of Truth)** trong PostGIS; tệp `*_onnx_completed.gpkg` dùng để chứng minh khả năng tự động hóa hoàn thiện lưới bằng AI 1 ONNX. Khi đồng bộ tăng dần vào PostGIS, [postgis_sync.py](../../../../modules/module1_ortho_pipeline/inference/postgis_sync.py) áp dụng 3 bộ lọc chống trùng (`(block_id, string_id, row_id, pin_index)`, `ST_DWithin(centroid_geom, ..., 0.524)` kết hợp GIST `ST_Expand` và `IoS > 0.15`), cắt giảm chèn trùng trên `TT12` từ `3,534` xuống `864` (chặn sạch `2,670` bản ghi trùng vị trí vật lý).

![Phân rã thời gian xử lý và hiệu quả nắn lưới Pipeline ONNX tự động](figures/ai1_onnx_autocomplete_pipeline.png)

---

## 5. Lệnh tái lập & Kiểm thử

```powershell
# 1. Xuất ONNX & verify sai số với PyTorch
python modules/module1_ortho_pipeline/scripts/09_export_ai1_onnx.py --int8

# 2. Benchmark công bằng PyTorch vs ONNX Runtime (mỗi cấu hình chạy trong subprocess độc lập)
python modules/module1_ortho_pipeline/scripts/10_benchmark_ai1_onnx.py --include-int8

# 3. Chạy Pipeline ONNX hoàn thiện .gpkg + đồng bộ PostGIS
python modules/module1_ortho_pipeline/scripts/11_run_ai1_onnx_gpkg_pipeline.py --all --device cuda --sync-postgis --dry-run-postgis

# 4. Khởi chạy Worker lắng nghe hàng đợi queue:solargis:ortho_jobs
python -m modules.module1_ortho_pipeline.worker.ortho_redis_worker

# 5. Chạy toàn bộ bộ kiểm thử tự động
pytest packages/spatial_grid_index/tests modules/module1_ortho_pipeline/tests -v
```
