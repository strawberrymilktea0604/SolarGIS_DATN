# HỢP ĐỒNG GIAO TIẾP DỮ LIỆU LIÊN MODULE (`DATA_CONTRACT.md`)

- **Dự án:** Hệ thống Bản sao số (Digital Twin) & AI Đa luồng Giám sát Nhà máy Điện mặt trời từ Dữ liệu UAV
- **Kho mã nguồn:** `solargis-digital-twin-rust`
- **Phiên bản hiện hành:** `V6.3 (Synced Pre-M2 & IEC TS 62446-3 Clause 7.4 Hardened)`
- **Ngày ký khóa ban đầu (`V1.0`):** `16/11/2026` — **Cập nhật gần nhất (`V6.3`):** `17/12/2026`
- **Thành viên ký kết:** Thành viên 1 (Module 1 – 33%) | Thành viên 2 (Module 2 – 33%) | Thành viên 3 (Module 3 – 34%)

### Lịch sử phiên bản (Changelog)
| Phiên bản | Ngày | Nội dung thay đổi chính |
| :---: | :---: | :--- |
| `V1.0` | `16/11/2026` | Khóa hợp đồng ban đầu: CRS `EPSG:32649`/`3857`, `module_id`, `mvt_id`, schema 7 bảng PostGIS, Redis JSON, API `spatial_grid_index`. |
| `V6.0–V6.2` | `12/2026` | Bổ sung `geom_3857`, `GIN pg_trgm`, 4 triggers an toàn (`MAX(flight_date)` + `CASCADE DELETE` + `COMPLETED 0 lỗi`), quy chuẩn `NGINX Single-Origin` & `Cloudflare R2`. |
| `V6.3` | `17/12/2026` | Chuẩn hóa Điều 7.4 IEC TS 62446-3 (`x = 1.5` cục bộ `SingleHotSpot`, `x = 1.0` diện rộng) & nguyên tắc *Preliminary CoA Screening*. |

---

## 1. QUY ƯỚC HỆ TỌA ĐỘ (CRS), ĐỊNH DANH & MÃ LỖI TOÀN CỤC

Mọi module trong hệ thống (Python AI 1, Python AI 2, Rust Axum Backend, PostGIS, Rust Leptos WASM + MapLibre Frontend) **bắt buộc** tuân thủ các hằng số bất biến sau:

### 1.1. Hệ quy chiếu không gian (CRS)
- **Lưu trữ & Tính toán hình học (`.gpkg`, PostGIS `geom`, `spatial_grid_index`, Homography, Hungarian):** `EPSG:32649` (WGS 84 / UTM Zone 49N — đơn vị: **mét**).
- **Truyền tải Bản đồ Web (`XYZ WebP Raster Tiles`, `PMTiles`, `PostGIS ST_AsMVT`):** `EPSG:3857` (Web Mercator).
- **Tọa độ GPS thô từ EXIF UAV:** `EPSG:4326` (WGS 84 kinh/vĩ độ) $\rightarrow$ phải chiếu ngay sang `EPSG:32649` khi nạp vào bảng `raw_image_pairs`.

### 1.2. Quy tắc đặt mã định danh
- **Mã nhà máy (`plant_code`):** Chỉ nhận 1 trong 4 giá trị chuỗi viết hoa cố định:
  - `TN19` (Thuận Nam 19)
  - `BIM2` (BIM 2)
  - `TNDL` (Thuận Nam Đức Long)
  - `TT12` (Thiên Tân 1.2)
- **Khóa chính nghiệp vụ tấm pin (`module_id` – `VARCHAR(64)`):**
  ```text
  {plant_code_lower}_block{B}_string{S}_{pin_index:05d}
  Ví dụ: tn19_block1_string4_00458
  ```
- **Khóa nguyên Vector Tile (`mvt_id` – `BIGSERIAL / int64 > 0`):**
  - Sinh tự động tại bảng `solar_modules`.
  - Dùng làm **top-level Feature ID** trong `ST_AsMVT(..., 'mvt_id')` và `map.setFeatureState({ id: mvt_id })`.
  - **Tuyệt đối không** dùng `promoteId: "module_id"` trên MapLibre GL JS để tránh nghẽn bộ nhớ WebGL và lỗi ép kiểu số nguyên.

### 1.3. Bảng mã 4 lớp lỗi nhiệt & Sàng lọc Phân hạng Sơ bộ chuẩn IEC TS 62446-3:2017

> **Nguyên tắc phân hạng (`Preliminary CoA Screening`):** Kết quả phân hạng `iec_coa_class` (CoA 2 / CoA 3) do pipeline AI sinh ra là **Sàng lọc phân hạng CoA sơ bộ tự động** phục vụ ưu tiên O&M; quyết định nghiệm thu cuối cùng yêu cầu kỹ sư O&M xác nhận trên giao diện QC kèm điều kiện đo hiện trường.

| `class_id` (YOLO-OBB) | `fault_class` (DB & JSON) | Thứ tự ưu tiên (`severity_rank`) | Hệ số mũ $x$ (Điều 7.4 IEC) | Quy tắc gán `iec_coa_class` sơ bộ chuẩn IEC TS 62446-3 | Gợi ý `om_priority` |
| :---: | :--- | :---: | :---: | :--- | :---: |
| *(Không hộp)* | `'NORMAL'` | `0` | `1.0` | **`1`** (*CoA 1: No thermal abnormality*) — Chỉ lưu ở `solar_modules` | — |
| `0` | `'SingleHotSpot'` | `1` | **`1.5`** *(cục bộ $\in [1.5, 1.8]$)* | **`3`** nếu $\Delta T_{\text{measured}} > 20.0^\circ\text{C}$; **`2`** nếu $\Delta T_{\text{measured}} \le 20.0^\circ\text{C}$ | `LOW` ($\le 10^\circ\text{C}$), `MEDIUM` ($10\text{–}20^\circ\text{C}$), `HIGH` ($> 20^\circ\text{C}$) |
| `1` | `'MultiHotSpot'` | `2` | **`1.0`** *(diện rộng)* | **`3`** nếu $\Delta T_{\text{measured}} > 20.0^\circ\text{C}$; **`2`** nếu $\Delta T_{\text{measured}} \le 20.0^\circ\text{C}$ | `MEDIUM` / `HIGH` |
| `2` | `'Bypass'` | `3` | **`1.0`** *(diện rộng)* | **`3`** (*Preliminary CoA 3: Safety-relevant abnormality*) | `HIGH` |
| `3` | `'ModuleOpenCircuit'` | `4` | **`1.0`** *(diện rộng)* | **`3`** (*Preliminary CoA 3: Safety-relevant abnormality*) | `HIGH` |

- **Công thức quy đổi chuẩn bức xạ $1000\text{ W/m}^2$ theo Điều 7.4 IEC TS 62446-3:2017:**
  $$\Delta T_{\text{norm}} = \Delta T_{\text{measured}} \times \left(\frac{1000.0}{G_{\text{POA}}}\right)^{x}$$
  trong đó $x = 1,5$ (thuộc khoảng $[1,5; 1,8]$) cho điểm nóng cục bộ (`SingleHotSpot`) và $x = 1,0$ cho bất thường diện rộng (`MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`).
