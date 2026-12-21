# Hướng Dẫn Chi Tiết Từng Bước Công Việc Tuần 7 & Quy Trình Push Git Theo Từng Việc Nhỏ (`28/12/2026` – `03/01/2027`)

Tài liệu này chia toàn bộ khối lượng **Tuần 7 (Mở đầu Giai đoạn 3 — Bản V6.3)** từ [ke_hoach_phan_cong_chi_tiet_9_tuan_solargis.md](file:///d:/SolarGIS_DATN/docs/ke_hoach_phan_cong_chi_tiet_9_tuan_solargis.md#L393-L419) và [chuan_hoa_form_phuong_phap_luan_va_khao_sat_toan_du_an.md](file:///d:/SolarGIS_DATN/docs/chuan_hoa_form_phuong_phap_luan_va_khao_sat_toan_du_an.md#L318-L328) thành **12 việc nhỏ độc lập (Atomic Tasks)**. Hoàn thành đến việc nhỏ nào, bạn kiểm chứng nhanh và **commit + push lên Git ngay tại mốc đó**.

> [!IMPORTANT]
> **Hiện trạng Git thực tế trên máy của bạn lúc này (`feature/module_1` — TV1 Phạm Hồng Thái):**
> - Thư mục làm việc hiện tại sạch (`working tree clean`), nhưng nhánh local `feature/module_1` đang **đi trước `origin/feature/module_1` 6 commits** (bao gồm commit `6798d1e` cập nhật [CauTrucThuMuc.md](file:///d:/SolarGIS_DATN/docs/CauTrucThuMuc.md) đồng bộ đến Tuần 6 và merge commit `7665acd` từ `main`).
> - Vì bạn đang dùng **Windows PowerShell 5.1**, toàn bộ lệnh dưới đây đều viết chuẩn cú pháp PowerShell (không dùng `&&` của Bash).

---

## Tổng Quan Lộ Trình 12 Việc Nhỏ & 12 Mốc Push Git Tuần 7

```mermaid
flowchart TD
    B0["Bước 0: Push 6 commit tồn đọng Tuần 6 & tạo nhánh Tuần 7"] --> A1["Việc 7.0.1: Chốt Hình 1.1, Ký hiệu Toán & Số liệu V3 M2 + Push #1"]
    A1 --> A2["Việc 7.0.2: Tạo .dockerignore, Dockerfile.frontend NGINX Single-Origin + Push #2"]
    A2 --> A3["Việc 7.0.3: Nâng cấp docker-compose.yml chạy 5 dịch vụ 1 lệnh + Push #3"]
    A3 --> A4["Việc 7.0.4: Đẩy 4 gói PMTiles 77.82MB lên Cloudflare R2 & Script chuyển CDN + Push #4"]
    A4 --> A5["Việc 7.0.5: Nâng cấp CI/CD ghcr.io & Triển khai VPS .id.vn SSL Full Strict + Push #5 & Merge PR"]
    A5 --> C0["Việc 7.1.0: Khởi tạo khung Quyển riêng TV1 & Phần đầu quyển + Push #6"]
    C0 --> C1["Việc 7.1.1: Viết Chương 1 - Sự cần thiết, RQ/H, Hình 1.1 & Phương pháp luận + Push #7"]
    C1 --> C2["Việc 7.1.2: Viết Chương 2 - Cơ sở lý thuyết, Bảng DOTAv1 ngoài mạng & Khoảng trống K1..K4 + Push #8"]
    C2 --> C3["Việc 7.1.3: Viết Chương 3 - Giải thuật PCA/AI1/Snapping, Big-O & Bảng Kế thừa-Mới + Push #9"]
    C3 --> C4["Việc 7.1.4: Viết Chương 4 - Dữ liệu 145.979 tấm V3, Block Split & Quy tắc chọn trên Val + Push #10"]
    C4 --> C5["Việc 7.1.5: Viết Chương 5 - Kết quả thực nghiệm trả lời RQ & Failure Cases + Push #11"]
```

### Quy ước phân nhánh Git trong Tuần 7 để 3 thành viên không đụng độ (Zero Merge Conflict)
1. **Nhánh hạ tầng & tài sản dùng chung (`Đầu việc 7.0` — Ngày 1 & Ngày 2):** Tạo nhánh `feat/week7-hybrid-deploy-and-shared` từ `main` mới nhất. Khi xong trọn cụm `7.0.1` $\rightarrow$ `7.0.5`, mở Pull Request gộp vào `main` để cả 3 thành viên (`TV1`, `TV2`, `TV3`) cùng kéo về.
2. **Nhánh viết quyển thuyết minh cá nhân (`Đầu việc 7.1` của TV1 — Ngày 3 đến Ngày 7):** Quay về nhánh cá nhân `feature/module_1`, đặt bản thảo 5 chương trong `docs/report/module-1/thesis_tv1/`. Viết xong chương nào push ngay chương đó lên `origin/feature/module_1`.

---

## BƯỚC 0: Đẩy Sạch 6 Commit Tồn Đọng Cuối Tuần 6 & Chuẩn Bị Nhánh Tuần 7 *(~5 phút)*

### 1. Việc cần làm
1. Kiểm tra lại 6 commit đang nằm ở local `feature/module_1` và đẩy lên GitHub để đồng bộ nhánh cá nhân.
2. Cập nhật nhánh `main` mới nhất từ `origin/main` rồi tách nhánh chung `feat/week7-hybrid-deploy-and-shared` để bắt đầu `Đầu việc 7.0`.

### 2. Lệnh thực thi & Push Git (Mốc #0)
Mở PowerShell tại thư mục gốc `d:\SolarGIS_DATN`:

```powershell
# 1. Xem lại các commit chưa push trên feature/module_1
git status
git log origin/feature/module_1..HEAD --oneline

# 2. Đẩy 6 commit tồn đọng (cập nhật CauTrucThuMuc.md Tuần 6) lên GitHub
git push origin feature/module_1
```

*(Nếu muốn gộp luôn commit `6798d1e` cập nhật `CauTrucThuMuc.md` vào `main`, bạn mở PR từ `feature/module_1` $\rightarrow$ `main` trên GitHub và Merge, sau đó chạy tiếp lệnh dưới đây để mở nhánh làm việc cho Đầu việc 7.0):*

```powershell
# 3. Chuyển về main, kéo code mới nhất và tạo nhánh cho Đầu việc chung 7.0
git checkout main
git pull origin main
git checkout -b feat/week7-hybrid-deploy-and-shared
git push -u origin feat/week7-hybrid-deploy-and-shared
```

---

## CỤM A — ĐẦU VIỆC CHUNG `7.0`: Tài Sản Học Thuật Nền Tảng & Triển Khai Lai 2 Tầng (`28/12` – `29/12/2026`)
*(Phân công: Bạn — TV1 Nhóm trưởng chủ trì mục học thuật chung `7.0.1` và mảng PMTiles R2 `7.0.4`, phối hợp cùng TV3 chủ trì Docker/NGINX/VPS `7.0.2, 7.0.3, 7.0.5` và TV2 kiểm chứng container AI Worker).*

---

### Việc nhỏ `7.0.1`: Chốt `Hình 1.1` Ranh Giới Cá Nhân, Bảng Ký Hiệu Toán & Khóa Số Liệu Chuẩn V3 M2
- [x] **Trạng thái:** Đã hoàn thành & Push (`07a9881`)

#### 1. Các bước thao tác chi tiết
1. **Điền kín thông tin hành chính còn khuyết trong Phiếu giao nhiệm vụ:**
   - Mở [Mau_DATN_01_Phieu_Giao_Nhiem_Vu.md](file:///d:/SolarGIS_DATN/docs/Mau_DATN_01_Phieu_Giao_Nhiem_Vu.md#L13-L20), điền chính xác `[Điền Lớp]` của 3 thành viên, `[Điền MSSV]` của Nguyễn Hải Cường và `[Họ hàm, Học vị, Họ và tên GVHD]`, sau đó xuất/cập nhật đồng bộ sang file Word [Mau_DATN_01_Phieu_Giao_Nhiem_Vu.docx](file:///d:/SolarGIS_DATN/docs/Mau_DATN_01_Phieu_Giao_Nhiem_Vu.docx).
2. **Tạo thư mục tài sản học thuật dùng chung `docs/thesis_shared/`:**
   - **Tệp 1 — Sơ đồ tổng thể `docs/thesis_shared/fig1_1_system_architecture.puml` (hoặc `.drawio`) và xuất 3 ảnh PNG (`300 DPI`):**
     - Vẽ luồng tổng thể 3 khối (`Module 1: Ortho Pipeline & spatial_grid_index` $\rightarrow$ `PostGIS 7 Bảng & Redis` $\leftrightarrow$ `Module 2: Dual-Sensor Thermal AI Worker` $\leftrightarrow$ `Module 3: Full-Stack Rust Axum + Leptos WASM 60 FPS + Typst PDF`).
     - Xuất **03 phiên bản ảnh** cho Chương 1 của 3 quyển riêng, mỗi ảnh dùng **khung nét đứt màu đỏ** ghi nhãn *"Phạm vi đồ án cá nhân"*:
       - `fig1_1_scope_tv1.png`: Khoanh nét đứt đỏ quanh **Module 1 + `spatial_grid_index` + `PMTiles`**.
       - `fig1_1_scope_tv2.png`: Khoanh nét đứt đỏ quanh **Module 2 + `DJI Thermal SDK` + `AI Worker`**.
       - `fig1_1_scope_tv3.png`: Khoanh nét đứt đỏ quanh **Module 3 (`PTTKHT + PostGIS 7 bảng + Rust Workspace + Hạ tầng Lai`)**.
   - **Tệp 2 — Chuẩn hóa ký hiệu & con số khóa cứng `docs/thesis_shared/QUY_CHUAN_KY_HIEU_VA_SO_LIEU_V3.md`:**
     - **Danh mục chữ viết tắt thống nhất:** `AGL`, `AOI`, `CoA`, `CSR`, `DBSCAN`, `DLT`, `DSM`, `FFI`, `GSD`, `HBB`, `ICPs`, `MVT`, `NMS`, `OBB`, `O&M`, `PCA`, `POA`, `QDQ`, `RTK`, `SSE`, `SWA`, `UAV`, `UTM`, `WASM`.
     - **Bảng ký hiệu toán học thống nhất:**
       - Hệ trục nội tại String: $\vec{u} = (\cos\theta, \sin\theta)$, $\vec{v} = (-u_y, u_x)$, bước lưới $(\Delta u, \Delta v)$.
       - Bức xạ & nhiệt học IEC TS 62446-3: $G_{\text{POA}}\ (\text{W/m}^2)$, $\varepsilon = 0,85$, $T_{\max}$, $T_{\text{median\_string}}$, $\Delta T_{\text{measured}} = T_{\max} - T_{\text{median\_string}}$, $\Delta T_{\text{norm}} = \Delta T_{\text{measured}} \times (1000 / G_{\text{POA}})$.
       - Phép chiếu & ghép cặp: Ma trận nội tại $K$, ma trận đồng trục $H_{\text{thermal}\rightarrow\text{rgb}}^{(h)}$, ma trận phối cảnh $H_t \in \mathbb{R}^{3\times 3}$, số điều kiện $\kappa_8(A)$, chi phí Hungarian $C_{ij}$.
     - **Bộ số liệu V3 khóa cứng sau Mốc M2 (Cấm viết lệch giữa 3 quyển):**
       - Tổng số tấm pin 4 trạm: **`145.979` tấm** (`TN19: 36.739` | `BIM2: 21.418` | `TNDL: 50.825` | `TT12: 36.997`), trong đó khôi phục vùng méo đường ghép **`+5.955` tấm** (`140.024` gốc QGIS $\rightarrow$ `145.979` hoàn chỉnh).
       - Bản đồ nền `.pmtiles` 4 trạm (`--xyz --exclude -z 15-21`): **`77,82 MB`** (`TN19: 12,72 MB`, `BIM2: 24,85 MB`, `TNDL: 19,04 MB`, `TT12: 21,21 MB`), cắt giảm **`78,53%`** ô rỗng.

#### 2. Kiểm tra & Push Git (Mốc #1)
```powershell
git status
git add docs/Mau_DATN_01_Phieu_Giao_Nhiem_Vu.md docs/Mau_DATN_01_Phieu_Giao_Nhiem_Vu.docx docs/thesis_shared/
git commit -m "docs(week7,shared): lock Figure 1.1 personal boundaries, math notations and V3 M2 metrics"
git push origin feat/week7-hybrid-deploy-and-shared
```

---

### Việc nhỏ `7.0.2`: Tạo `.dockerignore`, Xây Dựng `infra/Dockerfile.frontend` (`NGINX Single-Origin`) & Khóa CORS Backend
- [ ] **Trạng thái:** Chưa thực hiện

#### 1. Các bước thao tác chi tiết
1. **Tạo file `.dockerignore` ở thư mục gốc `d:\SolarGIS_DATN\.dockerignore`:**
   - Loại trừ toàn bộ dữ liệu nặng và thư mục build tạm để tốc độ gửi Docker build context chỉ mất `< 1 giây`:
     ```gitignore
     .git
     .github
     .env
     .env.*
     !.env.example
     data/
     runs/
     runs_*/
     weights_final/
     propotypes/
     graphify-out/
     **/target/
     **/dist/
     **/__pycache__/
     **/.pytest_cache/
     docs/
     ```
2. **Tạo file cấu hình Reverse Proxy `infra/nginx/default.conf`:**
   - Thiết lập cổng biên **Single-Origin** vừa phục vụ tĩnh `Leptos WASM` vừa chuyển tiếp `/api/` và `/tiles/` sang `http://backend:8080`:
     - Đặt `client_max_body_size 100M;` (khớp cơ chế chia lô `5–8 cặp ảnh/request < 50 MB` dưới trần Cloudflare Proxy).
     - Bật `gzip on;` với `gzip_types text/plain text/css application/json application/javascript application/wasm application/vnd.mapbox-vector-tile;`.
     - `location /api/events/stream`: **bắt buộc** có `proxy_http_version 1.1;`, `proxy_set_header Connection "";`, `proxy_buffering off;`, `proxy_cache off;`, `proxy_read_timeout 3600s;` để sự kiện SSE đẩy màu lỗi tức thì `< 100 ms`.
     - `location /api/` và `location /tiles/`: `proxy_pass http://backend:8080;`.
     - `location /`: `root /usr/share/nginx/html; index index.html; try_files $uri $uri/ /index.html;`.
3. **Tạo `infra/Dockerfile.frontend` (Multi-stage Build):**
   - *Stage 1 (`builder` từ `rust:1-bookworm`):* Cài `wasm32-unknown-unknown`, `trunk` và `binaryen` (`wasm-opt`); copy `modules/module3_digital_twin_app/Cargo.toml`, `Cargo.lock`, `crates/solar_shared` và `crates/solar_frontend` (lưu ý: tạo thư mục stub hoặc lọc workspace để build riêng `solar_frontend` không cần kéo `solar_backend`, hoặc copy `crates/` và chạy `trunk build --release` tại `crates/solar_frontend`).
   - *Stage 2 (`nginx:1.27-alpine`):* Copy kết quả `dist/` từ Stage 1 sang `/usr/share/nginx/html` và copy `infra/nginx/default.conf` sang `/etc/nginx/conf.d/default.conf`.
4. **Siết chặt CORS trong [main.rs](file:///d:/SolarGIS_DATN/modules/module3_digital_twin_app/crates/solar_backend/src/main.rs):**
   - Thay `CorsLayer::permissive()` bằng đọc biến môi trường `CORS_ALLOWED_ORIGINS`: khi chạy qua `NGINX Single-Origin` (biến rỗng hoặc không đặt), không mở wildcard CORS; khi chạy dev local (`trunk serve` ở cổng `3000`), đặt `CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000`.

#### 2. Tiêu chí nghiệm thu trước khi Commit
```powershell
# 1. Kiểm tra Rust workspace vẫn biên dịch sạch 100%
Push-Location modules\module3_digital_twin_app
cargo check --workspace
cargo check -p solar_frontend --target wasm32-unknown-unknown
Pop-Location

# 2. Kiểm tra đóng gói thành công container frontend
docker build -f infra/Dockerfile.frontend -t solargis-frontend:local .
```

#### 3. Push Git (Mốc #2)
```powershell
git status
git add .dockerignore infra/nginx/default.conf infra/Dockerfile.frontend modules/module3_digital_twin_app/crates/solar_backend/src/main.rs
git commit -m "feat(infra,week7): add .dockerignore, multi-stage Dockerfile.frontend and NGINX Single-Origin proxy"
git push origin feat/week7-hybrid-deploy-and-shared
```

---

### Việc nhỏ `7.0.3`: Hoàn Thiện `infra/docker-compose.yml` Chạy Trọn 5 Dịch Vụ Bằng 1 Lệnh (`Field GCS Mode`)
- [ ] **Trạng thái:** Chưa thực hiện

#### 1. Các bước thao tác chi tiết
1. **Cập nhật [docker-compose.yml](file:///d:/SolarGIS_DATN/infra/docker-compose.yml):**
   - Bổ sung service thứ 5 `frontend` (build từ `infra/Dockerfile.frontend`, mở cổng `${FRONTEND_PORT:-80}:80`, `depends_on: backend`).
   - **Gia cố bảo mật mạng nội bộ:**
     - Khóa cổng `postgis` chỉ nghe loopback máy trạm: `127.0.0.1:${POSTGRES_PORT:-5433}:5432`.
     - Cấu hình `redis` yêu cầu mật khẩu (`command: ["redis-server", "--appendonly", "yes", "--requirepass", "${REDIS_PASSWORD}"]`) và khóa cổng `127.0.0.1:6379:6379`; cập nhật `REDIS_URL: redis://:${REDIS_PASSWORD}@redis:6379` ở `backend` và `worker`.
     - Khóa cổng `backend` ở `127.0.0.1:8080:8080` (mọi truy cập bên ngoài đi qua cổng `80/443` của `frontend` NGINX).
   - **Gia cố vận hành Linux:** Thêm giới hạn `mem_limit` (`postgis: 1536m`, `redis: 256m`, `backend: 512m`, `frontend: 128m`, `worker: 3072m`) và xoay vòng log cho cả 5 dịch vụ:
     ```yaml
     logging:
       driver: "json-file"
       options:
         max-size: "10m"
         max-file: "3"
     ```
2. **Cập nhật [.env.example](file:///d:/SolarGIS_DATN/.env.example) và [Makefile](file:///d:/SolarGIS_DATN/Makefile):**
   - Thêm mẫu biến `REDIS_PASSWORD=change_me_redis_secret`, `FRONTEND_PORT=80`, `CORS_ALLOWED_ORIGINS=http://localhost:3000` vào `.env.example` (đồng thời bạn cập nhật biến tương ứng vào `.env` cục bộ trên máy).

> [!CAUTION]
> Tuyệt đối không bao giờ chạy `git add .env` hay đưa mật khẩu thật vào `docker-compose.yml`. Trước mỗi lệnh commit hạ tầng, luôn chạy `git status` để chắc chắn `.env` đang bị `.gitignore` chặn hoàn toàn.

#### 2. Tiêu chí nghiệm thu trước khi Commit
```powershell
# Chạy trọn bộ 5 container bằng đúng 1 lệnh duy nhất
docker compose --env-file .env -f infra/docker-compose.yml up -d --build
docker ps

# Kiểm tra API health đi xuyên qua NGINX Single-Origin ở cổng 80
curl.exe -s http://localhost/api/health
```
*(Mở trình duyệt tại `http://localhost`, xác nhận tải mượt 4 nhà máy `145.979` tấm pin ở `60 FPS` và luồng SSE hoạt động không bị lỗi CORS).*

#### 3. Push Git (Mốc #3)
```powershell
git status
git add infra/docker-compose.yml .env.example Makefile
git commit -m "feat(infra,week7): complete 5-service single-command docker-compose with loopback and log hardening"
git push origin feat/week7-hybrid-deploy-and-shared
```

---

### Việc nhỏ `7.0.4`: Đẩy 04 Gói `.pmtiles` (`77,82 MB`) Lên `Cloudflare R2` & Viết Script Chuyển Đổi `Local <-> R2 CDN` *(TV1 Chủ Trì)*
- [ ] **Trạng thái:** Chưa thực hiện

#### 1. Các bước thao tác chi tiết
1. **Khởi tạo Bucket & Upload 4 tệp `.pmtiles` trên Cloudflare Dashboard:**
   - Tạo R2 Bucket (ví dụ `solargis-pmtiles`), tải lên 4 tệp trong `data/artifacts/`:
     `tn19_ortho.pmtiles` (`12,72 MB`), `bim2_ortho.pmtiles` (`24,85 MB`), `tndl_ortho.pmtiles` (`19,04 MB`), `tt12_ortho.pmtiles` (`21,21 MB`).
   - Trong mục **Settings $\rightarrow$ Custom Domains** của Bucket, nối tên miền phụ `cdn.<ten-mien>.id.vn`.
2. **Lưu file chuẩn cấu hình CORS `infra/r2_cors_policy.json` trong Repo và dán lên R2 Bucket CORS Policy:**
   ```json
   [
     {
       "AllowedOrigins": [
         "https://solargis.<ten-mien>.id.vn",
         "http://localhost",
         "http://localhost:3000"
       ],
       "AllowedMethods": ["GET", "HEAD"],
       "AllowedHeaders": ["Range", "If-None-Match", "Content-Type"],
       "ExposeHeaders": ["Content-Range", "Content-Length", "ETag", "Accept-Ranges"],
       "MaxAgeSeconds": 86400
     }
   ]
   ```
3. **Viết script `infra/postgres/switch_pmtiles_source.py`:**
   - Cho phép chuyển đổi linh hoạt cột `pmtiles_url` trong bảng `solar_plants` giữa 2 chế độ mà không phải sửa code WASM (vì hàm `buildPmtilesUrl` trong [maplibre_bridge.js](file:///d:/SolarGIS_DATN/modules/module3_digital_twin_app/crates/solar_frontend/js/maplibre_bridge.js#L36-L45) đã tự động nhận diện cả `/tiles/...` lẫn `https://cdn...`):
     - `--mode local`: cập nhật về `/tiles/{code}_ortho.pmtiles` (chạy Offline 100% tại công trường Ninh Thuận).
     - `--mode r2 --base-url https://cdn.<ten-mien>.id.vn`: cập nhật sang `https://cdn.<ten-mien>.id.vn/{code}_ortho.pmtiles` (chạy Cloud VPS `0đ` băng thông).

#### 2. Tiêu chí nghiệm thu & Thu số liệu cho Chương 6 của TV1
```powershell
# Kiểm chứng phản hồi HTTP 206 Partial Content (Byte-Range Request) trực tiếp từ Cloudflare R2
curl.exe -I -H "Range: bytes=0-16383" https://cdn.<ten-mien>.id.vn/tn19_ortho.pmtiles
```
*(Ghi lại mã `HTTP/1.1 206 Partial Content`, header `Content-Range: bytes 0-16383/...` và thời gian phản hồi `ms` để bạn đưa thẳng vào Chương 6 quyển thuyết minh TV1!).*

#### 3. Push Git (Mốc #4)
```powershell
git status
git add infra/r2_cors_policy.json infra/postgres/switch_pmtiles_source.py
git commit -m "feat(module1,infra,week7): add Cloudflare R2 CORS config and PMTiles Local/CDN source switcher"
git push origin feat/week7-hybrid-deploy-and-shared
```

---

### Việc nhỏ `7.0.5`: Nâng Cấp `.github/workflows/ci.yml` (`Test Gate -> ghcr.io`) & Triển Khai `VPS .id.vn` (`SSL Full Strict`)
- [ ] **Trạng thái:** Chưa thực hiện

#### 1. Các bước thao tác chi tiết
1. **Mở rộng [ci.yml](file:///d:/SolarGIS_DATN/.github/workflows/ci.yml) theo chuẩn *Build Once, Deploy Anywhere*:**
   - **Job 1 (`check-and-test-rust`):** Chạy `cargo test --workspace` và `cargo check -p solar_frontend --target wasm32-unknown-unknown`.
   - **Job 2 (`test-python-modules`):** Cài đặt và chạy đủ `pytest packages/spatial_grid_index/tests modules/module1_ortho_pipeline/tests` (cùng unit tests của Module 2). Nếu bất kỳ test nào đỏ $\rightarrow$ chặn đứng pipeline.
   - **Job 3 (`publish-ghcr-images` — `needs: [check-and-test-rust, test-python-modules]`, chỉ chạy khi `github.ref == 'refs/heads/main'`):** Dùng `docker/login-action` vào `ghcr.io` bằng `secrets.GITHUB_TOKEN`, build và push 3 image (`solargis-frontend`, `solargis-backend`, `solargis-worker`) gắn nhãn `sha-<git_sha>` và `latest`.
2. **Tạo `infra/docker-compose.prod.yml` & `infra/nginx/prod_ssl.conf` cho VPS Ubuntu `x86_64` (`>= 4GB RAM + 4GB Swap`):**
   - Trong `docker-compose.prod.yml`, thay `build:` bằng `image: ghcr.io/<owner>/solargis-{frontend,backend,worker}:${IMAGE_TAG:-latest}` để máy chủ VPS tốn **`0 MB` RAM biên dịch Rust/WASM**.
   - Trong `prod_ssl.conf`, mở cổng `443 ssl http2`, trỏ tới chứng chỉ **Cloudflare Origin CA (15 năm)** đặt ngoài Git tại `/etc/solargis/certs/origin.pem` và `/etc/solargis/certs/origin.key`; trên Cloudflare Dashboard bật chế độ **SSL/TLS: `Full (Strict)`** cho tên miền `solargis.<ten-mien>.id.vn`.
3. **Cập nhật tài liệu hướng dẫn & cấu trúc thư mục:**
   - Ghi bổ sung lệnh vận hành VPS (`docker compose --env-file .env -f infra/docker-compose.prod.yml pull` và `up -d`) vào [HUONG_DAN_CHAY_BACKEND_FRONTEND.md](file:///d:/SolarGIS_DATN/docs/HUONG_DAN_CHAY_BACKEND_FRONTEND.md) và cập nhật cây thư mục [CauTrucThuMuc.md](file:///d:/SolarGIS_DATN/docs/CauTrucThuMuc.md).

#### 2. Tiêu chí nghiệm thu trước khi Commit
```powershell
# Chạy toàn bộ bộ test Python của bạn (TV1) để chắc chắn CI lên GitHub sẽ xanh 100%
pytest packages/spatial_grid_index/tests modules/module1_ortho_pipeline/tests -v
```

#### 3. Push Git & Mở Pull Request Gộp `7.0` Vào `main` (Mốc #5)
```powershell
git status
git add .github/workflows/ci.yml infra/docker-compose.prod.yml infra/nginx/prod_ssl.conf docs/HUONG_DAN_CHAY_BACKEND_FRONTEND.md docs/CauTrucThuMuc.md
git commit -m "ci(week7): enforce full unit-test gate, publish ghcr.io images and add VPS .id.vn SSL compose"
git push origin feat/week7-hybrid-deploy-and-shared
```
- Lên GitHub mở **Pull Request** từ `feat/week7-hybrid-deploy-and-shared` $\rightarrow$ `main`, đợi GitHub Actions chạy **Xanh 100%**, cả 3 thành viên review và bấm **Merge**!

---

## CỤM B — ĐẦU VIỆC CÁ NHÂN `7.1` CỦA BẠN (TV1): Viết Chương 1 $\rightarrow$ Chương 5 Quyển Thuyết Minh Riêng (`30/12/2026` – `03/01/2027`)

> [!TIP]
> **Chiến lược quản lý bản thảo ĐATN trên Git cực sạch cho TV1:**
> - Toàn bộ số liệu và biểu đồ từ Tuần 1 đến Tuần 6 của bạn đã nằm sẵn 100% trong `docs/report/module-1/`. Bạn **không phải train lại hay chạy lại thực nghiệm nặng nào nữa**.
> - Soạn thảo từng chương thành các file Markdown chuẩn học thuật trong `docs/report/module-1/thesis_tv1/` trên nhánh `feature/module_1` (có công thức LaTeX `$$...$$`, bảng GFM và đường dẫn hình ảnh rõ ràng). Cách này giúp lưu vết lịch sử Git từng chương, dễ kiểm tra chéo **0% trùng lặp văn bản** với TV2/TV3 ở Tuần 8, và xuất sang Word/Typst/LaTeX cực nhanh.

Trước khi bắt đầu Cụm B, chuyển về nhánh `feature/module_1` và kéo trọn bộ thành quả `7.0` từ `main`:

```powershell
git checkout feature/module_1
git pull origin main
git push origin feature/module_1
```

---

### Việc nhỏ `7.1.0`: Khởi Tạo Thư Mục Bản Thảo TV1 & Viết Phần Đầu Quyển (`00_front_matter.md`)
- [ ] **Trạng thái:** Chưa thực hiện

#### 1. Nội dung cần viết trong `docs/report/module-1/thesis_tv1/00_front_matter.md`
1. **Trang bìa chính & bìa phụ:**
   - Tên đề tài riêng của TV1 (Phạm Hồng Thái – `0127067`): **"Phát hiện tấm pin xoay hướng và tái cấu trúc tô-pô lưới bản sao số vùng biến dạng đường ghép trên ảnh trực giao UAV"**.
2. **Lời cảm ơn (`i`) & Tóm tắt Đồ án 1 trang (`ii` — Abstract tiếng Việt & tiếng Anh):**
   - Nêu gọn bài toán trên 4 nhà máy ĐMT Ninh Thuận, phương pháp đề xuất và **chốt ngay 5 con số đắt giá nhất**: chuẩn hóa **`145.979` tấm pin V3** (khôi phục **`+5.955` tấm vùng méo**, phát hiện **`18` dãy ngược chiều**), mô hình `AI 1 (YOLO11s-OBB)` đạt **`98,63% mAP@50`** (`+3,48%` Recall vùng méo nhờ `SeamlineShift`), thư viện `spatial_grid_index` tăng tốc truy vấn **`491× – 1.619×`** (`Collinearity RMS -> 0,00 cm`, độ phủ 4 trạm **`99,64%`**), đóng gói `PMTiles` còn **`77,82 MB`** (giảm **`78,53%`** ô rỗng).
3. **Lời cam đoan liêm chính học thuật (`iii`):**
   - Tách bạch minh bạch 2 phần: *(a) Tài sản làm việc nhóm chung* (`DATA_CONTRACT.md`, tích hợp hệ thống 4 nhà máy, hạ tầng Docker/VPS) và *(b) Đóng góp nghiên cứu & mã nguồn độc lập 100% của cá nhân SV1* (Module 1 + `spatial_grid_index`).
4. **Danh mục Chữ viết tắt & Danh mục Ký hiệu toán học:** Kế thừa thống nhất từ `docs/thesis_shared/QUY_CHUAN_KY_HIEU_VA_SO_LIEU_V3.md`.

#### 2. Push Git (Mốc #6)
```powershell
git status
git add docs/report/module-1/thesis_tv1/00_front_matter.md
git commit -m "docs(thesis-tv1,frontmatter): draft title, 1-page quantitative abstract, declaration and notations"
git push origin feature/module_1
```

---

### Việc nhỏ `7.1.1`: Viết Chương 1 — Sự Cần Thiết Của Bài Toán (`ch01_su_can_thiet.md`)
- [ ] **Trạng thái:** Chưa thực hiện

#### 1. Cấu trúc 6 mục bắt buộc & Nguồn dữ liệu ánh xạ
Soạn tệp `docs/report/module-1/thesis_tv1/ch01_su_can_thiet.md` (~10–14 trang A4 khi dàn trang):
- **`1.1. Bối cảnh thực tiễn và sự cần thiết của đề tài`:** Quy mô các nhà máy ĐMT hàng chục nghìn tấm pin tại Ninh Thuận; hạn chế khi bản đồ trực giao ghép từ hàng trăm ảnh UAV (`87m–100m`) xuất hiện biến dạng đường ghép mảnh (*Seamline Distortion*) khiến khâu số hóa thủ công trên QGIS phải bỏ trống hàng nghìn tấm pin.
- **`1.2. Phát biểu bài toán thực tế (Đầu vào – Đầu ra)`:** Mô tả rõ Đầu vào (ảnh trực giao `.tif` hệ `EPSG:32649` + tệp lưới sơ khởi `.gpkg` khuyết vùng méo của 4 nhà máy) và Đầu ra (cơ sở dữ liệu lưới Bản sao số hoàn chỉnh 100% vị trí & định danh `module_id` theo `Plant -> Block -> String -> Row -> ID_Pin` + bản đồ nền đa mức zoom `.pmtiles`).
- **`1.3. Mục tiêu nghiên cứu (MT1..MT4), Câu hỏi nghiên cứu (RQ1..RQ3) và Giả thuyết khoa học (H1..H3)`:**
  - `RQ1`: Kích thước cửa sổ cắt (`1024×1024` vs `640×640`) và phép tăng cường giả lập đường ghép (`SeamlineShift + ElasticTransform`) cải thiện khả năng phát hiện hộp xoay OBB tại vùng biến dạng như thế nào?
  - `RQ2`: Giải thuật nội suy PCA khóa hướng theo hiệp phương sai từng hàng (`Row-Wise Covariance PCA + DBSCAN`) kết hợp nắn lưới tô-pô (`Topological Snapping`) và mạng lò xo thưa (`Sparse Mass-Spring`) giảm sai số thẳng hàng và tỷ lệ khuyết lưới toàn trạm bao nhiêu phần trăm?
  - `RQ3`: Tối ưu hóa suy luận `ONNX Runtime` cắt tỉa theo `AOI` và đóng gói `PMTiles (--exclude -z 15-21)` tiết kiệm tài nguyên tính toán và lưu trữ ra sao trên trạm mặt đất & đám mây?
- **`1.4. Phạm vi giải quyết thực tế và Phương pháp luận nghiên cứu`:**
  - Chốt biên độ thực tế bằng con số: 4 nhà máy Ninh Thuận (`TN19`, `BIM2`, `TNDL`, `TT12`), độ cao bay Ortho `87m–100m` (`GSD = 1,05–1,25 cm/px`, kiến trúc bay 2 tầng đối chiếu từ [README.md](file:///d:/SolarGIS_DATN/docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/README.md#L7-L9)).
  - Chèn **`Hình 1.1` (`fig1_1_scope_tv1.png`)** khoanh nét đứt đỏ phạm vi cá nhân TV1 trong hệ thống chung.
  - Khai báo tường minh **03 trụ cột phương pháp luận**: *(1) Design Science Research (DSR)*, *(2) Thực nghiệm định lượng có kiểm soát (`seed=42`, chọn mô hình 100% trên `Val` trước khi mở `Test`)*, và *(3) Kiểm chứng kỹ nghệ phần mềm bảo toàn hợp đồng (`DATA_CONTRACT.md`)*.
- **`1.5. Các đóng góp chính của đồ án cá nhân (C1..C4)` & `1.6. Bố cục quyển thuyết minh`**.

#### 2. Push Git (Mốc #7)
```powershell
git status
git add docs/report/module-1/thesis_tv1/ch01_su_can_thiet.md
git commit -m "docs(thesis-tv1,ch1): complete Chapter 1 problem statement, RQ1-RQ3, Figure 1.1 scope and DSR methodology"
git push origin feature/module_1
```

---

### Việc nhỏ `7.1.2`: Viết Chương 2 — Cơ Sở Lý Thuyết & Khảo Sát Công Trình Liên Quan (`ch02_co_so_ly_thuyet.md`)
- [ ] **Trạng thái:** Chưa thực hiện

#### 1. Cấu trúc nội dung & Nguồn bảng khảo sát Tầng 1 (Số liệu công bố ngoài mạng)
Soạn tệp `docs/report/module-1/thesis_tv1/ch02_co_so_ly_thuyet.md` (~18–22 trang A4), đánh số công thức `(2.1)..(2.k)`:
- **`2.1. Quang trắc UAV, Biến dạng đường ghép ảnh trực giao (Seamline) và Hệ quy chiếu UTM EPSG:32649`:** Giải thích cơ chế ghép mảnh Orthomosaic và hiện tượng lệch pha/uốn cong tấm pin dọc đường seamline; giới hạn quang học `5×5 px/cell` của Phụ lục A.1 `IEC TS 62446-3:2017` lý giải vì sao cần kiến trúc bay 2 tầng (`87m–100m` lập bản đồ số Ortho kết hợp `31m–35m` bay nhiệt).
- **`2.2. Bài toán phát hiện đối tượng xoay hướng (Oriented Object Detection) và Hàm mất mát ProbIoU`:** Phân tích nhược điểm hộp ngang `HBB` trên vật thể xếp khít nghiêng góc; biểu diễn ma trận hiệp phương sai Gaussian 2D và khoảng cách Bhattacharyya trong `ProbIoU Loss` (Llerena et al., ICCV 2021); so sánh kiến trúc 4 họ (`Faster R-CNN / Oriented R-CNN`, `RetinaNet`, `RT-DETR` giới hạn `300 queries`, `YOLOv8-OBB C2f` vs `YOLO11-OBB C3k2 + C2PSA`).
- **`2.3. Nền tảng Hình học tính toán & Cấu trúc dữ liệu không gian`:** Phân tích giá trị kỳ dị `SVD/PCA` (bất định dấu $\pm \vec{u}$), phân cụm mật độ `DBSCAN`, cây chỉ mục không gian `STRtree` & `KD-Tree` ($O(\log N)$), và phương pháp Liên hợp Gradient (`Conjugate Gradient`) giải hệ ma trận thưa đối xứng xác định dương `CSR` ($O(I \cdot M)$).
- **`2.4. Kiến trúc phân phối bản đồ WebP XYZ Tiles và PMTiles v3`:** Đường cong lấp đầy không gian `Hilbert Curve` và cơ chế `HTTP 206 Byte-Range Requests` trên lưu trữ đối tượng S3/R2.
- **`2.5. Khảo sát các công trình liên quan & Bảng Benchmark Công bố Quốc tế (Khảo sát Tầng 1)`:**
  - Nhập trực tiếp bảng thông số công bố trên tập `DOTAv1` từ [chapter2_dotav1_external_benchmark.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task4_1_topological_snapping_mass_spring/metrics/chapter2_dotav1_external_benchmark.csv) và [obb_generations_v8_vs_v11_hardware_profile.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task4_1_topological_snapping_mass_spring/metrics/obb_generations_v8_vs_v11_hardware_profile.csv).
  - **Bắt buộc gắn dòng chú thích biên giới học thuật ngay dưới bảng:** *"Chú thích: Các chỉ số mAP trên tập DOTAv1 được tổng hợp từ công bố gốc của các tác giả (đa lớp vật thể viễn thám thưa) nhằm sàng lọc lý thuyết ban đầu; hiệu năng thực tế trên bài toán tấm pin mặt trời mật độ cao và biến dạng đường ghép sẽ được nhóm kiểm chứng độc lập trên cùng cấu hình phần cứng tại Chương 5."*
- **`2.6. Tổng hợp các Khoảng trống Kỹ thuật (K1..K4)`:** Chốt bảng ánh xạ `K1..K4` $\rightarrow$ `MT1..MT4`.

#### 2. Push Git (Mốc #8)
```powershell
git status
git add docs/report/module-1/thesis_tv1/ch02_co_so_ly_thuyet.md
git commit -m "docs(thesis-tv1,ch2): complete Chapter 2 theoretical foundations, DOTAv1 external survey and research gaps K1-K4"
git push origin feature/module_1
```

---

### Việc nhỏ `7.1.3`: Viết Chương 3 — Phương Pháp & Giải Thuật Đề Xuất (`ch03_phuong_phap_de_xuat.md`)
- [ ] **Trạng thái:** Chưa thực hiện

#### 1. Cấu trúc nội dung, Mã giả, Big-O & Bảng Kế thừa – Đóng góp mới
Soạn tệp `docs/report/module-1/thesis_tv1/ch03_phuong_phap_de_xuat.md` (~22–26 trang A4), bám sát mã nguồn thật của bạn:
- **`3.1. Kiến trúc tổng thể Pipeline Module 1`:** Sơ đồ khối từ `.tif` + `.gpkg` khuyết $\rightarrow$ Nội suy `PCA + DBSCAN` $\rightarrow$ Huấn luyện & suy luận cửa sổ trượt `AI 1 (Ortho-OBB)` cắt tỉa theo `AOI` $\rightarrow$ `spatial_grid_index` (`Topological Snapping` + `Sparse Mass-Spring`) $\rightarrow$ Đồng bộ `PostGIS` & đóng gói `PMTiles`.
- **`3.2. Giải thuật Nội suy Vùng khuyết theo Hệ trục Nội tại PCA Khóa Hướng Từng Hàng + DBSCAN (Thuật toán 3.1)`:**
  - Trình bày công thức hiệp phương sai từng hàng $\text{Cov}_r(u, \text{ID\_Pin}) = \sum_{i \in \text{Row } r} (u_i - \bar{u}_r)(\text{ID\_Pin}_i - \overline{\text{ID\_Pin}}_r)$ để triệt tiêu bất định dấu $\pm 180^\circ$ và tự động phát hiện dãy đánh số ngược/zíc-zắc, kết hợp tách cụm `DBSCAN (eps = 3,0m)` và kiểm tra chồng lấn bằng `STRtree` (đối chiếu [02_pca_gap_interp.py](file:///d:/SolarGIS_DATN/modules/module1_ortho_pipeline/scripts/02_pca_gap_interp.py)).
- **`3.3. Phép tăng cường Biến dạng Đường ghép (SeamlineShift + ElasticTransform) và Suy luận Cửa sổ Trượt AOI-Pruned (Thuật toán 3.2)`:**
  - Mô tả toán học phép dịch trượt lệch pha `5–15 px` cắt ngang thân tấm pin trong [03_tile_slicer.py](file:///d:/SolarGIS_DATN/modules/module1_ortho_pipeline/scripts/03_tile_slicer.py), suy luận cửa sổ trượt `1024×1024` chồng lấn `20%` cắt tỉa sớm ngoài `aoi_union` và lọc hậu xử lý `Rotational NMS / IoS` trong [ortho_gpkg_pipeline.py](file:///d:/SolarGIS_DATN/modules/module1_ortho_pipeline/inference/ortho_gpkg_pipeline.py).
- **`3.4. Thiết kế Thư viện Không gian spatial_grid_index, Topological Snapping và Mạng Lò xo Đàn hồi Thưa (Thuật toán 3.3 & 3.4)`:**
  - Cấu trúc chỉ mục kép `STRtree + cKDTree`, hàm `get_candidates_in_radius(r=0.524m)` và hàm trích xuất điểm neo biên hai đầu dải bay `get_block_string_boundary_landmarks` (chuẩn hóa chữ thường `block_code` & khóa dấu `_START`/`_END`, bao gồm bản vá tách nhánh `fallback_u` hướng Tây ở Tuần 6 trong [index.py](file:///d:/SolarGIS_DATN/packages/spatial_grid_index/spatial_grid_index/index.py)).
  - Phép chiếu trực giao vector hóa `Topological Snapping` trong [snapping.py](file:///d:/SolarGIS_DATN/packages/spatial_grid_index/spatial_grid_index/snapping.py) và hệ phương trình cân bằng lực đàn hồi thưa `CSR` giải bằng `Conjugate Gradient` trong [mass_spring.py](file:///d:/SolarGIS_DATN/packages/spatial_grid_index/spatial_grid_index/mass_spring.py).
- **`3.5. Đánh giá Độ phức tạp Giải thuật (Thời gian & Không gian Big-O)`:**
  - Lập bảng chứng minh chặt chẽ: Kiểm tra chồng lấn `STRtree` $O(M \log N)$ vs $O(M \cdot N)$; Truy vấn ứng viên `cKDTree` $O(M \log N + M \cdot k)$ vs $O(M \cdot N)$; `Topological Snapping` $O(M)$; Giải mạng lò xo `Sparse CG` $O(I \cdot M)$ thời gian & $O(M)$ bộ nhớ so với khử Gauss đặc $O(M^3)$ thời gian & $O(M^2)$ RAM.
- **`3.6. Bảng Phân định: Phần Kế thừa – Phần Thích nghi – Phần Đóng góp Mới`:** Lập bảng 3 cột rõ ràng theo đúng mẫu quyển chuẩn Bộ môn KHMT để Hội đồng thấy ngay giá trị sáng tạo kỹ thuật của riêng TV1.

#### 2. Push Git (Mốc #9)
```powershell
git status
git add docs/report/module-1/thesis_tv1/ch03_phuong_phap_de_xuat.md
git commit -m "docs(thesis-tv1,ch3): complete Chapter 3 algorithms, Big-O complexity proofs and inheritance-contribution matrix"
git push origin feature/module_1
```

---

### Việc nhỏ `7.1.4`: Viết Chương 4 — Xây Dựng Bộ Dữ Liệu & Thiết Kế Thực Nghiệm (`ch04_du_lieu_thiet_ke_thuc_nghiem.md`)
- [ ] **Trạng thái:** Chưa thực hiện

#### 1. Cấu trúc nội dung & Ánh xạ chính xác các file CSV kiểm toán
Soạn tệp `docs/report/module-1/thesis_tv1/ch04_du_lieu_thiet_ke_thuc_nghiem.md` (~14–18 trang A4):
- **`4.1. Khảo sát & Kiểm kê Dữ liệu Gốc 04 Nhà máy ĐMT Ninh Thuận`:**
  - Đưa bảng thông số kỹ thuật từ [task1_1_audit_4plants.csv](file:///d:/SolarGIS_DATN/docs/report/task1_1_audit_4plants.csv) và [audit_pca_summary.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task1_2_pca_gap_interp/metrics/audit_pca_summary.csv): cảm biến `DJI_ZH20T (87m, GSD 1,05 cm/px)` trên `TN19, TNDL, TT12` và cảm biến `DJI_P1 (100m, GSD 1,25 cm/px)` trên `BIM2`; phân bố tỷ lệ biến dạng đường ghép thực tế (đặc biệt `TT12` chiếm `14,11%` với `5.219` tấm vùng méo).
- **`4.2. Quy trình Cắt Mảnh Ortho 1024×1024 và Chiến lược Chia Tập Theo Block Chống Rò rỉ Không gian`:**
  - Lấy số liệu từ [tile_slicer_summary.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task1_3_ortho_tiles/metrics/tile_slicer_summary.csv), [ai1_v3_split_by_plant_audit.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task4_1_topological_snapping_mass_spring/metrics/ai1_v3_split_by_plant_audit.csv) và hình [obb_tile_samples_4plants.png](file:///d:/SolarGIS_DATN/docs/report/module-1/task1_3_ortho_tiles/figures/obb_tile_samples_4plants.png).
  - **Giải trình minh bạch phân phối cảm biến `BIM2` (Đã chuẩn hóa ở Đầu việc 4.1B):** Nêu rõ `BIM2` được tách độc lập theo ranh giới Block giữa `Train` (`235` ảnh) và `Test` (`33` ảnh / `19` mảnh đánh giá độc lập) nhằm kiểm thử nghiêm ngặt khả năng tổng quát hóa sang cảm biến `DJI_P1 100m` ở tập `Test`.
- **`4.3. Kỷ luật Thiết kế Thực nghiệm Có Kiểm soát & Quy tắc Lựa chọn Cố định trên Tập Validation`:**
  - Trình bày quy trình cố định `seed=42`, thiết lập **Tập con phân tầng `Stratified Subset 30%`** để khảo sát rộng 4 họ kiến trúc & 2 chế độ khởi tạo (`Pure Scratch 300 epochs` vs `Pretrained Backbone`), chốt quy tắc chọn kiến trúc **100% dựa trên chỉ số tập `Validation`** trước khi mở khóa tập `Test` (kèm đối soát `Strict Untouched Test` từ [ai1_strict_untouched_test_audit.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task4_1_topological_snapping_mass_spring/metrics/ai1_strict_untouched_test_audit.csv)).
- **`4.4. Môi trường Phần cứng Thực nghiệm & Hệ thống Độ đo Đánh giá`:**
  - Bảng cấu hình phần cứng huấn luyện (`NVIDIA L4 24GB VRAM`) & suy luận trạm mặt đất (`CPU/GPU Laptop`), công thức các độ đo `Skew-IoU`, `mAP@50`, `mAP@50:95`, `Distorted Seamline Recall`, `Collinearity RMS (cm)`, và công thức độ chênh lệch tương đối $\Delta X(\%) = \frac{X_{\text{đề xuất}} - X_{\text{cơ sở}}}{X_{\text{cơ sở}}} \times 100\%$.

#### 2. Push Git (Mốc #10)
```powershell
git status
git add docs/report/module-1/thesis_tv1/ch04_du_lieu_thiet_ke_thuc_nghiem.md
git commit -m "docs(thesis-tv1,ch4): complete Chapter 4 dataset construction, block-isolated split and Val selection protocol"
git push origin feature/module_1
```

---

### Việc nhỏ `7.1.5`: Viết Chương 5 — Kết Quả Thực Nghiệm & Thảo Luận (`ch05_ket_qua_thao_luan.md`)
- [ ] **Trạng thái:** Chưa thực hiện

#### 1. Cấu trúc 5 cụm thực nghiệm trả lời trực tiếp `RQ1..RQ3` & Phân tích Ca lỗi
Soạn tệp `docs/report/module-1/thesis_tv1/ch05_ket_qua_thao_luan.md` (~24–30 trang A4), trích xuất 100% số đo thật từ `docs/report/module-1/`:
- **`5.1. Kết quả Khôi phục Vùng khuyết bằng Row-Wise Covariance PCA + DBSCAN & Khảo sát Cửa sổ Cắt 640 vs 1024 (Trả lời RQ1 – Phần A)`:**
  - Bảng & biểu đồ từ [README.md](file:///d:/SolarGIS_DATN/docs/report/module-1/task1_2_pca_gap_interp/README.md) ([pca_gap_recovery_4plants.png](file:///d:/SolarGIS_DATN/docs/report/module-1/task1_2_pca_gap_interp/figures/pca_gap_recovery_4plants.png)): khôi phục **`+5.955` tấm** (`140.024 -> 145.979`), phát hiện đúng **`18` dãy ngược chiều Đông–Tây**, đồng bộ 3 chiều `.gpkg / spatial_grid_index / PostGIS` đạt 100% ([v3_145979_three_way_sync.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task4_1_topological_snapping_mass_spring/metrics/v3_145979_three_way_sync.csv)).
  - Bảng đối sánh `640×640` vs `1024×1024` từ [window_640_vs_1024_comparison.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task1_3_ortho_tiles/metrics/window_640_vs_1024_comparison.csv): giảm tỷ lệ hộp bị cắt cụt biên từ **`39,49%` xuống `27,04%`** (`-12,45%`).
- **`5.2. Khảo sát Lựa chọn Kiến trúc AI 1 theo Ràng buộc Phần cứng (CPU/GPU/VRAM) & Ablation SeamlineShift (Trả lời RQ1 – Phần B)`:**
  - Bảng đối sánh 4 họ mô hình + `Pure Scratch (300ep)` vs `Pretrained` từ [benchmark_ai1_subset30_v3.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task2_1_ai1_ortho_obb/metrics/benchmark_ai1_subset30_v3.csv) kèm hình [benchmark_ai1_subset30_v3_summary.png](file:///d:/SolarGIS_DATN/docs/report/module-1/task2_1_ai1_ortho_obb/figures/benchmark_ai1_subset30_v3_summary.png) và minh chứng trần `300 object queries` của `RT-DETR` ([rt_detr_300_query_ceiling_audit.png](file:///d:/SolarGIS_DATN/docs/report/module-1/task2_1_ai1_ortho_obb/figures/rt_detr_300_query_ceiling_audit.png)).
  - Đối sánh công bằng `YOLOv8s-OBB` vs `YOLO11s-OBB` (`98,63% mAP@50`, tiết kiệm **`-22,90% GFLOPs`**) và Ablation `SeamlineShift + ElasticTransform` (**`+3,48%` Recall vùng méo**, cứu thêm `59` tấm pin biến dạng nặng) từ [compare_v8_vs_v11_v3.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task2_1_ai1_ortho_obb/metrics/compare_v8_vs_v11_v3.csv) & hình [qualitative_test_seamline_tt12.png](file:///d:/SolarGIS_DATN/docs/report/module-1/task2_1_ai1_ortho_obb/figures/qualitative_test_seamline_tt12.png).
- **`5.3. Hiệu năng Chỉ mục Không gian spatial_grid_index, Nắn lưới Tô-pô & Mạng Lò xo Thưa (Trả lời RQ2)`:**
  - Benchmark `5.000` truy vấn `cKDTree` đạt **`0,0496 – 0,0764s`** (**nhanh gấp `491× – 1.619×`** vét cạn) từ [spatial_index_benchmark_5000.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task3_1_spatial_index/metrics/spatial_index_benchmark_5000.csv).
  - Benchmark `Sparse CG` vs `Dense np.linalg.solve` từ [mass_spring_solver_benchmark.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task4_1_topological_snapping_mass_spring/metrics/mass_spring_solver_benchmark.csv) ([mass_spring_cg_vs_dense_benchmark.png](file:///d:/SolarGIS_DATN/docs/report/module-1/task4_1_topological_snapping_mass_spring/figures/mass_spring_cg_vs_dense_benchmark.png)).
  - Hiệu quả `Topological Snapping` đưa `Collinearity RMS` từ `2,77–9,86 cm` về **`0,00 cm`** trên trục lưới chuẩn, đạt độ phủ khớp trung bình **`99,64%`** trên 4 trạm (`BIM2` cảm biến `DJI_P1` đạt **`99,89%`**) từ [topological_snapping_4plants.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task4_1_topological_snapping_mass_spring/metrics/topological_snapping_4plants.csv).
- **`5.4. Hiệu quả Nén Bản đồ PMTiles & Kiểm nghiệm Quang học Kiến trúc Bay 2 Tầng (Trả lời RQ3)`:**
  - Tỷ lệ nén GeoTIFF gốc hàng GB xuống **`77,82 MB` `.pmtiles`** (`-78,53%` ô rỗng) từ [raw_geotiff_vs_pmtiles_compression.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task4_1_topological_snapping_mass_spring/metrics/raw_geotiff_vs_pmtiles_compression.csv) *(ghi chú: chi tiết triển khai `ONNX FP32/FP16/INT8` từ [ai1_onnx_benchmark.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task5_1_onnx_pipeline/metrics/ai1_onnx_benchmark.csv) và phân phối `PMTiles` trên `Cloudflare R2` sẽ được mở rộng chi tiết tại Chương 6 ở Tuần 8)*.
  - Bảng phân tích quang học đa độ cao `5×5 px/cell` IEC TS 62446-3 và đa cảm biến từ [week6_cross_altitude_iec_5x5_matrix.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/metrics/week6_cross_altitude_iec_5x5_matrix.csv) ([fig1_iec_5x5_cross_altitude_optics.png](file:///d:/SolarGIS_DATN/docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/figures/fig1_iec_5x5_cross_altitude_optics.png)).
- **`5.5. Phân tích Định lượng và Định tính Các Ca Lỗi Điển hình (Worst-case Failure Cases)`:**
  - Bảng phân rã nguyên nhân `FN / FP` trên `137` mảnh `Test` (`24.270` hộp GT) từ [week6_ai1_failure_taxonomy_breakdown.csv](file:///d:/SolarGIS_DATN/docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/metrics/week6_ai1_failure_taxonomy_breakdown.csv) và Gallery `2×2` [fig4_ai1_worst_case_failure_gallery.png](file:///d:/SolarGIS_DATN/docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/figures/fig4_ai1_worst_case_failure_gallery.png): chứng minh tầng cứu hộ hình học giảm **`90,05%`** khuyết lưới (`3,50% -> 0,35%`), lọc sạch **`104.683`** hộp nhiễu ngoài AOI, đồng thời phân tích trung thực 2 ca biên tại `TT12` (*Boundary Over-extension 1m* và *vết rách mất phổ > 3m*).

#### 2. Push Git Chốt Hoàn Thành Tuần 7 Của TV1 (Mốc #11)
```powershell
git status
git add docs/report/module-1/thesis_tv1/ch05_ket_qua_thao_luan.md
git commit -m "docs(thesis-tv1,ch5): complete Chapter 5 experimental evaluation, cross-sensor audit and failure taxonomy"
git push origin feature/module_1
```

---

## PHỤ LỤC NHÓM TRƯỞNG: Checklist Điều Phối Tiến Độ Push Git Cho TV2 (`7.2`) & TV3 (`7.3`)

Với vai trò Nhóm trưởng, sau khi cả nhóm gộp xong PR `Đầu việc 7.0` vào `main` ở tối ngày thứ 2 của Tuần 7 (`29/12/2026`), bạn nhắc **Lã Minh Khánh (TV2)** và **Nguyễn Hải Cường (TV3)** thực hiện đúng quy trình chia nhỏ 5 mốc commit trên nhánh riêng của mỗi bạn từ `30/12/2026` đến `03/01/2027`:

| Thành viên & Nhánh Git | Thư mục lưu bản thảo riêng | 05 Mốc Commit & Push trong 5 ngày cuối Tuần 7 | Nguồn số liệu cốt lõi đã có sẵn trong Repo |
| :--- | :--- | :--- | :--- |
| **TV2 — Lã Minh Khánh**<br>Nhánh: `feature/module_2` | `docs/report/thesis_tv2/` | 1. `ch01`: Bài toán chẩn đoán nhiệt IEC, `RQ1..RQ2`, `fig1_1_scope_tv2.png`, dải bay `30–35m`, $G_{\text{POA}} \ge 600\text{ W/m}^2$.<br>2. `ch02`: Bức xạ Planck, `IEC TS 62446-3`, Brown-Conrady `P=K`, bảng công bố `COCO/DOTA` (`task4_2b`), `8-DoF Hartley DLT`, `Hungarian`.<br>3. `ch03`: Giải thuật 4 tham số `dirp`, `Ironbow Copy-Paste + SWA`, `Bidirectional Strip Anchoring + Negative-Space`, `Pruned Hungarian` $O(M \cdot k^2)$, `Multi-View`.<br>4. `ch04`: Tập `966` RGB & `2.306` Thermal cách ly `15m`, quy tắc chọn trên `Val` + `Strict Untouched Test`.<br>5. `ch05`: 3 phương pháp đọc nhiệt, khảo sát 4 họ AI 2A/2B, 7 chỉ số sai số `Strip Homography` (`Median 10,30 cm`), `Golden Audit Set` (`81,48%`), `Spot-Size Effect` & Failure Cases. | `docs/report/task1_4_*`, `task1_5_*`, `task2_2_*`, `task2_3_*`, `task3_2_*`, `task4_2*`, `task5_2_*`, `task6_1_*`, `task6_2_*` |
| **TV3 — Nguyễn Hải Cường**<br>Nhánh: `feature/module-3` | `docs/report/module-3/thesis_tv3/` | 1. `ch01`: Bài toán nền tảng WebGIS Bản sao số thời gian thực, `RQ1..RQ2`, `fig1_1_scope_tv3.png`.<br>2. `ch02`: Lý thuyết PTTKHT, `Polyglot Hybrid`, PostGIS `GIST`, `MVT Protobuf`, `Rust Tokio`, `Leptos WASM`, `Typst`, bảng công bố `TechEmpower / OGC`.<br>3. `ch03`: **Trọn bộ 6 Bước PTTKHT (`B1 -> B5`)**, ERD 7 bảng + Từ điển dữ liệu, luồng AI qua 7 bảng, lý giải `PostGIS + JSONB + Redis` vs `MongoDB / Qdrant`, Big-O $O(\log N + K_{\text{tile}})$ & $O(1)$ `mvt_id`.<br>4. `ch04`: Kịch bản kiểm thử `145.979` bản ghi, chịu tải `100–500 req/s` và lô bất đồng bộ.<br>5. `ch05`: `EXPLAIN ANALYZE` (`ST_AsMVT` vs GeoJSON & MongoDB), `mvt_id` vs `promoteId`, `Rust Axum` (`4,15 ms`, `27,6 MB RAM`) vs `FastAPI`, `Typst` vs `Headless Chrome`, SSE `< 100 ms`. | `docs/pttkht/*`, `docs/report/module-3/tuan_1..4_*` & số đo M2 Tuần 6 |
