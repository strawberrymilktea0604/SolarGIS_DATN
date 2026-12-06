'use client';

import React, { useRef, useEffect } from 'react';
import {
  Search,
  FileText,
  Plus,
  History,
  RotateCcw,
  AlertTriangle,
  WifiOff,
} from 'lucide-react';
import {
  PLANTS,
  PlantId,
  CampaignInfo,
  SystemUiState,
  formatVnNumber,
} from '@/lib/solargis-data';

interface TopCommandBarProps {
  selectedPlantId: PlantId;
  onSelectPlant: (id: PlantId) => void;
  campaigns: CampaignInfo[];
  activeCampaignId: string;
  onSelectCampaign: (id: string) => void;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  onSearchSubmit: (q: string) => void;
  onOpenReportModal: () => void;
  onOpenCreateCampaignModal: () => void;
  mvtLatencyMs: number;
  systemUiState: SystemUiState;
  onRecoverFromError: () => void;
  cleanMode: boolean;
}

export function TopCommandBar({
  selectedPlantId,
  onSelectPlant,
  campaigns,
  activeCampaignId,
  onSelectCampaign,
  searchQuery,
  onSearchChange,
  onSearchSubmit,
  onOpenReportModal,
  onOpenCreateCampaignModal,
  mvtLatencyMs,
  systemUiState,
  onRecoverFromError,
  cleanMode,
}: TopCommandBarProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const activeCampaign =
    campaigns.find((c) => c.id === activeCampaignId) || campaigns[0];
  const isHistorical = !activeCampaign.isLatest;
  const isLowIrradiance = activeCampaign.gPoa < 600;

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  return (
    <header className="h-[52px] shrink-0 bg-surface-container-low border-b border-outline-variant px-4 flex items-center justify-between gap-4 z-40">
      {/* Left Zone: Brand + Context Selectors */}
      <div className="flex items-center gap-3 min-w-0">
        <div className="flex items-center gap-2.5 shrink-0">
          <div className="w-7 h-7 rounded-[4px] bg-surface-container border border-outline-variant flex items-center justify-center shrink-0">
            <svg
              className="w-4 h-4 text-primary"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
            >
              <rect x="3" y="4" width="18" height="16" rx="1.5" />
              <line x1="9" y1="4" x2="9" y2="20" />
              <line x1="15" y1="4" x2="15" y2="20" />
              <line x1="3" y1="12" x2="21" y2="12" />
            </svg>
          </div>
          <span className="text-brand-sm text-on-surface whitespace-nowrap">
            SolarGIS Portal
          </span>
        </div>

        <span className="h-4 w-px bg-outline-variant shrink-0" />

        {/* Plant Selector */}
        <select
          aria-label="Chọn nhà máy điện mặt trời"
          value={selectedPlantId}
          onChange={(e) => onSelectPlant(e.target.value as PlantId)}
          className="h-8 bg-surface-container text-on-surface text-control-sm px-2.5 rounded-[4px] border border-outline-variant focus:border-primary focus:outline-none cursor-pointer"
        >
          {(Object.keys(PLANTS) as PlantId[]).map((pid) => {
            const p = PLANTS[pid];
            return (
              <option key={pid} value={pid}>
                {p.code} • {p.name} ({formatVnNumber(p.totalModules)} tấm)
              </option>
            );
          })}
        </select>

        {/* Campaign Selector */}
        <div className="relative flex items-center">
          <select
            aria-label="Chọn chiến dịch bay kiểm tra"
            value={activeCampaignId}
            onChange={(e) => onSelectCampaign(e.target.value)}
            className={`h-8 bg-surface-container text-control-sm px-2.5 rounded-[4px] border focus:outline-none cursor-pointer ${
              isHistorical
                ? 'border-coa2 text-coa2 font-medium'
                : 'border-outline-variant text-on-surface focus:border-primary'
            }`}
          >
            {campaigns.map((c) => (
              <option key={c.id} value={c.id}>
                {c.dateLabel} ({c.altitudeM}m) • {c.isLatest ? 'Mới nhất' : 'Lịch sử'}
                {c.gPoa < 600 ? ` • ${c.gPoa} W/m²` : ''}
              </option>
            ))}
          </select>
        </div>

        {/* Historical Mode Indicator */}
        {isHistorical && (
          <div className="hidden xl:flex items-center gap-2 pl-2 border-l border-outline-variant">
            <span className="inline-flex items-center gap-1.5 text-label-xs text-coa2 bg-coa2/10 border border-coa2/40 px-2 py-0.5 rounded-[2px]">
              <History className="w-3 h-3" />
              Đang xem lịch sử
            </span>
            <button
              type="button"
              onClick={() => onSelectCampaign('latest')}
              className="text-label-xs text-on-surface-variant hover:text-on-surface inline-flex items-center gap-1 cursor-pointer transition-colors"
            >
              <RotateCcw className="w-3 h-3" />
              Về mới nhất
            </button>
          </div>
        )}

        {/* Low Irradiance Indicator */}
        {isLowIrradiance && !isHistorical && (
          <span className="hidden xl:inline-flex items-center gap-1.5 text-label-xs text-coa2 bg-coa2/10 border border-coa2/40 px-2 py-0.5 rounded-[2px]">
            <AlertTriangle className="w-3 h-3" />
            Bức xạ thấp ({activeCampaign.gPoa} W/m²)
          </span>
        )}
      </div>

      {/* Center Zone: Global Search */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSearchSubmit(searchQuery);
        }}
        className="relative flex-1 max-w-[340px]"
      >
        <Search className="w-3.5 h-3.5 text-on-surface-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          ref={inputRef}
          type="text"
          value={searchQuery}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder={
            cleanMode
              ? 'Tìm mã tấm pin (#14829), Block, String...'
              : 'Tìm mã tấm pin (#14829, tn19_b1_s04), Block, String...'
          }
          className="w-full h-8 bg-surface-dim text-on-surface text-control-sm pl-8 pr-14 rounded-[4px] border border-outline-variant placeholder:text-on-surface-muted focus:border-primary focus:outline-none"
        />
        <span className="absolute right-2 top-1/2 -translate-y-1/2 text-[10px] font-mono text-on-surface-muted border border-outline-variant rounded-[2px] px-1 py-0.5 pointer-events-none">
          Ctrl+K
        </span>
      </form>

      {/* Right Zone: System State + Report + Single Primary CTA */}
      <div className="flex items-center gap-2 shrink-0">
        {systemUiState === 'error' ? (
          <button
            type="button"
            onClick={onRecoverFromError}
            className="hidden lg:inline-flex items-center gap-1.5 h-8 px-2.5 rounded-[4px] bg-coa3/10 border border-coa3/50 text-coa3 text-label-xs hover:bg-coa3/20 cursor-pointer transition-colors"
            title="Nhấn để khôi phục kết nối"
          >
            <WifiOff className="w-3 h-3" />
            <span>Mất kết nối • Thử lại</span>
          </button>
        ) : systemUiState === 'loading' ? (
          <div className="hidden lg:flex items-center gap-1.5 px-2 py-1 text-mono-xs text-coa2 tabular-mono">
            <span className="w-1.5 h-1.5 rounded-full bg-coa2 animate-pulse" />
            <span>{cleanMode ? 'Đang đồng bộ...' : 'Đang nạp Tile...'}</span>
          </div>
        ) : (
          <div className="hidden lg:flex items-center gap-1.5 px-2 py-1 text-mono-xs text-on-surface-variant tabular-mono">
            <span className="w-1.5 h-1.5 rounded-full bg-coa1" />
            <span>
              {cleanMode
                ? 'Sẵn sàng'
                : `Online • ${mvtLatencyMs.toFixed(1)}ms`}
            </span>
          </div>
        )}

        <button
          type="button"
          onClick={onOpenReportModal}
          className="h-8 px-3 rounded-[4px] bg-surface-container border border-outline-variant text-on-surface text-control-sm hover:bg-surface-container-high hover:border-outline flex items-center gap-1.5 cursor-pointer transition-colors"
        >
          <FileText className="w-3.5 h-3.5 text-on-surface-variant" />
          <span className="hidden sm:inline">Xuất PDF IEC</span>
        </button>

        <button
          type="button"
          onClick={onOpenCreateCampaignModal}
          className="h-8 px-3 rounded-[4px] bg-primary hover:bg-primary-hover text-white text-control-sm font-medium flex items-center gap-1.5 cursor-pointer transition-colors"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>Đợt bay mới</span>
        </button>
      </div>
    </header>
  );
}
