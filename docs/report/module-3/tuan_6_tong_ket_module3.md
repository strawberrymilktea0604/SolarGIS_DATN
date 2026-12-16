# TỔNG KẾT TUẦN 6 — MODULE 3 (`SolarGIS Digital Twin Full-Stack Rust`)

- **Phụ trách:** TV3 (Nguyễn Hải Cường — MSSV `0174067`)
- **Phạm vi:** Đầu việc `6.0` (*Pre-M2 Hardening*), `6.1` (*Thực nghiệm Toàn trình `REAL_AI` 4 Nhà máy — Mốc M2 30%*), `6.3` (*Giao diện Duyệt `PENDING_QC` `CLO2` & Xuất PDF chuẩn IEC TS 62446-3 bằng `Typst` CLI + `spawn_blocking`*) và tối ưu gói `.wasm` (`wasm-opt -Oz`).
- **Liên kết trước:** [tuan_5_tong_ket_module3.md](tuan_5_tong_ket_module3.md)
- **Tệp chứng từ định lượng:**
  - [week6_0_hardening_benchmark.json](metrics/week6_0_hardening_benchmark.json)
  - [week6_typst_pdf_benchmark.json](metrics/week6_typst_pdf_benchmark.json)
  - [week6_wasm_size_benchmark.json](metrics/week6_wasm_size_benchmark.json)
  - [task6_1_sse_sla_and_checks.json](../task6_1_real_ai_4plants_e2e/metrics/task6_1_sse_sla_and_checks.json)

---

## 1. Đầu việc `6.0` — Gia cố Đúng đắn Dữ liệu, Hiệu năng & An toàn Runtime (`Pre-M2 Hardening`)

Tất cả **5 nhóm kiểm thử gia cố** (`all_passed: true`) trên hạ tầng thật (`PostGIS 16-3.4`, `Redis 7`, `Rust Axum`, `Leptos WASM`) đã vượt qua 100%:

| Hạng mục Gia cố | Chỉ số đo thực tế (`week6_0_hardening_benchmark.json`) | Kết quả |
| :--- | :--- | :---: |
| **1. `get_blocks_summary` 2 CTE & `capacity_mwp` động** | Khớp tuyệt đối **`145.979 / 145.979`** tấm pin V3 trên 4 trạm (`TN19: 36.739`, `BIM2: 21.418`, `TNDL: 50.825`, `TT12: 36.997`); độ trễ `13,73 – 90,89 ms`; `capacity_mwp` động (`49 / 250 / 50 / 100 MWp`). | **PASS** |
| **2. Cột `geom_3857` & Chỉ mục `pg_trgm` GIN** | `145.979 / 145.979` tấm đã nạp `geom_3857`; `4` chỉ mục hardening hoạt động; truy vấn tìm kiếm `pg_trgm` DB chỉ **`0,207 ms`** (`HTTP P50 = 71,91 ms`, `25` kết quả); `ST_AsMVT` Z16 (`1.036,6 KB`) `DB = 165,89 ms`, `HTTP nocache P50 = 125,65 ms`. | **PASS** |
| **3. `tile_cache` theo `plant_id` & `ETag 304`** | Lần đầu `112,56 ms` → Cache `HIT` **`7,77 ms`** → `ETag 304 Not Modified` **`2,99 ms`**. Sau `PATCH /qc` trên `TN19` (`33,19 ms`), chỉ xóa cache `TN19` (`MISS`) trong khi `BIM2` vẫn giữ nguyên `HIT`. | **PASS** |
| **4. Chống Ghost State Trigger `PENDING` & `AFTER DELETE CASCADE`** | `3` tấm lỗi `CoA 3` giữ đúng `is_latest` dù có đợt bay `PENDING` mới hơn; sau khi xóa chiến dịch (`ON DELETE CASCADE`), `3/3` tấm tự động hoàn nguyên `NORMAL / CoA 1` trong `392,72 ms`. | **PASS** |
| **5. Streaming Upload + Kiểm tra JPEG Magic (`FF D8 FF`) + RAM** | Từ chối tệp giả mạo (`FAKE_0001_W.JPG`) ngay lập tức (`HTTP 400` trong `14,32 ms`); tải `3` lô (`36` tệp / `18` cặp) hết `295,33 ms` server (`60,95 cặp/s`; `304,78 ms` HTTP E2E tương ứng `59,1 cặp/s`), RAM backend chỉ tăng nhẹ từ `9,19 MiB` → `13,56 MiB`. | **PASS** |

