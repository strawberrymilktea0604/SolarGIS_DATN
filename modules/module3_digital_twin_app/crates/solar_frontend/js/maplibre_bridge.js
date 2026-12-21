// SolarGIS Digital Twin - Thin MapLibre GL JS + PMTiles WebGL Bridge
// Bảo toàn 4 hàm FFI lõi & các bất biến DESIGN.md Mục 5 (không promoteId, xóa Ghost State, lọc tuyến tính từ WASM)

let mapInstance = null;
let pmtilesProtocolRegistered = false;
let currentIsLatestCampaign = true;
let selectedModuleMvtId = null;
let mapReadyForFeatureState = false;
let pendingCampaignSync = null;
let pendingFilterArgs = null;
let pendingOrthoOpacity = null;
let pendingLayerVisibility = null;
let pendingHighlightId = null;
let pendingSingleUpdates = [];
const activeHeatmapIds = new Set();

function isMapStyleReady() {
  // Sau sự kiện 'load', style và toàn bộ layer đã tồn tại cố định.
  // Không dùng mapInstance.isStyleLoaded() vì MapLibre trả false mỗi khi có tile đang tải lúc pan/zoom,
  // gây rớt các sự kiện SSE/filter/đổi đợt bay nếu queue chỉ xả 1 lần trong map.once('load').
  return Boolean(mapInstance && mapReadyForFeatureState);
}

// Tên source-layer phải khớp chính xác với ST_AsMVT(..., 'solar_modules_layer', ...) trong PostGIS
const MVT_SOURCE_LAYER = 'solar_modules_layer';

// Lưu tập các mvt_id đang giữ feature-state để gỡ sạch khi đổi đợt bay (tránh Ghost State)
const activeFeatureStateIds = new Set();

function ensurePmtilesProtocol() {
  if (pmtilesProtocolRegistered) return;
  if (typeof window !== 'undefined' && window.pmtiles && window.maplibregl) {
    const protocol = new window.pmtiles.Protocol();
    window.maplibregl.addProtocol('pmtiles', protocol.tile);
    pmtilesProtocolRegistered = true;
  }
}

function buildAbsoluteTileUrl(template) {
  if (!template) return '';
  if (template.startsWith('http://') || template.startsWith('https://')) {
    return template;
  }
  const origin = window.location.origin;
  return template.startsWith('/') ? `${origin}${template}` : `${origin}/${template}`;
}

function buildPmtilesUrl(path) {
  if (!path) return '';
  if (path.startsWith('pmtiles://')) return path;
  if (path.startsWith('http://') || path.startsWith('https://')) {
    return `pmtiles://${path}`;
  }
  const origin = window.location.origin;
  const normalized = path.startsWith('/') ? path : `/${path}`;
  return `pmtiles://${origin}${normalized}`;
}

function effectiveCoaExpression(isLatest) {
  if (isLatest) {
    return [
      'coalesce',
      ['feature-state', 'coa_class'],
      ['get', 'current_coa_class'],
      1,
    ];
  }
  // Khi xem đợt bay lịch sử: bỏ qua current_coa_class mới nhất trong MVT, mặc định CoA 1 nếu không có fault state
  return ['coalesce', ['feature-state', 'coa_class'], 1];
}

function applyPaintMode(isLatest) {
  if (!mapInstance) return;
  const coaExpr = effectiveCoaExpression(isLatest);

  if (mapInstance.getLayer('modules-coa-fill')) {
    mapInstance.setPaintProperty('modules-coa-fill', 'fill-color', [
      'match',
      coaExpr,
      3,
      '#f43f5e',
      2,
      '#f59e0b',
      '#10b981',
    ]);

    // Giữ CoA 1 trong suốt vừa phải (0.36) để thấy rõ nền Ortho/PMTiles bên dưới
    mapInstance.setPaintProperty('modules-coa-fill', 'fill-opacity', [
      'match',
      coaExpr,
      3,
      0.85,
      2,
      0.72,
      0.36,
    ]);
  }

  if (mapInstance.getLayer('modules-outline')) {
    mapInstance.setPaintProperty('modules-outline', 'line-color', [
      'case',
      ['boolean', ['feature-state', 'selected'], false],
      '#38bdf8',
      ['==', coaExpr, 3],
      '#fda4af',
      ['==', coaExpr, 2],
      '#fcd34d',
      ['boolean', ['get', 'is_distorted_recovered'], false],
      '#38bdf8',
      '#1e293b',
    ]);
  }
}