- **Ngưỡng sàn nhiễu nhiệt & chất lượng đo:**
  - Nếu $G_{\text{POA}} < 600,0\text{ W/m}^2$: gắn cờ cảnh báo `LOW_IRRADIANCE` và đẩy sang hàng đợi hậu kiểm `PENDING_QC`.
  - Nếu có phát hiện lỗi nhưng $\Delta T_{\text{measured}} < 2,0^\circ\text{C}$: gắn cờ `LOW_DELTA_T` và đẩy sang `PENDING_QC` để tránh báo động giả.
  - Ngưỡng độ phân giải nhiệt Phụ lục A.1 ($5 \times 5\text{ px/cell}$ trên cell chuẩn $15,6\text{ cm}$): tách rõ mức `CELL_LEVEL` ($\text{GSD}_{\text{thermal}} \le 3,12\text{ cm/px}$) và `SCREENING_LEVEL` ($\text{GSD}_{\text{thermal}} > 3,12\text{ cm/px}$).
  - Hàm mất mát hồi quy hộp xoay OBB: `ProbIoU Loss` *(Llerena et al., WACV 2023 / arXiv:2106.06072)*.

---

## 2. CẤU HÌNH PHẦN CỨNG ĐA CAMERA (`CAMERA_PROFILES`) & KHỬ MÉO ỐNG KÍNH

### 2.1. Bảng thông số phần cứng đa cảm biến (Bản vá kỹ thuật #1)
Do nhà máy `BIM2` sử dụng tổ hợp `DJI_M2EA` + `DJI_P1` khác biệt với `DJI_ZH20T` tại 3 nhà máy còn lại, hệ thống tách bạch cấu hình phần cứng như sau:

```json
{
  "DJI_ZH20T": {
    "role": "THERMAL_INSPECTION_AND_RGB_PAIR",
    "rgb_resolution": [4056, 3040],
    "thermal_resolution": [640, 512],
    "thermal_focal_mm": 13.5,
    "thermal_pitch_um": 12.0,
    "thermal_decoder": "DJI_DIRP_SDK",
    "homography_profile_key": "zh20t_dual_sensor_h",
    "iec_cell_level_max_alt_m": 35.0
  },
  "DJI_M2EA": {
    "role": "THERMAL_INSPECTION_AND_RGB_PAIR",
    "rgb_resolution": [8000, 6000],
    "thermal_resolution": [640, 512],
    "thermal_focal_mm": 9.0,
    "thermal_pitch_um": 12.0,
    "thermal_decoder": "DJI_DIRP_SDK_OR_RJPG_CALIBRATED",
    "homography_profile_key": "m2ea_dual_sensor_h",
    "iec_cell_level_max_alt_m": 23.4,
    "note": "Ở 31m GSD nhiệt đạt ~4.13 cm/px -> đánh giá cấp Module/Sub-string, có xét Spot-Size Effect"
  },
  "DJI_P1": {
    "role": "ORTHOMOSAIC_BASE_MAP_ONLY",
    "rgb_resolution": [8192, 5460],
    "thermal_resolution": null,
    "note": "Chỉ phục vụ Module 1 (Ortho AI 1 & XYZ WebP Tiles), không đẩy vào hàng đợi lỗi nhiệt Module 2"
  }
}
```

### 2.2. Quy tắc Khử méo Ống kính (`DewarpData` + OpenCV `P=K`) & San tải Parser (Bản vá kỹ thuật #5)
1. **San tải Tuần 1:** TV3 (trong Rust khi upload) và TV1 (trong script kiểm kê Python) dùng chung logic đọc EXIF/XMP trích xuất `DewarpFlag`, `DewarpData`, `RtkFlag`, `RelativeAltitude`, `LRFTargetDistance` (`lrf_target_distance_m`), `FlightYawDegree`, `GimbalYawDegree`, `strip_id`, `strip_sequence_idx` để TV2 không phải viết lại bộ parser.
2. Nếu `dewarp_applied_in_camera == true` (`DewarpFlag == 1`, mặc định trên 100% ảnh khảo sát `ZH20T` & `M2EA`): giữ nguyên ảnh và tọa độ nhãn.
3. Nếu `dewarp_applied_in_camera == false` (`DewarpFlag == 0`):
   - Quy đổi tâm quang học từ chuẩn DJI sang chuẩn OpenCV:
     ```python
     cx_opencv = (W / 2.0) + cx_dewarp
     cy_opencv = (H / 2.0) + cy_dewarp
     ```
   - Khử méo đỉnh đa giác OBB **bắt buộc truyền `P=K`** để giữ nguyên hệ tọa độ pixel chứ không bị đưa về tọa độ chuẩn hóa $(x/z, y/z)$:
     ```python
     pts_undist_px = cv2.undistortPoints(
         pts_px.reshape(-1, 1, 2), K, dist_coeffs, R=None, P=K
     ).reshape(-1, 2)
     ```

---

## 3. HỢP ĐỒNG API PYTHON DÙNG CHUNG: `spatial_grid_index` (TV1 $\rightarrow$ TV2)

### 3.1. Chữ ký hàm Python cố định
TV1 bàn giao gói Python `packages/spatial_grid_index` (chốt cứng chữ ký hàm chậm nhất **23:59 ngày 29/11/2026**):

```python
from dataclasses import dataclass
from typing import List, Literal, Tuple
import numpy as np

@dataclass(frozen=True)
class ModuleCandidate:
    module_id: str
    mvt_id: int
    block_code: str
    string_code: str
    row_id: int                  # 1..6 (khớp CHECK row_id BETWEEN 1 AND 6 trong PostGIS)
    pin_index: int               # ID_Pin tăng dần theo trục u đã khóa hướng
    centroid_utm: Tuple[float, float]
    corners_utm: np.ndarray      # shape (4, 2), float64, thứ tự: TL, TR, BR, BL trên trục (u, v)

@dataclass(frozen=True)
class BoundaryLandmark:
    landmark_id: str
    landmark_type: Literal["TABLE_CORNER", "AISLE_GAP_EDGE", "BLOCK_BOUNDARY"]  # Thực tế index.py hiện sinh TABLE_CORNER & AISLE_GAP_EDGE (BLOCK_BOUNDARY dự phòng)
    block_code: str
    string_code: str
    pin_index_anchor: int        # Cột pin sát biên dùng để khóa cứng chỉ số cột tuyệt đối
    point_utm: Tuple[float, float]

class SpatialGridIndex:
    def __init__(self, postgis_dsn_or_gpkg_dir: str) -> None: ...

    def get_candidates_in_radius(
        self,
        plant_code: str,
        x_utm: float,
        y_utm: float,
        radius_m: float = 0.524,
    ) -> List[ModuleCandidate]:
        """Tra cứu R-Tree + KD-Tree trong O(log N). Bán kính mặc định 52.4 cm (< 1/2 bước cột 1.13m)."""

    def get_block_string_boundary_landmarks(
        self,
        plant_code: str,
        bbox_utm: Tuple[float, float, float, float],  # (min_x, min_y, max_x, max_y)
    ) -> List[BoundaryLandmark]:
        """
        Trả về cả biên 2 đầu dải bay LẪN các khe đường nội bộ giữa các Block/String (AISLE_GAP_EDGE)
        để TV2 làm điểm neo đầu/cuối và điểm neo trung gian (Mid-strip Anchor).
        """

    def mass_spring_refine(
        self,
        plant_code: str,
        projected_centers_utm: np.ndarray,  # shape (M, 2)
        neighbor_graph_edges: List[Tuple[int, int, Literal["ALONG_U", "ALONG_V"]]],
    ) -> np.ndarray:
        """Làm mịn đám mây tâm tấm pin bằng hệ lò xo thưa O(I * M), trả về mảng (M, 2) đã khử nhiễu."""
```

