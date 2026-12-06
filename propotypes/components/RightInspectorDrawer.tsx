'use client';

import React, { useState } from 'react';
import Image from 'next/image';
import {
  X,
  Check,
  ArrowLeftRight,
  Ban,
  Maximize2,
  Eye,
  EyeOff,
  AlertTriangle,
  History,
  CheckCircle2,
} from 'lucide-react';
import {
  PvModule,
  CampaignInfo,
  MODULE_RGB_CROP_IMAGE,
  MODULE_THERMAL_CROP_IMAGE,
  normalizeDeltaT,
} from '@/lib/solargis-data';

interface RightInspectorDrawerProps {
  module: PvModule;
  activeCampaign: CampaignInfo;
  onClose: () => void;
  qcNeighborPickMode: boolean;
  pickedNeighborId: string | null;
  onToggleNeighborPickMode: () => void;
  onQcAction: (
    moduleId: string,
    action: 'HUMAN_CONFIRMED' | 'HUMAN_CORRECTED' | 'QC_REJECTED',
    targetNeighbor?: string,
    note?: string
  ) => void;
  lastTriggerFeedback: string | null;
  cleanMode: boolean;
}

const FAULT_LABELS: Record<string, string> = {
  NORMAL: 'Bình thường',
  SingleHotSpot: 'Điểm nóng đơn (SingleHotSpot)',
  MultiHotSpot: 'Đa điểm nóng (MultiHotSpot)',
  Bypass: 'Lỗi Diode Bypass (Bypass)',
  ModuleOpenCircuit: 'Hở mạch tấm pin (ModuleOpenCircuit)',
};

const QC_STATUS_LABELS: Record<string, string> = {
  NONE: 'Không cần duyệt',
  AUTO_VERIFIED: 'Tự động xác thực',
  PENDING_QC: 'Đang chờ hậu kiểm QC',
  HUMAN_CONFIRMED: 'Kỹ sư đã xác nhận',
  HUMAN_CORRECTED: 'Đã điều chỉnh sang tấm kế cận',
  QC_REJECTED: 'Đã bác bỏ (Báo động giả)',
};