function buildBaseStyle(pmtilesUrl, mvtUrlTemplate) {
  const sources = {
    'solargis-mvt': {
      type: 'vector',
      tiles: [buildAbsoluteTileUrl(mvtUrlTemplate)],
      minzoom: 14,
      maxzoom: 22,
      // TUYỆT ĐỐI KHÔNG khai báo promoteId vì MVT đã gắn khóa nguyên `mvt_id` ở Feature.id
    },
  };

  const layers = [
    {
      id: 'solargis-void-bg',
      type: 'background',
      paint: {
        'background-color': '#090d16',
      },
    },
  ];

  if (pmtilesUrl) {
    sources['solargis-ortho'] = {
      type: 'raster',
      url: buildPmtilesUrl(pmtilesUrl),
      tileSize: 256,
    };
    layers.push({
      id: 'ortho-raster-layer',
      type: 'raster',
      source: 'solargis-ortho',
      minzoom: 14,
      maxzoom: 22,
      paint: {
        'raster-opacity': 0.88,
        'raster-fade-duration': 100,
      },
    });
  }

  layers.push(
    {
      id: 'modules-coa-fill',
      type: 'fill',
      source: 'solargis-mvt',
      'source-layer': MVT_SOURCE_LAYER,
      paint: {
        'fill-color': [
          'match',
          effectiveCoaExpression(true),
          3,
          '#f43f5e',
          2,
          '#f59e0b',
          '#10b981',
        ],
        'fill-opacity': [
          'match',
          effectiveCoaExpression(true),
          3,
          0.85,
          2,
          0.72,
          0.36,
        ],
      },
    },
    {
      id: 'modules-outline',
      type: 'line',
      source: 'solargis-mvt',
      'source-layer': MVT_SOURCE_LAYER,
      minzoom: 15,
      paint: {
        'line-color': [
          'case',
          ['boolean', ['feature-state', 'selected'], false],
          '#38bdf8',
          ['boolean', ['get', 'is_distorted_recovered'], false],
          '#38bdf8',
          '#1e293b',
        ],
        'line-width': [
          'case',
          ['boolean', ['feature-state', 'selected'], false],
          2.2,
          ['boolean', ['get', 'is_distorted_recovered'], false],
          1.4,
          0.7,
        ],
      },
    },
    {
      id: 'modules-coa3-heatmap',
      type: 'heatmap',
      source: 'solargis-mvt',
      'source-layer': MVT_SOURCE_LAYER,
      layout: {
        visibility: 'none',
      },
      filter: ['>=', ['coalesce', ['get', 'current_coa_class'], 1], 2],
      paint: {
        'heatmap-weight': [
          'match',
          ['coalesce', ['get', 'current_coa_class'], 1],
          3,
          1.0,
          2,
          0.5,
          0.0,
        ],
        'heatmap-radius': 22,
        'heatmap-opacity': 0.72,
        'heatmap-color': [
          'interpolate',
          ['linear'],
          ['heatmap-density'],
          0,
          'rgba(11,17,32,0)',
          0.4,
          'rgba(245,158,11,0.55)',
          0.8,
          'rgba(244,63,94,0.85)',
          1,
          '#f43f5e',
        ],
      },
    }
  );

  return {
    version: 8,
    sources,
    layers,
  };
}

