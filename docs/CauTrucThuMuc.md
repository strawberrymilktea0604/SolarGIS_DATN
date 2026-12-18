solargis-digital-twin-rust/

├── .github/

│   └── workflows/               # CI tự động chạy test Python (pytest) \& Rust (cargo check)

├── docs/                        # Hồ sơ học thuật & Quy chế ĐATN

│   ├── DATA_CONTRACT.md         # Hợp đồng giao tiếp dữ liệu V6.1 + Phụ lục triển khai V6.3 (Khóa cứng lược đồ 7 bảng)

│   ├── Mau_DATN_01_Phieu_Giao_Nhiem_Vu.md         # Phiếu giao nhiệm vụ ĐATN chuẩn QĐ 483/QĐ-ĐHXDHN

│   ├── dac_ta_tong_quan_datn_solargis.md          # Đặc tả tổng quan đề tài ĐATN V6.3

│   ├── ke_hoach_phan_cong_chi_tiet_9_tuan_solargis.md # Kế hoạch phân công 9 tuần V6.3 (Giai đoạn 1 -> 3)

│   ├── chuan_hoa_form_phuong_phap_luan_va_khao_sat_toan_du_an.md # Chuẩn hóa Form 7 chương, Slide, Phương pháp luận & Ma trận khảo sát V6.3

│   ├── DESIGN.md                                  # Đặc tả hệ thống thiết kế giao diện SCADA/GIS & Chống AI Slop

│   ├── HUONG_DAN_CHAY_BACKEND_FRONTEND.md         # Hướng dẫn chạy Local Full-Stack & Triển khai VPS (.id.vn + R2 + CI/CD)

│   ├── CauTrucThuMuc.md                           # Cây cấu trúc thư mục dự án

│   ├── pttkht/                  # Hồ sơ & Sơ đồ 6 bước PTTKHT (PlantUML, DBML & PNG)

│   │   ├── PTTKHT_Buoc1_2_3_UseCase_ERD.md        # Đặc tả PTTKHT Bước 1 đến Bước 5 (Bản V6.3)

│   │   ├── 00_fdd_hierarchy.puml                  # Sơ đồ phân rã chức năng FDD

│   │   ├── 01_use_case.puml                       # Sơ đồ Use Case tổng thể

│   │   ├── 02_erd_7tables.puml                    # Sơ đồ ERD 7 bảng PostGIS (PlantUML)

│   │   ├── 02_erd_7tables.txt                     # Sơ đồ ERD 7 bảng PostGIS (DBML)

│   │   ├── 03_activity_diagrams.puml              # Sơ đồ hoạt động Activity toàn trình

│   │   ├── 04_sequence_diagrams.puml              # Sơ đồ tuần tự Sequence bất đồng bộ

│   │   ├── 05_clean_architecture.puml             # Sơ đồ kiến trúc 4 tầng Clean Architecture

│   │   └── images/                                # Ảnh PNG kết xuất của 06 sơ đồ PTTKHT

│   └── report/                  # Báo cáo thực nghiệm từng đầu việc & Bản thảo ĐATN

│       ├── task1_1_audit_4plants.csv              # Bảng kiểm kê thông số kỹ thuật gốc 4 trang trại Ninh Thuận

│       ├── module-1/                              # Hồ sơ thực nghiệm Module 1 (TV1: Tuần 1 -> Tuần 6)

│       │   ├── task1_2_pca_gap_interp/            # Minh chứng TV1: Nội suy PCA khóa hướng hàng + DBSCAN

│       │   ├── task1_3_ortho_tiles/               # Minh chứng TV1: Cắt tile 1024x1024 & PMTiles (--exclude -z 15-21)

│       │   ├── task2_1_ai1_ortho_obb/             # Minh chứng TV1: Khảo sát 4 họ & Train AI 1 (YOLO11s-OBB V3)

│       │   ├── task3_1_spatial_index/             # Minh chứng TV1: Suy luận cửa sổ trượt & Benchmark spatial_grid_index

│       │   ├── task4_1_topological_snapping_mass_spring/ # Minh chứng TV1: Nắn lưới tô-pô, Mass-Spring CG & Kiểm toán 4.1B

│       │   ├── task5_1_onnx_pipeline/             # Minh chứng TV1: Xuất ONNX FP32/FP16/INT8 & Pipeline .gpkg -> PostGIS

│       │   └── task6_1_6_2_end_to_end_and_cross_audit/   # Minh chứng TV1: Toàn trình 4 trạm M2, Quang học IEC 5x5 & Failure Cases

│       │   └── task7_0b_non_iid_and_visual_overlay/      # Minh chứng TV1 (7.0B-Geo): Non-IID 4 nhà máy, Kiểm toán TT12 & Warped UAV over Ortho Z21