### 3.2. Quy tắc Chống đứt gãy Dải bay trong `Bidirectional Strip Anchoring` (Bản vá kỹ thuật #2)
- **Chế độ chuẩn (`BIDIRECTIONAL`):** Khi dải ảnh có $\ge 2$ điểm neo biên (`start_anchor` và `end_anchor`, hoặc `mid_strip_anchor` khi bay qua đường nội bộ giữa 2 Block `AISLE_GAP_EDGE`) $\rightarrow$ thực hiện nội suy song phương biến đổi cứng `4-DoF Similarity / 6-DoF Affine` liên khung kết hợp hàng rào an toàn RTK ($\pm 45\text{ cm}$ để bảo toàn độ mượt nội suy hai đầu mà không ghì lệch cục bộ khi bay nghiêng/chênh cao độ mặt đất).
- **Chế độ suy giảm an toàn (`UNIDIRECTIONAL_RTK_CLAMPED`):** Khi drone ngắt dải về thay pin (RTH) khiến chỉ 1 đầu thấy biên lối đi $\rightarrow$ lan truyền `4-DoF Similarity` từ đầu có biên kết hợp kẹp cứng bán kính sai số RTK (`rtk_fix_flag == 50`, $\pm 10\text{ cm}$). Nếu `rtk_fix_flag != 50` (Float/Single) hoặc độ lệch tích lũy $> 35\text{ cm}$, tự động ép trạng thái `qc_status = 'PENDING_QC'`.

---

## 4. HỢP ĐỒNG REDIS QUEUE & PUB/SUB (`Rust Axum` $\leftrightarrow$ `Python AI Worker`)

### 4.1. Tên kênh Redis cố định
- **Hàng đợi Pipeline AI 1 (Ortho Gap Recovery):** `queue:solargis:ortho_jobs` (`BLPOP`)
- **Kênh sự kiện Pipeline AI 1 (Worker Ortho bắn $\rightarrow$ Rust Axum đẩy SSE / invalidate tile cache):** `pubsub:solargis:ortho_events` (`PUBLISH`)
- **Hàng đợi Pipeline AI 2 (Theo từng Dải bay `strip_id` để chạy Strip Anchoring):** `queue:solargis:strip_inspection_jobs` (`BLPOP`)
- **Kênh sự kiện thời gian thực Pipeline AI 2 (Worker bắn $\rightarrow$ Rust Axum đẩy SSE lên Web):** `pubsub:solargis:campaign_events` (`PUBLISH`)

### 4.2. JSON Schema Job đầu vào: `queue:solargis:strip_inspection_jobs`
*(Lưu ý thiết kế quan trọng: Đẩy theo **từng dải bay `strip_id`** thay vì từng ảnh rời rạc để Worker của TV2 có đủ chuỗi ảnh liên tiếp `strip_sequence_idx` phục vụ `Bidirectional Strip Anchoring` và `Multi-View Deduplication`).*

```json
{
  "job_id": "019330a4-7c90-7b21-8812-9a1b2c3d4e5f",
  "campaign_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "plant_id": 1,
  "plant_code": "TN19",
  "uav_camera_model": "DJI_ZH20T",
  "strip_id": "TN19_20260411_31M_STRIP_04",
  "is_final_strip": true,
  "env_params": {
    "irradiance_wm2": 845.0,
    "wind_speed_ms": 3.2,
    "ambient_temp_c": 32.5,
    "relative_humidity_pct": 68.0,
    "reflected_temp_c": 5.0,
    "emissivity": 0.85
  },
  "image_pairs": [
    {
      "image_pair_id": "3f2504e0-4f89-11d3-9a0c-0305e82c3301",
      "strip_sequence_idx": 1,
      "rgb_path": "/data/uploads/TN19/camp_01/DJI_20260411101522_0001_W.JPG",
      "thermal_path": "/data/uploads/TN19/camp_01/DJI_20260411101522_0001_T.JPG",
      "gps_x_utm": 268412.35,
      "gps_y_utm": 1265890.12,
      "recorded_agl_m": 30.9,
      "lrf_target_distance_m": 31.1,
      "gimbal_yaw": -89.4,
      "gimbal_pitch": -90.0,
      "rtk_fix_flag": 50,
      "dewarp_applied_in_camera": false,
      "dewarp_params": {
        "fx": 2912.45,
        "fy": 2911.88,
        "cx_opencv": 2032.15,
        "cy_opencv": 1518.40,
        "k1": -0.0412,
        "k2": 0.0185,
        "p1": -0.0003,
        "p2": 0.0002,
        "k3": -0.0061
      }
    }
  ]
}
```
*(Ghi chú bổ sung Tuần 5: Trường tùy chọn `"is_final_strip"` mặc định `false`; khi `true` trên dải bay cuối cùng của đợt bay, Python Worker tự động gọi `reconcile_latest_campaign_solar_modules()` để đối soát reset các tấm đã sửa chữa lành từ đợt bay cũ về `NORMAL / CoA 1` và cập nhật `flight_campaigns.status = 'COMPLETED'`. Ảnh cắt lỗi RGB/Nhiệt được Worker lưu theo quy ước `/data/crops/{campaign_id}/{module_id}_{fault_class}_{rgb|thermal}.jpg` để `solar_backend` phục vụ tĩnh cho Inspector Drawer.)*

### 4.3. JSON Schema Sự kiện trả về: `pubsub:solargis:campaign_events`
Sau khi Python Worker UPSERT kết quả vào `module_inspection_logs` (kích hoạt Trigger PostGIS), Worker `PUBLISH` gói tin siêu nhẹ sau để Rust Axum chuyển tiếp ngay qua SSE lên trình duyệt gọi `map.setFeatureState`:

```json
{
  "event_type": "STRIP_PROCESSED",
  "campaign_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "plant_id": 1,
  "is_latest_campaign": true,
  "progress": {
    "processed_pairs": 120,
    "total_pairs": 640
  },
  "updated_modules": [
    {
      "mvt_id": 14829,
      "module_id": "tn19_block1_string4_00458",
      "fault_class": "SingleHotSpot",
      "iec_coa_class": 3,
      "om_priority": "HIGH",
      "temp_delta_measured_c": 24.6,
      "temp_delta_norm_1000wm2_c": 29.1,
      "qc_status": "AUTO_VERIFIED"
    }
  ]
}
```