/**
 * 1. FFI Lõi: Khởi tạo (hoặc cập nhật) bản đồ MapLibre GL JS & đăng ký click inspector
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
  ensurePmtilesProtocol();
  activeFeatureStateIds.clear();
  selectedModuleMvtId = null;
  currentIsLatestCampaign = true;
  mapReadyForFeatureState = false;
  pendingCampaignSync = null;
  pendingFilterArgs = null;
  pendingOrthoOpacity = null;
  pendingLayerVisibility = null;
  pendingHighlightId = null;
  pendingSingleUpdates = [];

  if (mapInstance) {
    try {
      mapInstance.remove();
    } catch (_) {
      // Ignore cleanup errors when re-initializing map instance
    }
    mapInstance = null;
  }

  const container = document.getElementById(containerId);
  if (!container || !window.maplibregl) {
    console.error('[SolarGIS] Không tìm thấy container bản đồ hoặc maplibregl:', containerId);
    return;
  }

  const map = new window.maplibregl.Map({
    container: containerId,
    style: buildBaseStyle(pmtilesUrl, mvtUrlTemplate),
    center: [centerLon, centerLat],
    zoom: zoom,
    minZoom: 12,
    maxZoom: 22,
    attributionControl: true,
    antialias: false,
  });

  mapInstance = map;

  // Replay trạng thái chiến dịch, layer visibility, highlight & bộ lọc WASM nếu API trả về trước sự kiện load của MapLibre
  map.once('load', () => {
    if (mapInstance !== map) return;
    mapReadyForFeatureState = true;
    if (pendingCampaignSync) {
      const syncData = pendingCampaignSync;
      apply_campaign_fault_states(syncData.isLatest, syncData.faults);
    }
    if (pendingSingleUpdates.length > 0) {
      const queued = pendingSingleUpdates.splice(0, pendingSingleUpdates.length);
      for (const u of queued) {
        upsert_single_module_state(
          u.mvtId,
          u.coaClass,
          u.faultClass,
          u.omPriority,
          u.qcStatus || 'AUTO_VERIFIED'
        );
      }
    }
    if (pendingFilterArgs) {
      const fArgs = pendingFilterArgs;
      apply_coa_or_fault_filter(
        fArgs.matchedMvtIds,
        fArgs.showAll,
        fArgs.filterMode,
        fArgs.targetCoa
      );
    }
    if (pendingOrthoOpacity !== null) {
      set_ortho_layer_opacity(pendingOrthoOpacity);
      pendingOrthoOpacity = null;
    }
    if (pendingLayerVisibility) {
      const vis = pendingLayerVisibility;
      set_module_layers_visibility(vis.showModules, vis.showHeatmap);
      pendingLayerVisibility = null;
    }
    if (pendingHighlightId !== null) {
      const hid = pendingHighlightId;
      pendingHighlightId = null;
      highlight_module_mvt(hid);
    }
  });

  // Bắt lỗi PMTiles/tile một cách im lặng để không làm sập phiên bản đồ khi chưa sinh PMTiles
  map.on('error', (e) => {
    if (e?.error?.message) {
      console.warn('[SolarGIS Map Notice]', e.error.message);
    }
  });

  map.on('mouseenter', 'modules-coa-fill', () => {
    map.getCanvas().style.cursor = 'pointer';
  });

  map.on('mouseleave', 'modules-coa-fill', () => {
    map.getCanvas().style.cursor = '';
  });

  map.on('click', 'modules-coa-fill', (e) => {
    if (!e.features?.length) return;
    const feat = e.features[0];
    const props = feat.properties || {};
    const mvtId = Number(feat.id ?? props.mvt_id_prop ?? 0);
    if (!Number.isFinite(mvtId) || mvtId <= 0) return;

    if (selectedModuleMvtId !== null && selectedModuleMvtId !== mvtId) {
      map.setFeatureState(
        { source: 'solargis-mvt', sourceLayer: MVT_SOURCE_LAYER, id: selectedModuleMvtId },
        { selected: false }
      );
    }
    selectedModuleMvtId = mvtId;
    map.setFeatureState(
      { source: 'solargis-mvt', sourceLayer: MVT_SOURCE_LAYER, id: mvtId },
      { selected: true }
    );

    const state = feat.state || {};
    const defaultCoa = currentIsLatestCampaign ? (props.current_coa_class || 1) : 1;
    const defaultFault = currentIsLatestCampaign ? (props.current_health_status || 'NORMAL') : 'NORMAL';
    const payload = {
      mvt_id: mvtId,
      module_id: String(props.module_id || `MOD-${mvtId}`),
      block_code: String(props.block_code || 'B01'),
      string_code: String(props.string_code || 'STR-01'),
      row_id: Number(props.row_id || 1),
      pin_index: Number(props.pin_index || 1),
      coa_class: Number(state.coa_class !== undefined ? state.coa_class : defaultCoa),
      fault_class: String(state.fault_class || defaultFault),
      om_priority: String(state.om_priority || 'LOW'),
      qc_status: String(state.qc_status || 'AUTO_VERIFIED'),
      lng: e.lngLat.lng,
      lat: e.lngLat.lat,
    };

    if (typeof onModuleClick === 'function') {
      onModuleClick(payload);
    }
  });
}

function clearAllFeatureStates() {
  try {
    mapInstance.removeFeatureState({
      source: 'solargis-mvt',
      sourceLayer: MVT_SOURCE_LAYER,
    });
  } catch (_) {
    for (const oldId of activeFeatureStateIds) {
      try {
        mapInstance.removeFeatureState({
          source: 'solargis-mvt',
          sourceLayer: MVT_SOURCE_LAYER,
          id: oldId,
        });
      } catch (_) {
        // Ignore if feature state was already removed or tile unloaded
      }
    }
  }
  activeFeatureStateIds.clear();

  if (selectedModuleMvtId !== null) {
    try {
      mapInstance.setFeatureState(
        { source: 'solargis-mvt', sourceLayer: MVT_SOURCE_LAYER, id: selectedModuleMvtId },
        { selected: true }
      );
      // Chống bug MapLibre updateState(): gọi setFeatureState({selected: true}) ngay sau
      // removeFeatureState({source, sourceLayer}) sẽ giữ nguyên các key cũ của selectedModuleMvtId
      // trong cùng animation frame -> phải xóa tường minh 4 key lỗi của tấm đang chọn.
      for (const key of ['coa_class', 'fault_class', 'om_priority', 'qc_status']) {
        mapInstance.removeFeatureState(
          { source: 'solargis-mvt', sourceLayer: MVT_SOURCE_LAYER, id: selectedModuleMvtId },
          key
        );
      }
    } catch (_) {
      // Ignore if selected feature source is not yet ready
    }
  }
}

function applyFaultFeatureStates(safeFaults) {
  const faultHeatmapIds = [];
  for (const f of safeFaults) {
    const id = Number(f.mvt_id);
    if (!Number.isFinite(id)) continue;
    const coa = Number(f.iec_coa_class || 1);
    try {
      mapInstance.setFeatureState(
        { source: 'solargis-mvt', sourceLayer: MVT_SOURCE_LAYER, id },
        {
          coa_class: coa,
          fault_class: String(f.fault_class || 'NORMAL'),
          om_priority: String(f.om_priority || 'LOW'),
          qc_status: String(f.qc_status || 'AUTO_VERIFIED'),
        }
      );
      activeFeatureStateIds.add(id);
      if (coa >= 2) {
        faultHeatmapIds.push(id);
      }
    } catch (_) {
      // Ignore feature-state updates for features not yet loaded
    }
  }
  return faultHeatmapIds;
}

function syncHeatmapLayer(faultHeatmapIds) {
  if (!mapInstance.getLayer('modules-coa3-heatmap')) return;
  try {
    if (currentIsLatestCampaign && faultHeatmapIds.length === 0) {
      mapInstance.setFilter('modules-coa3-heatmap', [
        '>=',
        ['coalesce', ['get', 'current_coa_class'], 1],
        2,
      ]);
    } else {
      mapInstance.setFilter('modules-coa3-heatmap', [
        'in',
        ['id'],
        ['literal', faultHeatmapIds],
      ]);
    }
    mapInstance.setPaintProperty('modules-coa3-heatmap', 'heatmap-weight', [
      'match',
      effectiveCoaExpression(currentIsLatestCampaign),
      3,
      1.0,
      2,
      0.5,
      0.0,
    ]);
  } catch (_) {
    // Ignore heatmap update errors before style is fully ready
  }
}

/**
 * 2. FFI Lõi: Đồng bộ hàng loạt trạng thái lỗi chiến dịch lên WebGL (chống Ghost State 3 bước)
 */
