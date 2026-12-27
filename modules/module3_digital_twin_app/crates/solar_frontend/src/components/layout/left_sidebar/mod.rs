//! Left Icon Rail (48px) + Left Context Panel (320px), tách theo 4 tab nghiệp vụ.

mod explorer;
mod pipeline;
mod qc_queue;
mod sla_sandbox;

use leptos::{
    component, create_memo, expect_context, view, IntoView, Show, SignalGet, SignalGetUntracked,
    SignalSet, SignalUpdate,
};
use solar_shared::QcStatus;

use crate::components::icons::{
    IconActivity, IconCheckSquare, IconChevronLeft, IconChevronRight, IconLayers, IconMaximize,
    IconRefresh, IconSliders,
};
use crate::components::primitives::{EmptyState, SectionHeader, SkeletonPanel};
use crate::state::{AppSignals, SidebarMode, UiAsyncMode};
use explorer::ExplorerPanelBody;
use pipeline::PipelinePanelBody;
use qc_queue::QcQueuePanelBody;
use sla_sandbox::SlaSandboxPanelBody;

#[component]
pub fn LeftSidebar() -> impl IntoView {
    let signals = expect_context::<AppSignals>();

    let pending_qc_count = create_memo(move |_| {
        signals
            .fault_cache
            .get()
            .iter()
            .filter(|f| matches!(f.qc_status, QcStatus::PendingQc))
            .count()
    });

    let switch_mode = move |mode: SidebarMode| {
        if signals.sidebar_mode.get_untracked() == mode && !signals.sidebar_collapsed.get_untracked()
        {
            signals.sidebar_collapsed.set(true);
        } else {
            signals.sidebar_mode.set(mode);
            signals.sidebar_collapsed.set(false);
        }
    };

    view! {
        <Show when=move || !signals.clean_map_mode.get()>
            // 1. Left Icon Rail (48px)
            <nav class="left-icon-rail" aria-label="Điều hướng công cụ SCADA">
                <div class="rail-group">
                    <button
                        class=move || {
                            if !signals.sidebar_collapsed.get()
                                && signals.sidebar_mode.get() == SidebarMode::Explorer
                            {
                                "rail-btn active"
                            } else {
                                "rail-btn"
                            }
                        }
                        title="Tổng quan & Lớp bản đồ"
                        on:click=move |_| switch_mode(SidebarMode::Explorer)
                    >
                        <IconLayers size=18 />
                    </button>

                    <button
                        class=move || {
                            if !signals.sidebar_collapsed.get()
                                && signals.sidebar_mode.get() == SidebarMode::Pipeline
                            {
                                "rail-btn active"
                            } else {
                                "rail-btn"
                            }
                        }
                        title="Luồng xử lý AI & SSE Realtime"
                        on:click=move |_| switch_mode(SidebarMode::Pipeline)
                    >
                        <IconActivity size=18 />
                    </button>

                    <button
                        class=move || {
                            if !signals.sidebar_collapsed.get()
                                && signals.sidebar_mode.get() == SidebarMode::QcQueue
                            {
                                "rail-btn active"
                            } else {
                                "rail-btn"
                            }
                        }
                        title="Hàng đợi hậu kiểm QC"
                        on:click=move |_| switch_mode(SidebarMode::QcQueue)
                    >
                        <IconCheckSquare size=18 />
                        <Show when=move || { pending_qc_count.get() > 0 }>
                            <span class="rail-badge">{move || pending_qc_count.get()}</span>
                        </Show>
                    </button>

                    <button
                        class=move || {
                            if !signals.sidebar_collapsed.get()
                                && signals.sidebar_mode.get() == SidebarMode::SlaSandbox
                            {
                                "rail-btn active"
                            } else {
                                "rail-btn"
                            }
                        }
                        title="Kiểm thử SLA & Trạng thái UI"
                        on:click=move |_| switch_mode(SidebarMode::SlaSandbox)
                    >
                        <IconSliders size=18 />
                    </button>
                </div>

                <div class="rail-group">
                    <button
                        class="rail-btn"
                        title="Thu gọn / Mở rộng Sidebar ([)"
                        on:click=move |_| signals.sidebar_collapsed.update(|v| *v = !*v)
                    >
                        {move || if signals.sidebar_collapsed.get() {
                            view! { <IconChevronRight size=16 /> }.into_view()
                        } else {
                            view! { <IconChevronLeft size=16 /> }.into_view()
                        }}
                    </button>

                    <button
                        class="rail-btn"
                        title="Chế độ Clean Map (Alt+P)"
                        on:click=move |_| signals.clean_map_mode.set(true)
                    >
                        <IconMaximize size=17 />
                    </button>
                </div>
            </nav>

            // 2. Left Context Panel (320px)
            <Show when=move || !signals.sidebar_collapsed.get()>
                <aside class="left-context-panel">
                    <div class="panel-header">
                        <span class="text-overline">
                            {move || match signals.sidebar_mode.get() {
                                SidebarMode::Explorer => "Khai phá & Lớp dữ liệu",
                                SidebarMode::Pipeline => "Luồng AI Worker & SSE",
                                SidebarMode::QcQueue => "Hàng đợi Hậu kiểm QC",
                                SidebarMode::SlaSandbox => "SLA & Kiểm thử Trạng thái",
                            }}
                        </span>
                        <span class="text-mono-sm text-muted">
                            {move || signals.selected_plant_code.get()}
                        </span>
                    </div>

                    <div class="panel-scroll">
                        {move || match signals.ui_async_mode.get() {
                            UiAsyncMode::Loading => view! {
                                <div class="panel-section">
                                    <SectionHeader title="Đang nạp dữ liệu..." />
                                    <SkeletonPanel rows=5 />
                                </div>
                            }.into_view(),
                            UiAsyncMode::Error => view! {
                                <div class="panel-section">
                                    <div class="alert-banner danger" style="margin-bottom: 10px;">
                                        "Mất đồng bộ PostGIS / Tile MVT (Chế độ Degraded). Bấm thử lại để khôi phục."
                                    </div>
                                    <button
                                        class="btn-secondary"
                                        style="width: 100%;"
                                        on:click=move |_| signals.ui_async_mode.set(UiAsyncMode::Normal)
                                    >
                                        <IconRefresh size=14 />
                                        <span>"Khôi phục trạng thái Normal"</span>
                                    </button>
                                </div>
                            }.into_view(),
                            UiAsyncMode::Empty => view! {
                                <div class="panel-section">
                                    <EmptyState
                                        title="Chưa có dữ liệu đợt bay"
                                        description="Nhà máy hiện tại chưa ghi nhận nhật ký kiểm tra nhiệt UAV hoặc đang bật giả lập trạng thái Empty."
                                    />
                                    <button
                                        class="btn-secondary"
                                        style="width: 100%; margin-top: 10px;"
                                        on:click=move |_| signals.ui_async_mode.set(UiAsyncMode::Normal)
                                    >
                                        "Quay lại chế độ Normal"
                                    </button>
                                </div>
                            }.into_view(),
                            UiAsyncMode::Normal => match signals.sidebar_mode.get() {
                                SidebarMode::Explorer => view! { <ExplorerPanelBody /> }.into_view(),
                                SidebarMode::Pipeline => view! { <PipelinePanelBody /> }.into_view(),
                                SidebarMode::QcQueue => view! { <QcQueuePanelBody /> }.into_view(),
                                SidebarMode::SlaSandbox => view! { <SlaSandboxPanelBody /> }.into_view(),
                            },
                        }}
                    </div>
                </aside>
            </Show>
        </Show>
    }
}