│       ├── task1_4_rgb_split_dewarp/              # Minh chứng TV2: Spatial Split 15m & Khử méo DewarpData (P=K)

│       ├── task1_5_thermal_sdk_iec/               # Minh chứng TV2: DJI Thermal SDK & Chuẩn hóa 4 lớp IEC

│       ├── task2_2_ai2a_rgb_panel/                # Minh chứng TV2: Khảo sát 4 họ & Train AI 2A (RGB OBB)

│       ├── task2_3_ai2b_thermal_fault/            # Minh chứng TV2: Khảo sát 4 họ & Train AI 2B (4 lớp nhiệt)

│       ├── task3_2_dual_sensor_align/             # Minh chứng TV2: Đồng đăng ký RGB-Nhiệt đa độ cao & đa cảm biến

│       ├── task4_2_strip_homography/              # Minh chứng TV2: Bidirectional Strip Homography + Hartley DLT

│       ├── task4_2b_methodology_patch/            # Minh chứng TV2: Kiểm toán Val -> Strict Test & Benchmark công bố

│       ├── task5_2_hungarian_multiview_sync/      # Minh chứng TV2: Hungarian hai ngưỡng, Multi-View & Worker 3 giai đoạn

│       └── module-3/                              # Báo cáo kiểm thử tải & tiến độ Module 3 (Rust/PostGIS)

│

├── infra/                       # Hạ tầng Docker, NGINX Reverse Proxy & CSDL (TV3 chủ trì, TV1 hỗ trợ)

│   ├── docker-compose.yml       # Chạy trọn bộ 5 dịch vụ Field GCS (NGINX + Leptos WASM, Rust Backend, PostGIS, Redis, Worker)

│   ├── docker-compose.prod.yml  # (Tuần 7) Triển khai VPS dùng image dựng sẵn từ ghcr.io + SSL Origin CA

│   ├── Dockerfile.frontend      # (Tuần 7) Multi-stage Trunk WASM -> NGINX Single-Origin Reverse Proxy

│   ├── Dockerfile.backend       # Multi-stage Build Rust Axum + trình biên dịch Typst PDF (non-root appuser)

│   ├── Dockerfile.worker        # Build Python AI Worker (--platform=linux/amd64 + DJI SDK, non-root worker)

│   ├── check_sync_artifacts.py  # Kiểm tra & đồng bộ .env, DJI SDK, 4 bộ .gpkg/.pmtiles & trọng số .pt/.onnx

│   ├── nginx/

│   │   ├── default.conf         # Cấu hình NGINX Single-Origin cổng 80 (SSE proxy_buffering off, gzip WASM/MVT)

│   │   └── prod_ssl.conf        # Cấu hình NGINX Production HTTPS 443 + Cloudflare Origin CA (Full Strict)

│   ├── dji_tsdk/                # Thư viện gốc DJI Thermal SDK (linux/ *.so & windows/ *.dll + libv_list.ini)

│   └── postgres/

│       ├── ingest_gpkg_to_postgis.py # Nạp siêu tốc bộ .gpkg 4 trang trại vào PostGIS

│       ├── migrations/          # Migration SQL idempotent (20261214_task6_0_hardening.sql)

│       └── init/

│           ├── 01_schema.sql             # DDL 7 bảng PostGIS (EPSG:32649) & chỉ mục GIST

│           ├── 02_triggers.sql           # Trigger fn_sync_module_health_after_inspection (INSERT/UPDATE/DELETE)

│           ├── 03_mvt_funcs.sql          # Hàm truy vấn Vector Tiles get_solar_modules_mvt (ST_AsMVT)

│           └── 04_seed_and_benchmark.sql # Khởi tạo 4 trang trại, sinh lưới mẫu TN19 & đo EXPLAIN ANALYZE

│

├── packages/                    # Thư viện Python dùng chung giữa Module 1 \& Module 2

│   └── spatial\_grid\_index/      # \[TV1 xây dựng -> TV2 gọi API]

│       ├── pyproject.toml

│       ├── spatial\_grid\_index/

│       │   ├── \_\_init\_\_.py

│       │   ├── index.py         # STRtree + cKDTree (get\_candidates\_in\_radius, landmarks)

│       │   ├── snapping.py      # Topological Grid Snapping

│       │   └── mass\_spring.py   # Elastic Mass-Spring Regularization (mass\_spring\_refine)

│       ├── benchmarks/          # Kịch bản đo độ phức tạp cKDTree (5.000 truy vấn) & Sparse CG vs Dense