---

## 5. LƯỢC ĐỒ 7 BẢNG POSTGIS & TRIGGER AN TOÀN INSERT / UPDATE / DELETE (TV3)

### 5.1. Lược đồ DDL 7 bảng cốt lõi (`EPSG:32649`)

```sql
-- =============================================================================
-- SolarGIS Digital Twin - 01_schema.sql
-- DDL 7 Bảng Cốt lõi PostGIS (Hệ quy chiếu chuẩn UTM Zone 49N - EPSG:32649)
-- Tham chiếu: DATA_CONTRACT.md (Mục 5.1) & 02_erd_7tables.puml (Bản V6.1)
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- -----------------------------------------------------------------------------
-- Bảng 1: Nhà máy điện mặt trời (solar_plants)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS solar_plants (
    id SERIAL PRIMARY KEY,
    plant_code VARCHAR(16) UNIQUE NOT NULL CHECK (plant_code IN ('TN19', 'BIM2', 'TNDL', 'TT12')),
    plant_name VARCHAR(128) NOT NULL,
    capacity_mwp DOUBLE PRECISION,
    crs_epsg INT NOT NULL DEFAULT 32649,
    pmtiles_url TEXT NOT NULL,
    raster_tile_url_template TEXT,
    boundary_geom GEOMETRY(MultiPolygon, 32649) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_solar_plants_boundary ON solar_plants USING GIST (boundary_geom);

-- -----------------------------------------------------------------------------
-- Bảng 2: Khu vực / Block inverter (solar_blocks)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS solar_blocks (
    id SERIAL PRIMARY KEY,
    plant_id INT NOT NULL REFERENCES solar_plants(id) ON DELETE CASCADE,
    block_code VARCHAR(32) NOT NULL,
    geom GEOMETRY(MultiPolygon, 32649) NOT NULL,
    UNIQUE (plant_id, block_code)
);

CREATE INDEX IF NOT EXISTS idx_solar_blocks_geom ON solar_blocks USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_solar_blocks_code_trgm ON solar_blocks USING GIN (block_code gin_trgm_ops);

-- -----------------------------------------------------------------------------
-- Bảng 3: Dãy bàn pin (solar_strings)
-- Lưu kèm hệ trục nội tại PCA (pca_axis_u_x, pca_axis_u_y) đã khóa hướng từng hàng
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS solar_strings (
    id SERIAL PRIMARY KEY,
    block_id INT NOT NULL REFERENCES solar_blocks(id) ON DELETE CASCADE,
    string_code VARCHAR(32) NOT NULL,
    tilt_deg DOUBLE PRECISION NOT NULL DEFAULT 12.0,
    azimuth_deg DOUBLE PRECISION NOT NULL DEFAULT 180.0,
    pca_axis_u_x DOUBLE PRECISION,
    pca_axis_u_y DOUBLE PRECISION,
    row_count SMALLINT NOT NULL DEFAULT 4,
    expected_modules INT,
    geom GEOMETRY(Polygon, 32649) NOT NULL,
    UNIQUE (block_id, string_code)
);

CREATE INDEX IF NOT EXISTS idx_solar_strings_geom ON solar_strings USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_solar_strings_code_trgm ON solar_strings USING GIN (string_code gin_trgm_ops);

-- -----------------------------------------------------------------------------
-- Bảng 4: Tấm pin mặt trời - Master Digital Twin Inventory (solar_modules)
-- Chuẩn hóa current_coa_class DEFAULT 1 (CoA 1 = Normal) theo IEC TS 62446-3:2017
-- Khóa nguyên mvt_id BIGSERIAL dùng trực tiếp làm Feature ID cho ST_AsMVT
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS solar_modules (
    mvt_id BIGSERIAL UNIQUE NOT NULL,
    module_id VARCHAR(64) PRIMARY KEY,
    plant_id INT NOT NULL REFERENCES solar_plants(id) ON DELETE CASCADE,
    block_id INT NOT NULL REFERENCES solar_blocks(id) ON DELETE CASCADE,
    string_id INT NOT NULL REFERENCES solar_strings(id) ON DELETE CASCADE,
    row_id SMALLINT NOT NULL CHECK (row_id BETWEEN 1 AND 6),
    pin_index INT NOT NULL CHECK (pin_index > 0),
    is_distorted_recovered BOOLEAN NOT NULL DEFAULT FALSE,
    current_health_status VARCHAR(32) NOT NULL DEFAULT 'NORMAL'
        CHECK (current_health_status IN ('NORMAL', 'SingleHotSpot', 'MultiHotSpot', 'Bypass', 'ModuleOpenCircuit')),
    current_coa_class SMALLINT NOT NULL DEFAULT 1
        CHECK (current_coa_class IN (1, 2, 3)),
    centroid_geom GEOMETRY(Point, 32649) NOT NULL,
    geom GEOMETRY(Polygon, 32649) NOT NULL,
    geom_3857 GEOMETRY(Polygon, 3857)
);

CREATE INDEX IF NOT EXISTS idx_solar_modules_geom ON solar_modules USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_solar_modules_geom_3857 ON solar_modules USING GIST (geom_3857);
CREATE INDEX IF NOT EXISTS idx_solar_modules_centroid ON solar_modules USING GIST (centroid_geom);
CREATE INDEX IF NOT EXISTS idx_solar_modules_plant_mvt ON solar_modules (plant_id, mvt_id);
CREATE INDEX IF NOT EXISTS idx_solar_modules_id_trgm ON solar_modules USING GIN (module_id gin_trgm_ops);

-- -----------------------------------------------------------------------------
-- Bảng 5: Chiến dịch / Đợt bay kiểm tra UAV (flight_campaigns)
-- Lưu đầy đủ 4 tham số vật lý cho DJI Thermal SDK (dirp) & chuẩn IEC TS 62446-3
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS flight_campaigns (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    plant_id INT NOT NULL REFERENCES solar_plants(id) ON DELETE CASCADE,
    campaign_name VARCHAR(128) NOT NULL,
    flight_date TIMESTAMPTZ NOT NULL,
    uav_camera_model VARCHAR(32) NOT NULL CHECK (uav_camera_model IN ('DJI_ZH20T', 'DJI_M2EA', 'DJI_P1')),
    planned_altitude_m DOUBLE PRECISION,
    recorded_altitude_m DOUBLE PRECISION,
    gsd_rgb_cm DOUBLE PRECISION,
    gsd_thermal_cm DOUBLE PRECISION,
    irradiance_wm2 DOUBLE PRECISION NOT NULL DEFAULT 850.0,
    ambient_temp_c DOUBLE PRECISION NOT NULL DEFAULT 32.0,
    wind_speed_ms DOUBLE PRECISION NOT NULL DEFAULT 2.5,
    relative_humidity_pct DOUBLE PRECISION NOT NULL DEFAULT 70.0,
    reflected_temp_c DOUBLE PRECISION NOT NULL DEFAULT 5.0,
    emissivity DOUBLE PRECISION NOT NULL DEFAULT 0.85,
    status VARCHAR(32) NOT NULL DEFAULT 'PROCESSING'
        CHECK (status IN ('PENDING', 'UPLOADED', 'PROCESSING', 'PROCESSING_AI', 'COMPLETED', 'FAILED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_flight_campaigns_plant_date ON flight_campaigns (plant_id, flight_date DESC);

-- -----------------------------------------------------------------------------
-- Bảng 6: Cặp ảnh thô RGB + Nhiệt theo dải bay (raw_image_pairs)
-- Lưu khoảng cách đo xa Laser LRF, cờ DewarpFlag (100% ảnh khảo sát đã khử méo
-- sẵn trong camera -> DEFAULT TRUE) và thứ tự dải bay Bidirectional Strip Anchoring
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw_image_pairs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    campaign_id UUID NOT NULL REFERENCES flight_campaigns(id) ON DELETE CASCADE,
    strip_id VARCHAR(64) NOT NULL,
    strip_sequence_idx INT NOT NULL,
    rgb_path TEXT NOT NULL,
    thermal_path TEXT,
    recorded_agl_m DOUBLE PRECISION NOT NULL,
    lrf_target_distance_m DOUBLE PRECISION,
    gimbal_yaw DOUBLE PRECISION NOT NULL,
    gimbal_pitch DOUBLE PRECISION NOT NULL,
    rtk_fix_flag SMALLINT NOT NULL DEFAULT 50,
    dewarp_applied_in_camera BOOLEAN NOT NULL DEFAULT TRUE,
    dewarp_params JSONB,
    camera_center_geom GEOMETRY(Point, 32649) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_raw_image_pairs_campaign_strip ON raw_image_pairs (campaign_id, strip_id, strip_sequence_idx);
CREATE INDEX IF NOT EXISTS idx_raw_image_pairs_center_geom ON raw_image_pairs USING GIST (camera_center_geom);

-- -----------------------------------------------------------------------------
-- Bảng 7: Nhật ký phát hiện lỗi nhiệt & Hậu kiểm QC (module_inspection_logs)
-- Chỉ ghi nhận các phát hiện lỗi thuộc iec_coa_class IN (2, 3) đã khử trùng lặp
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS module_inspection_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    campaign_id UUID NOT NULL REFERENCES flight_campaigns(id) ON DELETE CASCADE,
    module_id VARCHAR(64) NOT NULL REFERENCES solar_modules(module_id) ON DELETE CASCADE,
    best_image_pair_id UUID REFERENCES raw_image_pairs(id) ON DELETE SET NULL,
    observation_count SMALLINT NOT NULL DEFAULT 1,
    fault_class VARCHAR(32) NOT NULL
        CHECK (fault_class IN ('SingleHotSpot', 'MultiHotSpot', 'Bypass', 'ModuleOpenCircuit')),
    iec_coa_class SMALLINT NOT NULL CHECK (iec_coa_class IN (2, 3)),
    om_priority VARCHAR(16) NOT NULL CHECK (om_priority IN ('LOW', 'MEDIUM', 'HIGH')),
    confidence DOUBLE PRECISION NOT NULL,
    temp_max_c DOUBLE PRECISION NOT NULL,
    temp_median_ref_c DOUBLE PRECISION NOT NULL,
    temp_delta_measured_c DOUBLE PRECISION NOT NULL,
    temp_delta_norm_1000wm2_c DOUBLE PRECISION NOT NULL,
    spatial_iou DOUBLE PRECISION,
    centroid_error_cm DOUBLE PRECISION,
    hungarian_margin DOUBLE PRECISION,
    anchoring_mode VARCHAR(32) NOT NULL DEFAULT 'BIDIRECTIONAL'
        CHECK (anchoring_mode IN ('BIDIRECTIONAL', 'UNIDIRECTIONAL_RTK_CLAMPED')),
    qc_status VARCHAR(32) NOT NULL DEFAULT 'AUTO_VERIFIED',
    reviewer_note TEXT,
    crop_rgb_url TEXT,
    crop_thermal_url TEXT,
    bbox_thermal_px JSONB NOT NULL,
    hotspot_geom GEOMETRY(Polygon, 32649),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_campaign_module_fault UNIQUE (campaign_id, module_id, fault_class),
    CONSTRAINT chk_qc_status CHECK (
        qc_status IN ('AUTO_VERIFIED', 'PENDING_QC', 'HUMAN_CONFIRMED', 'HUMAN_CORRECTED', 'QC_REJECTED')
    )
);

CREATE INDEX IF NOT EXISTS idx_inspection_logs_campaign_module ON module_inspection_logs (campaign_id, module_id);
CREATE INDEX IF NOT EXISTS idx_inspection_logs_qc_status ON module_inspection_logs (campaign_id, qc_status);
```