---

## 2. Đầu việc `6.1` — Nghiệm thu Toàn trình `REAL_AI` 4 Nhà máy (`Mốc M2 — 30%`)

Đồng bộ trọn vẹn luồng `Module 2 Worker (3-Stage ONNX)` → `PostGIS Trigger` → `Redis Pub/Sub` → `Rust Axum SSE` → `Leptos WASM WebGL`:

| Nhà máy | Cảm biến (`AGL`) | Số cặp ảnh | Logs / Tấm duy nhất (`API`) | `DB UPSERT + Trigger` | `SSE Latency` (`SLA < 100 ms`) | `AUTO_VERIFIED` / `PENDING_QC` |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `DJI_ZH20T` (`31m`) | `44` | `118` / **`115`** | `210,54 ms` | **`3,15 ms`** | `94` / `24` |
| **BIM2** | `DJI_M2EA` (`30m`) | `42` | `12` / **`11`** | `199,34 ms` | **`3,40 ms`** | `6` / `6` |
| **TNDL** | `DJI_ZH20T` (`34m`) | `56` | `5` / **`5`** | `256,04 ms` | **`1,43 ms`** | `4` / `1` |
| **TT12** | `DJI_ZH20T` (`39m`) | `29` | `0` / **`0`** | `74,83 ms` | **`1,58 ms`** | `0` / `0` |
| **Tổng 4 trạm** | **2 cảm biến nhiệt (`ZH20T`, `M2EA`)** | **`171`** | **`135` / `131`** | **`74,83 – 256,04 ms`** | **Median `2,37 ms` / Max `3,40 ms`** | **`104` / `31`** |

- **Kiểm chứng chống Ghost State (`ghost_state_check`):** `TN19` giữ nguyên `115 → 115` tấm lỗi trước và sau khi tạo/xóa đợt bay nháp (`passed: true`, **`0% Ghost State`**).
- **Tổng số tấm pin đồng bộ PostGIS:** **`145.979`** tấm chuẩn V3 (`TN19: 36.739`, `BIM2: 21.418`, `TNDL: 50.825`, `TT12: 36.997`).

---

## 3. Đầu việc `6.3` — Giao diện Duyệt `PENDING_QC` (`CLO2`) & Xuất Báo cáo PDF Thật bằng `Typst`

- **Hàng đợi hậu kiểm `Human-in-the-Loop` (`GET /api/campaigns/:id/qc_queue` & `PATCH /api/inspections/:id/qc`):**
  - Hỗ trợ duyệt trực tiếp trên WebGIS (`HUMAN_CONFIRMED`, `QC_REJECTED`, `HUMAN_CORRECTED` đổi `module_id` kèm ghi chú `reviewer_note`), tự động đồng bộ lại WebGL và vô hiệu hóa chọn lọc cache MVT theo `plant_id`.
  - Tách bạch rõ 2 chỉ số vận hành `CLO2`: tỷ lệ hậu kiểm trên tổng quy mô trạm (`human_review_ratio_pct = 0,02%` trên thực nghiệm thật 4 trạm `31/145.979`, và `0,01%` trên kịch bản benchmark giả lập `3/36.739` — đều `< 1,5%`, mẫu số `total_modules`) và tỷ lệ ca lỗi bất định cần kỹ sư duyệt (`15,1%` trên Task 5.2 `TN19`; `22,96%` [`31/135`] trên Task 6.1 toàn 4 trạm, mẫu số `total_faults`).
