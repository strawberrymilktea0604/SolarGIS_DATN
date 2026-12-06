'use client';

import React, { useState } from 'react';
import {
  X,
  Play,
  ArrowRight,
  Database,
  User,
  Presentation,
  CheckCircle2,
} from 'lucide-react';
import { UC_GUIDES, ScenarioActionId } from '@/lib/solargis-data';

interface UcWalkthroughDrawerProps {
  onClose: () => void;
  onRunScenario: (id: ScenarioActionId) => void;
  lastScenarioFeedback: string | null;
  cleanMode: boolean;
  onToggleCleanMode: () => void;
}

export function UcWalkthroughDrawer({
  onClose,
  onRunScenario,
  lastScenarioFeedback,
  cleanMode,
  onToggleCleanMode,
}: UcWalkthroughDrawerProps) {
  const [selectedCode, setSelectedCode] = useState<string>('UC01');
  const activeGuide =
    UC_GUIDES.find((g) => g.code === selectedCode) || UC_GUIDES[0];

  return (
    <aside
      aria-label="Diễn giải và mô phỏng UC01-UC07"
      className="fixed top-[52px] bottom-0 left-[52px] w-[420px] max-w-[calc(100vw-52px)] bg-surface-container-low border-r border-outline-variant z-40 flex flex-col shadow-xl"
    >
      {/* Drawer Header */}
      <div className="px-4 py-3 border-b border-outline-variant flex items-center justify-between gap-2 shrink-0">
        <div>
          <h2 className="text-id-md text-on-surface">
            Diễn giải & Mô phỏng UC01–UC07
          </h2>
          <p className="text-label-xs text-on-surface-muted mt-0.5">
            Chọn từng Use Case để hiểu luồng nghiệp vụ và chạy thử trực tiếp mọi tình huống.
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          title="Đóng bảng diễn giải"
          className="w-7 h-7 rounded-[4px] text-on-surface-muted hover:text-on-surface hover:bg-surface-container flex items-center justify-center cursor-pointer shrink-0"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Clean Presentation Mode Bar */}
      <div className="px-4 py-2 bg-surface-dim border-b border-outline-variant flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-1.5 text-label-xs text-on-surface-variant">
          <Presentation className="w-3.5 h-3.5 text-primary" />
          <span>Chế độ Slide Mở đầu (Alt+P)</span>
        </div>
        <button
          type="button"
          onClick={onToggleCleanMode}
          className={`h-6 px-2 rounded-[4px] border text-[11px] font-mono cursor-pointer transition-colors ${
            cleanMode
              ? 'bg-coa2/15 border-coa2 text-coa2 font-medium'
              : 'bg-surface-container border-outline-variant text-on-surface-variant hover:text-on-surface'
          }`}
        >
          {cleanMode ? 'ĐANG BẬT (Ẩn thuật ngữ)' : 'TẮT (Đầy đủ kỹ thuật)'}
        </button>
      </div>

      {/* UC01 - UC07 Selector Strip */}
      <div className="px-4 py-2.5 border-b border-outline-variant flex flex-wrap gap-1.5 shrink-0">
        {UC_GUIDES.map((uc) => {
          const isActive = uc.code === activeGuide.code;
          return (
            <button
              key={uc.code}
              type="button"
              onClick={() => setSelectedCode(uc.code)}
              className={`h-7 px-2.5 rounded-[4px] font-mono text-label-xs border cursor-pointer transition-colors ${
                isActive
                  ? 'bg-primary text-white border-primary font-semibold'
                  : 'bg-surface-container border-outline-variant text-on-surface-variant hover:text-on-surface'
              }`}
            >
              {uc.code}
            </button>
          );
        })}
      </div>

      {/* Active UC Details & Live Simulator Buttons */}
      <div className="flex-1 overflow-y-auto divide-y divide-outline-variant">
        {/* Title & Plain Business Summary */}
        <div className="px-4 py-3.5 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-mono-xs px-1.5 py-0.5 rounded-[2px] bg-primary/15 text-primary font-semibold">
              {activeGuide.code}
            </span>
            <span className="inline-flex items-center gap-1 text-label-xs text-on-surface-muted">
              <User className="w-3 h-3" />
              {activeGuide.actor}
            </span>
          </div>
          <h3 className="text-section-sm text-on-surface leading-snug">
            {activeGuide.title}
          </h3>
          <p className="text-body-sm text-on-surface-variant leading-relaxed">
            {activeGuide.plainSummary}
          </p>
        </div>

        {/* 3-Step Flow: Input -> Process -> Output */}
        <div className="px-4 py-3.5 space-y-2.5">
          <div className="text-label-xs text-on-surface-muted uppercase tracking-wider">
            Luồng xử lý 3 bước (Đầu vào → Xử lý → Đầu ra)
          </div>
          <div className="space-y-2 text-label-xs">
            <div className="p-2.5 rounded-[4px] bg-surface-container border border-outline-variant">
              <div className="text-on-surface-muted font-medium mb-0.5">
                1. Đầu vào
              </div>
              <div className="text-on-surface leading-snug">
                {activeGuide.inputDesc}
              </div>
            </div>
            <div className="flex justify-center text-on-surface-muted">
              <ArrowRight className="w-3.5 h-3.5 rotate-90" />
            </div>
            <div className="p-2.5 rounded-[4px] bg-surface-container border border-outline-variant">
              <div className="text-primary font-medium mb-0.5">
                2. Xử lý cốt lõi
              </div>
              <div className="text-on-surface leading-snug">
                {activeGuide.processDesc}
              </div>
            </div>
            <div className="flex justify-center text-on-surface-muted">
              <ArrowRight className="w-3.5 h-3.5 rotate-90" />
            </div>
            <div className="p-2.5 rounded-[4px] bg-surface-container border border-outline-variant">
              <div className="text-coa1 font-medium mb-0.5">
                3. Kết quả đầu ra
              </div>
              <div className="text-on-surface leading-snug">
                {activeGuide.outputDesc}
              </div>
            </div>
          </div>

          {!cleanMode && (
            <div className="p-2 rounded-[4px] bg-surface-dim border border-outline-variant flex items-center gap-2 text-[11px] font-mono text-on-surface-muted">
              <Database className="w-3.5 h-3.5 text-primary shrink-0" />
              <span className="truncate">{activeGuide.dbTables}</span>
            </div>
          )}
        </div>

        {/* Interactive Scenarios (Happy Path & Edge Cases) */}
        <div className="px-4 py-3.5 space-y-2.5">
          <div className="text-label-xs text-on-surface-muted uppercase tracking-wider">
            Chạy thử trực tiếp các kịch bản ({activeGuide.scenarios.length})
          </div>

          <div className="space-y-2">
            {activeGuide.scenarios.map((sc) => (
              <button
                key={sc.id}
                type="button"
                onClick={() => onRunScenario(sc.id)}
                className="w-full p-2.5 rounded-[4px] bg-surface-container hover:bg-surface-container-high border border-outline-variant hover:border-primary/60 text-left flex items-start justify-between gap-2.5 cursor-pointer transition-colors group"
              >
                <div className="min-w-0">
                  <div className="text-control-sm text-on-surface font-medium group-hover:text-primary transition-colors">
                    {sc.label}
                  </div>
                  <div className="text-label-xs text-on-surface-muted mt-0.5 leading-snug">
                    {sc.detail}
                  </div>
                </div>
                <span className="w-7 h-7 rounded-[4px] bg-surface-dim border border-outline-variant group-hover:border-primary group-hover:text-primary text-on-surface-variant flex items-center justify-center shrink-0 mt-0.5 transition-colors">
                  <Play className="w-3 h-3" />
                </span>
              </button>
            ))}
          </div>

          {lastScenarioFeedback && (
            <div className="p-2.5 rounded-[4px] bg-coa1/10 border border-coa1/40 text-label-xs text-coa1 flex items-start gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              <span className="leading-snug">{lastScenarioFeedback}</span>
            </div>
          )}
        </div>
      </div>

      {/* Footer Quick Navigation */}
      <div className="px-4 py-2.5 border-t border-outline-variant flex items-center justify-between text-label-xs shrink-0 bg-surface-container-low">
        <button
          type="button"
          onClick={() => {
            const idx = UC_GUIDES.findIndex((u) => u.code === activeGuide.code);
            const prev = UC_GUIDES[(idx - 1 + UC_GUIDES.length) % UC_GUIDES.length];
            setSelectedCode(prev.code);
          }}
          className="text-on-surface-variant hover:text-on-surface cursor-pointer"
        >
          ← UC trước
        </button>
        <span className="font-mono text-on-surface-muted tabular-mono">
          {UC_GUIDES.findIndex((u) => u.code === activeGuide.code) + 1} / {UC_GUIDES.length}
        </span>
        <button
          type="button"
          onClick={() => {
            const idx = UC_GUIDES.findIndex((u) => u.code === activeGuide.code);
            const next = UC_GUIDES[(idx + 1) % UC_GUIDES.length];
            setSelectedCode(next.code);
          }}
          className="text-primary hover:underline cursor-pointer font-medium"
        >
          UC tiếp theo →
        </button>
      </div>
    </aside>
  );
}
