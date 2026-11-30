"use client";

import React, { useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import { Protocol } from "pmtiles";

const BACKEND_URL = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8080";

interface PlantConfig {
  code: "TN19" | "BIM2" | "TNDL" | "TT12";
  name: string;
  totalModules: number;
  recoveredModules: number;
  pmtilesFile: string;
  center: [number, number]; // [Lon, Lat] WGS84 trích xuất chính xác từ 4 file *_completed.gpkg
  zoom: number;
}

const PLANTS_CATALOG: Record<"TN19" | "BIM2" | "TNDL" | "TT12", PlantConfig> = {
  TN19: {
    code: "TN19",
    name: "1. Nhà máy Thuận Nam 19 (36.739 tấm pin - TN19)",
    totalModules: 36739,
    recoveredModules: 195,
    pmtilesFile: "/tiles/tn19_ortho.pmtiles",
    center: [108.851834, 11.42401],
    zoom: 16.5,
  },
  BIM2: {
    code: "BIM2",
    name: "2. Nhà máy BIM 2 (21.451 tấm pin - BIM2)",
    totalModules: 21451,
    recoveredModules: 315,
    pmtilesFile: "/tiles/bim2_ortho.pmtiles",
    center: [108.874313, 11.453177],
    zoom: 16.5,
  },
  TNDL: {
    code: "TNDL",
    name: "3. Thuận Nam Đức Long (50.835 tấm pin - TNDL)",
    totalModules: 50835,
    recoveredModules: 269,
    pmtilesFile: "/tiles/tndl_ortho.pmtiles",
    center: [108.855014, 11.413183],
    zoom: 16.3,
  },
  TT12: {
    code: "TT12",
    name: "4. Điện mặt trời Thiên Tân 1.2 (38.040 tấm pin - TT12)",
    totalModules: 38040,
    recoveredModules: 6260,
    pmtilesFile: "/tiles/tt12_ortho.pmtiles",
    center: [108.778551, 11.443612],
    zoom: 16.4,
  },
};

interface SelectedModuleInfo {
  mvt_id: number;
  module_id: string;
  row_id: number;
  pin_index: number;
  current_health_status: string;
  current_coa_class: number;
  is_distorted_recovered: boolean;
}

export default function SolarDigitalTwinPortal() {
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);

  const [plantCode, setPlantCode] = useState<"TN19" | "BIM2" | "TNDL" | "TT12">("TN19");
  const [activeFilter, setActiveFilter] = useState<"ALL" | "COA2" | "COA3" | "RECOVERED">("ALL");
  const [selectedModule, setSelectedModule] = useState<SelectedModuleInfo | null>(null);
  const [backendStatus, setBackendStatus] = useState<string>("Đang kiểm tra...");

  const currentPlant = PLANTS_CATALOG[plantCode];

  useEffect(() => {
    fetch(`${BACKEND_URL}/api/health`)
      .then((r) => r.json())
      .then((d) =>
        setBackendStatus(
          d.postgis_connected ? "Đã kết nối PostGIS & Rust Axum" : "Chưa kết nối PostGIS"
        )
      )
      .catch(() => setBackendStatus("Backend Rust Axum chưa bật (Port 8080)"));
  }, []);

  useEffect(() => {
    if (!mapContainerRef.current) return;

    // Đăng ký giao thức pmtiles:// cho MapLibre GL JS
    const protocol = new Protocol();
    maplibregl.addProtocol("pmtiles", protocol.tile);

    if (mapRef.current) {
      mapRef.current.remove();
      mapRef.current = null;
    }

    const activePlant = PLANTS_CATALOG[plantCode];
    setSelectedModule(null);
    setActiveFilter("ALL");

    const map = new maplibregl.Map({
      container: mapContainerRef.current,
      style: {
        version: 8,
        sources: {
          "osm-dark": {
            type: "raster",
            tiles: ["https://basemaps.cartocdn.com/dark_all/{z}/{x}/{y}@2x.png"],
            tileSize: 256,
            attribution: "&copy; OpenStreetMap &copy; CARTO",
          },
          "plant-ortho-pmtiles": {
            type: "raster",
            url: `pmtiles://${activePlant.pmtilesFile}`,
            tileSize: 256,
          },
          solar_modules: {
            type: "vector",
            // Truyền thẳng mã plantCode ('TN19' | 'BIM2' | 'TNDL' | 'TT12') vào Backend Rust Axum
            // để không bao giờ bị lệch thứ tự ID số nguyên trong PostGIS!
            tiles: [`${BACKEND_URL}/api/tiles/${activePlant.code}/{z}/{x}/{y}.mvt`],
            minzoom: 14,
            maxzoom: 22,
          },
        },
        layers: [
          {
            id: "background-map",
            type: "raster",
            source: "osm-dark",
          },
          {
            id: "plant-ortho-layer",
            type: "raster",
            source: "plant-ortho-pmtiles",
            minzoom: 14,
            maxzoom: 22,
          },
          {
            id: "solar-modules-fill",
            type: "fill",
            source: "solar_modules",
            "source-layer": "solar_modules_layer",
            paint: {
              // Chuẩn DATA_CONTRACT.md Mục 6.2:
              // Ưu tiên đọc feature-state (coa_class), fallback về current_coa_class của đợt bay mới nhất
              "fill-color": [
                "match",
                ["coalesce", ["feature-state", "coa_class"], ["get", "current_coa_class"]],
                3,
                "#ef4444", // CoA 3 - Đỏ (Safety-relevant abnormality)
                2,
                "#f59e0b", // CoA 2 - Vàng cam (Thermal abnormality)
                "#22c55e", // CoA 1 - Xanh lá (Normal)
              ],
              "fill-opacity": 0.42,
            },
          },
          {
            id: "solar-modules-outline",
            type: "line",
            source: "solar_modules",
            "source-layer": "solar_modules_layer",
            paint: {
              "line-color": [
                "case",
                ["boolean", ["get", "is_distorted_recovered"], false],
                "#38bdf8", // Viền xanh dương sáng cho các tấm pin vùng méo được khôi phục bởi PCA
                "#0f172a",
              ],
              "line-width": [
                "case",
                ["boolean", ["get", "is_distorted_recovered"], false],
                1.4,
                0.7,
              ],
            },
          },
        ],
      },
      center: activePlant.center,
      zoom: activePlant.zoom,
      maxZoom: 22,
    });

    map.addControl(new maplibregl.NavigationControl(), "top-right");

    map.on("click", "solar-modules-fill", (e) => {
      if (!e.features || e.features.length === 0) return;
      const feat = e.features[0];
      const props = feat.properties || {};
      setSelectedModule({
        mvt_id: Number(feat.id ?? props.mvt_id_prop ?? 0),
        module_id: String(props.module_id ?? ""),
        row_id: Number(props.row_id ?? 1),
        pin_index: Number(props.pin_index ?? 1),
        current_health_status: String(props.current_health_status ?? "NORMAL"),
        current_coa_class: Number(props.current_coa_class ?? 1),
        is_distorted_recovered: Boolean(props.is_distorted_recovered),
      });
    });

    map.on("mouseenter", "solar-modules-fill", () => {
      map.getCanvas().style.cursor = "pointer";
    });
    map.on("mouseleave", "solar-modules-fill", () => {
      map.getCanvas().style.cursor = "";
    });

    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [plantCode]);

  const handleFilterChange = (filter: "ALL" | "COA2" | "COA3" | "RECOVERED") => {
    setActiveFilter(filter);
    const map = mapRef.current;
    if (!map) return;

    if (filter === "ALL") {
      map.setFilter("solar-modules-fill", null);
      map.setFilter("solar-modules-outline", null);
    } else if (filter === "COA2") {
      map.setFilter("solar-modules-fill", ["==", ["get", "current_coa_class"], 2]);
      map.setFilter("solar-modules-outline", ["==", ["get", "current_coa_class"], 2]);
    } else if (filter === "COA3") {
      map.setFilter("solar-modules-fill", ["==", ["get", "current_coa_class"], 3]);
      map.setFilter("solar-modules-outline", ["==", ["get", "current_coa_class"], 3]);
    } else if (filter === "RECOVERED") {
      map.setFilter("solar-modules-fill", ["==", ["get", "is_distorted_recovered"], true]);
      map.setFilter("solar-modules-outline", ["==", ["get", "is_distorted_recovered"], true]);
    }
  };

  return (
    <div style={{ display: "flex", height: "100vh", width: "100vw", overflow: "hidden" }}>
      {/* Sidebar Điều khiển & Inspector Drawer */}
      <aside
        style={{
          width: "375px",
          backgroundColor: "#1e293b",
          borderRight: "1px solid #334155",
          padding: "20px",
          display: "flex",
          flexDirection: "column",
          gap: "15px",
          overflowY: "auto",
        }}
      >
        <div>
          <h1 style={{ fontSize: "18px", fontWeight: 700, margin: "0 0 4px 0", color: "#38bdf8" }}>
            SOLARGIS DIGITAL TWIN
          </h1>
          <p style={{ fontSize: "12px", color: "#94a3b8", margin: 0 }}>
            Rust Axum + PostGIS ST_AsMVT + MapLibre WebGL 60 FPS
          </p>
        </div>

        <div style={{ padding: "10px 12px", borderRadius: "6px", backgroundColor: "#0f172a", fontSize: "12.5px" }}>
          <strong>Trạng thái Backend:</strong>{" "}
          <span style={{ color: backendStatus.includes("Đã kết nối") ? "#4ade80" : "#fbbf24" }}>
            {backendStatus}
          </span>
        </div>

        {/* Bộ chọn trang trại theo mã plantCode */}
        <div>
          <label style={{ fontSize: "12.5px", fontWeight: 600, display: "block", marginBottom: "6px" }}>
            Chọn Nhà máy Điện mặt trời (4 Trang trại Ninh Thuận):
          </label>
          <select
            value={plantCode}
            onChange={(e) => setPlantCode(e.target.value as "TN19" | "BIM2" | "TNDL" | "TT12")}
            style={{
              width: "100%",
              padding: "8px 10px",
              borderRadius: "6px",
              backgroundColor: "#0f172a",
              color: "#f8fafc",
              border: "1px solid #475569",
            }}
          >
            {Object.values(PLANTS_CATALOG).map((p) => (
              <option key={p.code} value={p.code}>
                {p.name}
              </option>
            ))}
          </select>
          <div style={{ fontSize: "11.5px", color: "#94a3b8", marginTop: "6px" }}>
            Tổng số tấm pin: <strong style={{ color: "#f8fafc" }}>{currentPlant.totalModules.toLocaleString()}</strong>{" "}
            (Khôi phục vùng méo PCA: <strong style={{ color: "#38bdf8" }}>+{currentPlant.recoveredModules.toLocaleString()}</strong>)
          </div>
        </div>

        {/* Bộ lọc Phân hạng Bất thường Nhiệt IEC TS 62446-3 & Vùng méo PCA */}
        <div>
          <label style={{ fontSize: "12.5px", fontWeight: 600, display: "block", marginBottom: "6px" }}>
            Bộ lọc Chuẩn IEC TS 62446-3 & Vùng méo PCA:
          </label>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "6px" }}>
            {(
              [
                { id: "ALL", label: "Tất cả (100%)" },
                { id: "RECOVERED", label: "Vùng méo PCA" },
                { id: "COA2", label: "CoA 2 (Vàng)" },
                { id: "COA3", label: "CoA 3 (Đỏ)" },
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                onClick={() => handleFilterChange(f.id)}
                style={{
                  padding: "7px 8px",
                  borderRadius: "6px",
                  border: "1px solid #475569",
                  cursor: "pointer",
                  fontSize: "12px",
                  fontWeight: 600,
                  backgroundColor: activeFilter === f.id ? "#0284c7" : "#0f172a",
                  color: "#f8fafc",
                }}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        {/* Chú giải Màu sắc */}
        <div style={{ padding: "12px", borderRadius: "6px", backgroundColor: "#0f172a", fontSize: "12.5px" }}>
          <div style={{ fontWeight: 600, marginBottom: "8px" }}>Chú giải Phân hạng IEC TS 62446-3:</div>
          <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
            <span style={{ width: 12, height: 12, borderRadius: 3, backgroundColor: "#22c55e", display: "inline-block" }} />
            <span>CoA 1: Khỏe mạnh (Normal / OK)</span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
            <span style={{ width: 12, height: 12, borderRadius: 3, backgroundColor: "#f59e0b", display: "inline-block" }} />
            <span>CoA 2: Bất thường nhiệt (Theo dõi O&M)</span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
            <span style={{ width: 12, height: 12, borderRadius: 3, backgroundColor: "#ef4444", display: "inline-block" }} />
            <span>CoA 3: Nguy cơ mất an toàn (Can thiệp sớm)</span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
            <span style={{ width: 12, height: 12, borderRadius: 3, border: "2px solid #38bdf8", display: "inline-block" }} />
            <span>Viền xanh dương: Tấm pin vùng méo khôi phục bởi PCA</span>
          </div>
        </div>

        {/* Inspector Drawer khi Click vào 1 tấm pin */}
        <div
          style={{
            padding: "14px",
            borderRadius: "8px",
            backgroundColor: "#0f172a",
            border: "1px solid #334155",
            flex: 1,
          }}
        >
          <div style={{ fontWeight: 700, fontSize: "13.5px", marginBottom: "10px", color: "#38bdf8" }}>
            Chi tiết Tấm pin (Inspector Drawer)
          </div>
          {selectedModule ? (
            <div style={{ fontSize: "13px", lineHeight: 1.7 }}>
              <div>
                <strong>Mã định danh (`module_id`):</strong>
                <div style={{ color: "#4ade80", fontFamily: "monospace", fontSize: "13px" }}>
                  {selectedModule.module_id}
                </div>
              </div>
              <div>
                <strong>Khóa nguyên Vector Tile (`mvt_id`):</strong> <code>{selectedModule.mvt_id}</code>
              </div>
              <div>
                <strong>Hàng (`Row_ID`) / Thứ tự (`ID_Pin`):</strong> Hàng {selectedModule.row_id} — Tấm #{selectedModule.pin_index}
              </div>
              <div>
                <strong>Trạng thái sức khỏe:</strong> <code>{selectedModule.current_health_status}</code>
              </div>
              <div>
                <strong>Phân hạng IEC 62446-3:</strong>{" "}
                <span
                  style={{
                    padding: "2px 6px",
                    borderRadius: "4px",
                    backgroundColor:
                      selectedModule.current_coa_class === 3
                        ? "#ef4444"
                        : selectedModule.current_coa_class === 2
                        ? "#f59e0b"
                        : "#22c55e",
                    color: "#0f172a",
                    fontWeight: 700,
                  }}
                >
                  CoA {selectedModule.current_coa_class}
                </span>
              </div>
              <div>
                <strong>Khôi phục vùng méo Ortho:</strong>{" "}
                {selectedModule.is_distorted_recovered ? (
                  <span style={{ color: "#38bdf8", fontWeight: 600 }}>Có (PCA + Topological Snapping)</span>
                ) : (
                  "Không (Lưới chuẩn QGIS)"
                )}
              </div>
            </div>
          ) : (
            <p style={{ fontSize: "12.5px", color: "#94a3b8", margin: 0 }}>
              Bấm trực tiếp vào bất kỳ tấm pin nào trên bản đồ WebGL bên phải để xem mã <code>module_id</code>, khóa <code>mvt_id</code> và trạng thái nhiệt chuẩn IEC TS 62446-3.
            </p>
          )}
        </div>
      </aside>

      {/* Khung Bản đồ MapLibre GL JS 60 FPS */}
      <main style={{ flex: 1, position: "relative" }}>
        <div ref={mapContainerRef} style={{ width: "100%", height: "100%" }} />
      </main>
    </div>
  );
}
