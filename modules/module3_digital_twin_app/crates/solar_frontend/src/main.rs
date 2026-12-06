//! SolarGIS Digital Twin Portal — 100% Rust WebAssembly Frontend (`Leptos CSR` + `MapLibre WebGL 60 FPS`)
//! Dùng chung trực tiếp crate `solar_shared` với `solar_backend` (`End-to-End Compile-Time Type Safety`).

mod map_bridge;

use gloo_net::http::Request;
use leptos::*;
use map_bridge::{
    apply_campaign_fault_states, filter_modules_on_webgl, init_solargis_map,
    sync_fault_list_to_webgl, upsert_single_module_state, SelectedModuleInfo,
};
use serde::Deserialize;
use solar_shared::{CampaignProgressEvent, ModuleFaultStateItem};
use std::collections::HashMap;
use wasm_bindgen::{prelude::Closure, JsCast, JsValue};

#[derive(Debug, Clone, Copy, PartialEq)]
struct PlantCatalogItem {
    default_plant_id: i32,
    code: &'static str,
    label: &'static str,
    total_modules: u32,
    recovered_modules: u32,
    pmtiles_path: &'static str,
    center_lon: f64,
    center_lat: f64,
    zoom: f64,
}

/// Danh mục chuẩn 04 nhà máy Ninh Thuận khớp 100% kết quả kiểm kê V3 145.979 tấm pin (PCA + DBSCAN eps=3.0m)
const PLANTS_CATALOG: [PlantCatalogItem; 4] = [
    PlantCatalogItem {
        default_plant_id: 1,
        code: "TN19",
        label: "1. Nhà máy Thuận Nam 19 (36.739 tấm pin - TN19)",
        total_modules: 36_739,
        recovered_modules: 195,
        pmtiles_path: "/tiles/tn19_ortho.pmtiles",
        center_lon: 108.851834,
        center_lat: 11.424010,
        zoom: 16.5,
    },
    PlantCatalogItem {
        default_plant_id: 2,
        code: "BIM2",
        label: "2. Nhà máy BIM 2 (21.418 tấm pin - BIM2)",
        total_modules: 21_418,
        recovered_modules: 282,
        pmtiles_path: "/tiles/bim2_ortho.pmtiles",
        center_lon: 108.874313,
        center_lat: 11.453177,
        zoom: 16.5,
    },
    PlantCatalogItem {
        default_plant_id: 3,
        code: "TNDL",
        label: "3. Thuận Nam Đức Long (50.825 tấm pin - TNDL)",
        total_modules: 50_825,
        recovered_modules: 259,
        pmtiles_path: "/tiles/tndl_ortho.pmtiles",
        center_lon: 108.855014,
        center_lat: 11.413183,
        zoom: 16.3,
    },
    PlantCatalogItem {
        default_plant_id: 4,
        code: "TT12",
        label: "4. Điện mặt trời Thiên Tân 1.2 (36.997 tấm pin - TT12)",
        total_modules: 36_997,
        recovered_modules: 5_219,
        pmtiles_path: "/tiles/tt12_ortho.pmtiles",
        center_lon: 108.778551,
        center_lat: 11.443612,
        zoom: 16.4,
    },
];

#[derive(Debug, Deserialize)]
struct PlantIdEntry {
    id: i32,
    plant_code: String,
}

#[derive(Debug, Deserialize)]
struct PlantsListResp {
    plants: Vec<PlantIdEntry>,
}

#[derive(Debug, Deserialize)]
struct HealthCheckResp {
    postgis_connected: bool,
    redis_connected: Option<bool>,
    db_ping_ms: Option<f64>,
}

#[derive(Debug, Deserialize)]
struct SampleFaultsResp {
    faults: Vec<ModuleFaultStateItem>,
}

fn find_plant(code: &str) -> PlantCatalogItem {
    PLANTS_CATALOG
        .iter()
        .copied()
        .find(|p| p.code == code)
        .unwrap_or(PLANTS_CATALOG[0])
}

fn format_thousands(n: u32) -> String {
    let s = n.to_string();
    let mut out = String::new();
    for (i, ch) in s.chars().rev().enumerate() {
        if i > 0 && i % 3 == 0 {
            out.push('.');
        }
        out.push(ch);
    }
    out.chars().rev().collect()
}

