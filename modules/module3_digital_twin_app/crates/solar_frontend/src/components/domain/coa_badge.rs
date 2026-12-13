//! Badge phân hạng IEC TS 62446-3 (CoA 1/2/3) & Trạng thái hậu kiểm QC

use leptos::{component, view, IntoView, Signal, SignalGet};

#[component]
pub fn CoaBadge(
    #[prop(into)] coa_class: Signal<i16>,
    #[prop(default = true)] show_desc: bool,
) -> impl IntoView {
    view! {
        {move || {
            let coa = coa_class.get();
            let (cls, dot_color, label) = match coa {
                3 => (
                    "coa-badge coa-3",
                    "var(--coa-3)",
                    if show_desc { "CoA 3 · Nguy hiểm" } else { "CoA 3" },
                ),
                2 => (
                    "coa-badge coa-2",
                    "var(--coa-2)",
                    if show_desc { "CoA 2 · Bất thường" } else { "CoA 2" },
                ),
                _ => (
                    "coa-badge coa-1",
                    "var(--coa-1)",
                    if show_desc { "CoA 1 · Bình thường" } else { "CoA 1" },
                ),
            };
            view! {
                <span class=cls>
                    <span class="swatch" style=format!("background: {}; border-radius: 999px;", dot_color)></span>
                    <span>{label}</span>
                </span>
            }
        }}
    }
}

#[component]
pub fn QcStatusBadge(#[prop(into)] qc_status: Signal<String>) -> impl IntoView {
    view! {
        {move || {
            let st = qc_status.get();
            let (cls, label) = match st.as_str() {
                "PENDING_QC" => ("qc-badge pending", "PENDING_QC"),
                "HUMAN_CONFIRMED" => ("qc-badge verified", "HUMAN_CONFIRMED"),
                "HUMAN_CORRECTED" => ("qc-badge corrected", "HUMAN_CORRECTED"),
                "QC_REJECTED" => ("qc-badge rejected", "QC_REJECTED"),
                _ => ("qc-badge verified", "AUTO_VERIFIED"),
            };
            view! {
                <span class=cls>{label}</span>
            }
        }}
    }
}
