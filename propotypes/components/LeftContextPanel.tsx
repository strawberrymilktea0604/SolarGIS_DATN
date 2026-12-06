'use client';

import React, { useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Play,
  Pause,
  RotateCcw,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  WifiOff,
  Layers,
  ShieldAlert,
  BookOpen,
  Database,
} from 'lucide-react';
import {
  PlantInfo,
  CampaignInfo,
  PvModule,
  TabId,
  StatusFilter,
  QcReason,
  SystemUiState,
  formatVnNumber,
} from '@/lib/solargis-data';

export interface SlaMetrics {
  mvtLatencyMs: number;
  wasmFilterMs: number;
  featureStateBatchMs: number;
  ghostLeaks: number;
  e2eProgress: number;
  e2eRunning: boolean;
  lastActionNote: string;
}

export type Uc02RecoveryPhase = 'idle' | 'gap' | 'recovering' | 'restored';

interface LeftContextPanelProps {
  activeTab: TabId;
  plant: PlantInfo;
  campaigns: CampaignInfo[];
  activeCampaign: CampaignInfo;
  onSelectCampaign: (id: string) => void;
  modules: PvModule[];
  selectedModuleId: string | null;
  onSelectModule: (moduleId: string, zoomTo21?: boolean) => void;
  statusFilter: StatusFilter;
  onChangeStatusFilter: (f: StatusFilter) => void;
  selectedBlockId: string | null;
  onSelectBlock: (blockId: string | null) => void;
  sseRunning: boolean;
  onToggleSse: () => void;
  onReplaySse: () => void;
  recentSseEvents: {
    moduleId: string;
    mvtId: number;
    label: string;
    fault: string;
    coa: 2 | 3;
    time: string;
  }[];
  onTestOldFlightTrigger: () => void;
  oldFlightTriggerResult: string | null;
  uc02RecoveryPhase: Uc02RecoveryPhase;
  onRunUc02Recovery: () => void;
  onResetQcSamples: () => void;
  slaMetrics: SlaMetrics;
  onRunStress120: () => void;
  onRunClearGhost: () => void;
  onRunMockE2e: () => void;
  systemUiState: SystemUiState;
  onChangeSystemUiState: (state: SystemUiState) => void;
  cleanMode: boolean;
  onToggleCleanMode: () => void;
  onOpenUcGuide: () => void;
}