### 5.2. Trigger Đồng bộ Sức khỏe Tấm pin An toàn `INSERT / UPDATE / DELETE` & `geom_3857` (Đồng bộ `infra/postgres/init/02_triggers.sql` sau Hardening 6.0)
Xử lý trọn vẹn cả 3 thao tác `INSERT`, `UPDATE` (kể cả khi kỹ sư QC sửa mã `OLD.module_id` sang tấm pin bên cạnh `NEW.module_id` hoặc bác bỏ lỗi giả `QC_REJECTED`) và `DELETE` (kể cả khi xóa trực tiếp dòng cha trong `flight_campaigns` qua `ON DELETE CASCADE` bằng `trg_reconcile_plant_after_campaign_delete`), đồng thời bỏ qua các đợt `'PENDING'`/`'FAILED'` rỗng khi xét đợt bay hợp lệ mới nhất và tự động đồng bộ cột `geom_3857` (`trg_sync_solar_module_geom_3857`):

```sql
-- 1. Tự động đồng bộ cột geom_3857 mỗi khi chèn/cập nhật polygon tấm pin (EPSG:32649)
CREATE OR REPLACE FUNCTION fn_sync_solar_module_geom_3857()
RETURNS TRIGGER AS $$
BEGIN
    NEW.geom_3857 := CASE WHEN NEW.geom IS NOT NULL THEN ST_Transform(NEW.geom, 3857) ELSE NULL END;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_sync_solar_module_geom_3857 ON solar_modules;
CREATE TRIGGER trg_sync_solar_module_geom_3857
BEFORE INSERT OR UPDATE OF geom ON solar_modules
FOR EACH ROW EXECUTE FUNCTION fn_sync_solar_module_geom_3857();

-- 2. Hàm con tính lại trạng thái sức khỏe cho 1 tấm pin tại đợt bay hợp lệ mới nhất (bỏ qua PENDING/FAILED/rỗng)
CREATE OR REPLACE FUNCTION fn_recompute_single_module_health(
    p_campaign_id UUID,
    p_module_id VARCHAR
) RETURNS VOID AS $$
DECLARE
    v_plant_id INT;
    v_camp_date TIMESTAMPTZ;
    v_latest_cid UUID;
    v_latest_date TIMESTAMPTZ;
    v_top_fault TEXT;
    v_top_coa SMALLINT;
BEGIN
    IF p_module_id IS NULL THEN
        RETURN;
    END IF;

    SELECT plant_id, flight_date INTO v_plant_id, v_camp_date
    FROM flight_campaigns WHERE id = p_campaign_id;

    -- Fallback khi row flight_campaigns đã bị xóa bởi ON DELETE CASCADE
    IF v_plant_id IS NULL THEN
        SELECT plant_id INTO v_plant_id FROM solar_modules WHERE module_id = p_module_id;
    END IF;
    IF v_plant_id IS NULL THEN
        RETURN;
    END IF;

    SELECT fc.id, fc.flight_date INTO v_latest_cid, v_latest_date
    FROM flight_campaigns fc
    WHERE fc.plant_id = v_plant_id
      AND fc.status NOT IN ('PENDING', 'FAILED')
      AND (
          fc.status = 'COMPLETED'
          OR EXISTS (SELECT 1 FROM module_inspection_logs l WHERE l.campaign_id = fc.id)
      )
    ORDER BY fc.flight_date DESC, fc.created_at DESC
    LIMIT 1;

    -- Bỏ qua nếu sự kiện thuộc một đợt bay lịch sử cũ hơn đợt hợp lệ mới nhất
    IF v_camp_date IS NOT NULL AND v_latest_date IS NOT NULL
       AND v_camp_date < v_latest_date AND p_campaign_id <> v_latest_cid THEN
        RETURN;
    END IF;

    IF v_latest_cid IS NULL THEN
        UPDATE solar_modules
        SET current_health_status = 'NORMAL', current_coa_class = 1
        WHERE module_id = p_module_id;
        RETURN;
    END IF;

    SELECT fault_class, iec_coa_class INTO v_top_fault, v_top_coa
    FROM module_inspection_logs
    WHERE campaign_id = v_latest_cid
      AND module_id = p_module_id
      AND qc_status <> 'QC_REJECTED'
    ORDER BY iec_coa_class DESC,
             CASE fault_class
                 WHEN 'ModuleOpenCircuit' THEN 4
                 WHEN 'Bypass' THEN 3
                 WHEN 'MultiHotSpot' THEN 2
                 ELSE 1
             END DESC,
             temp_delta_measured_c DESC
    LIMIT 1;

    UPDATE solar_modules
    SET current_health_status = COALESCE(v_top_fault, 'NORMAL'),
        current_coa_class = COALESCE(v_top_coa, 1)
    WHERE module_id = p_module_id;
END;
$$ LANGUAGE plpgsql;

-- 3. Trigger chính trên module_inspection_logs (INSERT / UPDATE / DELETE)
-- và Trigger hậu kiểm trg_reconcile_plant_after_campaign_delete (AFTER DELETE ON flight_campaigns)
-- Chi tiết đầy đủ tại: infra/postgres/init/02_triggers.sql
```