export function apply_campaign_fault_states(isLatest, faults) {
  const safeFaults = Array.isArray(faults) ? faults : [];
  pendingCampaignSync = { isLatest: Boolean(isLatest), faults: safeFaults };
  if (!isMapStyleReady()) return 0;
  const t0 = performance.now();

  // Bước 1: Gỡ bỏ toàn bộ feature-state cũ trên source-layer tránh Ghost State
  clearAllFeatureStates();

  // Bước 2: Cập nhật mode đợt mới nhất hay đợt lịch sử
  currentIsLatestCampaign = Boolean(isLatest);
  applyPaintMode(currentIsLatestCampaign);

  // Bước 3: Bơm feature-state mới (mvt_id số nguyên 53-bit an toàn) & đồng bộ heatmap
  const faultHeatmapIds = applyFaultFeatureStates(safeFaults);
  activeHeatmapIds.clear();
  for (const id of faultHeatmapIds) {
    activeHeatmapIds.add(id);
  }
  syncHeatmapLayer(faultHeatmapIds);

  return Math.round((performance.now() - t0) * 100) / 100;
}

/**
 * 3. FFI Lõi: Áp dụng bộ lọc trên MapLibre — lọc theo mảng ID từ Rust WASM để lách MapLibre Issue #6213
 */
