# Đầu việc 3.1 (Module 1 — TV1): Suy luận Cửa sổ trượt AI 1 (V3) & Benchmark Thư viện `spatial_grid_index`

## 1. Tóm tắt kết quả thực hiện
- Xây dựng và nạp toàn bộ chỉ mục không gian `spatial_grid_index` cho **`145,979` tấm pin** chuẩn hóa V3 (`EPSG:32649`) trên 4 nhà máy trong **`4.46s`**.
- Truy vấn lân cận `5,000` hộp dự đoán (`r = 0.524m`, trung vị `5` lượt) qua `spatial_grid_index` đạt **`0.0555s – 0.0685s`** (~`12.1 µs/truy vấn`, vượt mục tiêu `< 0.2s`), nhanh gấp **`3.1× – 11.4×`** so với **vét cạn NumPy C** $O(M \times N)$ và **`676× – 1,437×`** so với vòng `for` Python thuần.


## 3. Benchmark Thư viện `spatial_grid_index` (`5,000` truy vấn, `r = 0.524m`, median `5` lượt)

| Mã nhà máy | Số tấm pin (`N`) | `spatial_grid_index` (`5,000` q) | Độ trễ / truy vấn | Vét cạn NumPy C $O(M \times N)$ | Vét cạn Python $O(M \times N)$ | Landmark / khung `60×45m` |
| :---: | ---: | :---: | ---: | :---: | :---: | ---: |
| **TN19** | `36,739` | **`0.0555s`** | `11.1 µs` | `0.402s` (**`7.2×`**) | `55.3s` (**`996×`**) | `0.12 ms` |
| **TNDL** | `50,825` | **`0.0685s`** | `13.7 µs` | `0.778s` (**`11.4×`**) | `98.5s` (**`1,437×`**) | `0.11 ms` |
| **TT12** | `36,997` | **`0.0586s`** | `11.7 µs` | `0.356s` (**`6.1×`**) | `66.8s` (**`1,141×`**) | `0.04 ms` |
| **BIM2** | `21,418` | **`0.0584s`** | `11.7 µs` | `0.181s` (**`3.1×`**) | `39.5s` (**`676×`**) | `0.03 ms` |

Chi tiết số liệu: [metrics/spatial_index_benchmark_5000.csv](metrics/spatial_index_benchmark_5000.csv), [metrics/verification_results_task3_1.json](metrics/verification_results_task3_1.json).

![So sánh tốc độ tra cứu 5.000 hộp dự đoán trên 4 nhà máy](figures/benchmark_latency_5000.png)

## 4. Lệnh tái lập cục bộ (Reproducibility)
```powershell
python modules\module1_ortho_pipeline\inference\sliding_window_infer.py
python packages\spatial_grid_index\benchmarks\bench_5000_queries.py
pytest packages\spatial_grid_index\tests -v
```
