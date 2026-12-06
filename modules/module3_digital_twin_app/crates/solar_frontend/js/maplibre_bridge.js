// =============================================================================
// crates/solar_frontend/js/maplibre_bridge.js
// Thin JS-Bridge (Đúng 4 hàm FFI bậc cao gắn với Rust Leptos WASM qua #[wasm_bindgen])
// Tham chiếu: DATA_CONTRACT.md (Mục 6.2 - Chống Ghost State & Lách MapLibre Issue #6213)
// =============================================================================

let activeMap = null;
let pmtilesProtocolRegistered = false;

/**
 * [FFI #1] Khởi tạo bản đồ MapLibre GL JS (60 FPS) phủ khít PMTiles + PostGIS ST_AsMVT.
 * TUYỆT ĐỐI KHÔNG đặt `promoteId: "module_id"` — sử dụng trực tiếp khóa nguyên `mvt_id` (uint64).
 */
export function init_solargis_map(
  containerId,
  pmtilesUrl,
  mvtUrlTemplate,
  centerLon,
  centerLat,
  zoom,
  onModuleClick
) {
  const maplibregl = window.maplibregl;
  if (!maplibregl) {
    console.error("[SolarGIS WASM Bridge] MapLibre GL JS chưa được nạp trong index.html");
    return;
  }

  if (!pmtilesProtocolRegistered && window.pmtiles) {
    const protocol = new window.pmtiles.Protocol();
    maplibregl.addProtocol("pmtiles", protocol.tile);
    pmtilesProtocolRegistered = true;
  }

  if (activeMap) {
    activeMap.remove();
    activeMap = null;
  }

  const resolvedPmtiles = pmtilesUrl.startsWith("http")
    ? pmtilesUrl
    : `${window.location.origin}${pmtilesUrl}`;
  const resolvedMvt = mvtUrlTemplate.startsWith("http")
    ? mvtUrlTemplate
    : `${window.location.origin}${mvtUrlTemplate}`;

  const map = new maplibregl.Map({
    container: containerId,
    style: {
      version: 8,
      sources: {
        "plant-ortho-pmtiles": {
          type: "raster",
          url: `pmtiles://${resolvedPmtiles}`,
          tileSize: 256,
        },
        solar_modules: {
          type: "vector",
          tiles: [resolvedMvt],
          minzoom: 14,
          maxzoom: 22,
        },
      },
      layers: [
        {
          id: "background-map",
          type: "background",
          paint: {
            "background-color": "#0f172a",
          },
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
            "fill-color": [
              "match",
              ["coalesce", ["feature-state", "coa_class"], ["get", "current_coa_class"]],
              3,
              "#ef4444", // CoA 3 - Đỏ (Safety-relevant abnormality)
              2,
              "#f59e0b", // CoA 2 - Vàng cam (Thermal abnormality)
              "#22c55e", // CoA 1 - Xanh lá (Normal)
            ],
            "fill-opacity": [
              "match",
              ["coalesce", ["feature-state", "coa_class"], ["get", "current_coa_class"]],
              3,
              0.88,
              2,
              0.88,
              0.38,
            ],
          },
        },
        {
          id: "solar-modules-outline",
          type: "line",
          source: "solar_modules",
          "source-layer": "solar_modules_layer",
          paint: {
            "line-color": [
              "match",
              ["coalesce", ["feature-state", "coa_class"], ["get", "current_coa_class"]],
              3,
              "#fecaca",
              2,
              "#fef08a",
              [
                "case",
                ["boolean", ["get", "is_distorted_recovered"], false],
                "#38bdf8", // Viền xanh dương cho tấm pin vùng méo khôi phục bởi PCA + DBSCAN
                "#0f172a",
              ],
            ],
            "line-width": [
              "match",
              ["coalesce", ["feature-state", "coa_class"], ["get", "current_coa_class"]],
              3,
              2.2,
              2,
              2.2,
              [
                "case",
                ["boolean", ["get", "is_distorted_recovered"], false],
                1.4,
                0.7,
              ],
            ],
          },
        },
      ],
    },
    center: [centerLon, centerLat],
    zoom: zoom,
    maxZoom: 22,
  });

  map.addControl(new maplibregl.NavigationControl(), "top-right");

  map.on("click", "solar-modules-fill", (e) => {
    if (!e.features || e.features.length === 0) return;
    const feat = e.features[0];
    const props = feat.properties || {};
    const fState = feat.state || {};
    const mvtId = Number(feat.id ?? props.mvt_id_prop ?? 0);

    onModuleClick(mvtId, {
      mvt_id: mvtId,
      module_id: String(props.module_id ?? ""),
      row_id: Number(props.row_id ?? 1),
      pin_index: Number(props.pin_index ?? 1),
      current_health_status: String(fState.fault_class ?? props.current_health_status ?? "NORMAL"),
      current_coa_class: Number(fState.coa_class ?? props.current_coa_class ?? 1),
      is_distorted_recovered: Boolean(props.is_distorted_recovered),
    });
  });

  map.on("mouseenter", "solar-modules-fill", () => {
    map.getCanvas().style.cursor = "pointer";
  });
  map.on("mouseleave", "solar-modules-fill", () => {
    map.getCanvas().style.cursor = "";
  });

  activeMap = map;
}