- **Biên dịch PDF chuẩn IEC TS 62446-3 bằng `Typst` CLI trong `tokio::task::spawn_blocking` (`POST /api/campaigns/:id/report.pdf`):**
  - Sử dụng mẫu [iec_62446_3_report.typ](../../../modules/module3_digital_twin_app/templates/iec_62446_3_report.typ), thư mục tạm dọn dẹp tự động theo mẫu RAII (`TempDirGuard`), chống Path Traversal (`sanitize_crop_subpath`) và chống CSV Formula Injection khi xuất CSV O&M.
  - Kết quả đo tải song song (`week6_typst_pdf_benchmark.json`) chứng minh không chặn Tokio Event Loop (`40/40` truy vấn MVT song song đều thành công ở mức `3,58 – 6,93 ms`):

| Quy mô lỗi trong báo cáo | Thời gian biên dịch `Typst` CLI | Tổng thời gian HTTP E2E | Dung lượng PDF | Độ trễ `qc_queue` | Tăng RAM (`ΔRSS`) | `40` MVT song song (`Avg / P95`) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`50` lỗi** *(lần đầu khởi động cold)* | `513,29 ms` | `525,17 ms` | `51,15 KB` | `23,08 ms` | `+0,12 MB` | **`6,82 ms` / `26,74 ms`** (`40/40 OK`) |
| **`200` lỗi** | **`226,86 ms`** | `245,25 ms` | `68,07 KB` | `11,85 ms` | **`+0,00 MB`** | **`6,93 ms` / `23,36 ms`** (`40/40 OK`) |
| **`500` lỗi** | **`477,23 ms`** | `503,55 ms` | `104,04 KB` | `17,41 ms` | `+0,25 MB` | **`3,58 ms` / `24,30 ms`** (`40/40 OK`) |

- **Bằng chứng PDF mẫu nghiệm thu trực tiếp từ dữ liệu `REAL_AI` thực tế (`TN19`, `118` bản ghi lỗi):**
  - Tệp PDF mẫu: [IEC_62446_3_TN19_4a01fc62_sample.pdf](samples/IEC_62446_3_TN19_4a01fc62_sample.pdf) (`184,68 KiB`, `X-Report-Compile-Ms: 189,95 ms`, `X-Report-Fault-Count: 118`).
  - Metadata & SHA-256 kiểm chứng: [sample_pdf_metadata.json](samples/sample_pdf_metadata.json).

---

## 4. Tối ưu Dung lượng Gói WebAssembly (`wasm-opt -Oz` + `gzip -6`)

Từ bản SCADA đầy đủ ở Tuần 4 (`3.030.832 B` raw / `678.859 B` gzip), sau khi bật tối ưu kích thước `data-wasm-opt="z"` trong `trunk build --release` (`week6_wasm_size_benchmark.json`):

- **Dung lượng `.wasm` thô (Raw):** **`990,25 KB`** (`0,97 MB`, giảm **`-66,5%`** so với Tuần 4).
- **Dung lượng truyền tải qua NGINX (`gzip_comp_level 6`):** **`343,91 KB`** (giảm **`-48,1%`**, tải tức thì dưới `1s` trên kết nối 4G thực địa).

---

## 5. Vá Kiểm toán Cuối Tuần 6 (Chốt 100% Done Trước Tuần 7)

1. **Vá lỗi kiểu `INT2` (`rtk_fix_flag`) trong `fetch_all_strip_pairs_json`:** Đổi `Option<i32>` → `Option<i16>` khớp `SMALLINT` trong `01_schema.sql`, đảm bảo upload bật `dispatch_redis=true` không bị panic runtime.
2. **Kích hoạt `pmtiles_url` động từ `GET /api/plants` trên `solar_frontend`:** Deserialize `pmtiles_url` trong `PlantApiItem` và truyền trực tiếp vào `init_solargis_map`, sẵn sàng cho Cloudflare R2 CDN ở Tuần 7.
3. **Trả mã HTTP `503 Service Unavailable` tại `GET /api/health` khi `degraded`** và cập nhật Trigger `02_triggers.sql` cho phép đợt bay `COMPLETED` có `0` lỗi reset trạng thái tấm pin về `NORMAL / CoA 1`.
4. **Gia cố luồng đọc Multipart & bảo vệ CSV Formula Injection** trong `solar_backend` và chuẩn hóa placeholder `module_id` (`tn19_block1_string4_00459`) trên `RightInspectorDrawer`.
