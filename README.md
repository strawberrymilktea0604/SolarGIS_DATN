# SolarGIS Digital Twin (`solargis-digital-twin-rust`)

**Đề tài Đồ án Tốt nghiệp Khoa học Máy tính (`7724162`) — Trường Đại học Xây dựng Hà Nội (HUCE)**  
*Hệ thống Bản sao số (Digital Twin) và Trí tuệ Nhân tạo Đa luồng trong Giám sát, Định vị Khuyết tật Nhà máy Điện mặt trời từ Dữ liệu UAV*

---

## 1. Kiến trúc Phân chia 03 Module Độc lập (`33% – 33% – 34%`)

| Thành viên | Module Phụ trách | Thư mục Mã nguồn Chính |
| :--- | :--- | :--- |
| **Thành viên 1 (`33%`)** | **Module 1:** Pipeline AI 1 Nhận diện Bản đồ Ortho chính (Bắt vùng pin méo), Nội suy Lưới PCA Khóa Hướng Từng Hàng, Thư viện `spatial_grid_index` & Xuất `PMTiles / XYZ WebP` | `packages/spatial_grid_index/`<br>`modules/module1_ortho_pipeline/` |
| **Thành viên 2 (`33%`)** | **Module 2:** Pipeline AI 2 Nhận diện Ảnh lẻ RGB + Lỗi Nhiệt (Chuẩn IEC TS 62446-3:2017 & `DJI Thermal SDK`), Khử méo `DewarpData` (`P=K`), Ánh xạ `Bidirectional Strip Homography` + `Hungarian` & `Multi-View Deduplication` | `modules/module2_uav_thermal_ai/` |
| **Thành viên 3 (`34%`)** | **Module 3:** Thiết kế PTTKHT 6 Bước, CSDL Không gian PostGIS 7 Bảng (`ST_AsMVT` + Trigger An toàn Thời gian) & Phần mềm Web Quản trị Bản sao số **100% Full-Stack Rust** (`Axum` Backend + `Leptos WASM` Frontend + `wasm-bindgen` MapLibre WebGL 60 FPS + `Typst PDF`) | `infra/`<br>`docs/pttkht/`<br>`modules/module3_digital_twin_app/` |

---

## 2. Lệnh Khởi chạy Nhanh (Quick Start)

```bash
# 1. Khởi chạy hạ tầng PostGIS 16-3.4 (tự động nạp 01_schema.sql -> 04_seed_and_benchmark.sql) & Redis 7
make up

# 2. Mở phiên truy vấn SQL trực tiếp vào container PostGIS
make psql

# 3. Kiểm tra biên dịch Workspace Rust của Module 3
make check-rust
```

---

## 3. Tài liệu Đặc tả, Phương pháp luận & Thiết kế Hệ thống (Bản chuẩn hóa V6.3)
- [Phiếu Giao Nhiệm vụ ĐATN (`Mẫu ĐATN-01` — QĐ `483/QĐ-ĐHXDHN`)](docs/Mau_DATN_01_Phieu_Giao_Nhiem_Vu.md)
- [Nhật ký Thực hiện ĐATN (`Mẫu ĐATN-02` — QĐ `483/QĐ-ĐHXDHN`, Tuần 1)](docs/Mau_DATN_02_Nhat_Ky_Thuc_Hien.md)
- [Đặc tả Tổng quan Đề tài ĐATN V6.3](docs/dac_ta_tong_quan_datn_solargis.md)
- [Kế hoạch Phân công Chi tiết 9 Tuần V6.3 (`16/11/2026` – `17/01/2027`)](docs/ke_hoach_phan_cong_chi_tiet_9_tuan_solargis.md)
- [Chuẩn hóa Form Báo cáo 7 Chương, Slide, Phương pháp luận & Ma trận Khảo sát Toàn Dự án](docs/chuan_hoa_form_phuong_phap_luan_va_khao_sat_toan_du_an.md)
- [Hợp đồng Giao tiếp Dữ liệu Liên Module (`DATA_CONTRACT.md`)](docs/DATA_CONTRACT.md)
- [Đặc tả Thiết kế Giao diện SCADA/GIS (`DESIGN.md`)](docs/DESIGN.md)
- [Hướng dẫn Khởi chạy Local & Triển khai Hybrid (`Field GCS Docker` + `VPS .id.vn / Cloudflare R2 / CI-CD`)](docs/HUONG_DAN_CHAY_BACKEND_FRONTEND.md)
- [Cấu trúc Thư mục Dự án](docs/CauTrucThuMuc.md)
- [Hồ sơ PTTKHT Bước 1 đến Bước 5 V6.3 (FDD, 7 Use Cases, ERD 7 Bảng PostGIS, Activity, Sequence & Clean Architecture)](docs/pttkht/PTTKHT_Buoc1_2_3_UseCase_ERD.md)
  - Sơ đồ Phân rã Chức năng (FDD): [00_fdd_hierarchy.puml](docs/pttkht/00_fdd_hierarchy.puml)
  - Sơ đồ Use Case Tổng thể: [01_use_case.puml](docs/pttkht/01_use_case.puml)
  - Sơ đồ ERD 7 Bảng PostGIS: [02_erd_7tables.puml](docs/pttkht/02_erd_7tables.puml) | [02_erd_7tables.txt (DBML)](docs/pttkht/02_erd_7tables.txt)
  - Sơ đồ Hoạt động (Activity): [03_activity_diagrams.puml](docs/pttkht/03_activity_diagrams.puml)
  - Sơ đồ Tuần tự (Sequence): [04_sequence_diagrams.puml](docs/pttkht/04_sequence_diagrams.puml)
  - Sơ đồ Kiến trúc 4 Tầng (Clean Architecture): [05_clean_architecture.puml](docs/pttkht/05_clean_architecture.puml)

---

## 4. Tái lập Dữ liệu & Kiểm chứng Toàn vẹn (`ARTIFACT_MANIFEST_SHA256.json`)
Các tệp dữ liệu lớn (`.gpkg`, `.pmtiles`, ảnh UAV gốc và tập chia `15m`) được loại khỏi Git qua `.gitignore`. Khi clone mới `origin/main`, cần tải bộ dữ liệu từ thư mục lưu trữ chung của nhóm (Google Drive dự án) đặt vào `data/` theo [CauTrucThuMuc.md](docs/CauTrucThuMuc.md) và đối chiếu mã băm SHA-256 của 19 artifact cốt lõi với [ARTIFACT_MANIFEST_SHA256.json](docs/report/ARTIFACT_MANIFEST_SHA256.json).
