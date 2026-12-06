'use client';

import React, { useState } from 'react';
import {
  X,
  Upload,
  CheckCircle2,
  AlertTriangle,
  Info,
  Camera,
} from 'lucide-react';
import {
  PLANTS,
  PlantId,
  CameraModel,
  CAMERA_PROFILES,
  CampaignInfo,
  computeThermalGsd,
} from '@/lib/solargis-data';

export type CreateCampaignPreset = 'normal' | 'low_gpoa' | 'm2ea' | 'p1' | 'dewarp0';

interface CreateCampaignModalProps {
  defaultPlantId: PlantId;
  initialPreset?: CreateCampaignPreset;
  onClose: () => void;
  onCreateCampaign: (campaign: CampaignInfo) => void;
  cleanMode: boolean;
}

function getPresetValues(preset: CreateCampaignPreset, defaultPlantId: PlantId) {
  switch (preset) {
    case 'low_gpoa':
      return {
        plantId: defaultPlantId,
        name: `${defaultPlantId}_20260412_31m_Cloudy`,
        sensor: 'DJI_ZH20T' as CameraModel,
        altitude: 31,
        gPoa: 520,
        emissivity: 0.85,
        humidity: 72,
        reflectedTemp: 5.0,
        dewarpApplied: true,
        matchedPairs: 24,
        orphanFiles: 0,
      };
    case 'm2ea':
      return {
        plantId: 'BIM2' as PlantId,
        name: 'BIM2_20260412_31m_M2EA',
        sensor: 'DJI_M2EA' as CameraModel,
        altitude: 31,
        gPoa: 910,
        emissivity: 0.85,
        humidity: 66,
        reflectedTemp: 5.0,
        dewarpApplied: true,
        matchedPairs: 20,
        orphanFiles: 0,
      };
    case 'p1':
      return {
        plantId: 'BIM2' as PlantId,
        name: 'BIM2_20260412_50m_OrthoP1',
        sensor: 'DJI_P1' as CameraModel,
        altitude: 50,
        gPoa: 950,
        emissivity: 0.85,
        humidity: 65,
        reflectedTemp: 5.0,
        dewarpApplied: true,
        matchedPairs: 48,
        orphanFiles: 0,
      };
    case 'dewarp0':
      return {
        plantId: defaultPlantId,
        name: `${defaultPlantId}_20260412_35m_RawLens`,
        sensor: 'DJI_ZH20T' as CameraModel,
        altitude: 35,
        gPoa: 890,
        emissivity: 0.85,
        humidity: 68,
        reflectedTemp: 5.0,
        dewarpApplied: false,
        matchedPairs: 23,
        orphanFiles: 1,
      };
    default:
      return {
        plantId: defaultPlantId,
        name: `${defaultPlantId}_20260412_31m_Morning`,
        sensor: 'DJI_ZH20T' as CameraModel,
        altitude: 31,
        gPoa: 942,
        emissivity: 0.85,
        humidity: 70,
        reflectedTemp: 5.0,
        dewarpApplied: true,
        matchedPairs: 24,
        orphanFiles: 0,
      };
  }
}

