-- PostgreSQL 15+ / 18+ Production Schema for EstateML
-- Full parity with SQLite relational tables, foreign keys, and indexes.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name VARCHAR(160) NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role VARCHAR(32) NOT NULL DEFAULT 'user',
    preferred_region VARCHAR(64) NOT NULL DEFAULT 'ames_iowa',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS locations (
    id BIGSERIAL PRIMARY KEY,
    formatted_address TEXT NOT NULL,
    locality VARCHAR(160),
    city VARCHAR(120) NOT NULL,
    district VARCHAR(120),
    state VARCHAR(120) NOT NULL,
    country VARCHAR(120) NOT NULL,
    postal_code VARCHAR(32),
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    region_id VARCHAR(64) NOT NULL DEFAULT 'ames_iowa',
    source VARCHAR(64) NOT NULL DEFAULT 'manual',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS properties (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    location_id BIGINT REFERENCES locations(id) ON DELETE SET NULL,
    region_id VARCHAR(64) NOT NULL DEFAULT 'ames_iowa',
    title VARCHAR(200) NOT NULL,
    property_type VARCHAR(64) NOT NULL DEFAULT '1Fam',
    living_area DOUBLE PRECISION NOT NULL,
    land_area DOUBLE PRECISION,
    bedrooms INTEGER NOT NULL DEFAULT 3,
    bathrooms DOUBLE PRECISION NOT NULL DEFAULT 2.0,
    floors INTEGER NOT NULL DEFAULT 1,
    year_built INTEGER NOT NULL DEFAULT 2000,
    overall_quality INTEGER NOT NULL DEFAULT 6,
    listed_price DOUBLE PRECISION,
    currency_code VARCHAR(8) NOT NULL DEFAULT 'USD',
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS model_versions (
    id BIGSERIAL PRIMARY KEY,
    region_id VARCHAR(64) NOT NULL,
    version_tag VARCHAR(48) NOT NULL,
    algorithm VARCHAR(120) NOT NULL,
    artifact_name VARCHAR(200) NOT NULL,
    r2_score DOUBLE PRECISION,
    rmse DOUBLE PRECISION,
    mae DOUBLE PRECISION,
    cv_r2 DOUBLE PRECISION,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    trained_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (region_id, version_tag)
);

CREATE TABLE IF NOT EXISTS predictions (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    guest_token VARCHAR(128),
    property_id BIGINT REFERENCES properties(id) ON DELETE SET NULL,
    location_id BIGINT REFERENCES locations(id) ON DELETE SET NULL,
    model_version_id BIGINT REFERENCES model_versions(id) ON DELETE SET NULL,
    region_id VARCHAR(64) NOT NULL DEFAULT 'ames_iowa',
    predicted_price DOUBLE PRECISION NOT NULL,
    formatted_price VARCHAR(64) NOT NULL,
    currency_code VARCHAR(8) NOT NULL DEFAULT 'USD',
    uncertainty_lower DOUBLE PRECISION,
    uncertainty_upper DOUBLE PRECISION,
    confidence_note TEXT,
    features_json JSONB NOT NULL,
    explanation_json JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS prediction_history (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    guest_token VARCHAR(128),
    location_id BIGINT REFERENCES locations(id) ON DELETE SET NULL,
    property_id BIGINT REFERENCES properties(id) ON DELETE SET NULL,
    prediction_id BIGINT REFERENCES predictions(id) ON DELETE SET NULL,
    region_id VARCHAR(64) NOT NULL DEFAULT 'ames_iowa',
    currency_code VARCHAR(8) NOT NULL DEFAULT 'USD',
    model_version VARCHAR(48) NOT NULL DEFAULT 'v2.0.0',
    living_area DOUBLE PRECISION NOT NULL,
    overall_quality INTEGER NOT NULL,
    overall_condition INTEGER NOT NULL,
    bedrooms INTEGER NOT NULL,
    full_bathrooms INTEGER NOT NULL,
    half_bathrooms INTEGER NOT NULL,
    garage_capacity INTEGER NOT NULL,
    basement_area DOUBLE PRECISION NOT NULL,
    floors INTEGER NOT NULL,
    year_built INTEGER NOT NULL,
    year_remodeled INTEGER NOT NULL,
    neighborhood VARCHAR(120) NOT NULL,
    house_type VARCHAR(64) NOT NULL,
    exterior_quality VARCHAR(32) NOT NULL,
    garage_type VARCHAR(64) NOT NULL,
    address_summary TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    predicted_price DOUBLE PRECISION NOT NULL,
    formatted_price VARCHAR(64) NOT NULL,
    uncertainty_lower DOUBLE PRECISION,
    uncertainty_upper DOUBLE PRECISION,
    explanation_json JSONB,
    model_used VARCHAR(120) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS feedback (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    prediction_id BIGINT REFERENCES predictions(id) ON DELETE CASCADE,
    history_id BIGINT REFERENCES prediction_history(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment TEXT,
    actual_observed_price DOUBLE PRECISION,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Case-insensitive email uniqueness (PostgreSQL equivalent of SQLite COLLATE NOCASE)
CREATE UNIQUE INDEX IF NOT EXISTS uq_pg_users_email_lower ON users (LOWER(email));

-- Performance indexes matching SQLite index coverage
CREATE INDEX IF NOT EXISTS idx_pg_history_user_created ON prediction_history (user_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_pg_history_guest_created ON prediction_history (guest_token, id DESC);
CREATE INDEX IF NOT EXISTS idx_pg_history_region ON prediction_history (region_id);
CREATE INDEX IF NOT EXISTS idx_pg_predictions_user ON predictions (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_pg_locations_city_state ON locations (city, state);
CREATE INDEX IF NOT EXISTS idx_pg_locations_coords ON locations (latitude, longitude);
CREATE INDEX IF NOT EXISTS idx_pg_properties_region ON properties (region_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_pg_properties_user ON properties (user_id);
CREATE INDEX IF NOT EXISTS idx_pg_model_versions_active ON model_versions (region_id, is_active);