> *Ghi chú đồng bộ hậu-Task 6.0 (`Pre-M2 Hardening`):* Bản triển khai hiện hành trong [01_schema.sql](../infra/postgres/init/01_schema.sql) và [02_triggers.sql](../infra/postgres/init/02_triggers.sql) bổ sung cột hình học chiếu sẵn `solar_modules.geom_3857` (chỉ mục GIST) cùng 3 chỉ mục `GIN pg_trgm` tìm kiếm nhanh (`idx_solar_modules_id_trgm`, `idx_solar_blocks_code_trgm`, `idx_solar_strings_code_trgm`) và 4 trigger đồng bộ toàn diện (`trg_sync_solar_module_geom_3857`, `trg_sync_module_health_after_inspection`, `trg_reconcile_plant_after_campaign_complete`, `trg_reconcile_plant_after_campaign_delete`) nhằm bảo đảm `0%` Ghost State cả khi hoàn tất đợt bay 0 lỗi hoặc xóa `ON DELETE CASCADE`.

---

## 6. HỢP ĐỒNG REST API & CẦU NỐI WASM-BINDGEN MAPLIBRE GL JS (`Rust Axum` $\leftrightarrow$ `solar_shared` $\leftrightarrow$ `Rust Leptos WASM`)

### 6.1. Các Endpoint bắt buộc trên Rust Axum (`crates/solar_backend`)
*(Các kiểu Enum & DTO lõi liên-module như `ThermalFaultClass`, `IecCoaClass`, `OmPriority`, `QcStatus`, `QcReviewRequest`, `CampaignFaultStatesResponse` được định nghĩa duy nhất tại `crates/solar_shared` và import trực tiếp vào cả `solar_backend` lẫn `solar_frontend` biên dịch `wasm32-unknown-unknown`. Trên môi trường triển khai công cộng `.id.vn`, các route ghi/xóa dữ liệu gốc (`POST /api/campaigns`, `POST .../upload`, `POST .../mock_run_10pairs`, `PATCH /api/inspections/{id}/qc`, `DELETE .../campaigns/empty`) được bảo vệ bằng khóa `SOLARGIS_API_KEY` qua `Authorization: Bearer <key>` hoặc `X-API-Key`; riêng `POST /api/campaigns/{id}/report.pdf` được giữ mở có chủ đích cho người dùng quét mã QR demo xuất biên bản và kiểm soát tần suất bằng `NGINX limit_req` `6r/m` kèm `pdf_export_semaphore`.)*

1. **`GET /api/tiles/{plant_id}/{z}/{x}/{y}.mvt`** *(Gọi hàm PostGIS `get_solar_modules_mvt(z, x, y, plant_id)` tại `03_mvt_funcs.sql`)*
   - Header trả về: `Content-Type: application/vnd.mapbox-vector-tile`, `Cache-Control: public, max-age=0, must-revalidate`, `ETag`.
   - Layer name bên trong MVT: `solar_modules_layer`.
   - Top-level Feature ID: `mvt_id` (`uint64`); thuộc tính đi kèm: `mvt_id_prop`, `module_id`, `row_id`, `pin_index`, `is_distorted_recovered`, `current_health_status`, `current_coa_class`.
2. **`POST /api/campaigns` & `POST /api/campaigns/{campaign_id}/upload`**
   - `POST /api/campaigns`: Khởi tạo bản ghi `flight_campaigns` kèm 4 tham số môi trường IEC TS 62446-3, trả về `campaign_id` và cờ `low_irradiance_warning` nếu $G_{\text{POA}} < 600.0\text{ W/m}^2$.
   - `POST /api/campaigns/{campaign_id}/upload`: Nhận luồng Multipart cặp ảnh `_W.JPG` & `_T.JPG`, bóc tách bất đồng bộ EXIF/XMP bằng `Tokio`, ghi vào `raw_image_pairs` và đẩy job dải bay vào `queue:solargis:strip_inspection_jobs`.
