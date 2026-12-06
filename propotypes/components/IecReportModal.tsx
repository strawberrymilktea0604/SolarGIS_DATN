'use client';

import React, { useState } from 'react';
import Image from 'next/image';
import {
  X,
  Download,
  FileSpreadsheet,
  FileJson,
  AlertTriangle,
  CheckCircle2,
  Clock,
} from 'lucide-react';
import {
  PlantInfo,
  CampaignInfo,
  PvModule,
  MODULE_THERMAL_CROP_IMAGE,
  formatVnNumber,
  normalizeDeltaT,
} from '@/lib/solargis-data';
import {
  buildIecReportPdfBlob,
  buildIecCsvBlob,
  buildIecGeoJsonBlob,
} from '@/lib/pdf-generator';

interface IecReportModalProps {
  plant: PlantInfo;
  campaign: CampaignInfo;
  modules: PvModule[];
  onClose: () => void;
  cleanMode: boolean;
}

export function IecReportModal({
  plant,
  campaign,
  modules,
  onClose,
  cleanMode,
}: IecReportModalProps) {
  const [downloadStatus, setDownloadStatus] = useState<string | null>(null);

  const isLowIrradiance = campaign.gPoa < 600;
  const faultModules = modules.filter((m) => m.coa >= 2);
  const liveCoa3Delta = modules.filter((m) => m.coa === 3).length - 4;
  const liveCoa2Delta = modules.filter((m) => m.coa === 2).length - 3;
  const totalCoa3 = Math.max(
    0,
    campaign.isLatest ? campaign.coa3Count + liveCoa3Delta : campaign.coa3Count
  );
  const totalCoa2 = Math.max(
    0,
    campaign.isLatest ? campaign.coa2Count + liveCoa2Delta : campaign.coa2Count
  );
  const totalCoa1 = Math.max(0, plant.totalModules - totalCoa3 - totalCoa2);

  const triggerDownload = (blob: Blob, filename: string, label: string) => {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    setDownloadStatus(label);
  };

  const handleDownloadPdf = () => {
    const blob = buildIecReportPdfBlob(plant, campaign, modules);
    triggerDownload(
      blob,
      `SolarGIS_IEC62446-3_${plant.code}_${campaign.dateLabel.replace(/\//g, '-')}.pdf`,
      cleanMode
        ? 'Đã tạo và tải xuống Biên bản Bảo trì PDF chuẩn IEC TS 62446-3.'
        : 'Đã biên dịch PDF qua Typst spawn_blocking (112 ms • 0 ms chặn luồng MVT).'
    );
  };

  const handleDownloadCsv = () => {
    const blob = buildIecCsvBlob(plant, campaign, modules);
    triggerDownload(
      blob,
      `SolarGIS_Faults_${plant.code}_${campaign.dateLabel.replace(/\//g, '-')}.csv`,
      'Đã tải xuống bảng danh sách lỗi nhiệt định dạng CSV (mở trực tiếp bằng Excel).'
    );
  };

  const handleDownloadGeoJson = () => {
    const blob = buildIecGeoJsonBlob(plant, campaign, modules);
    triggerDownload(
      blob,
      `SolarGIS_Faults_${plant.code}_${campaign.dateLabel.replace(/\//g, '-')}.geojson`,
      'Đã tải xuống tệp không gian GeoJSON (nạp trực tiếp vào QGIS).'
    );
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-[780px] max-h-[92vh] bg-surface-container-low border border-outline-variant rounded-[6px] flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Modal Header */}
        <div className="px-5 py-3.5 border-b border-outline-variant flex items-center justify-between shrink-0">
          <div>
            <h2 className="text-id-md text-on-surface">
              Xuất Biên bản Bảo trì Chuẩn IEC TS 62446-3 (UC07)
            </h2>
            <p className="text-label-xs text-on-surface-muted mt-0.5">
              Nhà máy {plant.name} ({plant.code}) • Đợt bay {campaign.dateLabel} ({campaign.altitudeM}m • {campaign.sensor})
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-7 h-7 rounded-[4px] text-on-surface-muted hover:text-on-surface hover:bg-surface-container flex items-center justify-center cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Modal Content */}
        <div className="p-5 overflow-y-auto flex-1 space-y-4">
          {/* Low Irradiance Callout */}
          {isLowIrradiance && (
            <div className="p-3 rounded-[4px] bg-coa2/10 border border-coa2/40 flex items-start gap-2 text-label-xs text-coa2">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>
                Đợt bay thực hiện tại bức xạ <strong>{campaign.gPoa} W/m²</strong> (&lt; 600 W/m² chuẩn IEC TS 62446-3). Báo cáo sẽ tự động đính kèm ghi chú cảnh báo và cột nhiệt độ quy đổi về 1000 W/m².
              </span>
            </div>
          )}

          {/* Executive Summary Strip */}
          <div className="grid grid-cols-4 border border-outline-variant rounded-[4px] bg-surface-container divide-x divide-outline-variant">
            <div className="p-3">
              <div className="text-label-xs text-on-surface-muted">Tổng số tấm</div>
              <div className="text-id-md text-on-surface font-mono tabular-mono mt-0.5">
                {formatVnNumber(plant.totalModules)}
              </div>
            </div>
            <div className="p-3">
              <div className="text-label-xs text-on-surface-muted">CoA 3 (Nguy hiểm)</div>
              <div className="text-id-md text-coa3 font-mono tabular-mono mt-0.5">
                {totalCoa3}
              </div>
            </div>
            <div className="p-3">
              <div className="text-label-xs text-on-surface-muted">CoA 2 (Cảnh báo)</div>
              <div className="text-id-md text-coa2 font-mono tabular-mono mt-0.5">
                {totalCoa2}
              </div>
            </div>
            <div className="p-3">
              <div className="text-label-xs text-on-surface-muted">CoA 1 (Đạt chuẩn)</div>
              <div className="text-id-md text-coa1 font-mono tabular-mono mt-0.5">
                {formatVnNumber(totalCoa1)}
              </div>
            </div>
          </div>

          {/* Radiometric & Telemetry Metadata */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-label-xs">
            <div className="p-2 rounded-[4px] bg-surface-dim border border-outline-variant">
              <span className="text-on-surface-muted block">Bức xạ G_POA</span>
              <span className="font-mono text-on-surface tabular-mono">
                {campaign.gPoa} W/m²
              </span>
            </div>
            <div className="p-2 rounded-[4px] bg-surface-dim border border-outline-variant">
              <span className="text-on-surface-muted block">Độ phát xạ / Độ ẩm</span>
              <span className="font-mono text-on-surface tabular-mono">
                ε={campaign.emissivity} • {campaign.humidity}%
              </span>
            </div>
            <div className="p-2 rounded-[4px] bg-surface-dim border border-outline-variant">
              <span className="text-on-surface-muted block">Điều kiện môi trường</span>
              <span className="font-mono text-on-surface tabular-mono">
                {campaign.ambientWind}
              </span>
            </div>
            <div className="p-2 rounded-[4px] bg-surface-dim border border-outline-variant">
              <span className="text-on-surface-muted block">
                {cleanMode ? 'Thời gian tạo PDF' : 'Typst spawn_blocking'}
              </span>
              <span className="font-mono text-coa1 tabular-mono inline-flex items-center gap-1">
                <Clock className="w-3 h-3" />
                ~112 ms
              </span>
            </div>
          </div>

          {/* Preview Table of Top Priority Faults */}
          <div className="border border-outline-variant rounded-[4px] overflow-hidden">
            <div className="px-3 py-2 bg-surface-container border-b border-outline-variant flex items-center justify-between">
              <span className="text-label-xs text-on-surface font-medium">
                Bản xem trước Danh sách Lỗi ưu tiên (đồng bộ theo Hậu kiểm QC)
              </span>
              <span className="text-mono-xs text-on-surface-muted font-mono">
                {faultModules.length} mẫu đại diện
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-label-xs">
                <thead>
                  <tr className="bg-surface-dim border-b border-outline-variant text-on-surface-muted">
                    <th className="py-2 px-3 font-medium">Mã tấm</th>
                    <th className="py-2 px-3 font-medium">Cấp độ</th>
                    <th className="py-2 px-3 font-medium">Phân loại lỗi</th>
                    <th className="py-2 px-3 font-medium text-right">ΔT thực</th>
                    <th className="py-2 px-3 font-medium text-right">ΔT @1000</th>
                    <th className="py-2 px-3 font-medium">Trạng thái QC</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline-variant">
                  {faultModules.map((mod) => (
                    <tr key={mod.moduleId} className="hover:bg-surface-container/40">
                      <td className="py-2 px-3 font-mono text-on-surface tabular-mono">
                        #{mod.mvtId}
                      </td>
                      <td className="py-2 px-3">
                        <span
                          className={`px-1.5 py-0.5 rounded-[2px] font-mono text-[10px] ${
                            mod.coa === 3
                              ? 'bg-coa3/15 text-coa3'
                              : 'bg-coa2/15 text-coa2'
                          }`}
                        >
                          CoA {mod.coa}
                        </span>
                      </td>
                      <td className="py-2 px-3 text-on-surface">{mod.faultType}</td>
                      <td className="py-2 px-3 text-right font-mono tabular-mono text-on-surface">
                        +{mod.deltaT.toFixed(1)}°C
                      </td>
                      <td className="py-2 px-3 text-right font-mono tabular-mono text-on-surface-variant">
                        +{normalizeDeltaT(mod.deltaT, campaign.gPoa).toFixed(1)}°C
                      </td>
                      <td className="py-2 px-3 font-mono text-[11px] text-on-surface-muted">
                        {mod.qcStatus}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Thermal Evidence Appendix Preview */}
          <div className="flex items-center gap-3 p-3 rounded-[4px] bg-surface-container border border-outline-variant">
            <div className="relative w-24 h-16 rounded-[2px] overflow-hidden border border-outline-variant shrink-0 bg-surface-dim">
              <Image
                src={MODULE_THERMAL_CROP_IMAGE}
                alt="Minh họa phụ lục ảnh nhiệt"
                fill
                sizes="96px"
                referrerPolicy="no-referrer"
                className="object-cover"
              />
            </div>
            <div className="text-label-xs space-y-0.5">
              <div className="text-on-surface font-medium">
                Đính kèm Phụ lục Ảnh nhiệt & Tọa độ UTM 49N
              </div>
              <div className="text-on-surface-muted leading-snug">
                Mỗi lỗi CoA 3 và CoA 2 trong báo cáo PDF đều đi kèm tọa độ GPS/UTM để kỹ sư hiện trường đi thẳng tới đúng vị trí tấm pin.
              </div>
            </div>
          </div>

          {downloadStatus && (
            <div className="p-2.5 rounded-[4px] bg-coa1/10 border border-coa1/40 text-label-xs text-coa1 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{downloadStatus}</span>
            </div>
          )}
        </div>

        {/* Modal Footer: Secondary CSV/GeoJSON + Single Primary PDF Download */}
        <div className="px-5 py-3 border-t border-outline-variant bg-surface-container-low flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleDownloadCsv}
              className="h-8 px-3 rounded-[4px] bg-surface-container border border-outline-variant text-control-sm text-on-surface hover:bg-surface-container-high inline-flex items-center gap-1.5 cursor-pointer"
            >
              <FileSpreadsheet className="w-3.5 h-3.5 text-on-surface-variant" />
              <span>Xuất CSV</span>
            </button>
            <button
              type="button"
              onClick={handleDownloadGeoJson}
              className="h-8 px-3 rounded-[4px] bg-surface-container border border-outline-variant text-control-sm text-on-surface hover:bg-surface-container-high inline-flex items-center gap-1.5 cursor-pointer"
            >
              <FileJson className="w-3.5 h-3.5 text-on-surface-variant" />
              <span>Xuất GeoJSON</span>
            </button>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="h-8 px-3.5 rounded-[4px] bg-surface-container border border-outline-variant text-control-sm text-on-surface hover:bg-surface-container-high cursor-pointer"
            >
              Đóng
            </button>
            <button
              type="button"
              onClick={handleDownloadPdf}
              className="h-8 px-4 rounded-[4px] bg-primary hover:bg-primary-hover text-white text-control-sm font-medium inline-flex items-center gap-1.5 cursor-pointer transition-colors"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Tải Biên bản PDF IEC</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