/// Xác định URL cơ sở của Backend (dùng đường dẫn tương đối qua Trunk Proxy hoặc fallback cổng 8080)
fn api_base_url() -> String {
    if let Some(win) = web_sys::window() {
        if let Ok(port) = win.location().port() {
            if port == "3000" || port == "8080" {
                return String::new();
            }
        }
    }
    "http://127.0.0.1:8080".to_string()
}

#[component]
fn SolarDigitalTwinApp() -> impl IntoView {
    let (plant_code, set_plant_code) = create_signal("TN19".to_string());
    let (active_filter, set_active_filter) = create_signal("ALL".to_string());
    let (selected_module, set_selected_module) = create_signal(Option::<SelectedModuleInfo>::None);
    let (backend_status, set_backend_status) = create_signal("Đang kiểm tra kết nối...".to_string());
    let (backend_ok, set_backend_ok) = create_signal(false);

    // Trạng thái Feature-State phục vụ chuyển đổi lịch sử đợt bay (Ghost-State-Free) & SSE Realtime
    let (active_faults, set_active_faults) = create_signal(Vec::<ModuleFaultStateItem>::new());
    let (has_feature_overlay, set_has_feature_overlay) = create_signal(false);
    let (status_banner, set_status_banner) = create_signal(Option::<String>::None);
    let (plant_id_map, set_plant_id_map) = create_signal(HashMap::<String, i32>::new());

    // Quản lý an toàn vòng đời Closure WASM <-> JS bằng StoredValue + on_cleanup (không dùng mem::forget)
    let click_closure_store = store_value(Option::<Closure<dyn FnMut(f64, JsValue)>>::None);
    let sse_source_store = store_value(Option::<web_sys::EventSource>::None);
    let sse_closure_store = store_value(Option::<Closure<dyn FnMut(web_sys::MessageEvent)>>::None);

    // 1. Kiểm tra kết nối Backend Rust Axum + PostGIS + Redis & mở luồng lắng nghe SSE thời gian thực
    create_effect(move |_| {
        spawn_local(async move {
            let url = format!("{}/api/health", api_base_url());
            match Request::get(&url).send().await {
                Ok(resp) => {
                    if let Ok(data) = resp.json::<HealthCheckResp>().await {
                        if data.postgis_connected {
                            let ping = data.db_ping_ms.unwrap_or(0.5);
                            let redis_txt = if data.redis_connected.unwrap_or(false) {
                                " + Redis"
                            } else {
                                ""
                            };
                            set_backend_ok.set(true);
                            set_backend_status.set(format!(
                                "Đã kết nối PostGIS{} & Rust Axum ({:.2} ms)",
                                redis_txt, ping
                            ));
                        } else {
                            set_backend_ok.set(false);
                            set_backend_status.set("Chưa kết nối PostGIS".to_string());
                        }
                    }
                }
                Err(_) => {
                    set_backend_ok.set(false);
                    set_backend_status.set("Backend Rust Axum chưa bật (Port 8080)".to_string());
                }
            }

            // Đồng bộ bảng ánh xạ plant_code -> plant_id thực tế từ PostGIS để lọc sự kiện SSE chuẩn xác
            let plants_url = format!("{}/api/plants", api_base_url());
            if let Ok(resp) = Request::get(&plants_url).send().await {
                if let Ok(list) = resp.json::<PlantsListResp>().await {
                    let map: HashMap<String, i32> = list
                        .plants
                        .into_iter()
                        .map(|p| (p.plant_code.to_uppercase(), p.id))
                        .collect();
                    if !map.is_empty() {
                        set_plant_id_map.set(map);
                    }
                }
            }
        });

        // Kết nối luồng sự kiện thời gian thực SSE `/api/events/stream`
        let sse_url = format!("{}/api/events/stream", api_base_url());
        if let Ok(es) = web_sys::EventSource::new(&sse_url) {
            let cb = Closure::wrap(Box::new(move |ev: web_sys::MessageEvent| {
                if let Some(json_txt) = ev.data().as_string() {
                    if let Ok(evt) = serde_json::from_str::<CampaignProgressEvent>(&json_txt) {
                        // Chỉ tô màu realtime lên bản đồ hiện tại khi là đợt bay mới nhất và đúng nhà máy đang mở
                        if !evt.is_latest_campaign {
                            return;
                        }
                        let cur_code = plant_code.get_untracked().to_uppercase();
                        let cur_plant_id = plant_id_map
                            .get_untracked()
                            .get(&cur_code)
                            .copied()
                            .unwrap_or_else(|| find_plant(&cur_code).default_plant_id);
                        if evt.plant_id != cur_plant_id {
                            return;
                        }

                        let mut incoming_faults = Vec::with_capacity(evt.updated_modules.len());
                        for item in &evt.updated_modules {
                            let f_str = format!("{:?}", item.fault_class);
                            let p_str = format!("{:?}", item.om_priority);
                            upsert_single_module_state(
                                item.mvt_id as f64,
                                item.iec_coa_class,
                                &f_str,
                                &p_str,
                            );
                            incoming_faults.push(ModuleFaultStateItem {
                                mvt_id: item.mvt_id,
                                fault_class: item.fault_class,
                                iec_coa_class: item.iec_coa_class,
                                om_priority: item.om_priority,
                                qc_status: item.qc_status,
                            });
                        }
                        set_active_faults.update(|list| {
                            for f in incoming_faults {
                                if let Some(existing) = list.iter_mut().find(|x| x.mvt_id == f.mvt_id) {
                                    *existing = f;
                                } else {
                                    list.push(f);
                                }
                            }
                        });
                        set_has_feature_overlay.set(true);
                        let cur_filter = active_filter.get_untracked();
                        if cur_filter == "COA2" || cur_filter == "COA3" {
                            let faults_now = active_faults.get_untracked();
                            filter_modules_on_webgl(&faults_now, true, &cur_filter);
                        }
                        set_status_banner.set(Some(format!(
                            "SSE Realtime: Đã cập nhật {} tấm pin lỗi ({}/{} cặp ảnh)",
                            evt.updated_modules.len(),
                            evt.progress.processed_pairs,
                            evt.progress.total_pairs
                        )));
                    }
                }
            }) as Box<dyn FnMut(web_sys::MessageEvent)>);

            let _ = es.add_event_listener_with_callback("campaign_event", cb.as_ref().unchecked_ref());
            sse_closure_store.set_value(Some(cb));
            sse_source_store.set_value(Some(es));
        }
    });

    // 2. Khởi tạo / chuyển đổi bản đồ MapLibre GL JS 60 FPS khi đổi nhà máy (sau khi DOM mount)
    create_effect(move |_| {
        let code = plant_code.get();
        let plant = find_plant(&code);

        set_selected_module.set(None);
        set_active_filter.set("ALL".to_string());
        set_active_faults.set(Vec::new());
        set_has_feature_overlay.set(false);
        set_status_banner.set(None);

        request_animation_frame(move || {
            let on_click = Closure::wrap(Box::new(move |_mvt_id: f64, props_js: JsValue| {
                if let Ok(info) = serde_wasm_bindgen::from_value::<SelectedModuleInfo>(props_js) {
                    set_selected_module.set(Some(info));
                }
            }) as Box<dyn FnMut(f64, JsValue)>);

            let base = api_base_url();
            let pmtiles_url = format!("{}{}", base, plant.pmtiles_path);
            let mvt_template = format!("{}/api/tiles/{}/{{z}}/{{x}}/{{y}}.mvt", base, plant.code);

            init_solargis_map(
                "solargis-map-canvas",
                &pmtiles_url,
                &mvt_template,
                plant.center_lon,
                plant.center_lat,
                plant.zoom,
                &on_click,
            );

            click_closure_store.set_value(Some(on_click));
        });
    });

    on_cleanup(move || {
        if let Some(es) = sse_source_store.get_value() {
            es.close();
        }
        sse_source_store.set_value(None);
        sse_closure_store.set_value(None);
        click_closure_store.set_value(None);
    });

    // Hành động 1: Nạp gói JSON lỗi lịch sử qua khóa nguyên `mvt_id` (chống Ghost State)
    let on_load_historical_faults = move |_| {
        let code = plant_code.get_untracked();
        spawn_local(async move {
            let url = format!("{}/api/plants/{}/sample_fault_mvt_ids", api_base_url(), code);
            match Request::get(&url).send().await {
                Ok(resp) => match resp.json::<SampleFaultsResp>().await {
                    Ok(payload) => {
                        let count = payload.faults.len();
                        let dt_ms = sync_fault_list_to_webgl(false, &payload.faults);
                        set_active_faults.set(payload.faults);
                        set_has_feature_overlay.set(true);
                        set_status_banner.set(Some(format!(
                            "WASM -> WebGL: Đã áp {} tấm pin lỗi theo khóa nguyên mvt_id trong {:.2} ms",
                            count, dt_ms
                        )));
                    }
                    Err(_) => {
                        set_status_banner.set(Some("Lỗi giải mã JSON từ sample_fault_mvt_ids".to_string()));
                    }
                },
                Err(_) => {
                    set_status_banner.set(Some(
                        "Không thể kết nối Backend cổng 8080 (kiểm tra solar_backend)".to_string(),
                    ));
                }
            }
        });
    };

    // Hành động 2: Xóa sạch Ghost State (`removeFeatureState`)
    let on_clear_ghost_state = move |_| {
        let dt_ms = apply_campaign_fault_states(true, JsValue::NULL);
        set_active_faults.set(Vec::new());
        set_has_feature_overlay.set(false);
        set_active_filter.set("ALL".to_string());
        set_status_banner.set(Some(format!(
            "Đã gọi removeFeatureState xóa sạch bóng ma trạng thái trong {:.2} ms",
            dt_ms
        )));
    };

    // Hành động 3: Kích hoạt luồng Mock End-to-End 10 cặp ảnh mẫu (Tuần 3 - Đầu việc 3.3)
    let on_trigger_mock_pipeline = move |_| {
        let code = plant_code.get_untracked();
        spawn_local(async move {
            let url = format!("{}/api/campaigns/mock_run_10pairs", api_base_url());
            let body = serde_json::json!({
                "plant_code": code,
                "pair_count": 10,
                "irradiance_wm2": 845.0
            });
            match Request::post(&url)
                .header("Content-Type", "application/json")
                .body(body.to_string())
            {
                Ok(req_builder) => match req_builder.send().await {
                    Ok(resp) if resp.ok() => {
                        set_status_banner.set(Some(format!(
                            "Đã đẩy Job 10 cặp ảnh {} vào Redis Queue -> Đang chờ SSE từ AI Worker...",
                            code
                        )));
                    }
                    _ => {
                        set_status_banner.set(Some(
                            "Không thể kích hoạt mock_run_10pairs (kiểm tra PostGIS & Redis)".to_string(),
                        ));
                    }
                },
                Err(_) => {}
            }
        });
    };

    // Hành động 4: Bộ lọc mảng `Vec<f64>` trên bộ nhớ tuyến tính WASM (Lách MapLibre Issue #6213)
    let apply_filter = move |mode: &'static str| {
        set_active_filter.set(mode.to_string());
        let faults = active_faults.get_untracked();
        let has_overlay = has_feature_overlay.get_untracked();
        filter_modules_on_webgl(&faults, has_overlay, mode);
    };

    view! {
        <div style="display:flex; height:100vh; width:100vw; overflow:hidden;">
            <aside style="width:395px; background:#1e293b; border-right:1px solid #334155; padding:18px; display:flex; flex-direction:column; gap:13px; overflow-y:auto;">
                <div>
                    <h1 style="font-size:18px; font-weight:700; margin:0 0 4px 0; color:#38bdf8;">
                        "SOLARGIS DIGITAL TWIN"
                    </h1>
                    <p style="font-size:12px; color:#94a3b8; margin:0;">
                        "100% Full-Stack Rust (Axum + Leptos WASM + MapLibre 60 FPS)"
                    </p>
                </div>

                <div style="padding:9px 12px; border-radius:6px; background:#0f172a; font-size:12.5px;">
                    <strong>"Trạng thái Backend: "</strong>
                    <span style=move || if backend_ok.get() { "color:#4ade80;" } else { "color:#fbbf24;" }>
                        {move || backend_status.get()}
                    </span>
                </div>

                <div>
                    <label style="font-size:12.5px; font-weight:600; display:block; margin-bottom:6px;">
                        "Chọn Nhà máy Điện mặt trời (4 Trang trại Ninh Thuận):"
                    </label>
                    <select
                        prop:value=move || plant_code.get()
                        on:change=move |ev| {
                            let val = event_target_value(&ev);
                            set_plant_code.set(val);
                        }
                        style="width:100%; padding:8px 10px; border-radius:6px; background:#0f172a; color:#f8fafc; border:1px solid #475569;"
                    >
                        {PLANTS_CATALOG.iter().map(|p| {
                            view! { <option value=p.code>{p.label}</option> }
                        }).collect_view()}
                    </select>
                    <div style="font-size:11.5px; color:#94a3b8; margin-top:5px;">
                        {move || {
                            let p = find_plant(&plant_code.get());
                            view! {
                                <span>
                                    "Tổng số tấm pin: "
                                    <strong style="color:#f8fafc;">{format_thousands(p.total_modules)}</strong>
                                    " (Khôi phục vùng méo PCA: "
                                    <strong style="color:#38bdf8;">"+" {format_thousands(p.recovered_modules)}</strong>
                                    ")"
                                </span>
                            }
                        }}
                    </div>
                </div>

                <div style="padding:11px; border-radius:6px; background:#0f172a; border:1px solid #334155; font-size:12px;">
                    <div style="font-weight:700; color:#fbbf24; margin-bottom:6px;">
                        "Kiểm chứng Mốc M1 & Tuần 3: mvt_id, Ghost State & SSE"
                    </div>
                    <div style="display:flex; gap:6px; margin-bottom:6px;">
                        <button
                            on:click=on_load_historical_faults
                            style="flex:1; padding:7px 8px; border-radius:5px; border:1px solid #f59e0b; background:#78350f; color:#fef3c7; cursor:pointer; font-size:11.5px; font-weight:600;"
                        >
                            "Nạp JSON Lỗi (setFeatureState)"
                        </button>
                        <button
                            on:click=on_clear_ghost_state
                            style="flex:1; padding:7px 8px; border-radius:5px; border:1px solid #475569; background:#1e293b; color:#e2e8f0; cursor:pointer; font-size:11.5px; font-weight:600;"
                        >
                            "Xóa Ghost (removeFeatureState)"
                        </button>
                    </div>
                    <button
                        on:click=on_trigger_mock_pipeline
                        style="width:100%; padding:7px 8px; border-radius:5px; border:1px solid #0ea5e9; background:#0c4a6e; color:#e0f2fe; cursor:pointer; font-size:11.5px; font-weight:600;"
                    >
                        "Chạy Mock Pipeline 10 Cặp Ảnh (Redis -> PostGIS -> SSE)"
                    </button>
                    {move || status_banner.get().map(|msg| view! {
                        <div style="margin-top:6px; color:#4ade80; font-size:11.5px;">{msg}</div>
                    })}
                </div>

                <div>
                    <label style="font-size:12.5px; font-weight:600; display:block; margin-bottom:6px;">
                        "Bộ lọc WASM Chuẩn IEC TS 62446-3 & Vùng méo PCA:"
                    </label>
                    <div style="display:grid; grid-template-columns:1fr 1fr; gap:6px;">
                        {[
                            ("ALL", "Tất cả (100%)"),
                            ("RECOVERED", "Vùng méo PCA"),
                            ("COA2", "CoA 2 (Vàng)"),
                            ("COA3", "CoA 3 (Đỏ)"),
                        ].into_iter().map(|(id, label)| {
                            view! {
                                <button
                                    on:click=move |_| apply_filter(id)
                                    style=move || format!(
                                        "padding:7px 8px; border-radius:6px; border:1px solid #475569; cursor:pointer; font-size:12px; font-weight:600; color:#f8fafc; background:{};",
                                        if active_filter.get() == id { "#0284c7" } else { "#0f172a" }
                                    )
                                >
                                    {label}
                                </button>
                            }
                        }).collect_view()}
                    </div>
                </div>

                <div style="padding:11px; border-radius:6px; background:#0f172a; font-size:12px;">
                    <div style="font-weight:600; margin-bottom:6px;">"Chú giải Phân hạng IEC TS 62446-3:"</div>
                    <div style="display:flex; align-items:center; gap:8px; margin-bottom:4px;">
                        <span style="width:12px; height:12px; border-radius:3px; background:#22c55e; display:inline-block;"></span>
                        <span>"CoA 1: Khỏe mạnh (Normal / OK)"</span>
                    </div>
                    <div style="display:flex; align-items:center; gap:8px; margin-bottom:4px;">
                        <span style="width:12px; height:12px; border-radius:3px; background:#f59e0b; display:inline-block;"></span>
                        <span>"CoA 2: Bất thường nhiệt (Theo dõi O&M)"</span>
                    </div>
                    <div style="display:flex; align-items:center; gap:8px; margin-bottom:4px;">
                        <span style="width:12px; height:12px; border-radius:3px; background:#ef4444; display:inline-block;"></span>
                        <span>"CoA 3: Nguy cơ mất an toàn (Can thiệp sớm)"</span>
                    </div>
                    <div style="display:flex; align-items:center; gap:8px;">
                        <span style="width:12px; height:12px; border-radius:3px; border:2px solid #38bdf8; display:inline-block;"></span>
                        <span>"Viền xanh dương: Tấm pin vùng méo khôi phục bởi PCA"</span>
                    </div>
                </div>

                <div style="padding:13px; border-radius:8px; background:#0f172a; border:1px solid #334155; flex:1;">
                    <div style="font-weight:700; font-size:13.5px; margin-bottom:8px; color:#38bdf8;">
                        "Chi tiết Tấm pin (Leptos Signal Inspector)"
                    </div>
                    {move || match selected_module.get() {
                        Some(info) => {
                            let badge_bg = match info.current_coa_class {
                                3 => "#ef4444",
                                2 => "#f59e0b",
                                _ => "#22c55e",
                            };
                            view! {
                                <div style="font-size:12.5px; line-height:1.65;">
                                    <div>
                                        <strong>"Mã định danh (module_id):"</strong>
                                        <div style="color:#4ade80; font-family:monospace; font-size:13px;">
                                            {info.module_id}
                                        </div>
                                    </div>
                                    <div>
                                        <strong>"Khóa nguyên Vector Tile (mvt_id): "</strong>
                                        <code>{info.mvt_id}</code>
                                    </div>
                                    <div>
                                        <strong>"Hàng (Row_ID) / Thứ tự (ID_Pin): "</strong>
                                        "Hàng " {info.row_id} " — Tấm #" {info.pin_index}
                                    </div>
                                    <div>
                                        <strong>"Trạng thái sức khỏe: "</strong>
                                        <code>{info.current_health_status}</code>
                                    </div>
                                    <div>
                                        <strong>"Phân hạng IEC 62446-3: "</strong>
                                        <span style=format!(
                                            "padding:2px 6px; border-radius:4px; background:{}; color:#0f172a; font-weight:700;",
                                            badge_bg
                                        )>
                                            "CoA " {info.current_coa_class}
                                        </span>
                                    </div>
                                    <div>
                                        <strong>"Khôi phục vùng méo Ortho: "</strong>
                                        {if info.is_distorted_recovered {
                                            view! { <span style="color:#38bdf8; font-weight:600;">"Có (PCA + DBSCAN)"</span> }.into_view()
                                        } else {
                                            view! { <span>"Không (Lưới chuẩn QGIS)"</span> }.into_view()
                                        }}
                                    </div>
                                </div>
                            }.into_view()
                        }
                        None => view! {
                            <p style="font-size:12px; color:#94a3b8; margin:0;">
                                "Bấm trực tiếp vào bất kỳ tấm pin nào trên bản đồ WebGL bên phải để gửi callback qua cầu nối #[wasm_bindgen] về Signal của Leptos."
                            </p>
                        }.into_view()
                    }}
                </div>
            </aside>

            <main style="flex:1; position:relative;">
                <div id="solargis-map-canvas" style="width:100%; height:100%;"></div>
            </main>
        </div>
    }
}

fn main() {
    mount_to_body(|| view! { <SolarDigitalTwinApp /> });
}