│       └── tests/               # Kiểm thử hợp đồng API, chuẩn hóa mã Block/String & nắn lưới 4 nhà máy

│

├── modules/                     # MÃ NGUỒN CHUYÊN BIỆT CỦA 3 THÀNH VIÊN

│   ├── module1\_ortho\_pipeline/  # \[THÀNH VIÊN 1 - 33%]

│   │   ├── pyproject.toml

│   │   ├── scripts/

│   │   │   ├── 01\_audit\_4plants.py                    # Kiểm kê thông số kỹ thuật 4 trang trại

│   │   │   ├── 02\_pca\_gap\_interp.py                   # Nội suy vùng pin méo theo PCA khóa hướng từng hàng + DBSCAN

│   │   │   ├── 03\_tile\_slicer.py                      # Cắt ảnh 1024x1024 \& SeamlineShift Augmentation

│   │   │   ├── 04\_build\_pmtiles.sh                    # Chạy gdal2tiles --xyz --exclude -z 15-21 -> .pmtiles

│   │   │   ├── 05\_generate\_week1\_reports.py           # Sinh biểu đồ & báo cáo nghiệm thu Tuần 1

│   │   │   ├── 06\_generate\_week2\_report.py            # Sinh biểu đồ & báo cáo khảo sát AI 1 Tuần 2

│   │   │   ├── 07\_week4\_topological\_snapping.py       # Nắn lưới tô-pô & đo Collinearity RMS 4 trang trại

│   │   │   ├── 08\_week4\_methodology\_audit\_4\_1b.py    # Kiểm toán Strict Test, đồng bộ 145.979 tấm & nén PMTiles

│   │   │   ├── 09\_export\_ai1\_onnx.py                  # Xuất & kiểm chứng đồ thị AI 1 sang ONNX (FP32/FP16/INT8 QDQ)

│   │   │   ├── 10\_benchmark\_ai1\_onnx.py               # Benchmark PyTorch vs ONNX Runtime trên GPU & CPU Laptop

│   │   │   ├── 11\_run\_ai1\_onnx\_gpkg\_pipeline.py      # Chạy Pipeline ONNX hoàn thiện .gpkg & đồng bộ PostGIS

│   │   │   ├── 12\_generate\_week5\_report.py            # Sinh biểu đồ & báo cáo Đầu việc 5.1

│   │   │   ├── 13\_week6\_cross\_altitude\_sensor\_audit.py # Khảo sát quang học IEC 5x5 px/cell & đa cảm biến 4 nhà máy

│   │   │   ├── 14\_week6\_failure\_cases\_analysis.py     # Phân tích định lượng & Gallery Worst-case Failure Cases AI 1

│   │   │   ├── 15\_week6\_e2e\_4plants\_m2\_benchmark.py  # Đo End-to-End Throughput & SLA toàn trình 4 nhà máy (Mốc M2)

│   │   │   ├── 16\_generate\_week6\_report.py            # Tổng hợp báo cáo nghiệm thu Đầu việc 6.1 & 6.2

│   │   │   ├── 17\_audit\_tt12\_pca\_vs\_onnx\_sample.py      # Kiểm toán phân tầng độc lập 80 mẫu PCA V3 vs 20 mẫu ONNX-only TT12

│   │   │   ├── 18\_week7\_non\_iid\_4plants\_profile.py       # Tổng hợp hồ sơ Non-IID 4 nhà máy cho 4 Client PFL & đồng bộ TT12

│   │   │   ├── 19\_week7\_warped\_uav\_over\_ortho\_z21.py     # Xuất bộ ảnh đối chiếu Warped UAV RGB trên nền Ortho Z21 (Alpha 50% & Checkerboard)

│   │   │   └── QGIS/                                  # Tập lệnh tiện ích PyQGIS tạo lưới, mã module\_id & aoi\_boundary

│   │   ├── training/                                  # Chuẩn bị dữ liệu & Notebook khảo sát 4 họ / Train Full AI 1 V3

│   │   ├── inference/                                 # Suy luận cửa sổ trượt, thuần ONNX Runtime, hoàn thiện .gpkg & PostGIS Sync

│   │   │   ├── sliding\_window\_infer.py

│   │   │   ├── onnx\_obb\_infer.py

│   │   │   ├── ortho\_gpkg\_pipeline.py

│   │   │   └── postgis\_sync.py

│   │   ├── worker/                                    # Worker lắng nghe hàng đợi queue:solargis:ortho\_jobs

│   │   │   └── ortho\_redis\_worker.py

│   │   └── tests/                                     # Unit tests ONNX Pipeline, PostGIS Sync, Worker & Kiểm định Tuần 6

│   │