export function CreateCampaignModal({
  defaultPlantId,
  initialPreset = 'normal',
  onClose,
  onCreateCampaign,
  cleanMode,
}: CreateCampaignModalProps) {
  const init = getPresetValues(initialPreset, defaultPlantId);
  const [plantId, setPlantId] = useState<PlantId>(init.plantId);
  const [name, setName] = useState(init.name);
  const [sensor, setSensor] = useState<CameraModel>(init.sensor);
  const [altitude, setAltitude] = useState<number>(init.altitude);
  const [gPoa, setGPoa] = useState<number>(init.gPoa);
  const [emissivity, setEmissivity] = useState<number>(init.emissivity);
  const [humidity, setHumidity] = useState<number>(init.humidity);
  const [reflectedTemp, setReflectedTemp] = useState<number>(init.reflectedTemp);
  const [dewarpApplied, setDewarpApplied] = useState<boolean>(init.dewarpApplied);
  const [matchedPairs, setMatchedPairs] = useState<number>(init.matchedPairs);
  const [orphanFiles, setOrphanFiles] = useState<number>(init.orphanFiles);
  const [activePreset, setActivePreset] = useState<CreateCampaignPreset>(initialPreset);

  const applyPreset = (p: CreateCampaignPreset) => {
    const vals = getPresetValues(p, defaultPlantId);
    setActivePreset(p);
    setPlantId(vals.plantId);
    setName(vals.name);
    setSensor(vals.sensor);
    setAltitude(vals.altitude);
    setGPoa(vals.gPoa);
    setEmissivity(vals.emissivity);
    setHumidity(vals.humidity);
    setReflectedTemp(vals.reflectedTemp);
    setDewarpApplied(vals.dewarpApplied);
    setMatchedPairs(vals.matchedPairs);
    setOrphanFiles(vals.orphanFiles);
  };

  const gsdInfo = computeThermalGsd(sensor, altitude);
  const cameraProfile = CAMERA_PROFILES[sensor];
  const isOrthoOnly = sensor === 'DJI_P1';
  const isLowIrradiance = gPoa < 600;
  const clampedSdkDistance = Math.min(altitude, 25.0);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const now = new Date();
    const dateLabel = `${String(now.getDate()).padStart(2, '0')}/${String(
      now.getMonth() + 1
    ).padStart(2, '0')}/${now.getFullYear()}`;

    const newCampaign: CampaignInfo = {
      id: `camp_${Date.now()}`,
      plantId,
      name: name.trim() || `${plantId}_${dateLabel}_${altitude}m`,
      dateLabel,
      flightIso: now.toISOString(),
      altitudeM: altitude,
      sensor,
      isLatest: true,
      status: isOrthoOnly ? 'Hoàn tất' : 'Đang chạy',
      gPoa,
      emissivity,
      humidity,
      reflectedTemp,
      ambientWind: '33.8 °C • 2.9 m/s',
      dewarpAppliedInCamera: dewarpApplied,
      coa3Count: isOrthoOnly ? 0 : 18,
      coa2Count: isOrthoOnly ? 0 : 42,
      pcaDistortedCount: PLANTS[plantId].pcaRecovered,
      faultCount: isOrthoOnly ? 0 : 60,
      rawDetectionsCount: isOrthoOnly ? 0 : 214,
      processedPairs: isOrthoOnly ? matchedPairs : 0,
      totalPairs: matchedPairs,
    };

    onCreateCampaign(newCampaign);
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-[680px] max-h-[92vh] bg-surface-container-low border border-outline-variant rounded-[6px] flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Modal Header */}
        <div className="px-5 py-3.5 border-b border-outline-variant flex items-center justify-between shrink-0">
          <div>
            <h2 className="text-id-md text-on-surface">
              Tạo Đợt bay Kiểm tra Mới (UC03)
            </h2>
            <p className="text-label-xs text-on-surface-muted mt-0.5">
              {cleanMode
                ? 'Khai báo thông số bay, kiểm chuẩn độ phân giải IEC và tải lên cặp ảnh quang học – nhiệt.'
                : 'Khai báo 4 tham số DJI Thermal SDK, kiểm chuẩn 5×5 px/cell (IEC A.1) và đối khớp _W.JPG / _T.JPG.'}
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

        {/* Quick Edge-Case Presets Bar */}
        <div className="px-5 py-2.5 bg-surface-dim border-b border-outline-variant flex flex-wrap items-center gap-1.5 shrink-0">
          <span className="text-label-xs text-on-surface-muted mr-1">
            Thử nhanh kịch bản:
          </span>
          {(
            [
              { id: 'normal', label: 'ZH20T 31m Chuẩn' },
              { id: 'low_gpoa', label: 'Bức xạ thấp 520 W/m²' },
              { id: 'm2ea', label: 'BIM2 M2EA 31m' },
              { id: 'p1', label: 'DJI_P1 Chỉ Ortho' },
              { id: 'dewarp0', label: 'DewarpFlag=0 & Ảnh lẻ' },
            ] as { id: CreateCampaignPreset; label: string }[]
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => applyPreset(item.id)}
              className={`h-6 px-2 rounded-[4px] text-label-xs border cursor-pointer transition-colors ${
                activePreset === item.id
                  ? 'bg-primary/15 border-primary text-on-surface font-medium'
                  : 'bg-surface-container border-outline-variant text-on-surface-variant hover:text-on-surface'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        {/* Modal Body */}
        <form onSubmit={handleSubmit} className="overflow-y-auto flex-1">
          <div className="p-5 space-y-4">
            {/* Row 1: Plant & Campaign Name */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-label-xs text-on-surface-variant block">
                  Nhà máy điện mặt trời
                </label>
                <select
                  value={plantId}
                  onChange={(e) => setPlantId(e.target.value as PlantId)}
                  className="w-full h-9 px-2.5 rounded-[4px] bg-surface-dim border border-outline-variant text-control-sm text-on-surface focus:border-primary focus:outline-none"
                >
                  {(Object.keys(PLANTS) as PlantId[]).map((pid) => (
                    <option key={pid} value={pid}>
                      {PLANTS[pid].code} • {PLANTS[pid].name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-label-xs text-on-surface-variant block">
                  Tên chiến dịch bay
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full h-9 px-2.5 rounded-[4px] bg-surface-dim border border-outline-variant text-control-sm text-on-surface font-mono focus:border-primary focus:outline-none"
                />
              </div>
            </div>

            {/* Row 2: Camera Profile & Flight Altitude */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-label-xs text-on-surface-variant block">
                  Cảm biến UAV (Camera Profile)
                </label>
                <select
                  value={sensor}
                  onChange={(e) => setSensor(e.target.value as CameraModel)}
                  className="w-full h-9 px-2.5 rounded-[4px] bg-surface-dim border border-outline-variant text-control-sm text-on-surface focus:border-primary focus:outline-none"
                >
                  <option value="DJI_ZH20T">
                    DJI Zenmuse H20T (f=13.5mm • 640×512)
                  </option>
                  <option value="DJI_M2EA">
                    DJI Mavic 2 Enterprise Adv. (f=9.0mm • 640×512)
                  </option>
                  <option value="DJI_P1">
                    DJI Zenmuse P1 (RGB Ortho Only • 8192×5460)
                  </option>
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-label-xs text-on-surface-variant block">
                  Độ cao bay AGL (mét)
                </label>
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    min={15}
                    max={120}
                    value={altitude}
                    onChange={(e) => setAltitude(Number(e.target.value) || 31)}
                    className="w-full h-9 px-2.5 rounded-[4px] bg-surface-dim border border-outline-variant text-control-sm text-on-surface font-mono tabular-mono focus:border-primary focus:outline-none"
                  />
                  <span className="text-mono-xs text-on-surface-muted whitespace-nowrap font-mono">
                    SDK ≤ {clampedSdkDistance.toFixed(1)}m
                  </span>
                </div>
              </div>
            </div>

            {/* Dynamic IEC GSD & Camera Capability Feedback Strip */}
            <div
              className={`p-3 rounded-[4px] border flex items-start gap-2.5 text-label-xs ${
                gsdInfo.status === 'PASS'
                  ? 'bg-coa1/10 border-coa1/40 text-coa1'
                  : gsdInfo.status === 'WARN'
                    ? 'bg-coa2/10 border-coa2/40 text-coa2'
                    : 'bg-primary/10 border-primary/40 text-primary'
              }`}
            >
              {gsdInfo.status === 'PASS' ? (
                <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              ) : gsdInfo.status === 'WARN' ? (
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              ) : (
                <Camera className="w-4 h-4 shrink-0 mt-0.5" />
              )}
              <div className="space-y-1">
                <div className="font-medium flex flex-wrap items-center gap-2">
                  <span>
                    {gsdInfo.gsdCm !== null
                      ? `GSD nhiệt: ${gsdInfo.gsdCm} cm/px • ${gsdInfo.note}`
                      : gsdInfo.note}
                  </span>
                </div>
                <div className="text-on-surface-variant leading-snug">
                  {cameraProfile.note}
                  {!isOrthoOnly && altitude > 25 && (
                    <span className="ml-1 font-mono text-on-surface-muted">
                      • Khóa khoảng cách DJI Thermal SDK = min({altitude}m, 25.0m) = 25.0m.
                    </span>
                  )}
                </div>
              </div>
            </div>

            {/* Row 3: 4 Physical Radiometric Parameters (IEC TS 62446-3 & DJI SDK) */}
            {!isOrthoOnly && (
              <div className="space-y-2.5 pt-1 border-t border-outline-variant">
                <div className="text-label-xs text-on-surface-muted uppercase tracking-wider">
                  4 Tham số bức xạ vật lý (IEC TS 62446-3)
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  <div className="space-y-1">
                    <label className="text-[11px] text-on-surface-variant block">
                      Bức xạ G_POA (W/m²)
                    </label>
                    <input
                      type="number"
                      min={100}
                      max={1400}
                      value={gPoa}
                      onChange={(e) => setGPoa(Number(e.target.value) || 0)}
                      className={`w-full h-8 px-2 rounded-[4px] bg-surface-dim border font-mono text-mono-sm tabular-mono focus:outline-none ${
                        isLowIrradiance
                          ? 'border-coa2 text-coa2'
                          : 'border-outline-variant text-on-surface focus:border-primary'
                      }`}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[11px] text-on-surface-variant block">
                      Độ phát xạ (ε)
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      min={0.5}
                      max={1.0}
                      value={emissivity}
                      onChange={(e) => setEmissivity(Number(e.target.value))}
                      className="w-full h-8 px-2 rounded-[4px] bg-surface-dim border border-outline-variant font-mono text-mono-sm text-on-surface tabular-mono focus:border-primary focus:outline-none"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[11px] text-on-surface-variant block">
                      Độ ẩm tương đối (%)
                    </label>
                    <input
                      type="number"
                      min={20}
                      max={100}
                      value={humidity}
                      onChange={(e) => setHumidity(Number(e.target.value))}
                      className="w-full h-8 px-2 rounded-[4px] bg-surface-dim border border-outline-variant font-mono text-mono-sm text-on-surface tabular-mono focus:border-primary focus:outline-none"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[11px] text-on-surface-variant block">
                      Nhiệt phản xạ (°C)
                    </label>
                    <input
                      type="number"
                      step="0.5"
                      min={-40}
                      max={60}
                      value={reflectedTemp}
                      onChange={(e) => setReflectedTemp(Number(e.target.value))}
                      className="w-full h-8 px-2 rounded-[4px] bg-surface-dim border border-outline-variant font-mono text-mono-sm text-on-surface tabular-mono focus:border-primary focus:outline-none"
                    />
                  </div>
                </div>

                {isLowIrradiance && (
                  <div className="p-2.5 rounded-[4px] bg-coa2/10 border border-coa2/40 text-label-xs text-coa2 flex items-start gap-2">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                    <span>
                      Cảnh báo: Dưới ngưỡng chuẩn IEC TS 62446-3 (600 W/m²). Hệ thống vẫn cho phép tạo đợt bay nhưng sẽ gắn nhãn cảnh báo và quy đổi ΔT về 1000 W/m².
                    </span>
                  </div>
                )}

                {/* DewarpFlag Selector (DATA_CONTRACT §2.2) */}
                <div className="flex items-center justify-between p-2.5 rounded-[4px] bg-surface-container border border-outline-variant text-label-xs">
                  <div className="flex items-center gap-2">
                    <Info className="w-3.5 h-3.5 text-primary shrink-0" />
                    <span className="text-on-surface">
                      {cleanMode
                        ? 'Khử méo ống kính quang học'
                        : 'XMP DewarpFlag (Nội tham số Camera)'}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setDewarpApplied((v) => !v)}
                    className={`px-2 py-1 rounded-[4px] border font-mono text-[11px] cursor-pointer ${
                      dewarpApplied
                        ? 'bg-coa1/10 border-coa1/40 text-coa1'
                        : 'bg-coa2/10 border-coa2/40 text-coa2'
                    }`}
                  >
                    {dewarpApplied
                      ? 'DewarpFlag = 1 (Đã khử trong camera)'
                      : 'DewarpFlag = 0 (Kích hoạt undistortPoints P=K)'}
                  </button>
                </div>
              </div>
            )}

            {/* Row 4: Paired Nadir File Upload Dropzone */}
            <div className="space-y-2 pt-1 border-t border-outline-variant">
              <div className="flex items-center justify-between">
                <span className="text-label-xs text-on-surface-muted uppercase tracking-wider">
                  {isOrthoOnly
                    ? 'Tệp ảnh RGB Trực giao (Module 1)'
                    : 'Đối khớp cặp ảnh Nadir (_W.JPG & _T.JPG)'}
                </span>
                {!isOrthoOnly && (
                  <button
                    type="button"
                    onClick={() => {
                      if (orphanFiles > 0) {
                        setOrphanFiles(0);
                        setMatchedPairs(24);
                      } else {
                        setOrphanFiles(1);
                        setMatchedPairs(23);
                      }
                    }}
                    className="text-label-xs text-primary hover:underline cursor-pointer"
                  >
                    {orphanFiles > 0
                      ? 'Bù đủ cặp ảnh'
                      : 'Thử trường hợp thiếu 1 ảnh _T.JPG'}
                  </button>
                )}
              </div>

              <div className="p-3.5 rounded-[4px] border border-dashed border-outline bg-surface-dim flex items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="w-8 h-8 rounded-[4px] bg-surface-container border border-outline-variant flex items-center justify-center shrink-0">
                    <Upload className="w-4 h-4 text-primary" />
                  </div>
                  <div>
                    <div className="text-control-sm text-on-surface font-medium tabular-mono">
                      {isOrthoOnly
                        ? `Đã chọn ${matchedPairs} ảnh RGB P1 (8192×5460)`
                        : `Khớp cặp hợp lệ: ${matchedPairs}/24 cặp (_W.JPG + _T.JPG)`}
                    </div>
                    <div className="text-label-xs text-on-surface-muted mt-0.5">
                      {isOrthoOnly
                        ? 'Dữ liệu chỉ chuyển sang quy trình tạo bản đồ nền PMTiles (Module 1).'
                        : orphanFiles > 0
                          ? `Cảnh báo: ${orphanFiles} ảnh lẻ DJI_0019_W.JPG bị thiếu ảnh nhiệt _T.JPG đi kèm (sẽ tự động bỏ qua khi đẩy Redis).`
                          : 'Tất cả cặp ảnh trùng khớp dấu thời gian EXIF & dải bay strip_id.'}
                    </div>
                  </div>
                </div>
                <span
                  className={`px-2 py-0.5 rounded-[2px] text-[11px] font-mono shrink-0 ${
                    orphanFiles > 0
                      ? 'bg-coa2/15 text-coa2'
                      : 'bg-coa1/15 text-coa1'
                  }`}
                >
                  {orphanFiles > 0 ? `${orphanFiles} ảnh lẻ` : 'Hợp lệ'}
                </span>
              </div>
            </div>
          </div>

          {/* Modal Footer (Single Primary CTA) */}
          <div className="px-5 py-3 border-t border-outline-variant bg-surface-container-low flex items-center justify-between gap-3">
            <div className="text-label-xs text-on-surface-muted font-mono">
              {isOrthoOnly
                ? 'Không đẩy vào hàng đợi lỗi nhiệt Module 2'
                : `Đẩy ${matchedPairs} cặp ảnh vào hàng đợi xử lý dải bay`}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="h-8 px-3.5 rounded-[4px] bg-surface-container border border-outline-variant text-control-sm text-on-surface hover:bg-surface-container-high cursor-pointer"
              >
                Hủy
              </button>
              <button
                type="submit"
                className="h-8 px-4 rounded-[4px] bg-primary hover:bg-primary-hover text-white text-control-sm font-medium cursor-pointer transition-colors"
              >
                {isOrthoOnly
                  ? 'Lưu vào kho Ortho (Module 1)'
                  : 'Khởi chạy phân tích AI'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
