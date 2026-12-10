//! SolarGIS Digital Twin - Leptos WASM SCADA Frontend Entrypoint (V1.1 Flat Tactical Slate)

mod api;
mod components;
mod map_bridge;
mod state;

use leptos::*;
use solar_shared::{CampaignProgressEvent, ModuleFaultStateItem};
use wasm_bindgen::{closure::Closure, JsCast};
use wasm_bindgen_futures::spawn_local;

use crate::components::icons::IconX;
use crate::components::layout::{
    campaign_modal::CreateCampaignModal, inspector_drawer::RightInspectorDrawer,
    left_sidebar::LeftSidebar, map_hud_overlays::MapHudOverlays, report_modal::IecReportModal,
    top_command_bar::TopCommandBar,
};
use crate::map_bridge::{
    clear_selected_module_highlight, filter_modules_on_webgl, focus_element_by_id,
    init_solargis_map, register_cursor_move_callback, sync_campaign_to_webgl,
    upsert_single_module_state, SelectedModuleInfo,
};
use crate::state::{find_plant_preset, AppSignals, SseTimelineEntry};

#[component]
fn SolarDigitalTwinApp() -> impl IntoView {
    let signals = AppSignals::new();
    provide_context(signals);

    // Giữ sống các JS Closures (Map click, Cursor move, SSE EventSource, Keyboard) và thu hồi khi unmount
    let map_click_cb: StoredValue<Option<Closure<dyn FnMut(wasm_bindgen::JsValue)>>> =
        store_value(None);
    let cursor_cb: StoredValue<Option<Closure<dyn FnMut(f64, f64, f64)>>> = store_value(None);
    let sse_source: StoredValue<Option<web_sys::EventSource>> = store_value(None);
    let sse_cb: StoredValue<Option<Closure<dyn FnMut(web_sys::MessageEvent)>>> = store_value(None);
    let keydown_cb: StoredValue<Option<Closure<dyn FnMut(web_sys::KeyboardEvent)>>> =
        store_value(None);

    on_cleanup(move || {
        if let Some(es) = sse_source.get_value() {
            es.close();
        }
        keydown_cb.update_value(|opt| {
            if let Some(cb) = opt.take() {
                if let Some(w) = web_sys::window() {
                    let _ =
                        w.remove_event_listener_with_callback("keydown", cb.as_ref().unchecked_ref());
                }
            }
        });
        map_click_cb.set_value(None);
        cursor_cb.set_value(None);
        sse_cb.set_value(None);
        sse_source.set_value(None);
    });

    // 1. Nạp /api/health, /api/plants, đăng ký bàn phím & khởi tạo SSE 1 lần khi mount
    create_effect(move |_| {
        spawn_local(async move {
            match api::fetch_health().await {
                Ok(h) => {
                    signals.health.set(Some(h));
                    signals.backend_error.set(None);
                }
                Err(e) => {
                    signals.backend_error.set(Some(e));
                }
            }
            if let Ok(plants) = api::fetch_plants().await {
                let map_vec: Vec<(String, i32)> =
                    plants.into_iter().map(|p| (p.plant_code, p.id)).collect();
                if !map_vec.is_empty() {
                    signals.plant_db_id_map.set(map_vec);
                }
            }
        });

        // Đăng ký phím tắt toàn cục: Ctrl+K (search), Alt+P (Clean Mode), Esc (đóng Modal/Drawer), [ (Sidebar)
        if keydown_cb.with_value(|v| v.is_none()) {
            let cb = Closure::wrap(Box::new(move |ev: web_sys::KeyboardEvent| {
                let key = ev.key();
                if (ev.ctrl_key() || ev.meta_key()) && key.eq_ignore_ascii_case("k") {
                    ev.prevent_default();
                    focus_element_by_id("global-module-search");
                } else if ev.alt_key() && key.eq_ignore_ascii_case("p") {
                    ev.prevent_default();
                    signals.clean_map_mode.update(|v| *v = !*v);
                } else if key == "Escape" {
                    if signals.show_create_campaign_modal.get_untracked() {
                        signals.show_create_campaign_modal.set(false);
                    } else if signals.show_iec_report_modal.get_untracked() {
                        signals.show_iec_report_modal.set(false);
                    } else if signals.selected_module.get_untracked().is_some() {
                        signals.selected_module.set(None);
                        clear_selected_module_highlight();
                    }
                } else if key == "[" {
                    // Tránh cướp phím khi đang gõ trong input/select
                    if let Some(doc) = web_sys::window().and_then(|w| w.document()) {
                        let tag = doc
                            .active_element()
                            .map(|el| el.tag_name().to_uppercase())
                            .unwrap_or_default();
                        if tag != "INPUT" && tag != "TEXTAREA" && tag != "SELECT" {
                            signals.sidebar_collapsed.update(|v| *v = !*v);
                        }
                    }
                }
            }) as Box<dyn FnMut(web_sys::KeyboardEvent)>);
            if let Some(w) = web_sys::window() {
                let _ = w.add_event_listener_with_callback("keydown", cb.as_ref().unchecked_ref());
            }
            keydown_cb.set_value(Some(cb));
        }

        // Kết nối luồng SSE /api/events/stream
        if sse_source.get_value().is_none() {
            if let Ok(es) = web_sys::EventSource::new("/api/events/stream") {
                signals.sse_connected.set(true);
                let cb = Closure::wrap(Box::new(move |ev: web_sys::MessageEvent| {
                    let Some(raw_str) = ev.data().as_string() else {
                        return;
                    };
                    let Ok(evt) = serde_json::from_str::<CampaignProgressEvent>(&raw_str) else {
                        return;
                    };

                    // Kiểm tra sự kiện có khớp nhà máy đang xem không
                    let cur_plant_code = signals.selected_plant_code.get_untracked();
                    let cur_plant_id = signals
                        .plant_db_id_map
                        .get_untracked()
                        .into_iter()
                        .find(|(c, _)| c == &cur_plant_code)
                        .map(|(_, id)| id)
                        .unwrap_or(1);

                    signals
                        .pipeline_processed_pairs
                        .set(evt.progress.processed_pairs);
                    signals.pipeline_total_pairs.set(evt.progress.total_pairs);
                    signals.active_pipeline_campaign_id.set(Some(evt.campaign_id));

                    let updated_len = evt.updated_modules.len();
                    let strip_label = evt
                        .strip_id
                        .clone()
                        .unwrap_or_else(|| "STRIP".to_string());
                    let ts_label = evt
                        .timestamp
                        .map(|dt| dt.format("%H:%M:%S").to_string())
                        .unwrap_or_else(|| "LIVE".to_string());

                    signals.sse_logs.update(|logs| {
                        logs.insert(
                            0,
                            SseTimelineEntry {
                                strip_id: strip_label,
                                processed: evt.progress.processed_pairs,
                                total: evt.progress.total_pairs,
                                updated_count: updated_len,
                                timestamp_label: ts_label,
                            },
                        );
                        if logs.len() > 25 {
                            logs.truncate(25);
                        }
                    });

                    // Chỉ tô màu SSE lên WebGL nếu người dùng đang xem đúng đợt bay này
                    // (tránh làm rò rỉ Ghost State khi kỹ sư đang mở xem lại đợt bay lịch sử)
                    let viewing_this_campaign = match signals.selected_campaign_id.get_untracked() {
                        Some(sel_cid) => sel_cid == evt.campaign_id,
                        None => evt.is_latest_campaign,
                    };

                    if evt.plant_id == cur_plant_id && viewing_this_campaign {
                        for item in &evt.updated_modules {
                            let fault_s = format!("{:?}", item.fault_class);
                            let prio_s = format!("{:?}", item.om_priority);
                            upsert_single_module_state(
                                item.mvt_id as f64,
                                item.iec_coa_class,
                                &fault_s,
                                &prio_s,
                            );
                        }

                        // Đồng bộ thêm vào fault_cache trong WASM RAM
                        signals.fault_cache.update(|cache| {
                            for item in &evt.updated_modules {
                                if let Some(existing) =
                                    cache.iter_mut().find(|f| f.mvt_id == item.mvt_id)
                                {
                                    existing.fault_class = item.fault_class;
                                    existing.iec_coa_class = item.iec_coa_class;
                                    existing.om_priority = item.om_priority;
                                    existing.qc_status = item.qc_status;
                                } else {
                                    cache.push(ModuleFaultStateItem {
                                        mvt_id: item.mvt_id,
                                        fault_class: item.fault_class,
                                        iec_coa_class: item.iec_coa_class,
                                        om_priority: item.om_priority,
                                        qc_status: item.qc_status,
                                    });
                                }
                            }
                        });
                    }
                }) as Box<dyn FnMut(web_sys::MessageEvent)>);

                let _ = es.add_event_listener_with_callback(
                    "campaign_event",
                    cb.as_ref().unchecked_ref(),
                );
                sse_cb.set_value(Some(cb));
                sse_source.set_value(Some(es));
            }
        }
    });

    // 2. Khi đổi nhà máy: khởi tạo lại MapLibre WebGL, nạp danh sách campaigns & blocks_summary
    create_effect(move |_| {
        let plant_code = signals.selected_plant_code.get();
        let preset = find_plant_preset(&plant_code);

        signals.selected_module.set(None);
        signals.selected_campaign_id.set(None);
        signals.is_latest_campaign.set(true);
        signals.fault_cache.set(Vec::new());
        signals.active_filter.set("ALL".to_string());
        signals.cursor_lon.set(preset.center_lon);
        signals.cursor_lat.set(preset.center_lat);
        signals.map_zoom.set(preset.default_zoom);

        // Khởi tạo MapLibre sau 1 animation frame để đảm bảo #solargis-map đã có mặt trong DOM
        request_animation_frame(move || {
            let click_closure =
                Closure::wrap(Box::new(move |val: wasm_bindgen::JsValue| {
                    if let Ok(info) = serde_wasm_bindgen::from_value::<SelectedModuleInfo>(val) {
                        signals.selected_module.set(Some(info));
                    }
                }) as Box<dyn FnMut(wasm_bindgen::JsValue)>);

            let mvt_template = format!("/api/tiles/{}/{{z}}/{{x}}/{{y}}.mvt", preset.code);
            init_solargis_map(
                "solargis-map",
                preset.pmtiles_url,
                &mvt_template,
                preset.center_lon,
                preset.center_lat,
                preset.default_zoom,
                &click_closure,
            );
            map_click_cb.set_value(Some(click_closure));

            let move_closure =
                Closure::wrap(Box::new(move |lon: f64, lat: f64, z: f64| {
                    signals.cursor_lon.set(lon);
                    signals.cursor_lat.set(lat);
                    signals.map_zoom.set(z);
                }) as Box<dyn FnMut(f64, f64, f64)>);
            register_cursor_move_callback(&move_closure);
            cursor_cb.set_value(Some(move_closure));
        });

        // Nạp song song danh sách đợt bay & cây Block Inverter của nhà máy
        signals.campaigns_loading.set(true);
        signals.blocks_loading.set(true);
        let p_code = plant_code.clone();
        spawn_local(async move {
            match api::fetch_campaigns(&p_code).await {
                Ok(list) => {
                    let latest_id_opt = list.first().map(|c| c.id);
                    signals.campaigns.set(list);
                    // Bước 3 Đầu việc 5.3: Tự động nạp fault_states của đợt bay mới nhất khi khởi tải ở chế độ mặc định
                    if signals.selected_campaign_id.get_untracked().is_none() {
                        if let Some(latest_id) = latest_id_opt {
                            if let Ok(resp) = api::fetch_campaign_fault_states(latest_id).await {
                                signals.is_latest_campaign.set(true);
                                let ms = sync_campaign_to_webgl(true, &resp.faults);
                                signals.sync_latency_ms.set(ms);
                                let (cnt, dt) = filter_modules_on_webgl(
                                    &resp.faults,
                                    true,
                                    &signals.active_filter.get_untracked(),
                                );
                                signals.filtered_count.set(cnt);
                                signals.filter_latency_ms.set(dt);
                                signals.fault_cache.set(resp.faults);
                            }
                        }
                    }
                }
                Err(_) => {
                    signals.campaigns.set(Vec::new());
                }
            }
            signals.campaigns_loading.set(false);

            match api::fetch_blocks_summary(&p_code).await {
                Ok(blocks) => signals.blocks_summary.set(blocks),
                Err(_) => signals.blocks_summary.set(Vec::new()),
            }
            signals.blocks_loading.set(false);
        });
    });

    // 3. Khi đổi đợt bay: tải `/api/campaigns/:id/fault_states` và đồng bộ lên WebGL (chống Ghost State)
    create_effect(move |_| {
        let camp_opt = signals.selected_campaign_id.get();
        let Some(cid) = camp_opt else {
            // Chế độ MVT mặc định mới nhất: nạp lại fault_states của đợt mới nhất (nếu đã có danh sách đợt bay)
            let latest_id_opt = signals
                .campaigns
                .get_untracked()
                .first()
                .map(|c| c.id);
            if let Some(latest_id) = latest_id_opt {
                spawn_local(async move {
                    if let Ok(resp) = api::fetch_campaign_fault_states(latest_id).await {
                        signals.is_latest_campaign.set(true);
                        let ms = sync_campaign_to_webgl(true, &resp.faults);
                        signals.sync_latency_ms.set(ms);
                        let (cnt, dt) = filter_modules_on_webgl(
                            &resp.faults,
                            true,
                            &signals.active_filter.get_untracked(),
                        );
                        signals.filtered_count.set(cnt);
                        signals.filter_latency_ms.set(dt);
                        signals.fault_cache.set(resp.faults);
                    }
                });
            } else {
                let ms = sync_campaign_to_webgl(true, &[]);
                signals.sync_latency_ms.set(ms);
                signals.fault_cache.set(Vec::new());
                let (cnt, dt) = filter_modules_on_webgl(
                    &[],
                    true,
                    &signals.active_filter.get_untracked(),
                );
                signals.filtered_count.set(cnt);
                signals.filter_latency_ms.set(dt);
            }
            return;
        };

        spawn_local(async move {
            match api::fetch_campaign_fault_states(cid).await {
                Ok(resp) => {
                    signals.is_latest_campaign.set(resp.is_latest);
                    let ms = sync_campaign_to_webgl(resp.is_latest, &resp.faults);
                    signals.sync_latency_ms.set(ms);
                    let (cnt, dt) = filter_modules_on_webgl(
                        &resp.faults,
                        resp.is_latest,
                        &signals.active_filter.get_untracked(),
                    );
                    signals.filtered_count.set(cnt);
                    signals.filter_latency_ms.set(dt);
                    signals.fault_cache.set(resp.faults);
                }
                Err(e) => {
                    signals
                        .status_notice
                        .set(Some(format!("Không tải được fault_states đợt bay: {}", e)));
                }
            }
        });
    });

    view! {
        <div class="app-shell">
            <Show when=move || !signals.clean_map_mode.get()>
                <TopCommandBar />
            </Show>

            <div class="workspace-body">
                <LeftSidebar />

                <main class="map-stage">
                    <div id="solargis-map"></div>
                    <MapHudOverlays />
                </main>

                <RightInspectorDrawer />
            </div>

            <CreateCampaignModal />
            <IecReportModal />

            {move || signals.status_notice.get().map(|msg| view! {
                <div class="status-toast" role="status">
                    <span class="status-toast-msg">{msg}</span>
                    <button
                        class="btn-ghost"
                        style="height: 22px; padding: 0 4px; flex-shrink: 0;"
                        title="Đóng thông báo"
                        on:click=move |_| signals.status_notice.set(None)
                    >
                        <IconX size=13 />
                    </button>
                </div>
            })}
        </div>
    }
}

fn main() {
    console_error_panic_hook_setup();
    mount_to_body(SolarDigitalTwinApp);
}

fn console_error_panic_hook_setup() {
    std::panic::set_hook(Box::new(|info| {
        let msg = format!("SolarGIS WASM Panic: {}", info);
        web_sys::console::error_1(&wasm_bindgen::JsValue::from_str(&msg));
    }));
}
