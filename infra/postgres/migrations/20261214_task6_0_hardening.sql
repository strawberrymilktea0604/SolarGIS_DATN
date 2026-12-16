-- =============================================================================
-- Migration Idempotent: Đầu việc 6.0 (Contract-Preserving Hardening)
-- Áp dụng an toàn cho volume PostGIS đang chạy mà không cần xóa dữ liệu 145.979 tấm pin
-- Chạy lệnh:
--   Get-Content infra/postgres/migrations/20261214_task6_0_hardening.sql | docker exec -i solargis_postgis psql -U solargis -d solargis_db
-- =============================================================================

BEGIN;

-- 1. Kích hoạt pg_trgm & các GIN trigram index phục vụ tìm kiếm ILIKE tức thì
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX IF NOT EXISTS idx_solar_modules_id_trgm ON solar_modules USING GIN (module_id gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_solar_blocks_code_trgm ON solar_blocks USING GIN (block_code gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_solar_strings_code_trgm ON solar_strings USING GIN (string_code gin_trgm_ops);

-- 2. Thêm cột pre-projected EPSG:3857 (geom_3857) và GIST index tương ứng
ALTER TABLE solar_modules ADD COLUMN IF NOT EXISTS geom_3857 GEOMETRY(Polygon, 3857);

UPDATE solar_modules
SET geom_3857 = ST_Transform(geom, 3857)
WHERE geom_3857 IS NULL AND geom IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_solar_modules_geom_3857 ON solar_modules USING GIST (geom_3857);

COMMIT;

-- 3. Nạp lại các trigger & hàm MVT mới nhất (02_triggers.sql + 03_mvt_funcs.sql)
CREATE OR REPLACE FUNCTION fn_sync_solar_module_geom_3857()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.geom IS NOT NULL THEN
        NEW.geom_3857 := ST_Transform(NEW.geom, 3857);
    ELSE
        NEW.geom_3857 := NULL;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_sync_solar_module_geom_3857 ON solar_modules;
CREATE TRIGGER trg_sync_solar_module_geom_3857
BEFORE INSERT OR UPDATE OF geom ON solar_modules
FOR EACH ROW EXECUTE FUNCTION fn_sync_solar_module_geom_3857();

CREATE OR REPLACE FUNCTION fn_recompute_single_module_health(
    p_campaign_id UUID,
    p_module_id VARCHAR
) RETURNS VOID AS $$
DECLARE
    v_plant_id INT;
    v_camp_date TIMESTAMPTZ;
    v_latest_cid UUID;
    v_latest_date TIMESTAMPTZ;
    v_top_fault TEXT;
    v_top_coa SMALLINT;
BEGIN
    IF p_module_id IS NULL THEN
        RETURN;
    END IF;

    SELECT plant_id, flight_date INTO v_plant_id, v_camp_date
    FROM flight_campaigns WHERE id = p_campaign_id;

    IF v_plant_id IS NULL THEN
        SELECT plant_id INTO v_plant_id
        FROM solar_modules WHERE module_id = p_module_id;
    END IF;

    IF v_plant_id IS NULL THEN
        RETURN;
    END IF;

    SELECT fc.id, fc.flight_date INTO v_latest_cid, v_latest_date
    FROM flight_campaigns fc
    WHERE fc.plant_id = v_plant_id
      AND fc.status NOT IN ('PENDING', 'FAILED')
      AND (
          fc.status = 'COMPLETED'
          OR EXISTS (
              SELECT 1 FROM module_inspection_logs l WHERE l.campaign_id = fc.id
          )
      )
    ORDER BY fc.flight_date DESC, fc.created_at DESC
    LIMIT 1;

    IF v_camp_date IS NOT NULL AND v_latest_date IS NOT NULL
       AND v_camp_date < v_latest_date AND p_campaign_id <> v_latest_cid THEN
        RETURN;
    END IF;

    IF v_latest_cid IS NULL THEN
        UPDATE solar_modules
        SET current_health_status = 'NORMAL',
            current_coa_class = 1
        WHERE module_id = p_module_id;
        RETURN;
    END IF;

    SELECT fault_class, iec_coa_class INTO v_top_fault, v_top_coa
    FROM module_inspection_logs
    WHERE campaign_id = v_latest_cid
      AND module_id = p_module_id
      AND qc_status <> 'QC_REJECTED'
    ORDER BY iec_coa_class DESC,
             CASE fault_class
                 WHEN 'ModuleOpenCircuit' THEN 4
                 WHEN 'Bypass' THEN 3
                 WHEN 'MultiHotSpot' THEN 2
                 ELSE 1
             END DESC,
             temp_delta_measured_c DESC
    LIMIT 1;

    UPDATE solar_modules
    SET current_health_status = COALESCE(v_top_fault, 'NORMAL'),
        current_coa_class = COALESCE(v_top_coa, 1)
    WHERE module_id = p_module_id;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION fn_sync_module_health_after_inspection()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        PERFORM fn_recompute_single_module_health(OLD.campaign_id, OLD.module_id);
        RETURN OLD;
    ELSIF TG_OP = 'UPDATE' THEN
        IF OLD.module_id IS DISTINCT FROM NEW.module_id THEN
            PERFORM fn_recompute_single_module_health(OLD.campaign_id, OLD.module_id);
        END IF;
        PERFORM fn_recompute_single_module_health(NEW.campaign_id, NEW.module_id);
        RETURN NEW;
    ELSE
        PERFORM fn_recompute_single_module_health(NEW.campaign_id, NEW.module_id);
        RETURN NEW;
    END IF;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_sync_module_health_after_inspection ON module_inspection_logs;
CREATE TRIGGER trg_sync_module_health_after_inspection
AFTER INSERT OR UPDATE OR DELETE ON module_inspection_logs
FOR EACH ROW EXECUTE FUNCTION fn_sync_module_health_after_inspection();

CREATE OR REPLACE FUNCTION fn_get_latest_valid_campaign_id(p_plant_id INT)
RETURNS UUID AS $$
    SELECT fc.id
    FROM flight_campaigns fc
    WHERE fc.plant_id = p_plant_id
      AND fc.status NOT IN ('PENDING', 'FAILED')
      AND (
          fc.status = 'COMPLETED'
          OR EXISTS (
              SELECT 1 FROM module_inspection_logs l WHERE l.campaign_id = fc.id
          )
      )
    ORDER BY fc.flight_date DESC, fc.created_at DESC
    LIMIT 1;
$$ LANGUAGE sql STABLE;

CREATE OR REPLACE FUNCTION fn_reconcile_plant_after_campaign_delete()
RETURNS TRIGGER AS $$
DECLARE
    v_latest_cid UUID;
BEGIN
    v_latest_cid := fn_get_latest_valid_campaign_id(OLD.plant_id);

    IF v_latest_cid IS NULL THEN
        UPDATE solar_modules
        SET current_health_status = 'NORMAL',
            current_coa_class = 1
        WHERE plant_id = OLD.plant_id
          AND (current_coa_class <> 1 OR current_health_status <> 'NORMAL');
        RETURN OLD;
    END IF;

    UPDATE solar_modules m
    SET current_health_status = COALESCE(top_log.fault_class, 'NORMAL'),
        current_coa_class = COALESCE(top_log.iec_coa_class, 1)
    FROM solar_modules m2
    LEFT JOIN LATERAL (
        SELECT l.fault_class, l.iec_coa_class
        FROM module_inspection_logs l
        WHERE l.campaign_id = v_latest_cid
          AND l.module_id = m2.module_id
          AND l.qc_status <> 'QC_REJECTED'
        ORDER BY l.iec_coa_class DESC,
                 CASE l.fault_class
                     WHEN 'ModuleOpenCircuit' THEN 4
                     WHEN 'Bypass' THEN 3
                     WHEN 'MultiHotSpot' THEN 2
                     ELSE 1
                 END DESC,
                 l.temp_delta_measured_c DESC
        LIMIT 1
    ) top_log ON TRUE
    WHERE m.module_id = m2.module_id
      AND m2.plant_id = OLD.plant_id
      AND (
          m.current_health_status IS DISTINCT FROM COALESCE(top_log.fault_class, 'NORMAL')
          OR m.current_coa_class IS DISTINCT FROM COALESCE(top_log.iec_coa_class, 1)
      );

    RETURN OLD;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_reconcile_plant_after_campaign_delete ON flight_campaigns;
CREATE TRIGGER trg_reconcile_plant_after_campaign_delete
AFTER DELETE ON flight_campaigns
FOR EACH ROW EXECUTE FUNCTION fn_reconcile_plant_after_campaign_delete();

-- Trigger tự động đối soát khi đợt bay mới nhất chuyển sang COMPLETED (đảm bảo đợt 0 lỗi như TT12 reset tấm cũ về NORMAL)
CREATE OR REPLACE FUNCTION fn_reconcile_plant_after_campaign_complete()
RETURNS TRIGGER AS $$
DECLARE
    v_latest_cid UUID;
BEGIN
    IF NEW.status <> 'COMPLETED' OR OLD.status IS NOT DISTINCT FROM NEW.status THEN
        RETURN NEW;
    END IF;

    v_latest_cid := fn_get_latest_valid_campaign_id(NEW.plant_id);
    IF v_latest_cid IS DISTINCT FROM NEW.id THEN
        RETURN NEW;
    END IF;

    UPDATE solar_modules m
    SET current_health_status = COALESCE(top_log.fault_class, 'NORMAL'),
        current_coa_class = COALESCE(top_log.iec_coa_class, 1)
    FROM solar_modules m2
    LEFT JOIN LATERAL (
        SELECT l.fault_class, l.iec_coa_class
        FROM module_inspection_logs l
        WHERE l.campaign_id = NEW.id
          AND l.module_id = m2.module_id
          AND l.qc_status <> 'QC_REJECTED'
        ORDER BY l.iec_coa_class DESC,
                 CASE l.fault_class
                     WHEN 'ModuleOpenCircuit' THEN 4
                     WHEN 'Bypass' THEN 3
                     WHEN 'MultiHotSpot' THEN 2
                     ELSE 1
                 END DESC,
                 l.temp_delta_measured_c DESC
        LIMIT 1
    ) top_log ON TRUE
    WHERE m.module_id = m2.module_id
      AND m2.plant_id = NEW.plant_id
      AND (
          m.current_health_status IS DISTINCT FROM COALESCE(top_log.fault_class, 'NORMAL')
          OR m.current_coa_class IS DISTINCT FROM COALESCE(top_log.iec_coa_class, 1)
      );

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_reconcile_plant_after_campaign_complete ON flight_campaigns;
CREATE TRIGGER trg_reconcile_plant_after_campaign_complete
AFTER UPDATE OF status ON flight_campaigns
FOR EACH ROW EXECUTE FUNCTION fn_reconcile_plant_after_campaign_complete();

CREATE OR REPLACE FUNCTION get_solar_modules_mvt(
    p_z INT,
    p_x INT,
    p_y INT,
    p_plant_id INT
) RETURNS BYTEA AS $$
DECLARE
    v_mvt BYTEA;
    v_env GEOMETRY := ST_TileEnvelope(p_z, p_x, p_y);
    v_env_margin GEOMETRY := ST_TileEnvelope(p_z, p_x, p_y, margin => (64.0 / 4096.0));
BEGIN
    SELECT ST_AsMVT(tile, 'solar_modules_layer', 4096, 'geom', 'mvt_id') INTO v_mvt
    FROM (
        SELECT
            m.mvt_id,
            m.mvt_id AS mvt_id_prop,
            m.module_id,
            m.row_id,
            m.pin_index,
            m.is_distorted_recovered,
            m.current_health_status,
            m.current_coa_class,
            ST_AsMVTGeom(
                COALESCE(m.geom_3857, ST_Transform(m.geom, 3857)),
                v_env,
                4096,
                64,
                true
            ) AS geom
        FROM solar_modules m
        WHERE m.plant_id = p_plant_id
          AND (
              m.geom_3857 && v_env_margin
              OR (m.geom_3857 IS NULL AND m.geom && ST_Transform(v_env_margin, 32649))
          )
    ) AS tile
    WHERE geom IS NOT NULL;

    RETURN COALESCE(v_mvt, ''::BYTEA);
END;
$$ LANGUAGE plpgsql STABLE PARALLEL SAFE;

ANALYZE solar_modules;
ANALYZE solar_blocks;
ANALYZE solar_strings;
