//! Các thành phần UI nguyên thủy phẳng (Zero Card-in-Card Nesting)

use leptos::{component, view, CollectView, IntoView};

#[component]
pub fn SectionHeader(
    title: &'static str,
    #[prop(optional, into)] meta: String,
) -> impl IntoView {
    view! {
        <div class="section-header-row">
            <span class="text-overline">{title}</span>
            {(!meta.is_empty()).then(|| view! {
                <span class="text-mono-sm text-muted">{meta}</span>
            })}
        </div>
    }
}

#[component]
pub fn DataRow(
    label: &'static str,
    #[prop(into)] value: String,
    #[prop(optional, into)] tone_color: String,
) -> impl IntoView {
    let style = if tone_color.is_empty() {
        String::new()
    } else {
        format!("color: {};", tone_color)
    };
    view! {
        <div class="kv-row">
            <span class="kv-key">{label}</span>
            <span class="kv-val" style=style>{value}</span>
        </div>
    }
}

#[component]
pub fn KpiCell(
    label: &'static str,
    #[prop(into)] value: String,
    #[prop(optional, into)] accent: String,
) -> impl IntoView {
    let style = if accent.is_empty() {
        String::new()
    } else {
        format!("color: {};", accent)
    };
    view! {
        <div class="kpi-cell">
            <div class="kpi-cell-label">{label}</div>
            <div class="text-mono-lg" style=style>{value}</div>
        </div>
    }
}

#[component]
pub fn EmptyState(
    title: &'static str,
    description: &'static str,
) -> impl IntoView {
    view! {
        <div class="empty-state-box">
            <span class="text-heading">{title}</span>
            <span style="font-size: 12px; color: var(--text-muted); max-width: 260px;">
                {description}
            </span>
        </div>
    }
}

#[component]
pub fn SkeletonPanel(#[prop(default = 3)] rows: usize) -> impl IntoView {
    view! {
        <div style="display: flex; flex-direction: column; gap: 10px; padding: 4px 0;">
            {(0..rows).map(|idx| {
                let width = if idx % 2 == 0 { "100%" } else { "76%" };
                view! {
                    <div class="skeleton-block" style=format!("height: 28px; width: {};", width)></div>
                }
            }).collect_view()}
        </div>
    }
}

pub fn fault_class_vi(fault: &str) -> &'static str {
    match fault {
        "Bypass" => "Lỗi Diode Bypass",
        "ModuleOpenCircuit" => "Hở mạch Module",
        "MultiHotSpot" => "Đa điểm quá nhiệt",
        "SingleHotSpot" => "Điểm quá nhiệt đơn",
        "NORMAL" => "Bình thường",
        _ => "Chưa phân loại",
    }
}

pub fn format_vn_int(val: usize) -> String {
    let s = val.to_string();
    let mut out = String::new();
    for (idx, ch) in s.chars().rev().enumerate() {
        if idx > 0 && idx % 3 == 0 {
            out.push('.');
        }
        out.push(ch);
    }
    out.chars().rev().collect()
}