│   ├── module2\_uav\_thermal\_ai/  # \[THÀNH VIÊN 2 - 33%]

│   │   ├── pyproject.toml

│   │   ├── preprocessing/

│   │   │   ├── spatial\_split\_15m.py     # Chia tập Train/Val/Test cách ly dải đệm 15m

│   │   │   ├── dewarp\_undistort.py      # Khử méo DewarpData (W/2, H/2 \& cv2.undistortPoints P=K)

│   │   │   └── dji\_dirp\_decoder.py      # Giải mã R-JPEG đủ 4 trường (emissivity=0.85, d<=25m)

│   │   ├── training/
│   │   │   ├── 01\_prepare\_colab\_datasets.py # Sinh Stratified Subset 30% + OBB Copy-Paste bám hàng pin & cổng phổ Ironbow
│   │   │   ├── 02\_colab\_train\_and\_benchmark.py # Khảo sát 4 họ mô hình & Train Full AI 2A / AI 2B trên Colab Pro
│   │   │   ├── verify\_task2\_2\_ai2a.py       # Kiểm định độc lập trọng số & xuất biểu đồ tập Test AI 2A
│   │   │   ├── HUONG\_DAN\_TRAIN\_COLAB\_TUAN2.md # Hướng dẫn chạy huấn luyện & cơ chế --resume trên Google Colab Pro
│   │   │   ├── ai2a\_rgb\_panel/               # Cấu hình YAML huấn luyện AI 2A (tấm pin ảnh lẻ RGB 1024x1024)
│   │   │   └── ai2b\_thermal\_fault/           # Cấu hình YAML huấn luyện AI 2B (4 lớp lỗi nhiệt IEC 62446-3 640x640)

│   │   ├── mapping/

│   │   │   ├── dual\_sensor\_align.py     # Ghép cặp RGB-Nhiệt theo độ cao 31m/35m/42m

│   │   │   ├── strip\_homography.py      # Bidirectional Strip Anchoring (4-DoF/6-DoF + Hartley DLT)

│   │   │   ├── hungarian\_matcher.py     # Ghép cặp tối ưu Hungarian hai ngưỡng

│   │   │   └── multiview\_agg.py         # Khử trùng lặp đa góc nhìn (chọn ảnh nadir nhất)

│   │   └── worker/

│   │       └── redis\_consumer.py        # Lắng nghe queue:solargis:strip\_inspection\_jobs

│   │

│   └── module3\_digital\_twin\_app/# \[THÀNH VIÊN 3 - 34% | 100% FULL-STACK RUST]

│       ├── Cargo.toml                   # Rust Workspace 3 Crates (shared, backend, frontend)

│       ├── crates/

│       │   ├── solar\_shared/            # Struct/DTO dùng chung (x86_64 & wasm32), Enum CoA 1/2/3, EXIF

│       │   ├── solar\_backend/           # Axum REST API, SQLx PostGIS, Redis Pub/Sub SSE, Typst PDF

│       │   └── solar\_frontend/          # Leptos CSR/WASM + Trunk + #[wasm_bindgen] MapLibre GL JS (60 FPS)

│       │       ├── Trunk.toml           # Cấu hình đóng gói WebAssembly & Proxy API sang cổng 8080

│       │       ├── index.html           # Entrypoint nạp WASM & stylesheet MapLibre GL

│       │       ├── js/maplibre\_bridge.js# Thin JS-Bridge (4 hàm FFI bậc cao điều khiển WebGL)

│       │       └── src/                 # Reactive Components, Inspector Drawer, QC Queue (Leptos)

│       └── templates/

│           └── iec\_62446\_3\_report.typ   # Mẫu biên bản bảo trì chuẩn IEC TS 62446-3 (Typst)

│

├── data/                        # Dữ liệu cục bộ (KHÔNG đẩy file nặng lên Git)

│   ├── raw/                     # .tif, \_W.JPG, \_T.JPG (ignored)

│   ├── gpkg/                    # thuannam19\_master.gpkg \& các file .gpkg 4 nhà máy

│   └── artifacts/               # Trọng số .pt, .onnx, .pmtiles & log train (ignored - lưu trên Drive/Releases)

│       ├── weights/module1/     # Trọng số production AI 1 (.pt & .onnx FP32/FP16/INT8) cho Pipeline Ortho

│       ├── weights/module2/     # Trọng số production AI 2A & AI 2B (.pt & .onnx) nạp cho AI Worker

│       └── training\_runs/       # Lịch sử chạy & checkpoint trung gian từ Colab (runs\_week2, ...)

│

├── .gitignore

├── Makefile                     # Lệnh tắt: make up, make test, make tiles-tn19

└── README.md



