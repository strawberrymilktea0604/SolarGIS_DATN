//! Bộ đệm Vector Tiles (MVT) có ETag, xóa chọn lọc theo `plant_id` và lưu QC diagnostics trên Redis.

use std::{
    collections::HashMap,
    sync::{Arc, RwLock},
};
use uuid::Uuid;

use crate::config::{REDIS_QC_DIAG_KEY_PREFIX, REDIS_QC_DIAG_TTL_SECS};
use crate::state::{AppState, CachedMvtTile, CampaignStripQcDiagnostics};

fn fnv1a_64(data: &[u8]) -> u64 {
    let mut hash: u64 = 0xcbf29ce484222325;
    for &b in data {
        hash ^= b as u64;
        hash = hash.wrapping_mul(0x100000001b3);
    }
    hash
}

pub(crate) fn compute_mvt_etag(bytes: &[u8]) -> String {
    format!("\"mvt-{:016x}-{}\"", fnv1a_64(bytes), bytes.len())
}

pub(crate) fn etag_matches(if_none_match: Option<&str>, etag: &str) -> bool {
    let Some(header_val) = if_none_match else {
        return false;
    };
    let normalized_target = etag.trim().trim_start_matches("W/").trim();
    header_val.split(',').any(|part| {
        let candidate = part.trim();
        candidate == "*" || candidate.trim_start_matches("W/").trim() == normalized_target
    })
}

pub(crate) fn invalidate_plant_tile_cache(
    tile_cache: &Arc<RwLock<HashMap<String, CachedMvtTile>>>,
    plant_id_opt: Option<i32>,
) {
    if let Ok(mut guard) = tile_cache.write() {
        match plant_id_opt {
            Some(pid) => {
                let prefix = format!("{}:", pid);
                guard.retain(|k, _| !k.starts_with(&prefix));
            }
            None => guard.clear(),
        }
    }
}

pub(crate) fn extract_plant_id_from_pubsub_payload(payload: &str) -> Option<i32> {
    serde_json::from_str::<serde_json::Value>(payload)
        .ok()
        .and_then(|v| v.get("plant_id").and_then(|x| x.as_i64()))
        .and_then(|id| i32::try_from(id).ok())
}

pub(crate) fn record_strip_qc_diagnostics_from_payload(
    store: &Arc<RwLock<HashMap<Uuid, CampaignStripQcDiagnostics>>>,
    payload: &str,
) -> Option<(Uuid, CampaignStripQcDiagnostics)> {
    let val = serde_json::from_str::<serde_json::Value>(payload).ok()?;
    if val.get("event_type").and_then(|v| v.as_str()) != Some("STRIP_PROCESSED") {
        return None;
    }
    let cid_str = val.get("campaign_id").and_then(|v| v.as_str())?;
    let cid = Uuid::parse_str(cid_str).ok()?;
    let unmatched = val
        .get("unmatched_observations_count")
        .and_then(|v| v.as_i64())
        .unwrap_or(0)
        .max(0) as i32;
    let aisle_rate = val
        .get("mean_aisle_intrusion_rate")
        .and_then(|v| v.as_f64());
    let aisle_warn = val
        .get("aisle_intrusion_warning")
        .and_then(|v| v.as_bool())
        .unwrap_or_else(|| aisle_rate.map(|r| r > 0.08).unwrap_or(false));
    let warning_msg = val
        .get("strip_qc_warning")
        .and_then(|v| v.as_str())
        .map(str::to_string);

    let mut guard = store.write().ok()?;
    if guard.len() >= 512 && !guard.contains_key(&cid) {
        guard.clear();
    }
    let entry = guard.entry(cid).or_default();
    entry.unmatched_observations_count = entry.unmatched_observations_count.saturating_add(unmatched);
    if let Some(rate) = aisle_rate {
        entry.mean_aisle_intrusion_rate = Some(
            entry
                .mean_aisle_intrusion_rate
                .map(|prev| prev.max(rate))
                .unwrap_or(rate),
        );
    }
    entry.aisle_intrusion_warning = entry.aisle_intrusion_warning || aisle_warn;
    if let Some(msg) = warning_msg {
        entry.strip_qc_warning = Some(msg);
    }
    Some((cid, entry.clone()))
}

pub(crate) async fn persist_strip_qc_diagnostics_to_redis(
    redis_client: &redis::Client,
    campaign_id: Uuid,
    diag: &CampaignStripQcDiagnostics,
) {
    let Ok(serialized) = serde_json::to_string(diag) else {
        return;
    };
    let key = format!("{REDIS_QC_DIAG_KEY_PREFIX}{campaign_id}");
    if let Ok(mut conn) = redis_client.get_multiplexed_async_connection().await {
        let res: redis::RedisResult<()> = redis::cmd("SET")
            .arg(&key)
            .arg(&serialized)
            .arg("EX")
            .arg(REDIS_QC_DIAG_TTL_SECS)
            .query_async(&mut conn)
            .await;
        if let Err(err) = res {
            tracing::warn!("Không thể lưu chẩn đoán QC chiến dịch {} vào Redis: {}", campaign_id, err);
        }
    }
}

pub(crate) async fn load_strip_qc_diagnostics(
    state: &AppState,
    campaign_id: Uuid,
) -> CampaignStripQcDiagnostics {
    if let Some(cached) = state
        .campaign_qc_diagnostics
        .read()
        .ok()
        .and_then(|guard| guard.get(&campaign_id).cloned())
    {
        return cached;
    }

    let key = format!("{REDIS_QC_DIAG_KEY_PREFIX}{campaign_id}");
    let Ok(mut conn) = state.redis_client.get_multiplexed_async_connection().await else {
        return CampaignStripQcDiagnostics::default();
    };
    let raw: redis::RedisResult<Option<String>> = redis::cmd("GET")
        .arg(&key)
        .query_async(&mut conn)
        .await;
    let Ok(Some(json_str)) = raw else {
        return CampaignStripQcDiagnostics::default();
    };
    let Ok(diag) = serde_json::from_str::<CampaignStripQcDiagnostics>(&json_str) else {
        return CampaignStripQcDiagnostics::default();
    };
    if let Ok(mut guard) = state.campaign_qc_diagnostics.write() {
        guard.insert(campaign_id, diag.clone());
    }
    diag
}