export function apply_coa_or_fault_filter(matchedMvtIds, showAll, filterMode, targetCoa) {
  const idArr = Array.from(matchedMvtIds || []).map(Number);
  pendingFilterArgs = {
    matchedMvtIds: idArr,
    showAll: Boolean(showAll),
    filterMode,
    targetCoa,
  };
  if (!isMapStyleReady()) return;
  const targetLayers = ['modules-coa-fill', 'modules-outline'];

  let expr = null;
  if (!showAll) {
    if (filterMode === 'DISTORTED_PCA') {
      expr = ['==', ['boolean', ['get', 'is_distorted_recovered'], false], true];
    } else if (filterMode === 'DB_COA') {
      expr = ['==', ['coalesce', ['get', 'current_coa_class'], 1], Number(targetCoa)];
    } else if (filterMode === 'WASM_EXCLUDE_IDS') {
      expr = ['!', ['in', ['id'], ['literal', idArr]]];
    } else {
      // WASM_IDS: danh sách mvt_id đã được Rust lọc trong Linear Memory
      expr = ['in', ['id'], ['literal', idArr]];
    }
  }

  for (const layerId of targetLayers) {
    if (mapInstance.getLayer(layerId)) {
      mapInstance.setFilter(layerId, expr);
    }
  }
}

/**
 * 4. FFI Lõi: Cập nhật tức thì 1 tấm pin (SSE Realtime / QC Patch) không reload bản đồ
 */
export function upsert_single_module_state(
  mvtId,
  coaClass,
  faultClass,
  omPriority,
  qcStatus = 'AUTO_VERIFIED'
) {
  const id = Number(mvtId);
  if (!Number.isFinite(id)) return;
  if (!isMapStyleReady()) {
    pendingSingleUpdates.push({ mvtId: id, coaClass, faultClass, omPriority, qcStatus });
    return;
  }

  const coaNum = Number(coaClass);
  mapInstance.setFeatureState(
    { source: 'solargis-mvt', sourceLayer: MVT_SOURCE_LAYER, id },
    {
      coa_class: coaNum,
      fault_class: String(faultClass || 'NORMAL'),
      om_priority: String(omPriority || 'LOW'),
      qc_status: String(qcStatus || 'AUTO_VERIFIED'),
    }
  );
  activeFeatureStateIds.add(id);
  if (coaNum >= 2) {
    activeHeatmapIds.add(id);
  } else {
    activeHeatmapIds.delete(id);
  }
  syncHeatmapLayer(Array.from(activeHeatmapIds));
}

// ----------------------------------------------------------------------------
// Các hàm Bridge bổ trợ cho UX SCADA (Zoom/Fly, Layer Toggle, HUD Telemetry)
// ----------------------------------------------------------------------------

export function fly_to_lng_lat(lon, lat, zoom) {
  if (!mapInstance) return;
  mapInstance.flyTo({
    center: [Number(lon), Number(lat)],
    zoom: Number(zoom || 19),
    duration: 650,
    essential: true,
  });
}

export function adjust_map_zoom(delta) {
  if (!mapInstance) return;
  const z = mapInstance.getZoom();
  mapInstance.easeTo({ zoom: z + Number(delta), duration: 220 });
}

