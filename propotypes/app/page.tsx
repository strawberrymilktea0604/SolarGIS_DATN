'use client';

import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  PLANTS,
  PlantId,
  TabId,
  StatusFilter,
  SystemUiState,
  INITIAL_CAMPAIGNS,
  INITIAL_MODULES,
  CampaignInfo,
  PvModule,
  ScenarioActionId,
} from '@/lib/solargis-data';
import { TopCommandBar } from '@/components/TopCommandBar';
import { LeftIconRail } from '@/components/LeftIconRail';
import {
  LeftContextPanel,
  SlaMetrics,
  Uc02RecoveryPhase,
} from '@/components/LeftContextPanel';
import { WebGisMapCanvas } from '@/components/WebGisMapCanvas';
import { RightInspectorDrawer } from '@/components/RightInspectorDrawer';
import {
  CreateCampaignModal,
  CreateCampaignPreset,
} from '@/components/CreateCampaignModal';
import { IecReportModal } from '@/components/IecReportModal';
import { UcWalkthroughDrawer } from '@/components/UcWalkthroughDrawer';

const INITIAL_SSE_EVENTS: {
  moduleId: string;
  mvtId: number;
  label: string;
  fault: string;
  coa: 2 | 3;
  time: string;
}[] = [
  {
    moduleId: 'tn19_block1_string4_00458',
    mvtId: 14829,
    label: 'B1 / S04 • ΔT +24.6°C',
    fault: 'SingleHotSpot',
    coa: 3,
    time: '14:12:04',
  },
  {
    moduleId: 'tn19_b3_s01_01204',
    mvtId: 19884,
    label: 'B3 / S01 • ΔT +23.5°C',
    fault: 'Bypass',
    coa: 3,
    time: '14:11:58',
  },
  {
    moduleId: 'tn19_b2_s11_01102',
    mvtId: 18412,
    label: 'B2 / S11 • ΔT +14.2°C',
    fault: 'MultiHotSpot',
    coa: 2,
    time: '14:11:51',
  },
  {
    moduleId: 'tn19_b2_s07_00814',
    mvtId: 16307,
    label: 'B2 / S07 • ΔT +11.4°C',
    fault: 'ModuleOpenCircuit',
    coa: 3,
    time: '14:11:44',
  },
  {
    moduleId: 'tn19_b4_s02_02391',
    mvtId: 24109,
    label: 'B4 / S02 • ΔT +18.9°C',
    fault: 'SingleHotSpot',
    coa: 2,
    time: '14:11:37',
  },
];

