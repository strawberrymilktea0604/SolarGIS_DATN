'use client';

import React, { useState, useRef } from 'react';
import Image from 'next/image';
import {
  Plus,
  Minus,
  Compass,
  Maximize2,
  Layers,
  History,
  RotateCcw,
  AlertTriangle,
  WifiOff,
  Crosshair,
  Activity,
  Sparkles,
} from 'lucide-react';
import {
  ORTHO_MAP_IMAGE,
  PlantInfo,
  CampaignInfo,
  PvModule,
  StatusFilter,
  SystemUiState,
} from '@/lib/solargis-data';
import type { Uc02RecoveryPhase } from './LeftContextPanel';

interface WebGisMapCanvasProps {
  plant: PlantInfo;
  activeCampaign: CampaignInfo;
  modules: PvModule[];
  selectedModuleId: string | null;
  onSelectModule: (moduleId: string) => void;
  statusFilter: StatusFilter;
  selectedBlockId: string | null;
  zoomLevel: number;
  onZoomChange: (z: number) => void;
  qcNeighborPickMode: boolean;
  pickedNeighborId: string | null;
  onPickNeighbor: (neighborLabel: string) => void;
  sseRunning: boolean;
  onReturnToLatest: () => void;
  mvtLatencyMs: number;
  wasmFilterMs: number;
  uc02RecoveryPhase: Uc02RecoveryPhase;
  systemUiState: SystemUiState;
  onRecoverFromError: () => void;
  cleanMode: boolean;
}