export function RightInspectorDrawer({
  module,
  activeCampaign,
  onClose,
  qcNeighborPickMode,
  pickedNeighborId,
  onToggleNeighborPickMode,
  onQcAction,
  lastTriggerFeedback,
  cleanMode,
}: RightInspectorDrawerProps) {
  const [showBbox, setShowBbox] = useState(true);
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const [qcNote, setQcNote] = useState('');

  const isHistorical = !activeCampaign.isLatest;
  const isLowIrradiance = activeCampaign.gPoa < 600;

  // Respect UC06 Historical Isolation inside the Inspector as well
  const histOverride = isHistorical
    ? activeCampaign.historicalFaultMvtIds?.[module.mvtId]
    : undefined;
  const effCoa = isHistorical ? (histOverride ? histOverride.coa : 1) : module.coa;
  const effFault = isHistorical
    ? histOverride
      ? histOverride.faultType
      : 'NORMAL'
    : module.faultType;
  const effDeltaT = isHistorical
    ? histOverride
      ? histOverride.deltaT
      : 1.1
    : module.deltaT;
  const effTMax = isHistorical
    ? Number((module.tMedian + effDeltaT).toFixed(1))
    : module.tMax;
  const effDeltaTNorm = normalizeDeltaT(effDeltaT, activeCampaign.gPoa);

  const coaBadgeClass =
    effCoa === 3
      ? 'bg-coa3/15 text-coa3 border-coa3/40'
      : effCoa === 2
        ? 'bg-coa2/15 text-coa2 border-coa2/40'
        : 'bg-coa1/15 text-coa1 border-coa1/40';

  const coaText =
    effCoa === 3
      ? 'CoA 3 • Nguy hiểm'
      : effCoa === 2
        ? 'CoA 2 • Cảnh báo'
        : 'CoA 1 • Bình thường';

  return (
    <>
      <aside className="w-[380px] shrink-0 bg-surface-container-low border-l border-outline-variant flex flex-col overflow-y-auto z-20">
        {/* Header */}
        <div className="px-4 py-3 border-b border-outline-variant flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-id-md text-on-surface font-mono tabular-mono">
                #{module.mvtId}
              </span>
              <span
                className={`text-label-xs px-1.5 py-0.5 rounded-[2px] border font-medium ${coaBadgeClass}`}
              >
                {coaText}
              </span>
            </div>
            <div className="text-label-xs text-on-surface-muted mt-1 truncate">
              {module.topologyLabel}
            </div>
            {!cleanMode && (
              <div className="text-[11px] font-mono text-on-surface-muted truncate mt-0.5">
                {module.moduleId}
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={onClose}
            title="Đóng bảng hồ sơ (Esc)"
            className="w-7 h-7 rounded-[4px] text-on-surface-muted hover:text-on-surface hover:bg-surface-container flex items-center justify-center cursor-pointer shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Historical Read-Only Notice */}
        {isHistorical && (
          <div className="px-4 py-2 bg-coa2/10 border-b border-coa2/40 flex items-center gap-2 text-label-xs text-coa2">
            <History className="w-3.5 h-3.5 shrink-0" />
            <span>
              Ảnh chụp lịch sử ngày {activeCampaign.dateLabel} (chỉ xem).
            </span>
          </div>
        )}

        {/* Section 1: Thermal Metrics (IEC TS 62446-3) */}
        <div className="px-4 py-3 border-b border-outline-variant space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-section-sm text-on-surface-variant uppercase tracking-wider text-[11px]">
              Hồ sơ Nhiệt học (IEC TS 62446-3)
            </span>
            <span className="text-mono-xs text-on-surface-muted font-mono tabular-mono">
              G_POA {activeCampaign.gPoa} W/m²
            </span>
          </div>

          <div className="grid grid-cols-3 gap-2">
            <div className="p-2 rounded-[4px] bg-surface-container border border-outline-variant">
              <div className="text-[11px] text-on-surface-muted">T_max</div>
              <div className="text-mono-sm text-on-surface font-mono font-semibold tabular-mono mt-0.5">
                {effTMax.toFixed(1)} °C
              </div>
            </div>
            <div className="p-2 rounded-[4px] bg-surface-container border border-outline-variant">
              <div className="text-[11px] text-on-surface-muted">ΔT đo thực</div>
              <div
                className={`text-mono-sm font-mono font-semibold tabular-mono mt-0.5 ${
                  effCoa === 3
                    ? 'text-coa3'
                    : effCoa === 2
                      ? 'text-coa2'
                      : 'text-coa1'
                }`}
              >
                +{effDeltaT.toFixed(1)} °C
              </div>
            </div>
            <div className="p-2 rounded-[4px] bg-surface-container border border-outline-variant">
              <div className="text-[11px] text-on-surface-muted">
                ΔT @1000
              </div>
              <div className="text-mono-sm text-on-surface font-mono font-semibold tabular-mono mt-0.5">
                +{effDeltaTNorm.toFixed(1)} °C
              </div>
            </div>
          </div>

          <div className="flex items-center justify-between text-label-xs pt-1">
            <span className="text-on-surface-muted">Phân loại lỗi</span>
            <span className="text-on-surface font-medium">
              {FAULT_LABELS[effFault] || effFault}
            </span>
          </div>

          {isLowIrradiance && (
            <div className="p-2 rounded-[4px] bg-coa2/10 border border-coa2/40 flex items-start gap-1.5 text-[11px] text-coa2">
              <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              <span>
                Bức xạ {activeCampaign.gPoa} W/m² &lt; 600 W/m² chuẩn IEC; ưu tiên tham chiếu ΔT quy đổi (+{effDeltaTNorm.toFixed(1)}°C).
              </span>
            </div>
          )}
        </div>

        {/* Section 2: Dual Nadir Crop Viewer (_W.JPG & _T.JPG) with BBox Toggle & Lightbox */}
        <div className="px-4 py-3 border-b border-outline-variant space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-section-sm text-on-surface-variant uppercase tracking-wider text-[11px]">
              Đối chiếu cặp ảnh cắt Nadir
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setShowBbox((v) => !v)}
                className="h-6 px-2 rounded-[4px] bg-surface-container border border-outline-variant text-[11px] text-on-surface-variant hover:text-on-surface inline-flex items-center gap-1 cursor-pointer"
              >
                {showBbox ? (
                  <Eye className="w-3 h-3" />
                ) : (
                  <EyeOff className="w-3 h-3" />
                )}
                <span>Khung lỗi</span>
              </button>
              <button
                type="button"
                onClick={() => setLightboxOpen(true)}
                className="h-6 px-2 rounded-[4px] bg-surface-container border border-outline-variant text-[11px] text-on-surface-variant hover:text-on-surface inline-flex items-center gap-1 cursor-pointer"
              >
                <Maximize2 className="w-3 h-3" />
                <span>Phóng to</span>
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            {/* Optical _W.JPG */}
            <div className="space-y-1">
              <div className="relative h-[112px] rounded-[4px] overflow-hidden border border-outline-variant bg-surface-dim">
                <Image
                  src={MODULE_RGB_CROP_IMAGE}
                  alt="Ảnh quang học cắt Nadir"
                  fill
                  sizes="170px"
                  referrerPolicy="no-referrer"
                  className="object-cover"
                />
                {showBbox && effCoa > 1 && (
                  <div className="absolute inset-[22%] border border-primary/90 pointer-events-none" />
                )}
              </div>
              <div className="text-[11px] font-mono text-on-surface-muted flex justify-between">
                <span>Quang học (_W)</span>
                <span>4056×3040</span>
              </div>
            </div>

            {/* Thermal _T.JPG */}
            <div className="space-y-1">
              <div className="relative h-[112px] rounded-[4px] overflow-hidden border border-outline-variant bg-surface-dim">
                <Image
                  src={MODULE_THERMAL_CROP_IMAGE}
                  alt="Ảnh nhiệt hồng ngoại cắt Nadir"
                  fill
                  sizes="170px"
                  referrerPolicy="no-referrer"
                  className="object-cover"
                />
                {showBbox && effCoa > 1 && (
                  <div
                    className={`absolute top-[24%] left-[28%] w-[44%] h-[46%] border-2 pointer-events-none ${
                      effCoa === 3 ? 'border-coa3' : 'border-coa2'
                    }`}
                  >
                    <span className="absolute -top-4 left-0 px-1 bg-surface-dim/90 text-[9px] font-mono text-on-surface whitespace-nowrap">
                      {effTMax.toFixed(1)}°C
                    </span>
                  </div>
                )}
              </div>
              <div className="text-[11px] font-mono text-on-surface-muted flex justify-between">
                <span>Hồng ngoại (_T)</span>
                <span>640×512</span>
              </div>
            </div>
          </div>
        </div>

        {/* Section 3: Geometric Precision & Multi-View Consensus */}
        <div className="px-4 py-3 border-b border-outline-variant space-y-1.5 text-label-xs">
          <div className="text-section-sm text-on-surface-variant uppercase tracking-wider text-[11px] mb-1.5">
            {cleanMode ? 'Độ tin cậy định vị' : 'Định vị Đa góc nhìn & Khớp lưới'}
          </div>
          <div className="flex justify-between py-1 border-b border-outline-variant/60">
            <span className="text-on-surface-muted">
              {cleanMode ? 'Độ phủ khớp khung' : 'Spatial IoU / Lệch tâm'}
            </span>
            <span className="font-mono text-on-surface tabular-mono">
              {module.iou.toFixed(2)} • {module.centerErrorCm.toFixed(1)} cm
            </span>
          </div>
          <div className="flex justify-between py-1 border-b border-outline-variant/60">
            <span className="text-on-surface-muted">
              {cleanMode ? 'Biên an toàn gán mã' : 'Hungarian Margin'}
            </span>
            <span
              className={`font-mono tabular-mono ${
                module.hungarianMargin < 0.15 ? 'text-qc font-semibold' : 'text-on-surface'
              }`}
            >
              {module.hungarianMargin.toFixed(2)}
              {module.hungarianMargin < 0.15 ? ' (< 0.15)' : ''}
            </span>
          </div>
          <div className="flex justify-between py-1 border-b border-outline-variant/60">
            <span className="text-on-surface-muted">Đồng thuận đa góc nhìn</span>
            <span className="font-mono text-on-surface tabular-mono">
              {module.observationCount} ảnh liên tiếp
            </span>
          </div>
          <div className="flex justify-between py-1 border-b border-outline-variant/60">
            <span className="text-on-surface-muted">Chế độ neo dải bay</span>
            <span
              className={`font-mono ${
                module.anchoringMode === 'UNIDIRECTIONAL_RTK_CLAMPED'
                  ? 'text-coa2'
                  : 'text-coa1'
              }`}
            >
              {module.anchoringMode === 'UNIDIRECTIONAL_RTK_CLAMPED'
                ? 'RTK Clamped'
                : 'Neo 2 đầu chuẩn'}
            </span>
          </div>
          <div className="flex justify-between py-1">
            <span className="text-on-surface-muted">Tọa độ UTM 49N</span>
            <span className="font-mono text-on-surface tabular-mono">
              {module.utmX.toFixed(1)}E, {module.utmY.toFixed(1)}N
            </span>
          </div>
        </div>

        {/* Section 4: Human-in-the-Loop QC Action Panel (UC05) */}
        <div className="px-4 py-3 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-section-sm text-on-surface-variant uppercase tracking-wider text-[11px]">
              Hậu kiểm kỹ sư (UC05)
            </span>
            <span
              className={`text-[10px] font-mono px-1.5 py-0.5 rounded-[2px] ${
                module.qcStatus === 'PENDING_QC'
                  ? 'bg-qc/15 text-qc'
                  : 'bg-surface-container text-on-surface-variant'
              }`}
            >
              {QC_STATUS_LABELS[module.qcStatus]}
            </span>
          </div>

          {!isHistorical && (
            <>
              <input
                type="text"
                value={qcNote}
                onChange={(e) => setQcNote(e.target.value)}
                placeholder="Ghi chú kiểm định (tùy chọn)..."
                className="w-full h-8 px-2.5 rounded-[4px] bg-surface-dim border border-outline-variant text-label-xs text-on-surface placeholder:text-on-surface-muted focus:border-primary focus:outline-none"
              />

              {/* Neighbor Pick Toggle */}
              <div className="p-2.5 rounded-[4px] bg-surface-container border border-outline-variant space-y-2">
                <div className="flex items-center justify-between text-label-xs">
                  <span className="text-on-surface-variant">
                    Tấm kế cận đề xuất:
                  </span>
                  <span className="font-mono text-primary">
                    {module.neighborIds[0]} / {module.neighborIds[1]}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={onToggleNeighborPickMode}
                  className={`w-full h-7 px-2.5 rounded-[4px] border text-label-xs flex items-center justify-center gap-1.5 cursor-pointer transition-colors ${
                    qcNeighborPickMode
                      ? 'bg-qc/15 border-qc text-qc font-medium'
                      : 'bg-surface-dim border-outline-variant text-on-surface hover:bg-surface-container-high'
                  }`}
                >
                  <ArrowLeftRight className="w-3.5 h-3.5" />
                  <span>
                    {qcNeighborPickMode
                      ? pickedNeighborId
                        ? `Đã chọn kế cận ${pickedNeighborId} (Nhấn Gán bên dưới)`
                        : 'Đang bật chọn trên bản đồ z21...'
                      : 'Chọn tấm kế cận trên bản đồ (z21)'}
                  </span>
                </button>
              </div>

              {/* 3 QC Decision Buttons (Neutral secondary styling, single primary for Confirm) */}
              <div className="grid grid-cols-3 gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    onQcAction(module.moduleId, 'HUMAN_CONFIRMED', undefined, qcNote);
                    setQcNote('');
                  }}
                  className="h-8 px-2 rounded-[4px] bg-primary hover:bg-primary-hover text-white text-label-xs font-medium inline-flex items-center justify-center gap-1 cursor-pointer transition-colors"
                >
                  <Check className="w-3.5 h-3.5" />
                  <span>Xác nhận</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    const target = pickedNeighborId || module.neighborIds[1];
                    onQcAction(module.moduleId, 'HUMAN_CORRECTED', target, qcNote);
                    setQcNote('');
                  }}
                  className="h-8 px-2 rounded-[4px] bg-surface-container hover:bg-surface-container-high border border-outline-variant text-on-surface text-label-xs inline-flex items-center justify-center gap-1 cursor-pointer transition-colors"
                >
                  <ArrowLeftRight className="w-3.5 h-3.5 text-primary" />
                  <span>Gán kế cận</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    onQcAction(module.moduleId, 'QC_REJECTED', undefined, qcNote);
                    setQcNote('');
                  }}
                  className="h-8 px-2 rounded-[4px] bg-surface-container hover:bg-surface-container-high border border-outline-variant text-on-surface text-label-xs inline-flex items-center justify-center gap-1 cursor-pointer transition-colors"
                >
                  <Ban className="w-3.5 h-3.5 text-on-surface-muted" />
                  <span>Bác bỏ</span>
                </button>
              </div>
            </>
          )}

          {/* Live Trigger Feedback */}
          {lastTriggerFeedback && (
            <div className="p-2.5 rounded-[4px] bg-coa1/10 border border-coa1/40 text-label-xs text-coa1 flex items-start gap-2">
              <CheckCircle2 className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              <span className="leading-snug">{lastTriggerFeedback}</span>
            </div>
          )}
        </div>
      </aside>

      {/* High-Resolution Dual Crop Lightbox Modal */}
      {lightboxOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/80 flex items-center justify-center p-6"
          onClick={() => setLightboxOpen(false)}
        >
          <div
            className="w-full max-w-4xl bg-surface-container-low border border-outline-variant rounded-[6px] overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-4 py-3 border-b border-outline-variant flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <span className="text-id-md text-on-surface font-mono">
                  Đối chiếu cận cảnh #{module.mvtId}
                </span>
                <span className="text-label-xs text-on-surface-muted">
                  T_max {effTMax.toFixed(1)}°C • ΔT +{effDeltaT.toFixed(1)}°C (Quy đổi +{effDeltaTNorm.toFixed(1)}°C)
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setShowBbox((v) => !v)}
                  className="h-7 px-2.5 rounded-[4px] bg-surface-container border border-outline-variant text-label-xs text-on-surface cursor-pointer"
                >
                  {showBbox ? 'Ẩn khung lỗi' : 'Hiện khung lỗi'}
                </button>
                <button
                  type="button"
                  onClick={() => setLightboxOpen(false)}
                  className="w-7 h-7 rounded-[4px] text-on-surface-muted hover:text-on-surface hover:bg-surface-container flex items-center justify-center cursor-pointer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 p-4">
              <div className="space-y-1.5">
                <div className="relative h-[320px] rounded-[4px] overflow-hidden border border-outline-variant bg-surface-dim">
                  <Image
                    src={MODULE_RGB_CROP_IMAGE}
                    alt="Ảnh quang học phóng to"
                    fill
                    sizes="420px"
                    referrerPolicy="no-referrer"
                    className="object-cover"
                  />
                  {showBbox && effCoa > 1 && (
                    <div className="absolute inset-[22%] border-2 border-primary pointer-events-none" />
                  )}
                </div>
                <div className="text-label-xs font-mono text-on-surface-muted flex justify-between">
                  <span>Ảnh quang học (_W.JPG)</span>
                  <span>Kiểm tra vật cản / bóng râm / phân chim</span>
                </div>
              </div>

              <div className="space-y-1.5">
                <div className="relative h-[320px] rounded-[4px] overflow-hidden border border-outline-variant bg-surface-dim">
                  <Image
                    src={MODULE_THERMAL_CROP_IMAGE}
                    alt="Ảnh nhiệt phóng to"
                    fill
                    sizes="420px"
                    referrerPolicy="no-referrer"
                    className="object-cover"
                  />
                  {showBbox && effCoa > 1 && (
                    <div
                      className={`absolute top-[24%] left-[28%] w-[44%] h-[46%] border-2 pointer-events-none ${
                        effCoa === 3 ? 'border-coa3' : 'border-coa2'
                      }`}
                    >
                      <span className="absolute -top-5 left-0 px-1.5 py-0.5 bg-surface-dim/95 text-mono-xs font-mono text-on-surface">
                        T_max {effTMax.toFixed(1)}°C • {effFault}
                      </span>
                    </div>
                  )}
                </div>
                <div className="text-label-xs font-mono text-on-surface-muted flex justify-between">
                  <span>Ảnh nhiệt 16-bit (_T.JPG)</span>
                  <span>ε={activeCampaign.emissivity} • RH={activeCampaign.humidity}%</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