/**
 * [FFI #2] Đồng bộ gói JSON trạng thái lỗi của đợt bay & Triệt tiêu 100% Bug "Bóng ma trạng thái" (Ghost State).
 * Trả về thời gian thực thi WebGL (ms).
 */
export function apply_campaign_fault_states(isLatest, faults) {
  if (!activeMap || !activeMap.getSource("solar_modules")) return 0.0;

  const t0 = performance.now();
  activeMap.removeFeatureState({
    source: "solar_modules",
    sourceLayer: "solar_modules_layer",
  });

  if (Array.isArray(faults)) {
    for (const item of faults) {
      activeMap.setFeatureState(
        {
          source: "solar_modules",
          sourceLayer: "solar_modules_layer",
          id: item.mvt_id,
        },
        {
          coa_class: item.iec_coa_class,
          fault_class: item.fault_class,
          om_priority: item.om_priority,
        }
      );
    }
  }

  // Tuyệt đối fallback về 1 (CoA 1 Normal) khi xem đợt bay lịch sử (!isLatest)
  const activeCoaExpr = isLatest
    ? ["coalesce", ["feature-state", "coa_class"], ["get", "current_coa_class"]]
    : ["coalesce", ["feature-state", "coa_class"], 1];

  // Cập nhật đồng bộ CẢ 4 thuộc tính tô màu, độ đục, màu viền & độ dày viền để triệt tiêu 100% Ghost State
  activeMap.setPaintProperty("solar-modules-fill", "fill-color", [
    "match",
    activeCoaExpr,
    3,
    "#ef4444",
    2,
    "#f59e0b",
    "#22c55e",
  ]);

  activeMap.setPaintProperty("solar-modules-fill", "fill-opacity", [
    "match",
    activeCoaExpr,
    3,
    0.88,
    2,
    0.88,
    0.38,
  ]);

  if (activeMap.getLayer("solar-modules-outline")) {
    activeMap.setPaintProperty("solar-modules-outline", "line-color", [
      "match",
      activeCoaExpr,
      3,
      "#fecaca",
      2,
      "#fef08a",
      [
        "case",
        ["boolean", ["get", "is_distorted_recovered"], false],
        "#38bdf8",
        "#0f172a",
      ],
    ]);

    activeMap.setPaintProperty("solar-modules-outline", "line-width", [
      "match",
      activeCoaExpr,
      3,
      2.2,
      2,
      2.2,
      [
        "case",
        ["boolean", ["get", "is_distorted_recovered"], false],
        1.4,
        0.7,
      ],
    ]);
  }

  if (isLatest && (!faults || faults.length === 0)) {
    activeMap.setFilter("solar-modules-fill", null);
    activeMap.setFilter("solar-modules-outline", null);
  }

  return performance.now() - t0;
}

/**
 * [FFI #3] Lọc đa giác tấm pin trên WebGL (Lách giới hạn MapLibre Issue #6213 bằng mảng khóa nguyên mvt_id từ WASM).
 */
export function apply_coa_or_fault_filter(matchedMvtIds, showAll, filterMode, targetCoa) {
  if (!activeMap || !activeMap.getLayer("solar-modules-fill")) return;

  if (showAll || filterMode === "ALL") {
    activeMap.setFilter("solar-modules-fill", null);
    activeMap.setFilter("solar-modules-outline", null);
  } else if (filterMode === "RECOVERED") {
    const recExpr = ["==", ["get", "is_distorted_recovered"], true];
    activeMap.setFilter("solar-modules-fill", recExpr);
    activeMap.setFilter("solar-modules-outline", recExpr);
  } else if (filterMode === "FEATURE_STATE_IDS") {
    const idExpr = ["in", ["id"], ["literal", Array.from(matchedMvtIds)]];
    activeMap.setFilter("solar-modules-fill", idExpr);
    activeMap.setFilter("solar-modules-outline", idExpr);
  } else {
    const dbExpr = ["==", ["get", "current_coa_class"], targetCoa];
    activeMap.setFilter("solar-modules-fill", dbExpr);
    activeMap.setFilter("solar-modules-outline", dbExpr);
  }
}

/**
 * [FFI #4] Cập nhật tức thì 1 tấm pin đơn lẻ khi nhận sự kiện SSE thời gian thực hoặc duyệt hậu kiểm QC.
 */
export function upsert_single_module_state(mvtId, coaClass, faultClass, omPriority) {
  if (!activeMap || !activeMap.getSource("solar_modules")) return;

  activeMap.setFeatureState(
    {
      source: "solar_modules",
      sourceLayer: "solar_modules_layer",
      id: mvtId,
    },
    {
      coa_class: coaClass,
      fault_class: faultClass,
      om_priority: omPriority,
    }
  );
}
