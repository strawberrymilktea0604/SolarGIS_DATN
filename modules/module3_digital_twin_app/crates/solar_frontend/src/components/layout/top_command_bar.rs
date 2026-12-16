//! Top Command Bar (48px) — Điều hướng Nhà máy, Đợt bay, Tìm kiếm Ctrl+K & Tác vụ chính

use leptos::{
    component, create_rw_signal, event_target_value, expect_context, view, CollectView, IntoView,
    Show, SignalGet, SignalGetUntracked, SignalSet,
};
use wasm_bindgen_futures::{spawn_local, JsFuture};

use crate::api;
use crate::components::icons::{IconFileText, IconPlus, IconSearch, IconSun, IconX};
use crate::components::primitives::format_vn_int;
use crate::map_bridge::{fly_to_lng_lat, highlight_module_mvt, sleep_ms, SelectedModuleInfo};
use crate::state::{AppSignals, ModuleSearchItem, PLANTS_CATALOG};

#[component]
pub fn TopCommandBar() -> impl IntoView {
    let signals = expect_context::<AppSignals>();
    let search_query = create_rw_signal(String::new());
    let search_results = create_rw_signal::<Vec<ModuleSearchItem>>(Vec::new());
    let search_loading = create_rw_signal(false);
    let search_open = create_rw_signal(false);
    let search_epoch = create_rw_signal(0u64);
    let api_key_popover_open = create_rw_signal(false);
    let api_key_input = create_rw_signal(api::get_stored_api_key().unwrap_or_default());
    let api_key_unlocked = create_rw_signal(api::get_stored_api_key().is_some());

    let on_search_input = move |ev: web_sys::Event| {
        let val = event_target_value(&ev);
        search_query.set(val.clone());
        let my_epoch = search_epoch.get_untracked().wrapping_add(1);
        search_epoch.set(my_epoch);

        let trimmed = val.trim().to_string();
        if trimmed.len() < 2 {
            search_results.set(Vec::new());
            search_open.set(false);
            search_loading.set(false);
            return;
        }
        search_open.set(true);
        search_loading.set(true);
        let plant = signals.selected_plant_code.get_untracked();
        spawn_local(async move {
            let _ = JsFuture::from(sleep_ms(250)).await;
            if search_epoch.get_untracked() != my_epoch {
                return;
            }
            let res = api::search_modules(&plant, &trimmed).await;
            if search_epoch.get_untracked() != my_epoch {
                return;
            }
            match res {
                Ok(items) => search_results.set(items),
                Err(_) => search_results.set(Vec::new()),
            }
            search_loading.set(false);
        });
    };

    let select_search_item = move |item: ModuleSearchItem| {
        search_open.set(false);
        fly_to_lng_lat(item.lon, item.lat, 19.8);
        highlight_module_mvt(item.mvt_id as f64);

        let is_latest = signals.is_latest_campaign.get_untracked();
        let (eff_coa, eff_fault, eff_prio, eff_qc) = if is_latest {
            let prio = if item.current_coa_class >= 3 {
                "HIGH".to_string()
            } else if item.current_coa_class == 2 {
                "MEDIUM".to_string()
            } else {
                "LOW".to_string()
            };
            (
                item.current_coa_class,
                item.current_health_status,
                prio,
                "AUTO_VERIFIED".to_string(),
            )
        } else {
            let cached = signals
                .fault_cache
                .get_untracked()
                .into_iter()
                .find(|f| f.mvt_id == item.mvt_id);
            match cached {
                Some(f) => (
                    f.iec_coa_class,
                    format!("{:?}", f.fault_class),
                    format!("{:?}", f.om_priority),
                    f.qc_status.as_str().to_string(),
                ),
                None => (
                    1,
                    "NORMAL".to_string(),
                    "LOW".to_string(),
                    "AUTO_VERIFIED".to_string(),
                ),
            }
        };

        signals.selected_module.set(Some(SelectedModuleInfo {
            mvt_id: item.mvt_id,
            module_id: item.module_id,
            block_code: item.block_code,
            string_code: item.string_code,
            row_id: item.row_id,
            pin_index: item.pin_index,
            coa_class: eff_coa,
            fault_class: eff_fault,
            om_priority: eff_prio,
            qc_status: eff_qc,
            lng: item.lon,
            lat: item.lat,
        }));
    };

    view! {
        <header class="top-command-bar">
            // Nhóm trái: Brand + Chọn nhà máy + Chọn đợt bay
            <div class="brand-group">
                <div style="display: flex; align-items: center; gap: 7px;">
                    <span style="color: var(--accent-info); display: flex;">
                        <IconSun size=17 />
                    </span>
                    <span class="brand-title">"SolarGIS"</span>
                    <span class="text-mono-sm text-muted">"SCADA"</span>
                </div>

                <div class="divider-v"></div>

                <select
                    class="control-select"
                    aria-label="Chọn nhà máy điện mặt trời"
                    prop:value=move || signals.selected_plant_code.get()
                    on:change=move |ev| {
                        let code = event_target_value(&ev);
                        signals.selected_plant_code.set(code);
                    }
                >
                    {PLANTS_CATALOG.iter().map(|p| {
                        view! {
                            <option value=p.code>
                                {format!("{} · {} tấm", p.code, format_vn_int(p.module_count))}
                            </option>
                        }
                    }).collect_view()}
                </select>

                <select
                    class="control-select"
                    style="max-width: 220px;"
                    aria-label="Chọn đợt bay kiểm tra"
                    prop:value=move || {
                        signals.selected_campaign_id.get().map(|id| id.to_string()).unwrap_or_else(|| "LATEST_MVT".to_string())
                    }
                    on:change=move |ev| {
                        let val = event_target_value(&ev);
                        if val == "LATEST_MVT" {
                            signals.selected_campaign_id.set(None);
                            signals.is_latest_campaign.set(true);
                        } else if let Ok(uuid) = uuid::Uuid::parse_str(&val) {
                            let is_top = crate::state::latest_valid_campaign_id(
                                &signals.campaigns.get_untracked(),
                            ) == Some(uuid);
                            signals.selected_campaign_id.set(Some(uuid));
                            signals.is_latest_campaign.set(is_top);
                        }
                    }
                >
                    <option value="LATEST_MVT">"Hiện trạng mới nhất (MVT)"</option>
                    {move || {
                        signals.campaigns.get().into_iter().map(|c| {
                            let val = c.id.to_string();
                            // flight_date định dạng RFC3339: lấy phần MM-DD HH:MM để phân biệt các đợt
                            let ts_short = if c.flight_date.len() >= 16 {
                                format!("{} {}", &c.flight_date[5..10], &c.flight_date[11..16])
                            } else {
                                String::new()
                            };
                            let label = format!(
                                "{} · {} · {} lỗi [{}]",
                                c.campaign_name, ts_short, c.fault_count, c.status
                            );
                            view! {
                                <option value=val>{label}</option>
                            }
                        }).collect_view()
                    }}
                </select>
            </div>

            // Nhóm giữa: Tìm kiếm nhanh module_id / block / string (Ctrl+K)
            <div class="top-search-wrap">
                <span class="search-icon-pos">
                    <IconSearch size=14 />
                </span>
                <input
                    id="global-module-search"
                    type="text"
                    class="control-input search-input-with-icon"
                    placeholder="Tìm module_id, block, string..."
                    prop:value=move || search_query.get()
                    on:input=on_search_input
                    on:focus=move |_| {
                        if search_query.get_untracked().trim().len() >= 2 {
                            search_open.set(true);
                        }
                    }
                />
                {move || if search_query.get().is_empty() {
                    view! { <span class="kbd-hint">"Ctrl+K"</span> }.into_view()
                } else {
                    view! {
                        <button
                            class="btn-ghost"
                            style="position: absolute; right: 2px; top: 1px; height: 28px; padding: 0 5px;"
                            title="Xóa tìm kiếm"
                            on:click=move |_| {
                                search_query.set(String::new());
                                search_results.set(Vec::new());
                                search_open.set(false);
                            }
                        >
                            <IconX size=12 />
                        </button>
                    }.into_view()
                }}

                <Show when=move || search_open.get()>
                    <div class="search-popover">
                        {move || {
                            if search_loading.get() {
                                view! {
                                    <div style="padding: 10px; font-size: 12px; color: var(--text-muted);">
                                        "Đang truy vấn PostGIS..."
                                    </div>
                                }.into_view()
                            } else {
                                let items = search_results.get();
                                if items.is_empty() {
                                    view! {
                                        <div style="padding: 10px; font-size: 12px; color: var(--text-muted);">
                                            "Không có module phù hợp từ khóa."
                                        </div>
                                    }.into_view()
                                } else {
                                    let is_latest = signals.is_latest_campaign.get();
                                    let faults_snap = if is_latest {
                                        Vec::new()
                                    } else {
                                        signals.fault_cache.get()
                                    };
                                    items.into_iter().map(|item| {
                                        let item_clone = item.clone();
                                        let disp_coa = if is_latest {
                                            item.current_coa_class
                                        } else {
                                            faults_snap
                                                .iter()
                                                .find(|f| f.mvt_id == item.mvt_id)
                                                .map(|f| f.iec_coa_class)
                                                .unwrap_or(1)
                                        };
                                        let coa_color = match disp_coa {
                                            3 => "var(--coa-3)",
                                            2 => "var(--coa-2)",
                                            _ => "var(--coa-1)",
                                        };
                                        view! {
                                            <button
                                                class="search-result-item"
                                                on:click=move |_| select_search_item(item_clone.clone())
                                            >
                                                <div style="min-width: 0;">
                                                    <div class="text-mono-sm" style="color: var(--text-primary);">
                                                        {item.module_id}
                                                    </div>
                                                    <div style="font-size: 11px; color: var(--text-muted);">
                                                        {format!("{} · {} · R{} P{}", item.block_code, item.string_code, item.row_id, item.pin_index)}
                                                    </div>
                                                </div>
                                                <span class="text-mono-sm" style=format!("color: {};", coa_color)>
                                                    {format!("CoA {}", disp_coa)}
                                                </span>
                                            </button>
                                        }
                                    }).collect_view()
                                }
                            }
                        }}
                    </div>
                </Show>
            </div>

            // Nhóm phải: Health status + Xuất PDF + 1 Primary Button (+ Tạo đợt bay)
            <div class="top-actions-group">
                <div
                    style="display: flex; align-items: center; gap: 6px; padding: 0 8px; height: 28px; border: 1px solid var(--border-subtle); border-radius: 5px; background: var(--bg-surface);"
                    title="Trạng thái kết nối PostGIS & Redis"
                >
                    {move || {
                        if let Some(h) = signals.health.get() {
                            let cls = if h.postgis_connected && h.redis_connected {
                                "health-dot ok"
                            } else {
                                "health-dot degraded"
                            };
                            view! {
                                <span class=cls></span>
                                <span class="text-mono-sm text-secondary">
                                    {format!("DB {:.1}ms", h.db_ping_ms)}
                                </span>
                            }.into_view()
                        } else {
                            view! {
                                <span class="health-dot offline"></span>
                                <span class="text-mono-sm text-muted">"Offline"</span>
                            }.into_view()
                        }
                    }}
                </div>

                <div style="position: relative;">
                    <button
                        class="btn-secondary"
                        style=move || {
                            if api_key_unlocked.get() {
                                "border-color: var(--coa-1); color: var(--coa-1);"
                            } else {
                                ""
                            }
                        }
                        title="Nhập SOLARGIS_API_KEY (lưu trong sessionStorage) để mở khóa quyền tạo đợt bay, upload ảnh và duyệt QC khi triển khai VPS"
                        on:click=move |_| api_key_popover_open.set(!api_key_popover_open.get_untracked())
                    >
                        <span>{move || if api_key_unlocked.get() { "API Key ✓" } else { "Demo R/O" }}</span>
                    </button>

                    <Show when=move || api_key_popover_open.get()>
                        <div
                            style="position: absolute; right: 0; top: 34px; z-index: 60; width: 270px; padding: 10px; border-radius: 6px; border: 1px solid var(--border-subtle); background: var(--bg-panel); box-shadow: 0 8px 24px rgba(0,0,0,0.35); display: flex; flex-direction: column; gap: 8px;"
                        >
                            <div style="font-size: 12px; font-weight: 600; color: var(--text-primary);">
                                "Xác thực quyền ghi (X-API-Key)"
                            </div>
                            <div style="font-size: 11px; color: var(--text-muted); line-height: 1.35;">
                                "Lưu cục bộ trong sessionStorage. Để trống nếu chạy nội bộ không bật SOLARGIS_API_KEY."
                            </div>
                            <input
                                type="password"
                                class="control-input"
                                placeholder="Nhập SOLARGIS_API_KEY..."
                                prop:value=move || api_key_input.get()
                                on:input=move |ev| api_key_input.set(event_target_value(&ev))
                            />
                            <div style="display: flex; gap: 6px; justify-content: flex-end;">
                                <button
                                    class="btn-secondary"
                                    on:click=move |_| {
                                        api::set_stored_api_key("");
                                        api_key_input.set(String::new());
                                        api_key_unlocked.set(false);
                                        api_key_popover_open.set(false);
                                    }
                                >
                                    "Xóa khóa"
                                </button>
                                <button
                                    class="btn-primary"
                                    on:click=move |_| {
                                        let val = api_key_input.get_untracked();
                                        api::set_stored_api_key(&val);
                                        api_key_unlocked.set(!val.trim().is_empty());
                                        api_key_popover_open.set(false);
                                    }
                                >
                                    "Lưu"
                                </button>
                            </div>
                        </div>
                    </Show>
                </div>

                <button
                    class="btn-secondary"
                    on:click=move |_| signals.show_iec_report_modal.set(true)
                >
                    <IconFileText size=14 />
                    <span>"Xuất PDF IEC"</span>
                </button>

                <button
                    class="btn-primary"
                    on:click=move |_| signals.show_create_campaign_modal.set(true)
                >
                    <IconPlus size=14 />
                    <span>"Tạo đợt bay"</span>
                </button>
            </div>
        </header>
    }
}