export function LeftContextPanel({
  activeTab,
  plant,
  campaigns,
  activeCampaign,
  onSelectCampaign,
  modules,
  selectedModuleId,
  onSelectModule,
  statusFilter,
  onChangeStatusFilter,
  selectedBlockId,
  onSelectBlock,
  sseRunning,
  onToggleSse,
  onReplaySse,
  recentSseEvents,
  onTestOldFlightTrigger,
  oldFlightTriggerResult,
  uc02RecoveryPhase,
  onRunUc02Recovery,
  onResetQcSamples,
  slaMetrics,
  onRunStress120,
  onRunClearGhost,
  onRunMockE2e,
  systemUiState,
  onChangeSystemUiState,
  cleanMode,
  onToggleCleanMode,
  onOpenUcGuide,
}: LeftContextPanelProps) {
  const [expandedBlocks, setExpandedBlocks] = useState<Record<string, boolean>>({
    B1: true,
    B2: true,
  });
  const [qcFilter, setQcFilter] = useState<'all' | QcReason>('all');

  const toggleBlockExpand = (id: string) => {
    setExpandedBlocks((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  // Handle Loading Skeleton State (DESIGN.md §4.4: no huge spinners, subtle flat gray blocks)
  if (systemUiState === 'loading') {
    return (
      <aside className="w-[310px] shrink-0 bg-surface-container-low border-r border-outline-variant flex flex-col overflow-y-auto z-20">
        <div className="px-4 py-3 border-b border-outline-variant space-y-2">
          <div className="h-3 w-28 bg-surface-container-high rounded-[2px] animate-pulse" />
          <div className="h-6 w-40 bg-surface-container-high rounded-[2px] animate-pulse" />
        </div>
        <div className="grid grid-cols-3 border-b border-outline-variant">
          {[0, 1, 2].map((i) => (
            <div
              key={i}
              className="px-3 py-3 border-r last:border-r-0 border-outline-variant space-y-2"
            >
              <div className="h-2.5 w-14 bg-surface-container-high rounded-[2px] animate-pulse" />
              <div className="h-6 w-12 bg-surface-container-high rounded-[2px] animate-pulse" />
            </div>
          ))}
        </div>
        <div className="px-4 py-4 border-b border-outline-variant space-y-2.5">
          <div className="h-3 w-36 bg-surface-container-high rounded-[2px] animate-pulse" />
          <div className="flex flex-wrap gap-1.5">
            {[64, 52, 58, 72, 68].map((w, idx) => (
              <div
                key={idx}
                style={{ width: w }}
                className="h-6 bg-surface-container-high rounded-[4px] animate-pulse"
              />
            ))}
          </div>
        </div>
        <div className="px-4 py-4 space-y-3">
          {[0, 1, 2, 3].map((i) => (
            <div
              key={i}
              className="h-9 w-full bg-surface-container-high rounded-[4px] animate-pulse"
            />
          ))}
        </div>
        <div className="mt-auto px-4 py-3 border-t border-outline-variant">
          <button
            type="button"
            onClick={() => onChangeSystemUiState('loaded')}
            className="w-full h-8 rounded-[4px] bg-surface-container border border-outline-variant text-control-sm text-on-surface hover:bg-surface-container-high cursor-pointer"
          >
            Hoàn tất tải dữ liệu mẫu
          </button>
        </div>
      </aside>
    );
  }

  // Handle Degraded Error State
  if (systemUiState === 'error') {
    return (
      <aside className="w-[310px] shrink-0 bg-surface-container-low border-r border-outline-variant flex flex-col justify-between z-20">
        <div className="px-4 py-5 border-b border-outline-variant space-y-3">
          <div className="flex items-center gap-2 text-coa3">
            <WifiOff className="w-4 h-4 shrink-0" />
            <span className="text-section-sm">Mất kết nối máy chủ</span>
          </div>
          <p className="text-body-sm text-on-surface-variant leading-relaxed">
            {cleanMode
              ? 'Không thể tải dữ liệu trạng thái tấm pin do máy chủ tạm thời không phản hồi. Hệ thống giữ lại lớp nền gần nhất.'
              : 'Hết thời gian chờ kết nối tới API Rust Axum (/api/campaigns) và dịch vụ Vector Tiles. Trạng thái hệ thống: Degraded.'}
          </p>
          <button
            type="button"
            onClick={() => onChangeSystemUiState('loaded')}
            className="w-full h-8 rounded-[4px] bg-primary hover:bg-primary-hover text-white text-control-sm font-medium cursor-pointer transition-colors"
          >
            Kết nối lại ngay
          </button>
        </div>
        <div className="px-4 py-3 text-mono-xs text-on-surface-muted border-t border-outline-variant">
          Mã chẩn đoán: ERR_TILE_UPSTREAM_TIMEOUT (504)
        </div>
      </aside>
    );
  }

  // Handle Empty Plant State
  if (systemUiState === 'empty') {
    return (
      <aside className="w-[310px] shrink-0 bg-surface-container-low border-r border-outline-variant flex flex-col justify-between z-20">
        <div className="px-4 py-5 border-b border-outline-variant space-y-3">
          <div className="flex items-center gap-2 text-on-surface-variant">
            <Database className="w-4 h-4 shrink-0" />
            <span className="text-section-sm">Chưa có đợt bay kiểm tra</span>
          </div>
          <p className="text-body-sm text-on-surface-variant leading-relaxed">
            Nhà máy {plant.name} hiện chỉ có bản đồ nền trống và chưa có dữ liệu ảnh nhiệt nào được tải lên. Hãy tạo đợt bay đầu tiên để kích hoạt phân tích.
          </p>
          <button
            type="button"
            onClick={() => onChangeSystemUiState('loaded')}
            className="w-full h-8 rounded-[4px] bg-surface-container border border-outline-variant text-on-surface text-control-sm hover:bg-surface-container-high cursor-pointer transition-colors"
          >
            Khôi phục dữ liệu đợt bay mẫu
          </button>
        </div>
      </aside>
    );
  }

  // Compute live fault counts reflecting QC changes on the active campaign
  const liveCoa3Delta = modules.filter((m) => m.coa === 3).length - 4;
  const liveCoa2Delta = modules.filter((m) => m.coa === 2).length - 3;
  const displayCoa3 = Math.max(
    0,
    activeCampaign.isLatest
      ? activeCampaign.coa3Count + liveCoa3Delta
      : activeCampaign.coa3Count
  );
  const displayCoa2 = Math.max(
    0,
    activeCampaign.isLatest
      ? activeCampaign.coa2Count + liveCoa2Delta
      : activeCampaign.coa2Count
  );
  const displayCoa1 = Math.max(0, plant.totalModules - displayCoa3 - displayCoa2);

  const pendingQcModules = modules.filter((m) => m.qcStatus === 'PENDING_QC');
  const filteredQcModules =
    qcFilter === 'all'
      ? pendingQcModules
      : pendingQcModules.filter((m) => m.qcReason === qcFilter);

  const progressPct = Math.round(
    (activeCampaign.processedPairs / Math.max(1, activeCampaign.totalPairs)) * 100
  );

  // ==================== TAB 1: OVERVIEW & FILTER (UC01) ====================
  if (activeTab === 'overview') {
    const filterChips: { id: StatusFilter; label: string; dotColor?: string }[] = [
      { id: 'all', label: 'Tất cả' },
      { id: 'coa3', label: 'Nguy hiểm (CoA 3)', dotColor: 'bg-coa3' },
      { id: 'coa2', label: 'Cảnh báo (CoA 2)', dotColor: 'bg-coa2' },
      { id: 'pending_qc', label: 'Chờ duyệt QC', dotColor: 'bg-qc' },
      { id: 'SingleHotSpot', label: 'Điểm nóng đơn' },
      { id: 'MultiHotSpot', label: 'Đa điểm nóng' },
      { id: 'Bypass', label: 'Lỗi Diode Bypass' },
      { id: 'ModuleOpenCircuit', label: 'Hở mạch tấm pin' },
      {
        id: 'pca',
        label: cleanMode ? 'Vùng khôi phục ảnh' : 'Vùng méo PCA',
        dotColor: 'bg-primary',
      },
    ];

    return (
      <aside className="w-[310px] shrink-0 bg-surface-container-low border-r border-outline-variant flex flex-col overflow-y-auto z-20">
        {/* Section 1: KPI Summary (flat hairline grid, no card-in-card) */}
        <div className="px-4 py-3 border-b border-outline-variant flex items-center justify-between">
          <div>
            <div className="text-label-xs text-on-surface-muted uppercase tracking-wider">
              {plant.code} • {plant.capacityMwp} MWp
            </div>
            <div className="text-id-md text-on-surface mt-0.5 tabular-mono">
              {formatVnNumber(plant.totalModules)} tấm pin
            </div>
          </div>
          <button
            type="button"
            onClick={onOpenUcGuide}
            className="h-7 px-2 rounded-[4px] bg-surface-container border border-outline-variant text-label-xs text-primary hover:bg-surface-container-high inline-flex items-center gap-1 cursor-pointer transition-colors"
            title="Mở bảng diễn giải & mô phỏng tất cả kịch bản UC01–UC07"
          >
            <BookOpen className="w-3 h-3" />
            <span>Kịch bản UC</span>
          </button>
        </div>

        <div className="grid grid-cols-3 border-b border-outline-variant">
          <button
            type="button"
            onClick={() => onChangeStatusFilter('coa3')}
            className="px-3 py-2.5 border-r border-outline-variant text-left hover:bg-surface-container/60 cursor-pointer transition-colors"
          >
            <div className="text-label-xs text-on-surface-muted flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-coa3" />
              CoA 3
            </div>
            <div className="text-kpi-lg text-coa3 tabular-mono mt-0.5">
              {displayCoa3}
            </div>
          </button>
          <button
            type="button"
            onClick={() => onChangeStatusFilter('coa2')}
            className="px-3 py-2.5 border-r border-outline-variant text-left hover:bg-surface-container/60 cursor-pointer transition-colors"
          >
            <div className="text-label-xs text-on-surface-muted flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-coa2" />
              CoA 2
            </div>
            <div className="text-kpi-lg text-coa2 tabular-mono mt-0.5">
              {displayCoa2}
            </div>
          </button>
          <button
            type="button"
            onClick={() => onChangeStatusFilter('all')}
            className="px-3 py-2.5 text-left hover:bg-surface-container/60 cursor-pointer transition-colors"
          >
            <div className="text-label-xs text-on-surface-muted flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-coa1" />
              CoA 1
            </div>
            <div className="text-kpi-lg text-coa1 tabular-mono mt-0.5">
              {formatVnNumber(displayCoa1)}
            </div>
          </button>
        </div>

        {/* Low Irradiance Note if applicable */}
        {activeCampaign.gPoa < 600 && (
          <div className="px-4 py-2.5 bg-coa2/10 border-b border-coa2/40 flex items-start gap-2">
            <AlertTriangle className="w-3.5 h-3.5 text-coa2 shrink-0 mt-0.5" />
            <div className="text-label-xs text-coa2 leading-snug">
              Đợt bay có bức xạ <strong>{activeCampaign.gPoa} W/m²</strong> (&lt; 600 W/m² chuẩn IEC). Các giá trị ΔT cần tham chiếu cột quy đổi @1000 W/m².
            </div>
          </div>
        )}

        {/* Section 2: Status Filter Chips */}
        <div className="px-4 py-3 border-b border-outline-variant">
          <div className="flex items-center justify-between mb-2">
            <span className="text-section-sm text-on-surface-variant uppercase tracking-wider text-[11px]">
              {cleanMode ? 'Lọc nhanh trạng thái' : 'Bộ lọc nhanh WASM'}
            </span>
            {!cleanMode && (
              <span className="text-mono-xs text-on-surface-muted tabular-mono">
                {slaMetrics.wasmFilterMs.toFixed(1)} ms
              </span>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {filterChips.map((chip) => {
              const active = statusFilter === chip.id;
              return (
                <button
                  key={chip.id}
                  type="button"
                  onClick={() => onChangeStatusFilter(chip.id)}
                  className={`h-6 px-2 rounded-[4px] text-label-xs inline-flex items-center gap-1.5 border cursor-pointer transition-colors ${
                    active
                      ? 'bg-primary/15 border-primary text-on-surface font-medium'
                      : 'bg-surface-container border-outline-variant text-on-surface-variant hover:text-on-surface hover:border-outline'
                  }`}
                >
                  {chip.dotColor && (
                    <span className={`w-1.5 h-1.5 rounded-full ${chip.dotColor}`} />
                  )}
                  <span>{chip.label}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Section 3: Plant Topology Tree */}
        <div className="px-4 py-3 border-b border-outline-variant flex-1">
          <div className="flex items-center justify-between mb-2">
            <span className="text-section-sm text-on-surface-variant uppercase tracking-wider text-[11px]">
              Cây phân cấp nhà máy
            </span>
            {selectedBlockId && (
              <button
                type="button"
                onClick={() => onSelectBlock(null)}
                className="text-label-xs text-primary hover:underline cursor-pointer"
              >
                Hiện tất cả
              </button>
            )}
          </div>

          <div className="space-y-1">
            {plant.blocks.map((block) => {
              const isExpanded = !!expandedBlocks[block.id];
              const isSelected = selectedBlockId === block.id;
              return (
                <div key={block.id}>
                  <div
                    className={`flex items-center justify-between px-2 py-1.5 rounded-[4px] cursor-pointer transition-colors ${
                      isSelected
                        ? 'bg-primary/15 text-on-surface'
                        : 'hover:bg-surface-container text-on-surface'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => toggleBlockExpand(block.id)}
                      className="flex items-center gap-1.5 text-control-sm font-medium cursor-pointer flex-1 text-left"
                    >
                      {isExpanded ? (
                        <ChevronDown className="w-3.5 h-3.5 text-on-surface-muted" />
                      ) : (
                        <ChevronRight className="w-3.5 h-3.5 text-on-surface-muted" />
                      )}
                      <span>{block.label}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        onSelectBlock(isSelected ? null : block.id)
                      }
                      className="text-mono-xs text-on-surface-muted hover:text-primary tabular-mono cursor-pointer"
                    >
                      {formatVnNumber(block.moduleCount)}
                    </button>
                  </div>

                  {isExpanded && (
                    <div className="ml-4 pl-2 border-l border-outline-variant space-y-0.5 mt-0.5">
                      {block.strings.map((st) => (
                        <button
                          key={st.id}
                          type="button"
                          onClick={() => {
                            onSelectBlock(block.id);
                            const matchMod = modules.find(
                              (m) => m.stringId === st.id && m.coa > 1
                            );
                            if (matchMod) onSelectModule(matchMod.moduleId);
                          }}
                          className="w-full flex items-center justify-between px-2 py-1 rounded-[4px] text-label-xs text-on-surface-variant hover:bg-surface-container hover:text-on-surface cursor-pointer transition-colors"
                        >
                          <span>{st.label}</span>
                          <span className="flex items-center gap-2 tabular-mono">
                            <span className="text-on-surface-muted">
                              {formatVnNumber(st.moduleCount)}
                            </span>
                            {st.faultCount > 0 && (
                              <span className="text-coa3 font-mono font-medium">
                                {st.faultCount} lỗi
                              </span>
                            )}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* Footer Summary */}
        <div className="px-4 py-2.5 text-label-xs text-on-surface-muted flex items-center justify-between tabular-mono">
          <span>
            {cleanMode ? 'Cảm biến mặc định' : 'Profile chuẩn'}
          </span>
          <span className="text-on-surface-variant font-mono">
            {plant.defaultSensor} • {activeCampaign.altitudeM}m
          </span>
        </div>
      </aside>
    );
  }

  // ==================== TAB 2: PIPELINE, SSE & ORTHO RECOVERY (UC02-UC04) ====================
  if (activeTab === 'pipeline') {
    return (
      <aside className="w-[310px] shrink-0 bg-surface-container-low border-r border-outline-variant flex flex-col overflow-y-auto z-20">
        {/* Section 1: SSE Live Progress (UC04) */}
        <div className="px-4 py-3 border-b border-outline-variant space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-section-sm text-on-surface uppercase tracking-wider text-[11px]">
              {cleanMode
                ? 'Tiến độ kiểm tra trực tiếp'
                : 'Tiến độ AI & Luồng SSE (UC04)'}
            </span>
            <span className="text-mono-xs text-primary tabular-mono font-medium">
              {activeCampaign.processedPairs}/{activeCampaign.totalPairs} cặp ({progressPct}%)
            </span>
          </div>

          {/* Flat Progress Bar */}
          <div className="w-full h-1.5 bg-surface-dim rounded-[2px] overflow-hidden">
            <div
              className="h-full bg-primary transition-all duration-300"
              style={{ width: `${progressPct}%` }}
            />
          </div>

          <div className="flex items-center justify-between text-label-xs text-on-surface-variant tabular-mono">
            <span>Khử trùng lặp đa góc nhìn</span>
            <span className="text-on-surface font-mono">
              {activeCampaign.rawDetectionsCount} thô → {activeCampaign.faultCount} duy nhất
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onToggleSse}
              className="flex-1 h-8 rounded-[4px] bg-surface-container border border-outline-variant text-control-sm text-on-surface hover:bg-surface-container-high inline-flex items-center justify-center gap-1.5 cursor-pointer transition-colors"
            >
              {sseRunning ? (
                <>
                  <Pause className="w-3.5 h-3.5 text-coa2" />
                  <span>Tạm dừng</span>
                </>
              ) : (
                <>
                  <Play className="w-3.5 h-3.5 text-primary" />
                  <span>
                    {activeCampaign.processedPairs >= activeCampaign.totalPairs
                      ? 'Chạy lại luồng'
                      : 'Tiếp tục SSE'}
                  </span>
                </>
              )}
            </button>
            <button
              type="button"
              onClick={onReplaySse}
              title="Phát lại tiến trình xử lý từ 18/24"
              className="h-8 px-2.5 rounded-[4px] bg-surface-container border border-outline-variant text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high cursor-pointer transition-colors"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>
          </div>

          {/* Recent Live Events */}
          <div className="space-y-1 pt-1">
            <div className="text-label-xs text-on-surface-muted">
              Cập nhật lỗi gần nhất (nhấn để định vị):
            </div>
            {recentSseEvents.map((ev, i) => (
              <button
                key={`${ev.mvtId}-${i}`}
                type="button"
                onClick={() => onSelectModule(ev.moduleId)}
                className="w-full px-2 py-1.5 rounded-[4px] bg-surface-container/60 hover:bg-surface-container border border-outline-variant/60 flex items-center justify-between text-left cursor-pointer transition-colors"
              >
                <div className="min-w-0">
                  <div className="text-mono-xs text-on-surface font-mono truncate">
                    #{ev.mvtId} • {ev.fault}
                  </div>
                  <div className="text-[11px] text-on-surface-muted truncate">
                    {ev.label}
                  </div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0 ml-2">
                  <span
                    className={`w-2 h-2 rounded-full ${
                      ev.coa === 3 ? 'bg-coa3' : 'bg-coa2'
                    }`}
                  />
                  <span className="text-[10px] font-mono text-on-surface-muted tabular-mono">
                    {ev.time}
                  </span>
                </div>
              </button>
            ))}
          </div>

          {/* Historical Re-upload Trigger Safety Test (DATA_CONTRACT §5.2) */}
          <div className="pt-1 border-t border-outline-variant/60 space-y-1.5">
            <button
              type="button"
              onClick={onTestOldFlightTrigger}
              className="w-full h-8 px-2.5 rounded-[4px] bg-surface-container border border-outline-variant text-label-xs text-on-surface hover:bg-surface-container-high flex items-center justify-center gap-1.5 cursor-pointer transition-colors"
            >
              <ShieldAlert className="w-3.5 h-3.5 text-coa2" />
              <span>
                {cleanMode
                  ? 'Kiểm tra chống ghi đè khi nạp đợt cũ'
                  : 'Thử nạp chèn đợt bay cũ (Test Trigger)'}
              </span>
            </button>
            {oldFlightTriggerResult && (
              <div className="p-2 rounded-[4px] bg-coa1/10 border border-coa1/40 text-[11px] text-coa1 leading-snug">
                {oldFlightTriggerResult}
              </div>
            )}
          </div>
        </div>

        {/* Section 2: Flight Campaigns List (UC03 & UC06) */}
        <div className="px-4 py-3 border-b border-outline-variant space-y-2">
          <span className="text-section-sm text-on-surface-variant uppercase tracking-wider text-[11px] block">
            Danh sách chiến dịch bay ({campaigns.length})
          </span>
          <div className="space-y-1.5">
            {campaigns.map((c) => {
              const isCurrent = c.id === activeCampaign.id;
              return (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => onSelectCampaign(c.id)}
                  className={`w-full p-2.5 rounded-[4px] border text-left cursor-pointer transition-colors ${
                    isCurrent
                      ? 'bg-primary/10 border-primary'
                      : 'bg-surface-container/50 border-outline-variant hover:bg-surface-container'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-control-sm text-on-surface font-medium tabular-mono">
                      {c.dateLabel} ({c.altitudeM}m)
                    </span>
                    <span
                      className={`text-[10px] font-mono px-1.5 py-0.5 rounded-[2px] ${
                        c.isLatest
                          ? 'bg-coa1/15 text-coa1'
                          : 'bg-coa2/15 text-coa2'
                      }`}
                    >
                      {c.isLatest ? 'Mới nhất' : 'Lịch sử'}
                    </span>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-label-xs text-on-surface-muted tabular-mono">
                    <span>
                      {c.sensor} • {c.gPoa} W/m²
                    </span>
                    <span className="text-on-surface-variant">
                      {c.faultCount} lỗi
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* Section 3: Ortho Grid Recovery (UC02) */}
        <div className="px-4 py-3 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-section-sm text-on-surface-variant uppercase tracking-wider text-[11px]">
              {cleanMode
                ? 'Khôi phục lưới vùng ảnh méo'
                : 'Khôi phục lưới Ortho (UC02)'}
            </span>
            <Layers className="w-3.5 h-3.5 text-primary" />
          </div>

          <div className="space-y-1.5 text-label-xs">
            <div className="flex items-center justify-between">
              <span className="text-on-surface-muted">Lưới gốc QGIS</span>
              <span className="font-mono text-on-surface tabular-mono">
                {formatVnNumber(plant.baseQgisModules)} tấm
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-on-surface-muted">
                {cleanMode ? '+ Tấm khôi phục vùng méo' : '+ Tấm vùng méo PCA'}
              </span>
              <span className="font-mono text-primary tabular-mono">
                +{plant.pcaRecovered} tấm
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-on-surface-muted">Dãy đảo chiều đã khóa</span>
              <span className="font-mono text-coa1 tabular-mono">
                {plant.reversedRowsFixed} dãy
              </span>
            </div>
            <div className="flex items-center justify-between pt-1 border-t border-outline-variant">
              <span className="text-on-surface font-medium">Tổng chuẩn V3</span>
              <span className="font-mono text-on-surface font-semibold tabular-mono">
                {formatVnNumber(plant.totalModules)} tấm
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={onRunUc02Recovery}
            className="w-full h-8 rounded-[4px] bg-surface-container border border-outline-variant text-control-sm text-on-surface hover:bg-surface-container-high inline-flex items-center justify-center gap-1.5 cursor-pointer transition-colors"
          >
            <RefreshCw
              className={`w-3.5 h-3.5 text-primary ${
                uc02RecoveryPhase === 'recovering' ? 'animate-spin' : ''
              }`}
            />
            <span>
              {uc02RecoveryPhase === 'gap'
                ? 'Đang phát hiện lỗ khuyết...'
                : uc02RecoveryPhase === 'recovering'
                  ? 'Đang điền bù lưới tấm pin...'
                  : 'Mô phỏng Khôi phục Vùng méo'}
            </span>
          </button>
        </div>
      </aside>
    );
  }

  // ==================== TAB 3: QC QUEUE (UC05) ====================
  if (activeTab === 'qc') {
    const qcReasons: ('all' | QcReason)[] = [
      'all',
      'Margin < 0.15',
      'IoU thấp',
      'RTK Clamp',
    ];

    return (
      <aside className="w-[310px] shrink-0 bg-surface-container-low border-r border-outline-variant flex flex-col overflow-y-auto z-20">
        <div className="px-4 py-3 border-b border-outline-variant">
          <div className="flex items-center justify-between">
            <span className="text-section-sm text-on-surface">
              Hàng đợi Hậu kiểm QC
            </span>
            <span className="px-1.5 py-0.5 rounded-[2px] bg-qc/20 text-qc text-mono-xs font-mono font-semibold tabular-mono">
              {pendingQcModules.length} chờ duyệt
            </span>
          </div>
          <p className="text-label-xs text-on-surface-muted mt-1 leading-snug">
            {cleanMode
              ? 'Chọn ca nghi ngờ để phóng to cận cảnh, đối chiếu ảnh nhiệt và xác nhận hoặc chuyển sang tấm kế cận.'
              : 'Mở bất kỳ ca PENDING_QC để kích hoạt chế độ z21 Neighbor Pick và gọi PATCH Trigger cập nhật OLD/NEW.'}
          </p>

          {/* Filter Chips */}
          <div className="flex flex-wrap gap-1.5 mt-2.5">
            {qcReasons.map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => setQcFilter(r)}
                className={`h-6 px-2 rounded-[4px] text-label-xs border cursor-pointer transition-colors ${
                  qcFilter === r
                    ? 'bg-qc/15 border-qc text-on-surface font-medium'
                    : 'bg-surface-container border-outline-variant text-on-surface-variant hover:text-on-surface'
                }`}
              >
                {r === 'all' ? 'Tất cả' : r}
              </button>
            ))}
          </div>
        </div>

        {/* Queue List */}
        {filteredQcModules.length === 0 ? (
          <div className="px-4 py-8 text-center space-y-3">
            <CheckCircle2 className="w-7 h-7 text-coa1 mx-auto" />
            <div className="text-control-sm text-on-surface font-medium">
              Tất cả ca hậu kiểm đã được xử lý
            </div>
            <p className="text-label-xs text-on-surface-muted">
              Không còn tấm pin nào ở trạng thái PENDING_QC trong bộ lọc hiện tại.
            </p>
            <button
              type="button"
              onClick={onResetQcSamples}
              className="h-8 px-3 rounded-[4px] bg-surface-container border border-outline-variant text-control-sm text-on-surface hover:bg-surface-container-high cursor-pointer transition-colors"
            >
              Khôi phục 3 ca mẫu QC
            </button>
          </div>
        ) : (
          <div className="divide-y divide-outline-variant">
            {filteredQcModules.map((mod) => {
              const isSelected = selectedModuleId === mod.moduleId;
              return (
                <button
                  key={mod.moduleId}
                  type="button"
                  onClick={() => onSelectModule(mod.moduleId, true)}
                  className={`w-full px-4 py-3 text-left transition-colors cursor-pointer ${
                    isSelected
                      ? 'bg-qc/10 border-l-2 border-l-qc'
                      : 'hover:bg-surface-container/60'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-mono-sm text-on-surface font-mono font-semibold tabular-mono">
                      #{mod.mvtId}
                    </span>
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded-[2px] bg-qc/15 text-qc border border-qc/40">
                      {mod.qcReason || 'PENDING_QC'}
                    </span>
                  </div>
                  <div className="text-label-xs text-on-surface-variant mt-1">
                    {mod.topologyLabel}
                  </div>
                  <div className="mt-1.5 flex items-center justify-between text-mono-xs tabular-mono">
                    <span
                      className={
                        mod.coa === 3
                          ? 'text-coa3 font-medium'
                          : 'text-coa2 font-medium'
                      }
                    >
                      CoA {mod.coa} • {mod.faultType}
                    </span>
                    <span className="text-on-surface-muted">
                      +{mod.deltaT.toFixed(1)}°C
                    </span>
                  </div>
                  {mod.qcDetail && (
                    <div className="mt-1 text-[11px] text-on-surface-muted font-mono">
                      {mod.qcDetail}
                    </div>
                  )}
                </button>
              );
            })}
          </div>
        )}
      </aside>
    );
  }

  // ==================== TAB 4: SLA SANDBOX & 4 UI STATES ====================
  return (
    <aside className="w-[310px] shrink-0 bg-surface-container-low border-r border-outline-variant flex flex-col overflow-y-auto z-20">
      <div className="px-4 py-3 border-b border-outline-variant">
        <div className="text-section-sm text-on-surface">
          {cleanMode
            ? 'Mô phỏng & Kiểm tra Giao diện'
            : 'Kiểm chứng Kỹ thuật & SLA'}
        </div>
        <p className="text-label-xs text-on-surface-muted mt-0.5">
          {cleanMode
            ? 'Chuyển đổi nhanh các trạng thái hệ thống để kiểm tra khả năng vận hành.'
            : 'Đo kiểm O(1) setFeatureState, kiểm chứng 0% Ghost State và 4 trạng thái UI.'}
        </p>
      </div>

      {/* Section 1: 3 Uniform Sandbox Actions (DESIGN.md §4.1: .btn-secondary only) */}
      <div className="px-4 py-3 border-b border-outline-variant space-y-2">
        <div className="text-label-xs text-on-surface-muted uppercase tracking-wider">
          Kịch bản kiểm tải chuẩn
        </div>
        <button
          type="button"
          onClick={onRunStress120}
          className="w-full h-8 px-3 rounded-[4px] bg-surface-container border border-outline-variant text-control-sm text-on-surface hover:bg-surface-container-high text-left cursor-pointer transition-colors"
        >
          {cleanMode
            ? 'Mô phỏng cập nhật 120 tấm pin đồng thời'
            : 'Nạp 120 mẫu setFeatureState (O(1))'}
        </button>
        <button
          type="button"
          onClick={onRunClearGhost}
          className="w-full h-8 px-3 rounded-[4px] bg-surface-container border border-outline-variant text-control-sm text-on-surface hover:bg-surface-container-high text-left cursor-pointer transition-colors"
        >
          {cleanMode
            ? 'Xóa sạch trạng thái lỗi lịch sử'
            : 'Xóa Ghost removeFeatureState (0% Leak)'}
        </button>
        <button
          type="button"
          onClick={onRunMockE2e}
          className="w-full h-8 px-3 rounded-[4px] bg-surface-container border border-outline-variant text-control-sm text-on-surface hover:bg-surface-container-high text-left cursor-pointer transition-colors"
        >
          {slaMetrics.e2eRunning
            ? `Đang chạy E2E (${slaMetrics.e2eProgress}/10 cặp)...`
            : 'Chạy Mock E2E 10 cặp ảnh liên tiếp'}
        </button>
        {slaMetrics.lastActionNote && (
          <div className="p-2 rounded-[4px] bg-surface-container border border-outline-variant text-label-xs text-on-surface-variant">
            {slaMetrics.lastActionNote}
          </div>
        )}
      </div>

      {/* Section 2: Real-Time SLA Telemetry */}
      <div className="px-4 py-3 border-b border-outline-variant space-y-2">
        <div className="text-label-xs text-on-surface-muted uppercase tracking-wider">
          Chỉ số SLA thời gian thực
        </div>
        <div className="grid grid-cols-2 gap-2 text-label-xs">
          <div className="p-2 rounded-[4px] bg-surface-container border border-outline-variant">
            <div className="text-on-surface-muted">
              {cleanMode ? 'Tải bản đồ' : 'MVT Tile P95'}
            </div>
            <div className="text-mono-sm text-coa1 font-mono font-semibold tabular-mono mt-0.5">
              {slaMetrics.mvtLatencyMs.toFixed(1)} ms
            </div>
          </div>
          <div className="p-2 rounded-[4px] bg-surface-container border border-outline-variant">
            <div className="text-on-surface-muted">
              {cleanMode ? 'Lọc danh sách' : 'WASM Filter'}
            </div>
            <div className="text-mono-sm text-coa1 font-mono font-semibold tabular-mono mt-0.5">
              {slaMetrics.wasmFilterMs.toFixed(2)} ms
            </div>
          </div>
          <div className="p-2 rounded-[4px] bg-surface-container border border-outline-variant">
            <div className="text-on-surface-muted">
              {cleanMode ? 'Đổi màu 120 tấm' : 'Batch 120 State'}
            </div>
            <div className="text-mono-sm text-primary font-mono font-semibold tabular-mono mt-0.5">
              {slaMetrics.featureStateBatchMs.toFixed(1)} ms
            </div>
          </div>
          <div className="p-2 rounded-[4px] bg-surface-container border border-outline-variant">
            <div className="text-on-surface-muted">Ghost State Leak</div>
            <div className="text-mono-sm text-coa1 font-mono font-semibold tabular-mono mt-0.5">
              {slaMetrics.ghostLeaks}%
            </div>
          </div>
        </div>
      </div>

      {/* Section 3: 4 UI States Simulator + Clean Mode (DESIGN.md §4.4 & §6.2) */}
      <div className="px-4 py-3 border-b border-outline-variant space-y-2.5">
        <div className="text-label-xs text-on-surface-muted uppercase tracking-wider">
          Mô phỏng 4 trạng thái giao diện
        </div>
        <div className="grid grid-cols-2 gap-1.5">
          {(
            [
              { id: 'loaded', label: '1. Bình thường' },
              { id: 'loading', label: '2. Đang tải (Skeleton)' },
              { id: 'empty', label: '3. Dữ liệu trống' },
              { id: 'error', label: '4. Lỗi (Degraded)' },
            ] as { id: SystemUiState; label: string }[]
          ).map((st) => (
            <button
              key={st.id}
              type="button"
              onClick={() => onChangeSystemUiState(st.id)}
              className={`h-7 px-2 rounded-[4px] text-label-xs border cursor-pointer transition-colors ${
                systemUiState === st.id
                  ? 'bg-primary/15 border-primary text-on-surface font-medium'
                  : 'bg-surface-container border-outline-variant text-on-surface-variant hover:text-on-surface'
              }`}
            >
              {st.label}
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={onToggleCleanMode}
          className={`w-full h-8 px-3 rounded-[4px] border text-label-xs flex items-center justify-between cursor-pointer transition-colors ${
            cleanMode
              ? 'bg-coa2/15 border-coa2 text-coa2 font-medium'
              : 'bg-surface-container border-outline-variant text-on-surface hover:bg-surface-container-high'
          }`}
        >
          <span>Chế độ Slide Mở đầu (Alt+P)</span>
          <span className="font-mono">{cleanMode ? 'ĐANG BẬT' : 'TẮT'}</span>
        </button>
      </div>

      {/* Section 4: FFI Contract Summary (hidden in cleanMode) */}
      {!cleanMode && (
        <div className="px-4 py-3 space-y-1.5 text-label-xs">
          <div className="text-on-surface-muted uppercase tracking-wider mb-1">
            Hợp đồng Kỹ thuật V6.1
          </div>
          <div className="flex justify-between py-1 border-b border-outline-variant/60">
            <span className="text-on-surface-muted">mvt_id lock</span>
            <span className="font-mono text-on-surface">BIGINT 32-bit</span>
          </div>
          <div className="flex justify-between py-1 border-b border-outline-variant/60">
            <span className="text-on-surface-muted">DJI SDK Clamp</span>
            <span className="font-mono text-on-surface">min(AGL, 25.0m)</span>
          </div>
          <div className="flex justify-between py-1 border-b border-outline-variant/60">
            <span className="text-on-surface-muted">Typst PDF</span>
            <span className="font-mono text-on-surface">spawn_blocking</span>
          </div>
          <div className="flex justify-between py-1">
            <span className="text-on-surface-muted">Tổng 4 nhà máy</span>
            <span className="font-mono text-on-surface tabular-mono">
              145.979 tấm
            </span>
          </div>
        </div>
      )}
    </aside>
  );
}
