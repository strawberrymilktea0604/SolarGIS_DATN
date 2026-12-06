'use client';

import React from 'react';
import {
  Map,
  Activity,
  ShieldCheck,
  Terminal,
  ChevronLeft,
  ChevronRight,
  BookOpen,
  Presentation,
} from 'lucide-react';
import { TabId } from '@/lib/solargis-data';

interface LeftIconRailProps {
  activeTab: TabId;
  onSelectTab: (tab: TabId) => void;
  sidebarCollapsed: boolean;
  onToggleSidebar: () => void;
  pendingQcCount: number;
  showUcGuide: boolean;
  onToggleUcGuide: () => void;
  cleanMode: boolean;
  onToggleCleanMode: () => void;
}

export function LeftIconRail({
  activeTab,
  onSelectTab,
  sidebarCollapsed,
  onToggleSidebar,
  pendingQcCount,
  showUcGuide,
  onToggleUcGuide,
  cleanMode,
  onToggleCleanMode,
}: LeftIconRailProps) {
  const navItems: {
    id: TabId;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    badge?: number;
  }[] = [
    {
      id: 'overview',
      label: 'Tổng quan & Lọc (UC01)',
      icon: Map,
    },
    {
      id: 'pipeline',
      label: cleanMode
        ? 'Chiến dịch & Tiến độ kiểm tra'
        : 'Chiến dịch & Đường ống AI (UC02-04)',
      icon: Activity,
    },
    {
      id: 'qc',
      label: 'Hàng đợi Hậu kiểm QC (UC05)',
      icon: ShieldCheck,
      badge: pendingQcCount,
    },
    {
      id: 'sla',
      label: cleanMode
        ? 'Mô phỏng trạng thái hệ thống'
        : 'Kiểm chứng Kỹ thuật & SLA',
      icon: Terminal,
    },
  ];

  return (
    <nav
      aria-label="Điều hướng chính"
      className="w-[52px] shrink-0 bg-surface-container-low border-r border-outline-variant flex flex-col items-center py-2.5 justify-between z-30"
    >
      <div className="flex flex-col items-center gap-1.5 w-full">
        {navItems.map((item) => {
          const Icon = item.icon;
          const isActive = activeTab === item.id && !sidebarCollapsed;
          return (
            <button
              key={item.id}
              type="button"
              title={item.label}
              onClick={() => {
                if (sidebarCollapsed) {
                  onToggleSidebar();
                }
                onSelectTab(item.id);
              }}
              className={`relative w-full h-10 flex items-center justify-center cursor-pointer transition-colors ${
                isActive
                  ? 'text-primary bg-surface-container/60'
                  : 'text-on-surface-muted hover:text-on-surface hover:bg-surface-container/40'
              }`}
            >
              {isActive && (
                <span className="absolute left-0 top-1.5 bottom-1.5 w-0.5 bg-primary" />
              )}
              <Icon className="w-[18px] h-[18px]" />
              {item.badge !== undefined && item.badge > 0 && (
                <span className="absolute top-1.5 right-2 min-w-[16px] h-[16px] px-1 rounded-[2px] bg-qc text-white text-[10px] font-mono font-semibold flex items-center justify-center tabular-mono">
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Bottom Utility Actions */}
      <div className="flex flex-col items-center gap-1.5 w-full pt-2 border-t border-outline-variant">
        <button
          type="button"
          title="Diễn giải & Mô phỏng kịch bản UC01–UC07"
          onClick={onToggleUcGuide}
          className={`relative w-9 h-9 rounded-[4px] flex items-center justify-center cursor-pointer transition-colors ${
            showUcGuide
              ? 'bg-primary text-white'
              : 'text-on-surface-variant hover:text-on-surface hover:bg-surface-container'
          }`}
        >
          <BookOpen className="w-4 h-4" />
        </button>

        <button
          type="button"
          title={
            cleanMode
              ? 'Đang bật Chế độ Trình bày Slide (Alt+P) — Nhấn để tắt'
              : 'Bật Chế độ Trình bày Slide Mở đầu (Alt+P) — Ẩn thuật ngữ kỹ thuật'
          }
          onClick={onToggleCleanMode}
          className={`w-9 h-9 rounded-[4px] flex items-center justify-center cursor-pointer transition-colors ${
            cleanMode
              ? 'bg-coa2/20 text-coa2 border border-coa2/50'
              : 'text-on-surface-muted hover:text-on-surface hover:bg-surface-container'
          }`}
        >
          <Presentation className="w-4 h-4" />
        </button>

        <button
          type="button"
          title={
            sidebarCollapsed
              ? 'Mở bảng ngữ cảnh (Phím [)'
              : 'Thu gọn bảng ngữ cảnh (Phím [)'
          }
          onClick={onToggleSidebar}
          className="w-9 h-9 rounded-[4px] text-on-surface-muted hover:text-on-surface hover:bg-surface-container flex items-center justify-center cursor-pointer transition-colors"
        >
          {sidebarCollapsed ? (
            <ChevronRight className="w-4 h-4" />
          ) : (
            <ChevronLeft className="w-4 h-4" />
          )}
        </button>
      </div>
    </nav>
  );
}