export function WebGisMapCanvas({
  plant,
  activeCampaign,
  modules,
  selectedModuleId,
  onSelectModule,
  statusFilter,
  selectedBlockId,
  zoomLevel,
  onZoomChange,
  qcNeighborPickMode,
  pickedNeighborId,
  onPickNeighbor,
  sseRunning,
  onReturnToLatest,
  mvtLatencyMs,
  wasmFilterMs,
  uc02RecoveryPhase,
  systemUiState,
  onRecoverFromError,
  cleanMode,
}: WebGisMapCanvasProps) {
  const [showOrthoLayer, setShowOrthoLayer] = useState(true);
  const [showPcaOverlay, setShowPcaOverlay] = useState(true);
  const [showLayerMenu, setShowLayerMenu] = useState(false);
  const [imgError, setImgError] = useState(false);
  const [cursorUtm, setCursorUtm] = useState({
    x: plant.utmBaseX,
    y: plant.utmBaseY,
  });
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const dragRef = useRef<{
    dragging: boolean;
    startX: number;
    startY: number;
    origX: number;
    origY: number;
  }>({ dragging: false, startX: 0, startY: 0, origX: 0, origY: 0 });

  const isHistorical = !activeCampaign.isLatest;
  const isLowIrradiance = activeCampaign.gPoa < 600;
  const selectedModule =
    modules.find((m) => m.moduleId === selectedModuleId) || null;

  // Compute effective CoA & FaultType for a module (strictly isolated in UC06 Historical Mode: 0% Ghost State)
  const getEffectiveModuleState = (mod: PvModule) => {
    if (isHistorical) {
      const histOverride = activeCampaign.historicalFaultMvtIds?.[mod.mvtId];
      if (histOverride) {
        return {
          coa: histOverride.coa,
          faultType: histOverride.faultType,
          deltaT: histOverride.deltaT,
          isPendingQc: false,
        };
      }
      // Strict fallback CoA = 1 (never leaks latest campaign's current_coa_class)
      return {
        coa: 1 as const,
        faultType: 'NORMAL' as const,
        deltaT: 1.1,
        isPendingQc: false,
      };
    }
    return {
      coa: mod.coa,
      faultType: mod.faultType,
      deltaT: mod.deltaT,
      isPendingQc: mod.qcStatus === 'PENDING_QC',
    };
  };

  const matchesFilter = (mod: PvModule) => {
    if (selectedBlockId && mod.blockId !== selectedBlockId) return false;
    const eff = getEffectiveModuleState(mod);
    switch (statusFilter) {
      case 'all':
        return true;
      case 'coa3':
        return eff.coa === 3;
      case 'coa2':
        return eff.coa === 2;
      case 'pending_qc':
        return eff.isPendingQc;
      case 'SingleHotSpot':
      case 'MultiHotSpot':
      case 'Bypass':
      case 'ModuleOpenCircuit':
        return eff.faultType === statusFilter;
      case 'pca':
        return mod.pcaDistorted;
      default:
        return true;
    }
  };

  // Scale factor from zoomLevel (16..22)
  const scale = Math.pow(1.22, zoomLevel - 18.5);
  const scaleMeters = Math.max(2, Math.round(40 / scale));

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest('button, [data-interactive="true"]')) {
      return;
    }
    dragRef.current = {
      dragging: true,
      startX: e.clientX,
      startY: e.clientY,
      origX: pan.x,
      origY: pan.y,
    };
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const relX = (e.clientX - rect.left) / Math.max(1, rect.width);
    const relY = (e.clientY - rect.top) / Math.max(1, rect.height);
    setCursorUtm({
      x: Number((plant.utmBaseX + (relX - 0.5) * 180).toFixed(1)),
      y: Number((plant.utmBaseY - (relY - 0.5) * 110).toFixed(1)),
    });

    if (dragRef.current.dragging) {
      setPan({
        x: dragRef.current.origX + (e.clientX - dragRef.current.startX),
        y: dragRef.current.origY + (e.clientY - dragRef.current.startY),
      });
    }
  };

  const handlePointerUp = () => {
    dragRef.current.dragging = false;
  };

  const handleResetView = () => {
    setPan({ x: 0, y: 0 });
    onZoomChange(18.5);
  };

  return (
    <main
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerLeave={handlePointerUp}
      className="relative flex-1 bg-surface-dim overflow-hidden select-none cursor-grab active:cursor-grabbing"
    >
      {/* Top-Center Conditional Status Banner (Max 1 active at a time by priority) */}
      <div className="absolute top-3 left-1/2 -translate-x-1/2 z-30 pointer-events-auto max-w-[92%]">
        {systemUiState === 'error' ? (
          <div className="px-3.5 py-2 rounded-[4px] bg-surface-container/95 border border-coa3 text-coa3 text-label-xs flex items-center gap-2.5 shadow-sm">
            <WifiOff className="w-3.5 h-3.5 shrink-0" />
            <span>
              {cleanMode
                ? 'Kết nối bản đồ tạm gián đoạn. Đang hiển thị lớp nền đệm gần nhất.'
                : 'Lỗi kết nối máy chủ Vector Tiles (HTTP 504) • Chế độ Degraded'}
            </span>
            <button
              type="button"
              onClick={onRecoverFromError}
              className="px-2 py-0.5 rounded-[2px] bg-coa3 text-white font-medium hover:opacity-90 cursor-pointer"
            >
              Thử lại
            </button>
          </div>
        ) : qcNeighborPickMode && selectedModule ? (
          <div className="px-3.5 py-2 rounded-[4px] bg-surface-container/95 border border-qc text-on-surface text-label-xs flex items-center gap-2.5 shadow-sm">
            <Crosshair className="w-3.5 h-3.5 text-qc shrink-0" />
            <span>
              Chế độ chọn tấm kế cận (z21): Nhấp vào 1 trong 2 tấm viền nét đứt{' '}
              <strong className="font-mono text-primary">
                {selectedModule.neighborIds[0]}
              </strong>{' '}
              hoặc{' '}
              <strong className="font-mono text-primary">
                {selectedModule.neighborIds[1]}
              </strong>{' '}
              {pickedNeighborId ? `• Đang chọn ${pickedNeighborId}` : ''}
            </span>
          </div>
        ) : uc02RecoveryPhase !== 'idle' ? (
          <div className="px-3.5 py-2 rounded-[4px] bg-surface-container/95 border border-primary text-on-surface text-label-xs flex items-center gap-2 shadow-sm">
            <Sparkles className="w-3.5 h-3.5 text-primary shrink-0" />
            <span>
              {uc02RecoveryPhase === 'gap'
                ? 'UC02 • Bước 1/3: Phát hiện vùng khuyết lưới trên đường ghép ảnh (Seamline)'
                : uc02RecoveryPhase === 'recovering'
                  ? cleanMode
                    ? `UC02 • Bước 2/3: Đang khôi phục tự động +${plant.pcaRecovered} tấm pin vùng ảnh méo...`
                    : `UC02 • Bước 2/3: Khóa dấu PCA + YOLO11s-OBB + Mass-Spring điền bù +${plant.pcaRecovered} tấm...`
                  : `UC02 • Bước 3/3: Đã khôi phục 100% (+${plant.pcaRecovered} tấm) & chuẩn hóa ${plant.reversedRowsFixed} dãy đảo chiều`}
            </span>
          </div>
        ) : isHistorical ? (
          <div className="px-3.5 py-2 rounded-[4px] bg-surface-container/95 border border-coa2 text-coa2 text-label-xs flex items-center gap-2.5 shadow-sm">
            <History className="w-3.5 h-3.5 shrink-0" />
            <span>
              {cleanMode
                ? `Đang xem ảnh chụp lịch sử ngày ${activeCampaign.dateLabel} (${activeCampaign.altitudeM}m)`
                : `Chế độ Lịch sử (${activeCampaign.dateLabel} • ${activeCampaign.altitudeM}m) • Đã xóa trạng thái mới nhất (0% Ghost State)`}
              {isLowIrradiance ? ` • Bức xạ thấp ${activeCampaign.gPoa} W/m²` : ''}
            </span>
            <button
              type="button"
              onClick={onReturnToLatest}
              className="px-2 py-0.5 rounded-[2px] bg-coa2 text-surface-dim font-medium inline-flex items-center gap-1 hover:opacity-90 cursor-pointer shrink-0"
            >
              <RotateCcw className="w-3 h-3" />
              Về mới nhất
            </button>
          </div>
        ) : isLowIrradiance ? (
          <div className="px-3.5 py-2 rounded-[4px] bg-surface-container/95 border border-coa2 text-coa2 text-label-xs flex items-center gap-2 shadow-sm">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span>
              Cảnh báo IEC TS 62446-3: Bức xạ đợt bay chỉ đạt{' '}
              <strong className="font-mono">{activeCampaign.gPoa} W/m²</strong>{' '}
              (&lt; 600 W/m²). Chỉ số ΔT đã được quy đổi tham chiếu về 1000 W/m².
            </span>
          </div>
        ) : sseRunning ? (
          <div className="px-3.5 py-2 rounded-[4px] bg-surface-container/95 border border-primary/60 text-on-surface text-label-xs flex items-center gap-2 shadow-sm">
            <Activity className="w-3.5 h-3.5 text-primary animate-pulse shrink-0" />
            <span>
              {cleanMode
                ? `Đang cập nhật trực tiếp kết quả kiểm tra (${activeCampaign.processedPairs}/${activeCampaign.totalPairs} cặp ảnh)`
                : `Luồng SSE trực tiếp • Đã xử lý ${activeCampaign.processedPairs}/${activeCampaign.totalPairs} cặp ảnh (setFeatureState O(1))`}
            </span>
          </div>
        ) : null}
      </div>

      {/* Interactive Zoom/Pan Map Plane */}
      <div
        className="w-full h-full flex items-center justify-center transition-transform duration-150 ease-out"
        style={{
          transform: `translate(${pan.x}px, ${pan.y}px) scale(${scale})`,
        }}
      >
        <div className="relative w-[780px] h-[460px] rounded-[2px] overflow-hidden border border-outline-variant/50 bg-[#0d1424]">
          {/* Base Orthomosaic Layer */}
          {showOrthoLayer && !imgError && (
            <Image
              src={ORTHO_MAP_IMAGE}
              alt={`Ảnh trực giao nhà máy ${plant.name}`}
              fill
              sizes="780px"
              referrerPolicy="no-referrer"
              onError={() => setImgError(true)}
              className="object-cover opacity-55 pointer-events-none"
              priority
            />
          )}

          {/* Subtle Technical Grid Fallback */}
          <div
            className="absolute inset-0 pointer-events-none opacity-25"
            style={{
              backgroundImage:
                'linear-gradient(to right, #334155 1px, transparent 1px), linear-gradient(to bottom, #334155 1px, transparent 1px)',
              backgroundSize: '40px 40px',
            }}
          />

          {/* Skeleton overlay in loading state */}
          {systemUiState === 'loading' && (
            <div className="absolute inset-0 bg-surface-dim/75 flex items-center justify-center z-20">
              <div className="px-4 py-2.5 rounded-[4px] bg-surface-container border border-outline-variant text-label-xs text-on-surface-variant">
                {cleanMode
                  ? 'Đang tải bản đồ trực giao và dữ liệu tấm pin...'
                  : 'Đang nạp PMTiles (z15–21) & ST_AsMVT Vector Tiles...'}
              </div>
            </div>
          )}

          {/* Empty state overlay */}
          {systemUiState === 'empty' ? (
            <div className="absolute inset-0 bg-surface-dim/70 flex items-center justify-center z-20">
              <div className="px-4 py-3 rounded-[4px] bg-surface-container border border-outline-variant text-center max-w-xs space-y-1">
                <div className="text-control-sm text-on-surface font-medium">
                  Chưa có dữ liệu lỗi nhiệt
                </div>
                <div className="text-label-xs text-on-surface-muted">
                  Tạo đợt bay kiểm tra mới để hiển thị trạng thái phân hạng CoA trên bản đồ.
                </div>
              </div>
            </div>
          ) : (
            /* Vector Polygon Overlay (SVG representing MVT Layer) */
            <svg
              viewBox="0 0 780 460"
              className="absolute inset-0 w-full h-full"
            >
              {/* PCA Seamline Recovered Zone Bounding Box */}
              {showPcaOverlay && (
                <g>
                  <rect
                    x="430"
                    y="124"
                    width="244"
                    height="190"
                    fill={
                      uc02RecoveryPhase === 'gap'
                        ? 'rgba(245, 158, 11, 0.12)'
                        : uc02RecoveryPhase === 'recovering'
                          ? 'rgba(2, 132, 199, 0.14)'
                          : 'rgba(2, 132, 199, 0.05)'
                    }
                    stroke={
                      uc02RecoveryPhase === 'gap' ? '#f59e0b' : '#0284c7'
                    }
                    strokeWidth="1.2"
                    strokeDasharray="5 4"
                    rx="2"
                  />
                  <text
                    x="436"
                    y="118"
                    fill={uc02RecoveryPhase === 'gap' ? '#f59e0b' : '#38bdf8'}
                    fontSize="9"
                    fontFamily="var(--font-mono)"
                  >
                    {uc02RecoveryPhase === 'gap'
                      ? 'Vùng khuyết seamline (chưa điền bù)'
                      : cleanMode
                        ? `Vùng khôi phục ảnh (+${plant.pcaRecovered} tấm)`
                        : `Vùng méo PCA đã khôi phục (+${plant.pcaRecovered})`}
                  </text>
                </g>
              )}

              {/* Live Flight Strip Indicator when SSE is running */}
              {sseRunning && !isHistorical && (
                <g>
                  <rect
                    x="80"
                    y="124"
                    width="300"
                    height="190"
                    fill="rgba(2, 132, 199, 0.06)"
                    stroke="#0284c7"
                    strokeWidth="1"
                    strokeDasharray="3 3"
                    rx="2"
                  />
                  <text
                    x="86"
                    y="118"
                    fill="#38bdf8"
                    fontSize="9"
                    fontFamily="var(--font-mono)"
                  >
                    {cleanMode
                      ? 'Khu vực đang quét kiểm tra'
                      : 'Dải bay SSE đang nạp (Strip #04)'}
                  </text>
                </g>
              )}

              {/* Render Solar Module Polygons */}
              {modules.map((mod) => {
                // During UC02 'gap' phase, hide PCA-recovered panels to visually demonstrate the missing seamline hole
                if (uc02RecoveryPhase === 'gap' && mod.pcaDistorted) {
                  return null;
                }

                const eff = getEffectiveModuleState(mod);
                const visible = matchesFilter(mod);
                const isSelected = mod.moduleId === selectedModuleId;
                const isNeighborCandidate =
                  qcNeighborPickMode &&
                  selectedModule &&
                  selectedModule.neighborMvtIds.includes(mod.mvtId);
                const isPickedNeighbor =
                  isNeighborCandidate &&
                  pickedNeighborId === `#${mod.mvtId}`;

                let fill = 'rgba(34, 197, 94, 0.36)'; // CoA 1 Green
                let stroke = '#22c55e';

                if (uc02RecoveryPhase === 'recovering' && mod.pcaDistorted) {
                  fill = 'rgba(2, 132, 199, 0.45)';
                  stroke = '#38bdf8';
                } else if (eff.isPendingQc && !isHistorical) {
                  fill = 'rgba(168, 85, 247, 0.45)'; // Purple PENDING_QC
                  stroke = '#a855f7';
                } else if (eff.coa === 3) {
                  fill = 'rgba(239, 68, 68, 0.52)'; // CoA 3 Red
                  stroke = '#ef4444';
                } else if (eff.coa === 2) {
                  fill = 'rgba(245, 158, 11, 0.48)'; // CoA 2 Amber
                  stroke = '#f59e0b';
                }

                if (isPickedNeighbor) {
                  fill = 'rgba(2, 132, 199, 0.55)';
                  stroke = '#38bdf8';
                }

                const opacity = visible ? 1 : 0.14;

                return (
                  <g
                    key={mod.moduleId}
                    data-interactive="true"
                    onClick={(e) => {
                      e.stopPropagation();
                      if (isNeighborCandidate) {
                        onPickNeighbor(`#${mod.mvtId}`);
                      } else {
                        onSelectModule(mod.moduleId);
                      }
                    }}
                    className="cursor-pointer"
                    style={{ opacity }}
                  >
                    <rect
                      x={mod.svgRect.x}
                      y={mod.svgRect.y}
                      width={mod.svgRect.w}
                      height={mod.svgRect.h}
                      rx="1.5"
                      fill={fill}
                      stroke={
                        isSelected
                          ? '#f8fafc'
                          : isNeighborCandidate
                            ? '#38bdf8'
                            : stroke
                      }
                      strokeWidth={
                        isSelected ? 2 : isNeighborCandidate ? 1.8 : 1
                      }
                      strokeDasharray={
                        isNeighborCandidate && !isPickedNeighbor
                          ? '3 2'
                          : undefined
                      }
                    />
                    <text
                      x={mod.svgRect.x + mod.svgRect.w / 2}
                      y={mod.svgRect.y + mod.svgRect.h / 2 + 3}
                      textAnchor="middle"
                      fill="#f8fafc"
                      fontSize="7.5"
                      fontFamily="var(--font-mono)"
                      className="pointer-events-none"
                    >
                      #{mod.mvtId}
                    </text>

                    {/* Selected Module Callout Pin */}
                    {isSelected && (
                      <g className="pointer-events-none">
                        <rect
                          x={mod.svgRect.x - 16}
                          y={mod.svgRect.y - 22}
                          width="94"
                          height="16"
                          rx="2"
                          fill="#0b1120"
                          stroke="#0284c7"
                          strokeWidth="1"
                        />
                        <text
                          x={mod.svgRect.x + 31}
                          y={mod.svgRect.y - 11}
                          textAnchor="middle"
                          fill="#f8fafc"
                          fontSize="7.5"
                          fontFamily="var(--font-mono)"
                        >
                          #{mod.mvtId} • CoA {eff.coa} (+{eff.deltaT.toFixed(1)}°C)
                        </text>
                      </g>
                    )}
                  </g>
                );
              })}
            </svg>
          )}
        </div>
      </div>

      {/* Floating HUD Cluster 1 (Top-Right): Zoom, Compass, Fit, Layers */}
      <div className="absolute top-3 right-3 z-20 flex flex-col gap-1.5">
        <div className="bg-surface-container/95 border border-outline-variant rounded-[4px] flex flex-col divide-y divide-outline-variant">
          <button
            type="button"
            title="Phóng to"
            onClick={() => onZoomChange(Math.min(22, Number((zoomLevel + 0.5).toFixed(1))))}
            className="w-8 h-8 flex items-center justify-center text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
          <div className="h-6 flex items-center justify-center text-[10px] font-mono text-on-surface-muted tabular-mono">
            z{zoomLevel.toFixed(1)}
          </div>
          <button
            type="button"
            title="Thu nhỏ"
            onClick={() => onZoomChange(Math.max(16, Number((zoomLevel - 0.5).toFixed(1))))}
            className="w-8 h-8 flex items-center justify-center text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high cursor-pointer"
          >
            <Minus className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            title="Căn giữa toàn cảnh nhà máy"
            onClick={handleResetView}
            className="w-8 h-8 flex items-center justify-center text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high cursor-pointer"
          >
            <Maximize2 className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            title="Khóa hướng Bắc"
            onClick={handleResetView}
            className="w-8 h-8 flex items-center justify-center text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high cursor-pointer"
          >
            <Compass className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="relative">
          <button
            type="button"
            title="Tùy chỉnh lớp bản đồ"
            onClick={() => setShowLayerMenu((v) => !v)}
            className={`w-8 h-8 rounded-[4px] border flex items-center justify-center cursor-pointer transition-colors ${
              showLayerMenu
                ? 'bg-primary text-white border-primary'
                : 'bg-surface-container/95 border-outline-variant text-on-surface-variant hover:text-on-surface'
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
          </button>

          {showLayerMenu && (
            <div className="absolute right-10 top-0 w-52 p-2.5 rounded-[4px] bg-surface-container border border-outline-variant space-y-2 z-30">
              <div className="text-label-xs text-on-surface-muted uppercase tracking-wider">
                Lớp hiển thị bản đồ
              </div>
              <label className="flex items-center justify-between text-label-xs text-on-surface cursor-pointer">
                <span>Ảnh nền trực giao Ortho</span>
                <input
                  type="checkbox"
                  checked={showOrthoLayer}
                  onChange={(e) => setShowOrthoLayer(e.target.checked)}
                  className="accent-primary"
                />
              </label>
              <label className="flex items-center justify-between text-label-xs text-on-surface cursor-pointer">
                <span>
                  {cleanMode ? 'Khung vùng khôi phục' : 'Khung vùng méo PCA'}
                </span>
                <input
                  type="checkbox"
                  checked={showPcaOverlay}
                  onChange={(e) => setShowPcaOverlay(e.target.checked)}
                  className="accent-primary"
                />
              </label>
            </div>
          )}
        </div>
      </div>

      {/* Floating HUD Cluster 2 (Bottom-Left): Legend + Scale Bar & UTM Coordinates */}
      <div className="absolute bottom-3 left-3 z-20 flex flex-col gap-1.5 pointer-events-none">
        <div className="px-2.5 py-1.5 rounded-[4px] bg-surface-container/90 border border-outline-variant flex items-center gap-3 text-[11px] text-on-surface-variant">
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-[1px] bg-coa1" />
            CoA 1
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-[1px] bg-coa2" />
            CoA 2
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-[1px] bg-coa3" />
            CoA 3
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-[1px] bg-qc" />
            Chờ QC
          </span>
        </div>

        <div className="px-2.5 py-1 rounded-[4px] bg-surface-container/90 border border-outline-variant flex items-center gap-3 text-mono-xs text-on-surface-muted font-mono tabular-mono">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-10 h-1 border-b border-l border-r border-on-surface-muted inline-block" />
            {scaleMeters}m
          </span>
          <span className="h-3 w-px bg-outline-variant" />
          <span>
            UTM 49N: {cursorUtm.x.toFixed(1)}E, {cursorUtm.y.toFixed(1)}N
          </span>
        </div>
      </div>

      {/* Floating HUD Cluster 3 (Bottom-Right): Compact Technical SLA Telemetry (Hidden in Clean Presentation Mode per DESIGN.md §6.2) */}
      {!cleanMode && (
        <div className="absolute bottom-3 right-3 z-20 px-2.5 py-1 rounded-[4px] bg-surface-container/90 border border-outline-variant text-mono-xs text-on-surface-muted font-mono tabular-mono flex items-center gap-2 pointer-events-none">
          <span className="text-coa1">60 FPS</span>
          <span>•</span>
          <span>MVT {mvtLatencyMs.toFixed(1)}ms</span>
          <span>•</span>
          <span>WASM {wasmFilterMs.toFixed(1)}ms</span>
        </div>
      )}
    </main>
  );
}