3. **`GET /api/campaigns/{campaign_id}/fault_states`**
   - Phục vụ chuyển đổi đợt bay lịch sử (~20 KB JSON, khớp struct `CampaignFaultStatesResponse` trong `solar_shared`):
     ```json
     {
       "campaign_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
       "is_latest": false,
       "irradiance_wm2": 845.0,
       "faults": [
         {
           "mvt_id": 14829,
           "fault_class": "SingleHotSpot",
           "iec_coa_class": 3,
           "om_priority": "HIGH",
           "qc_status": "AUTO_VERIFIED"
         }
       ]
     }
     ```
4. **`PATCH /api/inspections/{log_id}/qc`**
   - Body JSON khi kỹ sư duyệt QC (khớp struct `QcReviewRequest` trong `solar_shared`):
     ```json
     {
       "qc_status": "HUMAN_CORRECTED",
       "corrected_module_id": "tn19_block1_string4_00459",
       "reviewer_note": "Lệch 1 cột ở biên dải cắt ngắt pin"
     }
     ```
   - Response trả về mảng `affected_modules` (gồm cả `old_mvt_id` và `new_mvt_id` cùng `current_coa_class` mới) để Frontend `Leptos WASM` cập nhật màu tức thì mà không cần tải lại Vector Tile.
5. **`POST /api/campaigns/{campaign_id}/report.pdf`**
   - Bắt buộc chạy trình biên dịch Typst bên trong `tokio::task::spawn_blocking` để không chặn bất đồng bộ event loop của Tokio.
   - *Chính sách truy cập (chủ đích cho demo QR):* Không gắn `SOLARGIS_API_KEY` để khách mời / Hội đồng quét mã QR có thể tự bấm xuất thử biên bản PDF chuẩn IEC TS 62446-3 trực tiếp (khớp `benchmark_week6_typst_pdf.py`), được bảo vệ chống quá tải bằng `NGINX pdf_export` (`6r/m`, `burst=2`) và `pdf_export_semaphore` trên Backend.

### 6.2. Quy tắc Bất biến trên Frontend `Leptos (Rust WASM)` + Thin Bridge `wasm-bindgen` MapLibre GL JS (Chống Ghost State & Lỗi Filter #6213)
*(Ghi chú đồng bộ Task 6.0: Trong triển khai thực tế tại `crates/solar_frontend/js/maplibre_bridge.js`, mọi lệnh từ Rust WASM gọi trước khi MapLibre hoàn tất nạp style đều được đưa vào hàng đợi `!isMapStyleReady()` và phát lại trong `map.once('load')`; sự kiện `mousemove` được throttle qua `requestAnimationFrame` để không nghẽn cầu FFI WASM–JS).*

```rust
// [A] Phía Rust WASM: crates/solar_frontend/src/map_bridge.rs
use solar_shared::{CampaignFaultStatesResponse, ModuleFaultStateItem};
use wasm_bindgen::prelude::*;

#[wasm_bindgen(module = "/js/maplibre_bridge.js")]
extern "C" {
    pub fn init_solargis_map(
        container_id: &str,
        pmtiles_url: &str,
        mvt_url_template: &str,
        on_module_click: &Closure<dyn FnMut(f64, JsValue)>,
    );
    pub fn apply_campaign_fault_states(is_latest: bool, faults: JsValue);
    pub fn apply_coa_or_fault_filter(matched_mvt_ids: &[f64], show_all: bool);
    pub fn upsert_single_module_state(
        mvt_id: f64,
        coa_class: i16,
        fault_class: &str,
        om_priority: &str,
        qc_status: &str,
    );
}

// 1. Khi đổi đợt bay (Campaign Switcher trong Leptos Effect):
pub fn sync_campaign_to_webgl(resp: &CampaignFaultStatesResponse) {
    let faults_js = serde_wasm_bindgen::to_value(&resp.faults).expect("valid fault list");
    apply_campaign_fault_states(resp.is_latest, faults_js);
}

// 2. Khi lọc theo lỗi / CoA trên bộ nhớ tuyến tính WASM (Lách giới hạn MapLibre Issue #6213):
pub fn filter_modules_on_webgl(faults: &[ModuleFaultStateItem], target_coa: Option<i16>) {
    match target_coa {
        None => apply_coa_or_fault_filter(&[], true),
        Some(coa) => {
            let matched_ids: Vec<f64> = faults
                .iter()
                .filter(|f| f.iec_coa_class == coa)
                .map(|f| f.mvt_id as f64) // Chính xác tuyệt đối trong miền integer 53-bit của JS
                .collect();
            apply_coa_or_fault_filter(&matched_ids, false);
        }
    }
}
```

```javascript
// [B] Phía Thin JS Bridge: crates/solar_frontend/js/maplibre_bridge.js
export function apply_campaign_fault_states(isLatest, faults) {
  map.removeFeatureState({ source: "solargis-mvt", sourceLayer: "solar_modules_layer" });
  for (const item of faults) {
    map.setFeatureState(
      { source: "solargis-mvt", sourceLayer: "solar_modules_layer", id: item.mvt_id },
      { coa_class: item.iec_coa_class, fault_class: item.fault_class, om_priority: item.om_priority }
    );
  }
  // Tuyệt đối fallback về 1 (CoA 1 Normal) khi xem lịch sử, KHÔNG fallback về ["get", "current_coa_class"]
  const activeCoaExpr = isLatest
    ? ["coalesce", ["feature-state", "coa_class"], ["get", "current_coa_class"]]
    : ["coalesce", ["feature-state", "coa_class"], 1];

  map.setPaintProperty("modules-coa-fill", "fill-color", [
    "match", activeCoaExpr,
    3, "#ef4444", // CoA 3 - Đỏ
    2, "#f59e0b", // CoA 2 - Vàng cam
    "#22c55e"     // CoA 1 - Xanh lá (Normal)
  ]);
}

export function apply_coa_or_fault_filter(matchedMvtIds, showAll) {
  if (showAll) {
    map.setFilter("modules-coa-fill", null);
  } else {
    map.setFilter("modules-coa-fill", ["in", ["id"], ["literal", Array.from(matchedMvtIds)]]);
  }
}
```

---

## 7. QUY CHUẨN MÔI TRƯỜNG DOCKER & CÔNG CỤ BUILD BẢN ĐỒ (Bản vá kỹ thuật #4)

### 7.1. Container AI Worker (`infra/Dockerfile.worker`)
- Bắt buộc khai báo `FROM --platform=linux/amd64 python:3.11-slim-bookworm` (hỗ trợ chạy `ONNX Runtime` nhẹ không phụ thuộc PyTorch, `ENV USE_ONNX_RUNTIME="1"`, chạy bằng người dùng non-root `USER worker`; có thể đổi base sang `nvidia/cuda:12.1.1-cudnn8-runtime-ubuntu22.04` khi triển khai GPU) vì thư viện gốc `libdirp.so` của DJI Thermal SDK chỉ biên dịch cho kiến trúc `x86_64`.
- Toàn bộ các tệp `libdirp.so`, `libv_dirp.so`, `libv_iirp.so`, `libv_list.ini` phải nằm chung một thư mục `/opt/dji_tsdk/` và khai báo:
  ```dockerfile
  ENV LD_LIBRARY_PATH="/opt/dji_tsdk:${LD_LIBRARY_PATH}"
  ```
