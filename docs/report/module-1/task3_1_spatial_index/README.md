# Báo cáo Đầu việc 3.1 — Suy luận Ortho AI 1 & Benchmark Thư viện `spatial_grid_index`

- **Phụ trách:** Thành viên 1 (Module 1)
- **Hệ quy chiếu tính toán:** `EPSG:32649` (UTM Zone 49N, đơn vị mét)
- **Thời gian nạp toàn bộ chỉ mục 4 nhà máy (`148,899` tấm):** `17.20s`

## 1. Kết quả Suy luận Cửa sổ trượt AI 1 (Sliding Window + Rotational NMS IoU/IoS)

Để khắc phục hiện tượng mảnh pin bị cắt nửa ở mép ô trượt `1024×1024` (lọt qua ngưỡng `IoU >= 0.45` thông thường), bộ lọc Rotational NMS toàn cục kết hợp thêm ngưỡng **`IoS >= 0.50`** (*Intersection over Smaller*) và xếp hạng ưu tiên theo `conf × min(1.0, area / median_area)`.

| Nhà máy | Trước lọc IoS | Loại cắt mép | Sau lọc (Tổng) | Trong AOI | GT chuẩn | Khớp GT (%) | Ngoài AOI |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| TN19 | 39,927 | 2,713 | 37,214 | 36,693 | 36,739 | 99.87% | 521 |
| TNDL | 55,471 | 4,033 | 51,438 | 50,832 | 50,890 | 99.89% | 606 |
| TT12 | 67,402 | 5,116 | 62,286 | 38,040 | 39,784 | 95.62% | 24,246 |
| BIM2 | 114,381 | 12,665 | 101,716 | 21,439 | 21,486 | 99.78% | 80,277 |

[figures/ai1_4plants_coverage.png]

## 2. Benchmark Thư viện `spatial_grid_index` (`5.000` truy vấn, `r = 0.524m`)

| Nhà máy | Số tấm pin (N) | `spatial_grid_index` (5.000 q) | Độ trễ / truy vấn | Vét cạn $O(M \times N)$ | Tăng tốc | Landmark / khung 31m |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| TN19 | 36,739 | 0.0509s | 10.2 µs | 62.7s | **1,231x** | 0.04 ms |
| TNDL | 50,890 | 0.0508s | 10.2 µs | 88.8s | **1,748x** | 0.03 ms |
| TT12 | 39,784 | 0.0546s | 10.9 µs | 67.6s | **1,237x** | 0.06 ms |
| BIM2 | 21,486 | 0.0544s | 10.9 µs | 37.4s | **686x** | 0.05 ms |

[figures/benchmark_latency_5000.png]

## 3. Lệnh tái lập cục bộ (Reproducibility)

```powershell
python modules\module1_ortho_pipeline\inference\sliding_window_infer.py
python packages\spatial_grid_index\benchmarks\bench_5000_queries.py
pytest packages\spatial_grid_index\tests -v
```