export function set_ortho_layer_opacity(opacity) {
  const val = Math.max(0, Math.min(1, Number(opacity)));
  if (!isMapStyleReady() || !mapInstance?.getLayer('ortho-raster-layer')) {
    pendingOrthoOpacity = val;
    return;
  }
  mapInstance.setPaintProperty('ortho-raster-layer', 'raster-opacity', val);
  mapInstance.setLayoutProperty(
    'ortho-raster-layer',
    'visibility',
    val <= 0.01 ? 'none' : 'visible'
  );
}

export function set_module_layers_visibility(showModules, showHeatmap) {
  if (!isMapStyleReady()) {
    pendingLayerVisibility = {
      showModules: Boolean(showModules),
      showHeatmap: Boolean(showHeatmap),
    };
    return;
  }
  const modVis = showModules ? 'visible' : 'none';
  if (mapInstance.getLayer('modules-coa-fill')) {
    mapInstance.setLayoutProperty('modules-coa-fill', 'visibility', modVis);
  }
  if (mapInstance.getLayer('modules-outline')) {
    mapInstance.setLayoutProperty('modules-outline', 'visibility', modVis);
  }
  if (mapInstance.getLayer('modules-coa3-heatmap')) {
    mapInstance.setLayoutProperty(
      'modules-coa3-heatmap',
      'visibility',
      showHeatmap ? 'visible' : 'none'
    );
  }
}

export function clear_selected_module_highlight() {
  pendingHighlightId = null;
  if (!mapInstance || selectedModuleMvtId === null) return;
  try {
    mapInstance.setFeatureState(
      { source: 'solargis-mvt', sourceLayer: MVT_SOURCE_LAYER, id: selectedModuleMvtId },
      { selected: false }
    );
  } catch (_) {
    // Ignore feature state errors when clearing selection highlight
  }
  selectedModuleMvtId = null;
}

export function highlight_module_mvt(mvtId) {
  const id = Number(mvtId);
  if (!Number.isFinite(id)) return;
  if (!isMapStyleReady()) {
    pendingHighlightId = id;
    return;
  }
  if (selectedModuleMvtId !== null && selectedModuleMvtId !== id) {
    try {
      mapInstance.setFeatureState(
        { source: 'solargis-mvt', sourceLayer: MVT_SOURCE_LAYER, id: selectedModuleMvtId },
        { selected: false }
      );
    } catch (_) {
      // Ignore feature state errors when clearing previous highlight
    }
  }
  selectedModuleMvtId = id;
  try {
    mapInstance.setFeatureState(
      { source: 'solargis-mvt', sourceLayer: MVT_SOURCE_LAYER, id },
      { selected: true }
    );
  } catch (_) {
    // Ignore feature state errors when applying selection highlight
  }
}

export function register_cursor_move_callback(callback) {
  if (!mapInstance || typeof callback !== 'function') return;
  let rafPending = false;
  let latestLng = 0;
  let latestLat = 0;
  const boundMap = mapInstance;

  boundMap.on('mousemove', (e) => {
    latestLng = e.lngLat.lng;
    latestLat = e.lngLat.lat;
    if (rafPending) return;
    rafPending = true;
    requestAnimationFrame(() => {
      rafPending = false;
      if (mapInstance !== boundMap) return;
      callback(latestLng, latestLat, boundMap.getZoom());
    });
  });

  boundMap.on('zoomend', () => {
    if (mapInstance !== boundMap) return;
    const c = boundMap.getCenter();
    callback(c.lng, c.lat, boundMap.getZoom());
  });
}

export function sleep_ms(ms) {
  return new Promise((resolve) => setTimeout(resolve, Number(ms) || 0));
}

export function copy_text_to_clipboard(text) {
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    navigator.clipboard.writeText(String(text || '')).catch(() => {});
  }
}

export function focus_element_by_id(elemId) {
  const el = document.getElementById(elemId);
  el?.focus?.();
}

export function download_binary_file(bytes, mimeType, filename) {
  try {
    const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes || []);
    const blob = new Blob([arr], { type: mimeType || 'application/octet-stream' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename || 'solargis_export.bin';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (err) {
    console.error('[SolarGIS] Lỗi tải file Blob:', err);
  }
}