export default function SolarGisPortalPage() {
  const [selectedPlantId, setSelectedPlantId] = useState<PlantId>('TN19');
  const [activeTab, setActiveTab] = useState<TabId>('overview');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  const [campaigns, setCampaigns] = useState<CampaignInfo[]>(INITIAL_CAMPAIGNS);
  const [activeCampaignId, setActiveCampaignId] = useState<string>('latest');
  const [modules, setModules] = useState<PvModule[]>(INITIAL_MODULES);
  const [selectedModuleId, setSelectedModuleId] = useState<string | null>(
    'tn19_block1_string4_00458'
  );

  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [selectedBlockId, setSelectedBlockId] = useState<string | null>(null);
  const [zoomLevel, setZoomLevel] = useState<number>(18.5);

  // UC05 QC Neighbor Pick Mode & Trigger feedback
  const [qcNeighborPickMode, setQcNeighborPickMode] = useState(false);
  const [pickedNeighborId, setPickedNeighborId] = useState<string | null>(null);
  const [lastTriggerFeedback, setLastTriggerFeedback] = useState<string | null>(null);

  // UC04 SSE Live Progress & Old-Flight Trigger Test
  const [sseRunning, setSseRunning] = useState(false);
  const [recentSseEvents, setRecentSseEvents] = useState(INITIAL_SSE_EVENTS);
  const [oldFlightTriggerResult, setOldFlightTriggerResult] = useState<string | null>(
    null
  );

  // UC02 Ortho Recovery Animation
  const [uc02RecoveryPhase, setUc02RecoveryPhase] =
    useState<Uc02RecoveryPhase>('idle');
  const uc02TimersRef = useRef<number[]>([]);

  // Modals, UC Walkthrough Drawer & Global Modes
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [createModalPreset, setCreateModalPreset] =
    useState<CreateCampaignPreset>('normal');
  const [showReportModal, setShowReportModal] = useState(false);
  const [showUcGuide, setShowUcGuide] = useState(false);
  const [lastScenarioFeedback, setLastScenarioFeedback] = useState<string | null>(
    null
  );
  const [systemUiState, setSystemUiState] = useState<SystemUiState>('loaded');
  const [cleanMode, setCleanMode] = useState(false);

  // Tab 4 SLA Sandbox Metrics
  const [slaMetrics, setSlaMetrics] = useState<SlaMetrics>({
    mvtLatencyMs: 6.4,
    wasmFilterMs: 0.72,
    featureStateBatchMs: 3.8,
    ghostLeaks: 0,
    e2eProgress: 0,
    e2eRunning: false,
    lastActionNote: 'Sẵn sàng kiểm chứng O(1) setFeatureState & 0% Ghost State.',
  });

  const plant = PLANTS[selectedPlantId];
  const activeCampaign =
    campaigns.find((c) => c.id === activeCampaignId) || campaigns[0];
  const selectedModule =
    modules.find((m) => m.moduleId === selectedModuleId) || null;
  const pendingQcCount = modules.filter(
    (m) => m.qcStatus === 'PENDING_QC'
  ).length;

  // Global Keyboard Shortcuts: Alt+P (Clean Presentation Mode), [ (Toggle Sidebar), Esc (Close drawers/modals)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isInput =
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT');

      if (e.altKey && e.key.toLowerCase() === 'p') {
        e.preventDefault();
        setCleanMode((v) => !v);
        return;
      }

      if (e.key === 'Escape') {
        if (showCreateModal) setShowCreateModal(false);
        else if (showReportModal) setShowReportModal(false);
        else if (showUcGuide) setShowUcGuide(false);
        else if (qcNeighborPickMode) setQcNeighborPickMode(false);
        else if (selectedModuleId) setSelectedModuleId(null);
        return;
      }

      if (!isInput && e.key === '[') {
        e.preventDefault();
        setSidebarCollapsed((v) => !v);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [showCreateModal, showReportModal, showUcGuide, qcNeighborPickMode, selectedModuleId]);

  // UC04 Live SSE Progression Effect
  useEffect(() => {
    if (!sseRunning) return;
    const timer = window.setInterval(() => {
      setCampaigns((prev) =>
        prev.map((c) => {
          if (c.id !== activeCampaignId) return c;
          if (c.processedPairs >= c.totalPairs) {
            setSseRunning(false);
            return { ...c, status: 'Hoàn tất' };
          }
          const nextPairs = c.processedPairs + 1;
          const isDone = nextPairs >= c.totalPairs;
          if (isDone) setSseRunning(false);
          return {
            ...c,
            processedPairs: nextPairs,
            rawDetectionsCount: c.rawDetectionsCount + 6,
            faultCount: c.faultCount + (nextPairs % 2 === 0 ? 1 : 0),
            status: isDone ? 'Hoàn tất' : 'Đang chạy',
          };
        })
      );

      setRecentSseEvents((prev) => {
        const now = new Date();
        const ts = `${String(now.getHours()).padStart(2, '0')}:${String(
          now.getMinutes()
        ).padStart(2, '0')}:${String(now.getSeconds()).padStart(2, '0')}`;
        const pool = [
          {
            moduleId: 'tn19_b3_s02_01249',
            mvtId: 19929,
            label: 'B3 / S02 • Đồng thuận 4 góc nhìn',
            fault: 'MultiHotSpot',
            coa: 2 as const,
            time: ts,
          },
          {
            moduleId: 'tn19_b2_s07_00812',
            mvtId: 16305,
            label: 'B2 / S07 • Đã khử trùng lặp 3 ảnh',
            fault: 'Bypass',
            coa: 3 as const,
            time: ts,
          },
          {
            moduleId: 'tn19_block1_string4_00458',
            mvtId: 14829,
            label: 'B1 / S04 • ΔT +24.6°C',
            fault: 'SingleHotSpot',
            coa: 3 as const,
            time: ts,
          },
        ];
        const nextEv = pool[Math.floor(Math.random() * pool.length)];
        return [nextEv, ...prev.slice(0, 4)];
      });

      setSlaMetrics((prev) => ({
        ...prev,
        mvtLatencyMs: Number((5.8 + Math.random() * 1.4).toFixed(1)),
      }));
    }, 1100);

    return () => window.clearInterval(timer);
  }, [sseRunning, activeCampaignId]);

  // Cleanup UC02 timers on unmount
  useEffect(() => {
    return () => {
      uc02TimersRef.current.forEach((id) => window.clearTimeout(id));
    };
  }, []);

  const handleSelectPlant = useCallback((pid: PlantId) => {
    setSelectedPlantId(pid);
    setSelectedBlockId(null);
    setStatusFilter('all');
    setSystemUiState('loaded');
    setSlaMetrics((prev) => ({
      ...prev,
      mvtLatencyMs: Number((5.9 + Math.random() * 1.5).toFixed(1)),
      lastActionNote: `Đã nạp bản đồ ${PLANTS[pid].name} (${PLANTS[pid].totalModules.toLocaleString('de-DE')} tấm).`,
    }));
  }, []);

  const handleSelectCampaign = useCallback(
    (id: string) => {
      setActiveCampaignId(id);
      setQcNeighborPickMode(false);
      setPickedNeighborId(null);
      const target = campaigns.find((c) => c.id === id);
      if (target && !target.isLatest) {
        setSseRunning(false);
        setSlaMetrics((prev) => ({
          ...prev,
          ghostLeaks: 0,
          featureStateBatchMs: 2.4,
          lastActionNote: `UC06: Đã gọi removeFeatureState() và nạp snapshot ${target.dateLabel} (0% Ghost State).`,
        }));
      }
    },
    [campaigns]
  );

  const handleSelectModule = useCallback(
    (moduleId: string, zoomTo21 = false) => {
      setSelectedModuleId(moduleId);
      setPickedNeighborId(null);
      setLastTriggerFeedback(null);
      if (zoomTo21) {
        setZoomLevel(21.0);
        setQcNeighborPickMode(true);
      } else {
        setQcNeighborPickMode(false);
      }
    },
    []
  );

  const handleChangeStatusFilter = useCallback((f: StatusFilter) => {
    setStatusFilter(f);
    setSlaMetrics((prev) => ({
      ...prev,
      wasmFilterMs: Number((0.45 + Math.random() * 0.45).toFixed(2)),
    }));
  }, []);

  const handleSearchSubmit = useCallback(
    (q: string) => {
      const cleaned = q.trim().toLowerCase().replace(/^#/, '');
      if (!cleaned) return;
      const found = modules.find(
        (m) =>
          String(m.mvtId) === cleaned ||
          m.moduleId.toLowerCase().includes(cleaned) ||
          m.topologyLabel.toLowerCase().includes(cleaned)
      );
      if (found) {
        setSelectedModuleId(found.moduleId);
        setZoomLevel(20.5);
        setSystemUiState('loaded');
      }
    },
    [modules]
  );

  // UC05: Human-in-the-Loop QC Action with real OLD & NEW PostGIS Trigger simulation
  const handleQcAction = useCallback(
    (
      moduleId: string,
      action: 'HUMAN_CONFIRMED' | 'HUMAN_CORRECTED' | 'QC_REJECTED',
      targetNeighbor?: string,
      note?: string
    ) => {
      const sourceMod = modules.find((m) => m.moduleId === moduleId);
      if (!sourceMod) return;

      const targetMvtNum = targetNeighbor
        ? Number(targetNeighbor.replace('#', ''))
        : sourceMod.neighborMvtIds[1];

      setModules((prev) =>
        prev.map((m) => {
          if (action === 'HUMAN_CONFIRMED' && m.moduleId === moduleId) {
            return {
              ...m,
              qcStatus: 'HUMAN_CONFIRMED',
              qcNote: note || 'Đã xác nhận đúng vị trí tấm pin',
            };
          }
          if (action === 'QC_REJECTED' && m.moduleId === moduleId) {
            return {
              ...m,
              coa: 1,
              faultType: 'NORMAL',
              priority: 'NONE',
              deltaT: 1.2,
              deltaTNorm: 1.3,
              tMax: Number((m.tMedian + 1.2).toFixed(1)),
              qcStatus: 'QC_REJECTED',
              qcNote: note || 'Báo động giả (bóng râm / phản xạ)',
            };
          }
          if (action === 'HUMAN_CORRECTED') {
            // Revert OLD module to Healthy CoA 1
            if (m.moduleId === moduleId) {
              return {
                ...m,
                coa: 1,
                faultType: 'NORMAL',
                priority: 'NONE',
                deltaT: 1.1,
                deltaTNorm: 1.2,
                tMax: Number((m.tMedian + 1.1).toFixed(1)),
                qcStatus: 'HUMAN_CORRECTED',
                qcNote: `Đã chuyển lỗi sang #${targetMvtNum}`,
              };
            }
            // Elevate NEW neighbor module to the source fault's CoA & thermal profile
            if (m.mvtId === targetMvtNum) {
              return {
                ...m,
                coa: sourceMod.coa,
                faultType: sourceMod.faultType,
                priority: sourceMod.priority,
                tMax: sourceMod.tMax,
                deltaT: sourceMod.deltaT,
                deltaTNorm: sourceMod.deltaTNorm,
                qcStatus: 'HUMAN_CONFIRMED',
                qcNote: `Nhận chuyển gán từ #${sourceMod.mvtId}`,
              };
            }
          }
          return m;
        })
      );

      setQcNeighborPickMode(false);
      setPickedNeighborId(null);

      if (action === 'HUMAN_CONFIRMED') {
        setLastTriggerFeedback(
          `Đã xác nhận #${sourceMod.mvtId} (HUMAN_CONFIRMED). Trạng thái giữ nguyên CoA ${sourceMod.coa}.`
        );
      } else if (action === 'QC_REJECTED') {
        setLastTriggerFeedback(
          `Trigger PostGIS đã tính lại #${sourceMod.mvtId}: chuyển về Bình thường (CoA 1 • Màu xanh) sau khi bác bỏ (QC_REJECTED).`
        );
      } else {
        setLastTriggerFeedback(
          `Trigger PostGIS đã cập nhật đồng thời 2 tấm: OLD #${sourceMod.mvtId} → Xanh (CoA 1) & NEW #${targetMvtNum} → CoA ${sourceMod.coa} (${sourceMod.faultType}).`
        );
      }
    },
    [modules]
  );

  const handleResetQcSamples = useCallback(() => {
    setModules(INITIAL_MODULES);
    setSelectedModuleId('tn19_block1_string4_00458');
    setLastTriggerFeedback('Đã khôi phục 3 ca hậu kiểm QC mẫu.');
  }, []);

  // UC02: Animated Ortho Grid Recovery
  const handleRunUc02Recovery = useCallback(() => {
    uc02TimersRef.current.forEach((id) => window.clearTimeout(id));
    uc02TimersRef.current = [];
    setSystemUiState('loaded');
    setActiveCampaignId('latest');
    setStatusFilter('all');
    setUc02RecoveryPhase('gap');

    const t1 = window.setTimeout(() => {
      setUc02RecoveryPhase('recovering');
    }, 1200);
    const t2 = window.setTimeout(() => {
      setUc02RecoveryPhase('restored');
    }, 2600);
    const t3 = window.setTimeout(() => {
      setUc02RecoveryPhase('idle');
    }, 5200);
    uc02TimersRef.current = [t1, t2, t3];
  }, []);

  // UC04: Historical Re-upload Trigger Safety Check
  const handleTestOldFlightTrigger = useCallback(() => {
    setOldFlightTriggerResult(
      'Kiểm chứng thành công: Đã chèn bản ghi đợt bay cũ (18/03/2026) vào module_inspection_logs. Vì flight_date < MAX(flight_date), Trigger ĐÃ CHẶN ghi đè lên trạng thái hiện hành (solar_modules).'
    );
  }, []);

  const handleCreateCampaign = useCallback((newCamp: CampaignInfo) => {
    setCampaigns((prev) => [
      newCamp,
      ...prev.map((c) => ({ ...c, isLatest: false })),
    ]);
    setSelectedPlantId(newCamp.plantId);
    setActiveCampaignId(newCamp.id);
    setShowCreateModal(false);
    setActiveTab('pipeline');
    setSystemUiState('loaded');
    if (newCamp.sensor !== 'DJI_P1') {
      setSseRunning(true);
    } else {
      setSseRunning(false);
    }
  }, []);

  // Tab 4 SLA Sandbox actions
  const handleRunStress120 = useCallback(() => {
    setSlaMetrics((prev) => ({
      ...prev,
      featureStateBatchMs: Number((2.9 + Math.random() * 1.4).toFixed(1)),
      mvtLatencyMs: Number((5.9 + Math.random() * 0.9).toFixed(1)),
      lastActionNote:
        'Đã nạp đồng loạt 120 trạng thái setFeatureState trong < 5 ms (60 FPS ổn định, 0 lần tải lại MVT).',
    }));
  }, []);

  const handleRunClearGhost = useCallback(() => {
    setSlaMetrics((prev) => ({
      ...prev,
      ghostLeaks: 0,
      featureStateBatchMs: 1.8,
      lastActionNote:
        'Đã thực thi map.removeFeatureState(): 0% Ghost State rò rỉ giữa các chiến dịch bay.',
    }));
  }, []);

  const handleRunMockE2e = useCallback(() => {
    if (slaMetrics.e2eRunning) return;
    setSlaMetrics((prev) => ({
      ...prev,
      e2eRunning: true,
      e2eProgress: 0,
      lastActionNote: 'Đang chạy chuỗi E2E 10 cặp ảnh liên tiếp qua Redis → Worker → SSE...',
    }));
    let count = 0;
    const interval = window.setInterval(() => {
      count += 1;
      setSlaMetrics((prev) => ({
        ...prev,
        e2eProgress: count,
        e2eRunning: count < 10,
        lastActionNote:
          count < 10
            ? `Đang giải mã 16-bit & neo dải bay cặp ${count}/10...`
            : 'Hoàn tất Mock E2E 10/10 cặp ảnh: 100% khớp mã tấm pin, SLA đạt chuẩn.',
      }));
      if (count >= 10) window.clearInterval(interval);
    }, 320);
  }, [slaMetrics.e2eRunning]);

  // Interactive Walkthrough Handler for all 21 UC01–UC07 scenarios
  const handleRunScenario = useCallback(
    (id: ScenarioActionId) => {
      setSystemUiState('loaded');
      switch (id) {
        case 'uc01_tn19_overview':
          setSelectedPlantId('TN19');
          setActiveCampaignId('latest');
          setActiveTab('overview');
          setStatusFilter('all');
          setSelectedBlockId(null);
          setSelectedModuleId('tn19_block1_string4_00458');
          setZoomLevel(18.5);
          setQcNeighborPickMode(false);
          setLastScenarioFeedback(
            'UC01: Đã chuyển về nhà máy Thuận Nam 19 (36.739 tấm) và mở hồ sơ tấm lỗi #14829.'
          );
          break;
        case 'uc01_bim2_switch':
          setSelectedPlantId('BIM2');
          setActiveCampaignId('latest');
          setActiveTab('overview');
          setStatusFilter('all');
          setLastScenarioFeedback(
            'UC01: Đã đổi sang nhà máy BIM 2 (21.418 tấm) — tổ hợp đặc biệt DJI_M2EA + DJI_P1.'
          );
          break;
        case 'uc01_filter_coa3':
          setActiveTab('overview');
          setActiveCampaignId('latest');
          handleChangeStatusFilter('coa3');
          setLastScenarioFeedback(
            'UC01: Đã kích hoạt lọc WASM chỉ giữ lại các tấm lỗi nghiêm trọng CoA 3.'
          );
          break;
        case 'uc01_filter_pca':
          setActiveTab('overview');
          setActiveCampaignId('latest');
          handleChangeStatusFilter('pca');
          setLastScenarioFeedback(
            'UC01: Đã lọc nổi bật nhóm tấm pin vùng méo ảnh trực giao được khôi phục (is_distorted_recovered = TRUE).'
          );
          break;
        case 'uc02_ortho_recovery':
          setActiveTab('pipeline');
          setShowUcGuide(false);
          handleRunUc02Recovery();
          setLastScenarioFeedback(
            'UC02: Đang chạy hoạt ảnh ẩn lỗ khuyết seamline và điền bù tự động +195 tấm pin trên bản đồ.'
          );
          break;
        case 'uc03_normal_zh20t':
          setCreateModalPreset('normal');
          setShowCreateModal(true);
          setLastScenarioFeedback(
            'UC03: Mở hộp thoại Tạo đợt bay với cấu hình chuẩn ZH20T 31m • 942 W/m² (Đạt 5,7×5,7 px/cell).'
          );
          break;
        case 'uc03_low_gpoa':
          setCreateModalPreset('low_gpoa');
          setShowCreateModal(true);
          setLastScenarioFeedback(
            'UC03: Mở hộp thoại với bức xạ thấp 520 W/m² — quan sát viền cảnh báo IEC TS 62446-3.'
          );
          break;
        case 'uc03_m2ea_spotsize':
          setCreateModalPreset('m2ea');
          setShowCreateModal(true);
          setLastScenarioFeedback(
            'UC03: Mở hộp thoại với DJI_M2EA ở 31m — hệ thống tự tính GSD 4,13 cm/px và cảnh báo Spot-Size Effect.'
          );
          break;
        case 'uc03_p1_ortho_only':
          setCreateModalPreset('p1');
          setShowCreateModal(true);
          setLastScenarioFeedback(
            'UC03: Mở hộp thoại với DJI_P1 — hệ thống tự động chặn luồng AI nhiệt và chuyển sang kho Ortho Module 1.'
          );
          break;
        case 'uc04_sse_stream':
          setActiveTab('pipeline');
          setActiveCampaignId('latest');
          setCampaigns((prev) =>
            prev.map((c) =>
              c.id === 'latest'
                ? { ...c, processedPairs: 18, status: 'Đang chạy' }
                : c
            )
          );
          setSseRunning(true);
          setLastScenarioFeedback(
            'UC04: Đã bật luồng cập nhật SSE trực tiếp (18/24 → 24/24 cặp ảnh) ở Tab 2.'
          );
          break;
        case 'uc04_trigger_old_flight':
          setActiveTab('pipeline');
          handleTestOldFlightTrigger();
          setLastScenarioFeedback(
            'UC04: Đã kiểm chứng an toàn Trigger khi nạp chèn dữ liệu đợt bay cũ — không ghi đè sức khỏe hiện hành.'
          );
          break;
        case 'uc05_qc_queue':
          setActiveTab('qc');
          setActiveCampaignId('latest');
          setModules(INITIAL_MODULES);
          handleSelectModule('tn19_block1_string4_00458', true);
          setShowUcGuide(false);
          setLastScenarioFeedback(
            'UC05: Đã mở Hàng đợi QC và phóng to z21 vào ca #14829 (Margin 0.11 < 0.15).'
          );
          break;
        case 'uc05_qc_pick_neighbor':
          setActiveTab('qc');
          setActiveCampaignId('latest');
          setModules(INITIAL_MODULES);
          handleSelectModule('tn19_block1_string4_00458', true);
          setPickedNeighborId('#14830');
          setShowUcGuide(false);
          setLastScenarioFeedback(
            'UC05: Đã chọn sẵn tấm kế cận #14830 — hãy nhấn "Gán kế cận" ở bảng phải để thấy #14829 về Xanh và #14830 chuyển Đỏ!'
          );
          break;
        case 'uc06_historical_1803':
          handleSelectCampaign('hist1');
          setSelectedModuleId('tn19_block1_string4_00458');
          setLastScenarioFeedback(
            'UC06: Đã chuyển về lịch sử 18/03/2026 — tấm #14829 sạch lỗi về màu Xanh (chứng minh 0% Ghost State).'
          );
          break;
        case 'uc06_historical_low_gpoa':
          handleSelectCampaign('hist2');
          setSelectedModuleId('tn19_b2_s07_00812');
          setLastScenarioFeedback(
            'UC06: Đã chuyển về lịch sử 02/02/2026 (42m • 540 W/m²) — hiển thị đồng thời Chế độ lịch sử và Cảnh báo bức xạ thấp.'
          );
          break;
        case 'uc06_return_latest':
          handleSelectCampaign('latest');
          setLastScenarioFeedback(
            'UC06: Đã quay về đợt bay mới nhất 11/04/2026.'
          );
          break;
        case 'uc07_open_report':
          setShowReportModal(true);
          setLastScenarioFeedback(
            'UC07: Đã mở hộp thoại Xuất Biên bản IEC TS 62446-3 (hỗ trợ tải PDF, CSV, GeoJSON thật).'
          );
          break;
        case 'sla_stress_120':
          setActiveTab('sla');
          handleRunStress120();
          setLastScenarioFeedback(
            'SLA Sandbox: Đã chuyển sang Tab 4 và chạy kiểm tải 120 mẫu setFeatureState O(1).'
          );
          break;
        case 'state_skeleton':
          setSystemUiState('loading');
          setShowUcGuide(false);
          setLastScenarioFeedback(
            'UI State 2/4: Đang hiển thị trạng thái Loading Skeleton (không vòng xoay lớn).'
          );
          break;
        case 'state_degraded':
          setSystemUiState('error');
          setShowUcGuide(false);
          setLastScenarioFeedback(
            'UI State 4/4: Đang mô phỏng mất kết nối máy chủ Tile (Degraded) kèm nút khôi phục.'
          );
          break;
        case 'toggle_clean_mode':
          setCleanMode((v) => !v);
          setLastScenarioFeedback(
            'Đã chuyển đổi Chế độ Trình bày Slide Mở đầu (Alt+P).'
          );
          break;
      }
    },
    [
      handleChangeStatusFilter,
      handleRunUc02Recovery,
      handleTestOldFlightTrigger,
      handleSelectModule,
      handleSelectCampaign,
      handleRunStress120,
    ]
  );

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-surface-dim text-on-surface">
      {/* Tier 0: Top Command Bar */}
      <TopCommandBar
        selectedPlantId={selectedPlantId}
        onSelectPlant={handleSelectPlant}
        campaigns={campaigns}
        activeCampaignId={activeCampaignId}
        onSelectCampaign={handleSelectCampaign}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        onSearchSubmit={handleSearchSubmit}
        onOpenReportModal={() => setShowReportModal(true)}
        onOpenCreateCampaignModal={() => {
          setCreateModalPreset('normal');
          setShowCreateModal(true);
        }}
        mvtLatencyMs={slaMetrics.mvtLatencyMs}
        systemUiState={systemUiState}
        onRecoverFromError={() => setSystemUiState('loaded')}
        cleanMode={cleanMode}
      />

      {/* Main Workspace */}
      <div className="flex-1 flex min-h-0 overflow-hidden relative">
        {/* Tier 1: Left Icon Rail */}
        <LeftIconRail
          activeTab={activeTab}
          onSelectTab={setActiveTab}
          sidebarCollapsed={sidebarCollapsed}
          onToggleSidebar={() => setSidebarCollapsed((v) => !v)}
          pendingQcCount={pendingQcCount}
          showUcGuide={showUcGuide}
          onToggleUcGuide={() => setShowUcGuide((v) => !v)}
          cleanMode={cleanMode}
          onToggleCleanMode={() => setCleanMode((v) => !v)}
        />

        {/* Tier 2: Left Context Panel (Collapsible) */}
        {!sidebarCollapsed && (
          <LeftContextPanel
            activeTab={activeTab}
            plant={plant}
            campaigns={campaigns}
            activeCampaign={activeCampaign}
            onSelectCampaign={handleSelectCampaign}
            modules={modules}
            selectedModuleId={selectedModuleId}
            onSelectModule={handleSelectModule}
            statusFilter={statusFilter}
            onChangeStatusFilter={handleChangeStatusFilter}
            selectedBlockId={selectedBlockId}
            onSelectBlock={setSelectedBlockId}
            sseRunning={sseRunning}
            onToggleSse={() => setSseRunning((v) => !v)}
            onReplaySse={() => {
              setCampaigns((prev) =>
                prev.map((c) =>
                  c.id === activeCampaignId
                    ? { ...c, processedPairs: 18, status: 'Đang chạy' }
                    : c
                )
              );
              setSseRunning(true);
            }}
            recentSseEvents={recentSseEvents}
            onTestOldFlightTrigger={handleTestOldFlightTrigger}
            oldFlightTriggerResult={oldFlightTriggerResult}
            uc02RecoveryPhase={uc02RecoveryPhase}
            onRunUc02Recovery={handleRunUc02Recovery}
            onResetQcSamples={handleResetQcSamples}
            slaMetrics={slaMetrics}
            onRunStress120={handleRunStress120}
            onRunClearGhost={handleRunClearGhost}
            onRunMockE2e={handleRunMockE2e}
            systemUiState={systemUiState}
            onChangeSystemUiState={setSystemUiState}
            cleanMode={cleanMode}
            onToggleCleanMode={() => setCleanMode((v) => !v)}
            onOpenUcGuide={() => setShowUcGuide(true)}
          />
        )}

        {/* Tier 3: WebGIS Map Viewport Canvas */}
        <WebGisMapCanvas
          plant={plant}
          activeCampaign={activeCampaign}
          modules={modules}
          selectedModuleId={selectedModuleId}
          onSelectModule={(id) => handleSelectModule(id, false)}
          statusFilter={statusFilter}
          selectedBlockId={selectedBlockId}
          zoomLevel={zoomLevel}
          onZoomChange={setZoomLevel}
          qcNeighborPickMode={qcNeighborPickMode}
          pickedNeighborId={pickedNeighborId}
          onPickNeighbor={(neighborLabel) => setPickedNeighborId(neighborLabel)}
          sseRunning={sseRunning}
          onReturnToLatest={() => handleSelectCampaign('latest')}
          mvtLatencyMs={slaMetrics.mvtLatencyMs}
          wasmFilterMs={slaMetrics.wasmFilterMs}
          uc02RecoveryPhase={uc02RecoveryPhase}
          systemUiState={systemUiState}
          onRecoverFromError={() => setSystemUiState('loaded')}
          cleanMode={cleanMode}
        />

        {/* Tier 4: Right Module Inspector Drawer */}
        {selectedModule && systemUiState === 'loaded' && (
          <RightInspectorDrawer
            module={selectedModule}
            activeCampaign={activeCampaign}
            onClose={() => {
              setSelectedModuleId(null);
              setQcNeighborPickMode(false);
            }}
            qcNeighborPickMode={qcNeighborPickMode}
            pickedNeighborId={pickedNeighborId}
            onToggleNeighborPickMode={() => {
              setQcNeighborPickMode((v) => {
                const next = !v;
                if (next) setZoomLevel(21.0);
                return next;
              });
            }}
            onQcAction={handleQcAction}
            lastTriggerFeedback={lastTriggerFeedback}
            cleanMode={cleanMode}
          />
        )}

        {/* Interactive UC01-UC07 Walkthrough & Edge-Case Simulator Drawer */}
        {showUcGuide && (
          <UcWalkthroughDrawer
            onClose={() => setShowUcGuide(false)}
            onRunScenario={handleRunScenario}
            lastScenarioFeedback={lastScenarioFeedback}
            cleanMode={cleanMode}
            onToggleCleanMode={() => setCleanMode((v) => !v)}
          />
        )}
      </div>

      {/* UC03 Modal: Create New Flight Campaign */}
      {showCreateModal && (
        <CreateCampaignModal
          defaultPlantId={selectedPlantId}
          initialPreset={createModalPreset}
          onClose={() => setShowCreateModal(false)}
          onCreateCampaign={handleCreateCampaign}
          cleanMode={cleanMode}
        />
      )}

      {/* UC07 Modal: IEC TS 62446-3 Report Preview & Export */}
      {showReportModal && (
        <IecReportModal
          plant={plant}
          campaign={activeCampaign}
          modules={modules}
          onClose={() => setShowReportModal(false)}
          cleanMode={cleanMode}
        />
      )}
    </div>
  );
}