- *(Lưu ý bind-mount Linux VPS: cần chạy `chown -R 1000:1000 data/uploads data/crops` trên host trước khi `docker compose up -d` để container non-root `worker` và `backend` có quyền ghi tệp).*

### 7.2. Quy trình chuẩn xuất XYZ WebP $\rightarrow$ PMTiles (TV1 – Chốt bàn giao TN19 ngày 18/11/2026)

```bash
# Bước 1: Cắt XYZ WebP bằng container GDAL chính thức có sẵn libwebp
docker run --rm -e GDAL_CACHEMAX=4096 -v "$(pwd):/work" ghcr.io/osgeo/gdal:ubuntu-full-3.8.4 \
  gdal2tiles.py --xyz --exclude --processes=8 -z 15-21 \
  --tiledriver=WEBP --webp-quality=85 \
  /work/SonarPanel.tif /work/tiles_tn19/

# Bước 2: Đóng gói thành 1 file tĩnh .pmtiles duy nhất (qua mb-util + pmtiles CLI)
mb-util --image_format=webp --scheme=xyz ./tiles_tn19 ./tn19_ortho.mbtiles
pmtiles convert ./tn19_ortho.mbtiles ./tn19_ortho.pmtiles
```

### 7.3. Quy chuẩn Gia cố Tuần 6 (`Pre-M2 Hardening`) & Triển khai Lai Tuần 7 (`Field GCS Docker` + `VPS .id.vn / NGINX / Cloudflare R2 / CI-CD ghcr.io`)
*(Phụ lục mở rộng hạ tầng V6.3 — Bảo toàn 100% lược đồ 7 bảng, chữ ký Python & REST DTO đã khóa)*:
- **Cổng biên `NGINX Single-Origin` (`Dockerfile.frontend`) & `Cloudflare Full (Strict) Origin CA`:**
  - Phục vụ tĩnh gói `Leptos WASM` tại `/` và chuyển tiếp `/api/*` sang `http://backend:8080` trên cùng tên miền `https://solargis.<ten-mien>.id.vn` (tắt `CorsLayer::permissive()`).
  - Riêng route SSE (`/api/events/stream`) bắt buộc khai báo `proxy_buffering off; proxy_cache off; proxy_http_version 1.1; proxy_read_timeout 3600s;` để không giữ đệm sự kiện `STRIP_PROCESSED`.
  - Do gói Cloudflare Proxy giới hạn body `100 MB/request`, giao diện chia lô upload theo từng đợt nhỏ `5–8 cặp ảnh/request` (`< 50 MB`) kết hợp `client_max_body_size 100M;` trên NGINX.
- **Lưu trữ Lai (`Local Hot Volume` + `Cloudflare R2 Object Storage`):**
  - Ảnh bay thô `_W.JPG` & `_T.JPG` giữ trên shared volume cục bộ (`/app/data/uploads/...`) để `libdirp.so` giải mã trực tiếp tốc độ đĩa.
  - 04 tệp `.pmtiles` (`77,82 MB`) lưu trên bucket **Cloudflare R2** gắn tên miền phụ `https://cdn.<ten-mien>.id.vn` (bật CORS `AllowedMethods: ["GET", "HEAD"]`, `AllowedHeaders: ["Range", "If-None-Match"]`, `ExposeHeaders: ["Content-Range", "Content-Length", "ETag", "Accept-Ranges"]`) — tương thích sẵn với hàm `buildPmtilesUrl` trong `maplibre_bridge.js`.
- **Cổng CI/CD Tự động (`GitHub Actions -> ghcr.io -> VPS`):** Mọi bản phát hành bắt buộc vượt qua `cargo test`, `cargo check -p solar_frontend --target wasm32-unknown-unknown` và `pytest` trước khi đóng gói image gắn nhãn `git SHA` đẩy lên `ghcr.io`; máy chủ VPS đặt sẵn `.env` ngoài Git và chỉ thực thi `docker compose pull && docker compose up -d`.

---

## 8. CAM KẾT MỐC BÀN GIAO ĐƯỜNG GĂNG (CRITICAL PATH HANDOFFS)

| Mốc thời gian | Bên giao $\rightarrow$ Bên nhận | Sản phẩm bàn giao bắt buộc (Deliverables) |
| :---: | :---: | :--- |
| **17/11/2026** | Cả nhóm | Chốt Mẫu ĐATN-01, gom đủ `.gpkg` 4 nhà máy, commit `DATA_CONTRACT.md` lên nhánh `main` + Bảng kiểm kê thông số 4 trang trại. |
| **18/11/2026** | TV1 $\rightarrow$ TV3 | Gói `tn19_ortho.pmtiles` (hoặc `tiles_tn19/`) của Thuận Nam 19 để TV3 dựng bản đồ WebGL ngay trong Tuần 1–2. |
| **22/11/2026** | TV3 $\rightarrow$ TV1, TV2 | Docker Compose chạy sẵn PostGIS 16-3.4 (đủ 7 bảng + Trigger `INSERT/UPDATE/DELETE` + hàm `ST_AsMVT`) & Redis 7. |
| **29/11/2026** | TV1 $\rightarrow$ TV2 | Khóa cứng chữ ký hàm `spatial_grid_index` + Báo cáo Mốc M1 (20%). |
| **06/12/2026** | Cả nhóm | Nối thông Mock End-to-End Pipeline 10 cặp ảnh mẫu từ Giao diện Web $\rightarrow$ Rust Axum $\rightarrow$ Redis $\rightarrow$ Python Worker $\rightarrow$ PostGIS $\rightarrow$ SSE đổi màu bản đồ 60 FPS. |

---

## 9. CHỮ KÝ XÁC NHẬN KHÓA HỢP ĐỒNG (`LOCKED FREEZE`)

Mọi thay đổi đối với tên trường JSON, kiểu dữ liệu cột PostGIS, chữ ký hàm `spatial_grid_index` hoặc biểu thức màu MapLibre sau ngày **16/11/2026** đều phải tạo Pull Request có đủ sự đồng thuận (Approve) của cả 3 thành viên.

- **Thành viên 1 (Module 1 – Khôi phục Lưới Tấm pin Orthomosaic & Spatial Index):** Phạm Hồng Thái *(Đã xác nhận khóa hợp đồng V6.1)*
- **Thành viên 2 (Module 2 – AI Đa phương thức Nhiệt–Quang & Strip Anchoring):** Lã Minh Khánh *(Đã xác nhận khóa hợp đồng V6.1)*
- **Thành viên 3 (Module 3 – Rust Axum Backend, PostGIS, MapLibre 60 FPS & Typst):** Nguyễn Hải Cường *(Đã xác nhận khóa hợp đồng V6.1)*