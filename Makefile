.PHONY: help up up-build up-web down logs psql benchmark-mvt ingest-tn19 check-rust test-python tiles-tn19 check-sync

help:
	@echo "SolarGIS Digital Twin - Command Reference"
	@echo "  make check-sync    - Verify & sync gitignored artifacts (.gpkg, .pmtiles, DJI SDK, .env)"
	@echo "  make up            - Start all 5 services (PostGIS, Redis, Rust Backend, NGINX Frontend, AI Worker)"
	@echo "  make up-build      - Build & start all 5 services in 1 command (Field GCS Mode)"
	@echo "  make up-web        - Start 4 Web/DB services (PostGIS, Redis, Rust Backend, NGINX Frontend)"
	@echo "  make down          - Stop all containers"
	@echo "  make logs          - Follow logs of all containers"
	@echo "  make psql          - Open interactive psql shell inside PostGIS container"
	@echo "  make benchmark-mvt - Seed 36,544 synthetic TN19 modules & run EXPLAIN ANALYZE (ST_AsMVT vs GeoJSON)"
	@echo "  make ingest-tn19   - Ingest data/gpkg/thuannam19_completed.gpkg into PostGIS"
	@echo "  make check-rust    - Run cargo check, workspace tests & wasm32 check on Module 3"
	@echo "  make test-python   - Run pytest on spatial_grid_index and modules"
	@echo "  make tiles-tn19    - Build XYZ WebP & PMTiles for Thuan Nam 19"

up:
	docker compose --env-file .env -f infra/docker-compose.yml up -d

up-build:
	docker compose --env-file .env -f infra/docker-compose.yml up -d --build

up-web:
	docker compose --env-file .env -f infra/docker-compose.yml up -d --build postgis redis backend frontend

down:
	docker compose --env-file .env -f infra/docker-compose.yml down

logs:
	docker compose --env-file .env -f infra/docker-compose.yml logs -f

psql:
	docker exec -it solargis_postgis psql -U solargis -d solargis_db

benchmark-mvt:
	docker exec -it solargis_postgis psql -U solargis -d solargis_db -c "SELECT seed_synthetic_tn19_modules(36544); ANALYZE solar_modules; EXPLAIN (ANALYZE, BUFFERS) SELECT OCTET_LENGTH(get_solar_modules_mvt(18, 209348, 122145, 1));"

ingest-tn19:
	python infra/postgres/ingest_gpkg_to_postgis.py --gpkg data/gpkg/thuannam19_completed.gpkg --plant TN19

check-rust:
	cd modules/module3_digital_twin_app && cargo test --workspace && cargo check -p solar_frontend --target wasm32-unknown-unknown

test-python:
	python -m pytest packages/spatial_grid_index/tests modules/module1_ortho_pipeline/tests modules/module2_uav_thermal_ai -v

tiles-tn19:
	bash modules/module1_ortho_pipeline/scripts/04_build_pmtiles.sh

check-sync:
	python infra/check_sync_artifacts.py
