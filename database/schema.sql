-- =====================================================================
--  FARM MANAGEMENT SYSTEM (FMS) - MySQL 8.0.16+ SCHEMA
--  Phase 1: Database design
--
--  Conventions
--   * Engine InnoDB, charset utf8mb4.
--   * "Major" transactional entities use CHAR(36) UUID primary keys
--     (DEFAULT (UUID()), requires MySQL 8.0.13+). Catalogue / lookup /
--     log tables use integer keys.
--   * All timestamps are DATETIME. The application sets every connection to
--     Africa/Nairobi (+03:00, no DST):  SET time_zone = '+03:00'
--   * Money = DECIMAL(14,2) (KES default). Quantities = DECIMAL(14,3).
--   * Soft delete = deleted_at / deleted_by on important operational rows.
--   * CHECK constraints are enforced from MySQL 8.0.16.
--   * Run with the mysql CLI (the file contains triggers using DELIMITER):
--         mysql -u root -p < database/schema.sql
-- =====================================================================

CREATE DATABASE IF NOT EXISTS farm_management
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE farm_management;

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- =====================================================================
-- MODULE 0 : GLOBAL LOOKUPS
-- =====================================================================

CREATE TABLE counties (
  county_id    SMALLINT UNSIGNED NOT NULL,            -- official county code 1..47
  county_name  VARCHAR(60) NOT NULL,
  PRIMARY KEY (county_id),
  UNIQUE KEY uq_counties_name (county_name)
) ENGINE=InnoDB;

CREATE TABLE units_of_measure (
  unit_code        VARCHAR(20) NOT NULL,              -- e.g. KG, L, PIECE
  unit_name        VARCHAR(60) NOT NULL,
  unit_type        ENUM('MASS','VOLUME','COUNT','AREA','LENGTH') NOT NULL,
  to_base_factor   DECIMAL(14,6) NULL,                -- factor to base unit of the type (KG, L); NULL = not convertible
  PRIMARY KEY (unit_code)
) ENGINE=InnoDB;

CREATE TABLE system_settings (
  setting_key    VARCHAR(100) NOT NULL,
  setting_value  VARCHAR(500) NOT NULL,
  value_type     ENUM('STRING','INT','DECIMAL','BOOL','JSON') NOT NULL DEFAULT 'STRING',
  description    VARCHAR(255) NULL,
  updated_by     CHAR(36) NULL,                       -- FK added after users
  updated_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (setting_key)
) ENGINE=InnoDB;

-- =====================================================================
-- MODULE 1 : USERS, ROLES, PERMISSIONS, FARMS
-- =====================================================================

CREATE TABLE roles (
  role_id      TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
  role_name    VARCHAR(30) NOT NULL,
  description  VARCHAR(255) NULL,
  PRIMARY KEY (role_id),
  UNIQUE KEY uq_roles_name (role_name)
) ENGINE=InnoDB;

CREATE TABLE permissions (
  permission_id    SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  permission_name  VARCHAR(80) NOT NULL,              -- e.g. inventory.issue
  module_name      VARCHAR(40) NOT NULL,
  description      VARCHAR(255) NULL,
  PRIMARY KEY (permission_id),
  UNIQUE KEY uq_permissions_name (permission_name)
) ENGINE=InnoDB;

CREATE TABLE role_permissions (
  id             INT UNSIGNED NOT NULL AUTO_INCREMENT,
  role_id        TINYINT UNSIGNED NOT NULL,
  permission_id  SMALLINT UNSIGNED NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_role_perm (role_id, permission_id),
  CONSTRAINT fk_rp_role FOREIGN KEY (role_id) REFERENCES roles(role_id) ON DELETE CASCADE,
  CONSTRAINT fk_rp_perm FOREIGN KEY (permission_id) REFERENCES permissions(permission_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE users (
  user_id                 CHAR(36) NOT NULL DEFAULT (UUID()),
  full_name               VARCHAR(150) NOT NULL,
  username                VARCHAR(50)  NOT NULL,
  email                   VARCHAR(190) NOT NULL,
  phone_number            VARCHAR(20)  NULL,
  password_hash           VARCHAR(255) NOT NULL,       -- Werkzeug hash, never plain text
  profile_photo           VARCHAR(500) NULL,
  role_id                 TINYINT UNSIGNED NOT NULL,   -- system-wide role (see farm_users for per-farm role)
  account_status          ENUM('PENDING','ACTIVE','INACTIVE','SUSPENDED') NOT NULL DEFAULT 'ACTIVE',
  must_change_password    TINYINT(1) NOT NULL DEFAULT 1,   -- forces change after owner-created/reset password
  failed_login_attempts   SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  locked_until            DATETIME NULL,
  last_login              DATETIME NULL,
  created_by              CHAR(36) NULL,
  created_at              DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at              DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at              DATETIME NULL,
  PRIMARY KEY (user_id),
  UNIQUE KEY uq_users_username (username),
  UNIQUE KEY uq_users_email (email),
  KEY ix_users_role (role_id),
  KEY ix_users_status (account_status),
  CONSTRAINT fk_users_role FOREIGN KEY (role_id) REFERENCES roles(role_id),
  CONSTRAINT fk_users_creator FOREIGN KEY (created_by) REFERENCES users(user_id) ON DELETE SET NULL
) ENGINE=InnoDB;

ALTER TABLE system_settings
  ADD CONSTRAINT fk_settings_user FOREIGN KEY (updated_by) REFERENCES users(user_id) ON DELETE SET NULL;

CREATE TABLE farms (
  farm_id            CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_name          VARCHAR(150) NOT NULL,
  farm_code          VARCHAR(30)  NOT NULL,
  owner_user_id      CHAR(36) NOT NULL,                -- every farm must have an owner
  county_id          SMALLINT UNSIGNED NULL,
  sub_county         VARCHAR(80) NULL,
  ward               VARCHAR(80) NULL,
  physical_location  VARCHAR(255) NULL,
  latitude           DECIMAL(9,6) NULL,
  longitude          DECIMAL(9,6) NULL,
  altitude_m         SMALLINT NULL,
  total_acreage      DECIMAL(10,2) NOT NULL DEFAULT 0,
  currency           CHAR(3) NOT NULL DEFAULT 'KES',
  timezone           VARCHAR(40) NOT NULL DEFAULT 'Africa/Nairobi',
  description        TEXT NULL,
  status             ENUM('ACTIVE','INACTIVE','ARCHIVED') NOT NULL DEFAULT 'ACTIVE',
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at         DATETIME NULL,
  PRIMARY KEY (farm_id),
  UNIQUE KEY uq_farms_code (farm_code),
  KEY ix_farms_owner (owner_user_id),
  KEY ix_farms_county (county_id),
  CONSTRAINT fk_farms_owner  FOREIGN KEY (owner_user_id) REFERENCES users(user_id),
  CONSTRAINT fk_farms_county FOREIGN KEY (county_id) REFERENCES counties(county_id),
  CONSTRAINT ck_farms_lat  CHECK (latitude  IS NULL OR latitude  BETWEEN -90  AND 90),
  CONSTRAINT ck_farms_lon  CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
  CONSTRAINT ck_farms_acre CHECK (total_acreage >= 0)
) ENGINE=InnoDB;

CREATE TABLE farm_users (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  farm_id      CHAR(36) NOT NULL,
  user_id      CHAR(36) NOT NULL,
  role_id      TINYINT UNSIGNED NOT NULL,             -- role the user holds ON THIS FARM
  assigned_by  CHAR(36) NULL,
  assigned_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  status       ENUM('ACTIVE','REVOKED') NOT NULL DEFAULT 'ACTIVE',
  revoked_at   DATETIME NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_farm_user (farm_id, user_id),
  KEY ix_fu_user (user_id, status),
  CONSTRAINT fk_fu_farm FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT fk_fu_user FOREIGN KEY (user_id) REFERENCES users(user_id),
  CONSTRAINT fk_fu_role FOREIGN KEY (role_id) REFERENCES roles(role_id),
  CONSTRAINT fk_fu_assigner FOREIGN KEY (assigned_by) REFERENCES users(user_id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE password_reset_tokens (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id        CHAR(36) NOT NULL,
  token_hash     CHAR(64) NOT NULL,                   -- SHA-256 of the emailed token; raw token never stored
  expires_at     DATETIME NOT NULL,
  used_at        DATETIME NULL,
  requested_ip   VARCHAR(45) NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_prt_hash (token_hash),
  KEY ix_prt_user (user_id),
  CONSTRAINT fk_prt_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE refresh_tokens (                         -- ADDED: supports refresh + logout + rotation
  token_id     CHAR(36) NOT NULL DEFAULT (UUID()),
  user_id      CHAR(36) NOT NULL,
  token_hash   CHAR(64) NOT NULL,
  expires_at   DATETIME NOT NULL,
  revoked_at   DATETIME NULL,
  ip_address   VARCHAR(45) NULL,
  user_agent   VARCHAR(255) NULL,
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (token_id),
  UNIQUE KEY uq_rt_hash (token_hash),
  KEY ix_rt_user (user_id, revoked_at),
  CONSTRAINT fk_rt_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE token_blocklist (                        -- ADDED: revoked access-token JTIs until they expire
  jti         CHAR(36) NOT NULL,
  user_id     CHAR(36) NULL,
  expires_at  DATETIME NOT NULL,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (jti),
  KEY ix_tb_expiry (expires_at)
) ENGINE=InnoDB;

-- =====================================================================
-- MODULE 2 : LAND, CROPS, PRODUCTION CYCLES
-- =====================================================================

CREATE TABLE seasons (                                -- ADDED: for "financial year or season" report filters
  season_id        CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id          CHAR(36) NOT NULL,
  season_name      VARCHAR(80) NOT NULL,              -- e.g. "Long Rains 2026"
  season_type      ENUM('LONG_RAINS','SHORT_RAINS','DRY_SEASON','IRRIGATED','OTHER') NOT NULL DEFAULT 'OTHER',
  start_date       DATE NOT NULL,
  end_date         DATE NOT NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (season_id),
  UNIQUE KEY uq_season (farm_id, season_name),
  CONSTRAINT fk_season_farm FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT ck_season_dates CHECK (end_date >= start_date)
) ENGINE=InnoDB;

CREATE TABLE farm_blocks (
  block_id         CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id          CHAR(36) NOT NULL,
  block_name       VARCHAR(100) NOT NULL,
  block_code       VARCHAR(30)  NOT NULL,
  acreage          DECIMAL(10,2) NOT NULL,
  soil_type        VARCHAR(60) NULL,
  irrigation_type  ENUM('RAIN_FED','DRIP','SPRINKLER','FURROW','FLOOD','OTHER') NOT NULL DEFAULT 'RAIN_FED',
  latitude         DECIMAL(9,6) NULL,
  longitude        DECIMAL(9,6) NULL,
  description      TEXT NULL,
  status           ENUM('ACTIVE','FALLOW','INACTIVE') NOT NULL DEFAULT 'ACTIVE',
  created_by       CHAR(36) NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at       DATETIME NULL,
  PRIMARY KEY (block_id),
  UNIQUE KEY uq_block_code (farm_id, block_code),
  UNIQUE KEY uq_block_farm (block_id, farm_id),        -- target for composite FKs (block must belong to the farm)
  CONSTRAINT fk_block_farm FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT fk_block_creator FOREIGN KEY (created_by) REFERENCES users(user_id) ON DELETE SET NULL,
  CONSTRAINT ck_block_acreage CHECK (acreage > 0)
) ENGINE=InnoDB;

CREATE TABLE crops (
  crop_id         SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  crop_name       VARCHAR(80) NOT NULL,
  scientific_name VARCHAR(120) NULL,
  crop_category   ENUM('VEGETABLE','CEREAL','LEGUME','ROOT_TUBER','FRUIT','CASH_CROP','OTHER') NOT NULL DEFAULT 'OTHER',
  description     TEXT NULL,
  crop_image      VARCHAR(500) NULL,
  default_yield_unit VARCHAR(20) NOT NULL DEFAULT 'KG',
  status          ENUM('ACTIVE','INACTIVE') NOT NULL DEFAULT 'ACTIVE',
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (crop_id),
  UNIQUE KEY uq_crop_name (crop_name),
  CONSTRAINT fk_crop_unit FOREIGN KEY (default_yield_unit) REFERENCES units_of_measure(unit_code)
) ENGINE=InnoDB;

CREATE TABLE crop_varieties (
  variety_id           INT UNSIGNED NOT NULL AUTO_INCREMENT,
  crop_id              SMALLINT UNSIGNED NOT NULL,
  variety_name         VARCHAR(100) NOT NULL,
  description          TEXT NULL,
  maturity_period_days SMALLINT UNSIGNED NULL,
  status               ENUM('ACTIVE','INACTIVE') NOT NULL DEFAULT 'ACTIVE',
  PRIMARY KEY (variety_id),
  UNIQUE KEY uq_variety (crop_id, variety_name),
  CONSTRAINT fk_variety_crop FOREIGN KEY (crop_id) REFERENCES crops(crop_id)
) ENGINE=InnoDB;

CREATE TABLE crop_growth_stages (
  stage_id                    INT UNSIGNED NOT NULL AUTO_INCREMENT,
  crop_id                     SMALLINT UNSIGNED NOT NULL,
  stage_name                  VARCHAR(100) NOT NULL,
  stage_order                 TINYINT UNSIGNED NOT NULL,
  minimum_days                SMALLINT UNSIGNED NULL,     -- days after planting; NULL = not yet configured
  maximum_days                SMALLINT UNSIGNED NULL,
  description                 TEXT NULL,
  key_agronomic_requirements  TEXT NULL,
  PRIMARY KEY (stage_id),
  UNIQUE KEY uq_stage_order (crop_id, stage_order),
  UNIQUE KEY uq_stage_name  (crop_id, stage_name),
  UNIQUE KEY uq_stage_crop  (stage_id, crop_id),         -- target for composite FKs
  CONSTRAINT fk_stage_crop FOREIGN KEY (crop_id) REFERENCES crops(crop_id),
  CONSTRAINT ck_stage_days CHECK (minimum_days IS NULL OR maximum_days IS NULL OR maximum_days >= minimum_days)
) ENGINE=InnoDB;

CREATE TABLE weather_locations (
  location_id     CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id         CHAR(36) NOT NULL,
  location_name   VARCHAR(120) NOT NULL,
  latitude        DECIMAL(9,6) NOT NULL,
  longitude       DECIMAL(9,6) NOT NULL,
  altitude        SMALLINT NULL,                          -- metres above sea level
  is_primary      TINYINT(1) NOT NULL DEFAULT 0,
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (location_id),
  UNIQUE KEY uq_wloc (farm_id, location_name),
  CONSTRAINT fk_wloc_farm FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT ck_wloc_lat CHECK (latitude BETWEEN -90 AND 90),
  CONSTRAINT ck_wloc_lon CHECK (longitude BETWEEN -180 AND 180)
) ENGINE=InnoDB;

CREATE TABLE production_cycles (
  cycle_id               CHAR(36) NOT NULL DEFAULT (UUID()),
  cycle_name             VARCHAR(150) NULL,
  farm_id                CHAR(36) NOT NULL,
  block_id               CHAR(36) NOT NULL,
  crop_id                SMALLINT UNSIGNED NOT NULL,
  variety_id             INT UNSIGNED NULL,
  season_id              CHAR(36) NULL,
  weather_location_id    CHAR(36) NULL,                   -- ties weather data to the cycle
  planting_date          DATE NOT NULL,
  expected_harvest_date  DATE NULL,
  actual_harvest_end_date DATE NULL,
  planted_area           DECIMAL(10,2) NOT NULL,          -- acres
  seed_quantity          DECIMAL(14,3) NULL,
  seed_unit              VARCHAR(20) NULL,
  expected_yield         DECIMAL(14,3) NULL,
  expected_yield_unit    VARCHAR(20) NOT NULL DEFAULT 'KG',
  cycle_status           ENUM('PLANNED','ACTIVE','HARVESTING','COMPLETED','CANCELLED') NOT NULL DEFAULT 'PLANNED',
  notes                  TEXT NULL,
  created_by             CHAR(36) NOT NULL,
  created_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at             DATETIME NULL,
  PRIMARY KEY (cycle_id),
  UNIQUE KEY uq_cycle_farm (cycle_id, farm_id),           -- composite-FK targets: children inherit & verify farm / crop
  UNIQUE KEY uq_cycle_crop (cycle_id, crop_id),
  KEY ix_cycle_block (block_id, planting_date),
  KEY ix_cycle_farm_status (farm_id, cycle_status),
  KEY ix_cycle_crop (crop_id),
  KEY ix_cycle_season (season_id),
  CONSTRAINT fk_cycle_block_farm FOREIGN KEY (block_id, farm_id) REFERENCES farm_blocks(block_id, farm_id),
  CONSTRAINT fk_cycle_crop    FOREIGN KEY (crop_id)    REFERENCES crops(crop_id),
  CONSTRAINT fk_cycle_variety FOREIGN KEY (variety_id) REFERENCES crop_varieties(variety_id),
  CONSTRAINT fk_cycle_season  FOREIGN KEY (season_id)  REFERENCES seasons(season_id),
  CONSTRAINT fk_cycle_wloc    FOREIGN KEY (weather_location_id) REFERENCES weather_locations(location_id) ON DELETE SET NULL,
  CONSTRAINT fk_cycle_creator FOREIGN KEY (created_by) REFERENCES users(user_id),
  CONSTRAINT ck_cycle_area  CHECK (planted_area > 0),
  CONSTRAINT ck_cycle_dates CHECK (expected_harvest_date IS NULL OR expected_harvest_date >= planting_date)
) ENGINE=InnoDB;

CREATE TABLE crop_stage_logs (
  log_id           CHAR(36) NOT NULL DEFAULT (UUID()),
  cycle_id         CHAR(36) NOT NULL,
  crop_id          SMALLINT UNSIGNED NOT NULL,            -- denormalised so the DB can verify stage belongs to cycle's crop
  stage_id         INT UNSIGNED NOT NULL,
  observation_date DATE NOT NULL,
  observed_by      CHAR(36) NOT NULL,
  observations     TEXT NULL,
  photograph       VARCHAR(500) NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (log_id),
  KEY ix_csl_cycle (cycle_id, observation_date),
  CONSTRAINT fk_csl_cycle FOREIGN KEY (cycle_id, crop_id) REFERENCES production_cycles(cycle_id, crop_id),
  CONSTRAINT fk_csl_stage FOREIGN KEY (stage_id, crop_id) REFERENCES crop_growth_stages(stage_id, crop_id),
  CONSTRAINT fk_csl_user  FOREIGN KEY (observed_by) REFERENCES users(user_id)
) ENGINE=InnoDB;

-- =====================================================================
-- MODULE 6a : EXPENSE CATEGORIES (defined early: inventory & activities map to them)
-- =====================================================================
CREATE TABLE expense_categories (
  category_id          SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  category_code        VARCHAR(30) NOT NULL,
  category_name        VARCHAR(80) NOT NULL,
  description          VARCHAR(255) NULL,
  -- Anti double-counting flags (see docs/ACCOUNTING_MODEL.md)
  is_inventory_backed  TINYINT(1) NOT NULL DEFAULT 0,   -- cost arises from inventory STOCK_OUT -> not allowed in farm_expenses
  is_activity_backed   TINYINT(1) NOT NULL DEFAULT 0,   -- cost arises from production/harvest records -> not allowed as DIRECT expense
  status               ENUM('ACTIVE','INACTIVE') NOT NULL DEFAULT 'ACTIVE',
  PRIMARY KEY (category_id),
  UNIQUE KEY uq_expcat_code (category_code),
  UNIQUE KEY uq_expcat_name (category_name)
) ENGINE=InnoDB;

-- =====================================================================
-- MODULE 3 : PRODUCTION RECORDS
-- =====================================================================
CREATE TABLE activity_types (                          -- lookup instead of ENUM: new activity types need no ALTER
  activity_type_id      SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  activity_code         VARCHAR(40) NOT NULL,
  activity_name         VARCHAR(80) NOT NULL,
  activity_group        ENUM('LAND_PREPARATION','PLANTING','NUTRITION','IRRIGATION','CROP_PROTECTION','CROP_CARE','MONITORING','OTHER') NOT NULL,
  rollup_category_code  VARCHAR(30) NULL,               -- if set, ALL costs of this activity roll up to this expense category;
                                                         -- if NULL, costs split by component (labour/equipment/other)
  status                ENUM('ACTIVE','INACTIVE') NOT NULL DEFAULT 'ACTIVE',
  PRIMARY KEY (activity_type_id),
  UNIQUE KEY uq_activity_code (activity_code)
) ENGINE=InnoDB;

CREATE TABLE production_records (
  record_id            CHAR(36) NOT NULL DEFAULT (UUID()),
  cycle_id             CHAR(36) NOT NULL,
  farm_id              CHAR(36) NOT NULL,               -- denormalised for fast farm-scoped RBAC; verified by composite FK
  activity_type_id     SMALLINT UNSIGNED NOT NULL,
  activity_date        DATE NOT NULL,
  activity_description TEXT NULL,
  labour_used          DECIMAL(8,2) NULL,               -- person-days
  labour_cost          DECIMAL(14,2) NOT NULL DEFAULT 0,
  equipment_cost       DECIMAL(14,2) NOT NULL DEFAULT 0,
  other_cost           DECIMAL(14,2) NOT NULL DEFAULT 0,
  activity_cost_total  DECIMAL(14,2) GENERATED ALWAYS AS (labour_cost + equipment_cost + other_cost) STORED,
  recorded_by          CHAR(36) NOT NULL,
  reviewed_by          CHAR(36) NULL,
  reviewed_at          DATETIME NULL,
  review_comment       VARCHAR(500) NULL,                -- reviewer's reason when a record is rejected / notes on approval
  approval_status      ENUM('DRAFT','SUBMITTED','APPROVED','REJECTED') NOT NULL DEFAULT 'DRAFT',
  remarks              TEXT NULL,
  created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at           DATETIME NULL,
  deleted_by           CHAR(36) NULL,
  PRIMARY KEY (record_id),
  KEY ix_pr_cycle_date (cycle_id, activity_date),
  KEY ix_pr_farm_date (farm_id, activity_date),
  KEY ix_pr_status (farm_id, approval_status),
  KEY ix_pr_recorder (recorded_by),
  CONSTRAINT fk_pr_cycle FOREIGN KEY (cycle_id, farm_id) REFERENCES production_cycles(cycle_id, farm_id),
  CONSTRAINT fk_pr_type  FOREIGN KEY (activity_type_id) REFERENCES activity_types(activity_type_id),
  CONSTRAINT fk_pr_rec   FOREIGN KEY (recorded_by) REFERENCES users(user_id),
  CONSTRAINT fk_pr_rev   FOREIGN KEY (reviewed_by) REFERENCES users(user_id),
  CONSTRAINT ck_pr_costs CHECK (labour_cost >= 0 AND equipment_cost >= 0 AND other_cost >= 0)
) ENGINE=InnoDB;

-- =====================================================================
-- MODULE 5 : INVENTORY
-- =====================================================================
CREATE TABLE inventory_categories (
  category_id          SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  category_name        VARCHAR(80) NOT NULL,
  description          VARCHAR(255) NULL,
  expense_category_id  SMALLINT UNSIGNED NULL,          -- cost category used when items are consumed
  is_consumable        TINYINT(1) NOT NULL DEFAULT 1,   -- 0 = durable (equipment): not expensed on issue
  PRIMARY KEY (category_id),
  UNIQUE KEY uq_invcat_name (category_name),
  CONSTRAINT fk_invcat_exp FOREIGN KEY (expense_category_id) REFERENCES expense_categories(category_id)
) ENGINE=InnoDB;

CREATE TABLE suppliers (
  supplier_id      CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id          CHAR(36) NOT NULL,
  supplier_name    VARCHAR(150) NOT NULL,
  contact_person   VARCHAR(120) NULL,
  phone_number     VARCHAR(20) NULL,
  email            VARCHAR(190) NULL,
  physical_address VARCHAR(255) NULL,
  county_id        SMALLINT UNSIGNED NULL,
  status           ENUM('ACTIVE','INACTIVE') NOT NULL DEFAULT 'ACTIVE',
  created_by       CHAR(36) NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at       DATETIME NULL,
  PRIMARY KEY (supplier_id),
  UNIQUE KEY uq_supplier (farm_id, supplier_name),
  UNIQUE KEY uq_supplier_farm (supplier_id, farm_id),
  CONSTRAINT fk_sup_farm   FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT fk_sup_county FOREIGN KEY (county_id) REFERENCES counties(county_id),
  CONSTRAINT fk_sup_user   FOREIGN KEY (created_by) REFERENCES users(user_id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE inventory_items (
  item_id              CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id              CHAR(36) NOT NULL,
  category_id          SMALLINT UNSIGNED NOT NULL,
  item_name            VARCHAR(150) NOT NULL,
  brand_name           VARCHAR(100) NOT NULL DEFAULT '',
  product_description  TEXT NULL,
  unit_of_measure      VARCHAR(20) NOT NULL,
  reorder_level        DECIMAL(14,3) NOT NULL DEFAULT 0,
  current_quantity     DECIMAL(14,3) NOT NULL DEFAULT 0,   -- maintained ONLY by inventory_service inside a DB transaction
  average_unit_cost    DECIMAL(14,4) NOT NULL DEFAULT 0,   -- weighted average cost
  storage_location     VARCHAR(120) NULL,
  expiry_date          DATE NULL,                          -- earliest expiry among stock on hand (maintained by service)
  status               ENUM('ACTIVE','INACTIVE') NOT NULL DEFAULT 'ACTIVE',
  created_by           CHAR(36) NULL,
  created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at           DATETIME NULL,
  PRIMARY KEY (item_id),
  UNIQUE KEY uq_item (farm_id, item_name, brand_name),
  UNIQUE KEY uq_item_farm (item_id, farm_id),
  KEY ix_item_cat (farm_id, category_id),
  KEY ix_item_expiry (farm_id, expiry_date),
  CONSTRAINT fk_item_farm FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT fk_item_cat  FOREIGN KEY (category_id) REFERENCES inventory_categories(category_id),
  CONSTRAINT fk_item_unit FOREIGN KEY (unit_of_measure) REFERENCES units_of_measure(unit_code),
  CONSTRAINT fk_item_user FOREIGN KEY (created_by) REFERENCES users(user_id) ON DELETE SET NULL,
  CONSTRAINT ck_item_qty  CHECK (current_quantity >= 0),          -- DB-level guard against negative stock
  CONSTRAINT ck_item_cost CHECK (average_unit_cost >= 0 AND reorder_level >= 0)
) ENGINE=InnoDB;

CREATE TABLE inventory_transactions (
  transaction_id        CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id               CHAR(36) NOT NULL,
  item_id               CHAR(36) NOT NULL,
  transaction_type      ENUM('STOCK_IN','STOCK_OUT','ADJUSTMENT','RETURN','STOCK_TRANSFER') NOT NULL,
  quantity              DECIMAL(14,3) NOT NULL,            -- always positive, as entered
  quantity_delta        DECIMAL(14,3) NOT NULL,            -- signed effect on stock; SUM(delta) must equal item.current_quantity
  unit_cost             DECIMAL(14,4) NOT NULL DEFAULT 0,  -- purchase cost (STOCK_IN) or weighted-avg cost snapshot (others)
  total_cost            DECIMAL(14,2) GENERATED ALWAYS AS (ROUND(quantity * unit_cost, 2)) STORED,
  balance_after         DECIMAL(14,3) NOT NULL,
  supplier_id           CHAR(36) NULL,
  reference_number      VARCHAR(60) NULL,                  -- invoice / delivery note / requisition no.
  transaction_date      DATE NOT NULL,
  expiry_date           DATE NULL,                         -- batch expiry for STOCK_IN
  cycle_id              CHAR(36) NULL,                     -- consumption traceability
  production_record_id  CHAR(36) NULL,
  destination_farm_id   CHAR(36) NULL,                     -- STOCK_TRANSFER target
  linked_transaction_id CHAR(36) NULL,                     -- transfer counterpart or reversal target
  adjustment_reason     VARCHAR(255) NULL,
  approved_by           CHAR(36) NULL,                     -- mandatory for ADJUSTMENT
  recorded_by           CHAR(36) NOT NULL,
  remarks               TEXT NULL,
  created_at            DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),   -- immutable ledger (corrections are reversals); microseconds keep same-second entries in order
  PRIMARY KEY (transaction_id),
  KEY ix_it_item_date (item_id, transaction_date),
  KEY ix_it_farm_date (farm_id, transaction_date),
  KEY ix_it_cycle (cycle_id),
  KEY ix_it_prodrec (production_record_id),
  KEY ix_it_type (farm_id, transaction_type, transaction_date),
  UNIQUE KEY uq_it_ref (farm_id, transaction_type, reference_number),
  CONSTRAINT fk_it_item     FOREIGN KEY (item_id, farm_id) REFERENCES inventory_items(item_id, farm_id),
  CONSTRAINT fk_it_supplier FOREIGN KEY (supplier_id) REFERENCES suppliers(supplier_id),
  CONSTRAINT fk_it_cycle    FOREIGN KEY (cycle_id, farm_id) REFERENCES production_cycles(cycle_id, farm_id),
  CONSTRAINT fk_it_prodrec  FOREIGN KEY (production_record_id) REFERENCES production_records(record_id),
  CONSTRAINT fk_it_destfarm FOREIGN KEY (destination_farm_id) REFERENCES farms(farm_id),
  CONSTRAINT fk_it_link     FOREIGN KEY (linked_transaction_id) REFERENCES inventory_transactions(transaction_id),
  CONSTRAINT fk_it_appr     FOREIGN KEY (approved_by) REFERENCES users(user_id),
  CONSTRAINT fk_it_user     FOREIGN KEY (recorded_by) REFERENCES users(user_id),
  CONSTRAINT ck_it_qty      CHECK (quantity > 0),
  CONSTRAINT ck_it_cost     CHECK (unit_cost >= 0),
  CONSTRAINT ck_it_sign     CHECK (
        (transaction_type IN ('STOCK_IN','RETURN') AND quantity_delta = quantity)
     OR (transaction_type IN ('STOCK_OUT','STOCK_TRANSFER') AND quantity_delta = -quantity)
     OR (transaction_type = 'ADJUSTMENT' AND ABS(quantity_delta) = quantity)),
  CONSTRAINT ck_it_adjust   CHECK (transaction_type <> 'ADJUSTMENT' OR (approved_by IS NOT NULL AND adjustment_reason IS NOT NULL)),
  CONSTRAINT ck_it_transfer CHECK (transaction_type <> 'STOCK_TRANSFER' OR destination_farm_id IS NOT NULL)
) ENGINE=InnoDB;

CREATE TABLE production_record_inputs (
  id                      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  record_id               CHAR(36) NOT NULL,
  inventory_item_id       CHAR(36) NOT NULL,
  quantity_used           DECIMAL(14,3) NOT NULL,
  inventory_transaction_id CHAR(36) NULL,                  -- set when the STOCK_OUT is posted (on approval)
  unit_cost               DECIMAL(14,4) NULL,              -- weighted-average cost snapshot copied from the STOCK_OUT
  total_cost              DECIMAL(14,2) GENERATED ALWAYS AS (ROUND(quantity_used * unit_cost, 2)) STORED,
  created_at              DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_pri_tx (inventory_transaction_id),
  KEY ix_pri_record (record_id),
  KEY ix_pri_item (inventory_item_id),
  CONSTRAINT fk_pri_record FOREIGN KEY (record_id) REFERENCES production_records(record_id) ON DELETE CASCADE,
  CONSTRAINT fk_pri_item   FOREIGN KEY (inventory_item_id) REFERENCES inventory_items(item_id),
  CONSTRAINT fk_pri_tx     FOREIGN KEY (inventory_transaction_id) REFERENCES inventory_transactions(transaction_id),
  CONSTRAINT ck_pri_qty    CHECK (quantity_used > 0)
) ENGINE=InnoDB;

CREATE TABLE field_observations (
  observation_id          CHAR(36) NOT NULL DEFAULT (UUID()),
  cycle_id                CHAR(36) NOT NULL,
  block_id                CHAR(36) NOT NULL,
  observation_date        DATE NOT NULL,
  growth_stage_id         INT UNSIGNED NULL,
  observation_type        ENUM('GENERAL','CROP_CONDITION','PEST','DISEASE','NUTRIENT_DEFICIENCY','WEED','WEATHER_DAMAGE','SOIL_MOISTURE','OTHER') NOT NULL DEFAULT 'GENERAL',
  observation_description TEXT NOT NULL,
  severity                ENUM('NONE','LOW','MODERATE','HIGH','SEVERE') NOT NULL DEFAULT 'NONE',
  affected_area           DECIMAL(10,2) NULL,              -- acres
  photograph              VARCHAR(500) NULL,
  recommendation          TEXT NULL,
  recorded_by             CHAR(36) NOT NULL,
  created_at              DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted_at              DATETIME NULL,
  PRIMARY KEY (observation_id),
  KEY ix_fo_cycle (cycle_id, observation_date),
  KEY ix_fo_block (block_id),
  CONSTRAINT fk_fo_cycle FOREIGN KEY (cycle_id) REFERENCES production_cycles(cycle_id),
  CONSTRAINT fk_fo_block FOREIGN KEY (block_id) REFERENCES farm_blocks(block_id),
  CONSTRAINT fk_fo_stage FOREIGN KEY (growth_stage_id) REFERENCES crop_growth_stages(stage_id),
  CONSTRAINT fk_fo_user  FOREIGN KEY (recorded_by) REFERENCES users(user_id)
) ENGINE=InnoDB;

-- =====================================================================
-- MODULE 4 : HARVEST
-- =====================================================================
CREATE TABLE harvest_records (
  harvest_id            CHAR(36) NOT NULL DEFAULT (UUID()),
  cycle_id              CHAR(36) NOT NULL,
  farm_id               CHAR(36) NOT NULL,
  crop_id               SMALLINT UNSIGNED NOT NULL,       -- must equal the cycle's crop (composite FK)
  harvest_date          DATE NOT NULL,
  quantity_harvested    DECIMAL(14,3) NOT NULL,
  unit                  VARCHAR(20) NOT NULL DEFAULT 'KG',
  quantity_kg           DECIMAL(14,3) NOT NULL,           -- normalised mass for cost/kg and yield maths (service converts)
  grade_a_quantity      DECIMAL(14,3) NOT NULL DEFAULT 0,
  grade_b_quantity      DECIMAL(14,3) NOT NULL DEFAULT 0,
  grade_c_quantity      DECIMAL(14,3) NOT NULL DEFAULT 0,
  rejected_quantity     DECIMAL(14,3) NOT NULL DEFAULT 0,
  saleable_quantity     DECIMAL(14,3) GENERATED ALWAYS AS (quantity_harvested - rejected_quantity) STORED,
  quality_notes         TEXT NULL,
  harvesting_labour_cost DECIMAL(14,2) NOT NULL DEFAULT 0,
  recorded_by           CHAR(36) NOT NULL,
  remarks               TEXT NULL,
  created_at            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at            DATETIME NULL,
  deleted_by            CHAR(36) NULL,
  PRIMARY KEY (harvest_id),
  UNIQUE KEY uq_harvest_unit (harvest_id, unit),
  KEY ix_hr_cycle_date (cycle_id, harvest_date),
  KEY ix_hr_farm_date (farm_id, harvest_date),
  KEY ix_hr_crop (crop_id, harvest_date),
  CONSTRAINT fk_hr_cycle_farm FOREIGN KEY (cycle_id, farm_id) REFERENCES production_cycles(cycle_id, farm_id),
  CONSTRAINT fk_hr_cycle_crop FOREIGN KEY (cycle_id, crop_id) REFERENCES production_cycles(cycle_id, crop_id),
  CONSTRAINT fk_hr_unit FOREIGN KEY (unit) REFERENCES units_of_measure(unit_code),
  CONSTRAINT fk_hr_user FOREIGN KEY (recorded_by) REFERENCES users(user_id),
  CONSTRAINT ck_hr_qty    CHECK (quantity_harvested > 0 AND quantity_kg > 0),
  CONSTRAINT ck_hr_nonneg CHECK (grade_a_quantity >= 0 AND grade_b_quantity >= 0 AND grade_c_quantity >= 0
                                 AND rejected_quantity >= 0 AND harvesting_labour_cost >= 0),
  CONSTRAINT ck_hr_grades CHECK (grade_a_quantity + grade_b_quantity + grade_c_quantity + rejected_quantity <= quantity_harvested)
) ENGINE=InnoDB;

CREATE TABLE harvest_sales (
  sale_id                  CHAR(36) NOT NULL DEFAULT (UUID()),
  harvest_id               CHAR(36) NOT NULL,
  unit                     VARCHAR(20) NOT NULL,           -- must equal harvest unit (composite FK)
  customer_name            VARCHAR(150) NOT NULL,
  customer_phone           VARCHAR(20) NULL,
  quantity_sold            DECIMAL(14,3) NOT NULL,
  selling_price_per_unit   DECIMAL(14,2) NOT NULL,
  total_amount             DECIMAL(14,2) GENERATED ALWAYS AS (ROUND(quantity_sold * selling_price_per_unit, 2)) STORED,
  amount_received          DECIMAL(14,2) NOT NULL DEFAULT 0,
  sale_date                DATE NOT NULL,
  payment_status           ENUM('PENDING','PARTIAL','PAID') NOT NULL DEFAULT 'PENDING',
  payment_method           ENUM('CASH','MPESA','BANK_TRANSFER','CHEQUE','CREDIT','OTHER') NOT NULL DEFAULT 'CASH',
  recorded_by              CHAR(36) NOT NULL,
  created_at               DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at               DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  cancelled_at             DATETIME NULL,                  -- soft delete: cancelled sales free the quantity again
  PRIMARY KEY (sale_id),
  KEY ix_hs_harvest (harvest_id),
  KEY ix_hs_date (sale_date),
  CONSTRAINT fk_hs_harvest FOREIGN KEY (harvest_id, unit) REFERENCES harvest_records(harvest_id, unit),
  CONSTRAINT fk_hs_user    FOREIGN KEY (recorded_by) REFERENCES users(user_id),
  CONSTRAINT ck_hs_qty     CHECK (quantity_sold > 0 AND selling_price_per_unit >= 0 AND amount_received >= 0)
) ENGINE=InnoDB;

-- Trigger-level guarantee: total sold can never exceed the saleable harvest quantity.
DELIMITER $$
CREATE TRIGGER trg_hs_bi BEFORE INSERT ON harvest_sales FOR EACH ROW
BEGIN
  DECLARE v_saleable DECIMAL(14,3);
  DECLARE v_sold DECIMAL(14,3);
  SELECT saleable_quantity INTO v_saleable FROM harvest_records WHERE harvest_id = NEW.harvest_id FOR UPDATE;
  SELECT COALESCE(SUM(quantity_sold),0) INTO v_sold FROM harvest_sales
   WHERE harvest_id = NEW.harvest_id AND cancelled_at IS NULL;
  IF NEW.cancelled_at IS NULL AND v_sold + NEW.quantity_sold > v_saleable THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Quantity sold exceeds saleable harvested quantity';
  END IF;
END$$
CREATE TRIGGER trg_hs_bu BEFORE UPDATE ON harvest_sales FOR EACH ROW
BEGIN
  DECLARE v_saleable DECIMAL(14,3);
  DECLARE v_sold DECIMAL(14,3);
  SELECT saleable_quantity INTO v_saleable FROM harvest_records WHERE harvest_id = NEW.harvest_id FOR UPDATE;
  SELECT COALESCE(SUM(quantity_sold),0) INTO v_sold FROM harvest_sales
   WHERE harvest_id = NEW.harvest_id AND cancelled_at IS NULL AND sale_id <> NEW.sale_id;
  IF NEW.cancelled_at IS NULL AND v_sold + NEW.quantity_sold > v_saleable THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Quantity sold exceeds saleable harvested quantity';
  END IF;
END$$
DELIMITER ;

-- =====================================================================
-- MODULE 6b : FARM EXPENSES & REVENUE
-- =====================================================================
CREATE TABLE farm_expenses (
  expense_id           CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id              CHAR(36) NOT NULL,
  expense_type         ENUM('DIRECT','OVERHEAD') NOT NULL,     -- DIRECT = attributable to a cycle; OVERHEAD = general farm cost
  cycle_id             CHAR(36) NULL,
  block_id             CHAR(36) NULL,
  category_id          SMALLINT UNSIGNED NOT NULL,
  expense_description  VARCHAR(255) NOT NULL,
  amount               DECIMAL(14,2) NOT NULL,
  payment_date         DATE NOT NULL,
  payment_method       ENUM('CASH','MPESA','BANK_TRANSFER','CHEQUE','CREDIT','OTHER') NOT NULL DEFAULT 'CASH',
  reference_number     VARCHAR(60) NULL,
  receipt_image        VARCHAR(500) NULL,
  recorded_by          CHAR(36) NOT NULL,
  created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at           DATETIME NULL,
  deleted_by           CHAR(36) NULL,
  PRIMARY KEY (expense_id),
  KEY ix_fe_farm_date (farm_id, payment_date),
  KEY ix_fe_cycle (cycle_id),
  KEY ix_fe_cat (category_id),
  CONSTRAINT fk_fe_farm  FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT fk_fe_cycle FOREIGN KEY (cycle_id, farm_id) REFERENCES production_cycles(cycle_id, farm_id),
  CONSTRAINT fk_fe_block FOREIGN KEY (block_id, farm_id) REFERENCES farm_blocks(block_id, farm_id),
  CONSTRAINT fk_fe_cat   FOREIGN KEY (category_id) REFERENCES expense_categories(category_id),
  CONSTRAINT fk_fe_user  FOREIGN KEY (recorded_by) REFERENCES users(user_id),
  CONSTRAINT ck_fe_amount CHECK (amount > 0),
  CONSTRAINT ck_fe_type   CHECK ((expense_type = 'DIRECT' AND cycle_id IS NOT NULL) OR (expense_type = 'OVERHEAD' AND cycle_id IS NULL))
) ENGINE=InnoDB;

CREATE TABLE farm_revenue (
  revenue_id        CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id           CHAR(36) NOT NULL,
  cycle_id          CHAR(36) NULL,
  harvest_id        CHAR(36) NULL,
  sale_id           CHAR(36) NULL,                         -- UNIQUE: one revenue row per sale -> no double counting
  revenue_source    ENUM('CROP_SALE','BYPRODUCT_SALE','SERVICE_INCOME','GRANT_SUBSIDY','OTHER') NOT NULL,
  description       VARCHAR(255) NULL,
  quantity          DECIMAL(14,3) NULL,
  unit_price        DECIMAL(14,2) NULL,
  total_amount      DECIMAL(14,2) NOT NULL,
  transaction_date  DATE NOT NULL,
  payment_status    ENUM('PENDING','PARTIAL','PAID') NOT NULL DEFAULT 'PAID',
  recorded_by       CHAR(36) NOT NULL,
  created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted_at        DATETIME NULL,
  PRIMARY KEY (revenue_id),
  UNIQUE KEY uq_rev_sale (sale_id),
  KEY ix_rev_farm_date (farm_id, transaction_date),
  KEY ix_rev_cycle (cycle_id),
  CONSTRAINT fk_rev_farm    FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT fk_rev_cycle   FOREIGN KEY (cycle_id, farm_id) REFERENCES production_cycles(cycle_id, farm_id),
  CONSTRAINT fk_rev_harvest FOREIGN KEY (harvest_id) REFERENCES harvest_records(harvest_id),
  CONSTRAINT fk_rev_sale    FOREIGN KEY (sale_id) REFERENCES harvest_sales(sale_id),
  CONSTRAINT fk_rev_user    FOREIGN KEY (recorded_by) REFERENCES users(user_id),
  CONSTRAINT ck_rev_amount  CHECK (total_amount >= 0),
  CONSTRAINT ck_rev_math    CHECK (quantity IS NULL OR unit_price IS NULL OR ABS(total_amount - quantity * unit_price) < 0.01),
  CONSTRAINT ck_rev_crop    CHECK (revenue_source <> 'CROP_SALE' OR (sale_id IS NOT NULL AND harvest_id IS NOT NULL AND cycle_id IS NOT NULL))
) ENGINE=InnoDB;

-- =====================================================================
-- MODULE 7 : WEATHER  (observations and forecasts are kept in SEPARATE tables)
-- =====================================================================
CREATE TABLE weather_observations (                    -- ACTUAL measured / reanalysis data only
  observation_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  location_id           CHAR(36) NOT NULL,
  observation_datetime  DATETIME NOT NULL,
  observation_period    ENUM('CURRENT','HOURLY','DAILY') NOT NULL DEFAULT 'DAILY',
  temperature_min       DECIMAL(5,2) NULL,
  temperature_max       DECIMAL(5,2) NULL,
  temperature           DECIMAL(5,2) NULL,
  rainfall              DECIMAL(7,2) NULL,                 -- mm
  humidity              DECIMAL(5,2) NULL,                 -- %
  wind_speed            DECIMAL(6,2) NULL,                 -- km/h
  wind_direction        SMALLINT NULL,                     -- degrees
  solar_radiation       DECIMAL(8,2) NULL,                 -- MJ/m2
  data_source           VARCHAR(40) NOT NULL DEFAULT 'open-meteo',
  created_at            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (observation_id),
  UNIQUE KEY uq_wobs (location_id, observation_datetime, observation_period, data_source),
  KEY ix_wobs_time (location_id, observation_datetime),
  CONSTRAINT fk_wobs_loc FOREIGN KEY (location_id) REFERENCES weather_locations(location_id) ON DELETE CASCADE,
  CONSTRAINT ck_wobs_hum CHECK (humidity IS NULL OR humidity BETWEEN 0 AND 100)
) ENGINE=InnoDB;

CREATE TABLE weather_forecasts (                       -- PREDICTED data only; refreshed by upsert
  forecast_id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  location_id           CHAR(36) NOT NULL,
  forecast_date         DATE NOT NULL,
  temperature_min       DECIMAL(5,2) NULL,
  temperature_max       DECIMAL(5,2) NULL,
  rainfall_probability  DECIMAL(5,2) NULL,                 -- %
  expected_rainfall     DECIMAL(7,2) NULL,                 -- mm
  humidity              DECIMAL(5,2) NULL,
  wind_speed            DECIMAL(6,2) NULL,
  weather_description   VARCHAR(120) NULL,
  data_source           VARCHAR(40) NOT NULL DEFAULT 'open-meteo',
  fetched_at            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (forecast_id),
  UNIQUE KEY uq_wfc (location_id, forecast_date, data_source),
  CONSTRAINT fk_wfc_loc FOREIGN KEY (location_id) REFERENCES weather_locations(location_id) ON DELETE CASCADE,
  CONSTRAINT ck_wfc_prob CHECK (rainfall_probability IS NULL OR rainfall_probability BETWEEN 0 AND 100)
) ENGINE=InnoDB;

CREATE TABLE weather_alerts (
  alert_id          CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id           CHAR(36) NOT NULL,
  cycle_id          CHAR(36) NULL,
  crop_id           SMALLINT UNSIGNED NULL,
  alert_type        ENUM('HEAVY_RAIN','DRY_SPELL','HIGH_TEMPERATURE','LOW_TEMPERATURE','STRONG_WIND','FLOOD_RISK',
                         'SPRAY_WARNING','IRRIGATION_ADVISORY','DISEASE_PRESSURE','OTHER') NOT NULL,
  alert_title       VARCHAR(150) NOT NULL,
  alert_description TEXT NULL,
  severity          ENUM('INFO','LOW','MEDIUM','HIGH','CRITICAL') NOT NULL DEFAULT 'INFO',
  basis             ENUM('OBSERVATION','FORECAST') NOT NULL,   -- makes explicit whether alert rests on actual or predicted data
  source            ENUM('PROVIDER','RULE_ENGINE','MANUAL') NOT NULL DEFAULT 'RULE_ENGINE',
  dedup_key         VARCHAR(120) NULL,                         -- prevents the scheduler repeating the same alert
  start_datetime    DATETIME NOT NULL,
  end_datetime      DATETIME NULL,
  status            ENUM('ACTIVE','EXPIRED','DISMISSED') NOT NULL DEFAULT 'ACTIVE',
  created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (alert_id),
  UNIQUE KEY uq_walert_dedup (farm_id, dedup_key),
  KEY ix_walert_farm (farm_id, status, start_datetime),
  CONSTRAINT fk_walert_farm  FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT fk_walert_cycle FOREIGN KEY (cycle_id) REFERENCES production_cycles(cycle_id),
  CONSTRAINT fk_walert_crop  FOREIGN KEY (crop_id) REFERENCES crops(crop_id)
) ENGINE=InnoDB;

-- =====================================================================
-- MODULE 8 : PEST & DISEASE KNOWLEDGE BASE, SCOUTING, TREATMENT
-- =====================================================================
CREATE TABLE pests (
  pest_id               INT UNSIGNED NOT NULL AUTO_INCREMENT,
  pest_name             VARCHAR(120) NOT NULL,
  scientific_name       VARCHAR(150) NULL,
  pest_type             ENUM('INSECT','MITE','NEMATODE','BIRD','RODENT','OTHER') NOT NULL DEFAULT 'INSECT',
  description           TEXT NULL,
  symptoms              TEXT NULL,
  favourable_conditions TEXT NULL,
  prevention_methods    TEXT NULL,
  control_methods       TEXT NULL,
  image                 VARCHAR(500) NULL,
  status                ENUM('ACTIVE','INACTIVE','DRAFT') NOT NULL DEFAULT 'ACTIVE',
  verified_by           CHAR(36) NULL,                      -- agronomist who validated the entry (NULL = starter content)
  verified_at           DATETIME NULL,
  updated_by            CHAR(36) NULL,
  updated_at            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (pest_id),
  UNIQUE KEY uq_pest_name (pest_name),
  CONSTRAINT fk_pest_ver FOREIGN KEY (verified_by) REFERENCES users(user_id) ON DELETE SET NULL,
  CONSTRAINT fk_pest_upd FOREIGN KEY (updated_by)  REFERENCES users(user_id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE diseases (
  disease_id            INT UNSIGNED NOT NULL AUTO_INCREMENT,
  disease_name          VARCHAR(120) NOT NULL,
  causal_organism       VARCHAR(150) NULL,
  pathogen_type         ENUM('FUNGUS','OOMYCETE','BACTERIUM','VIRUS','NEMATODE','PHYSIOLOGICAL','OTHER') NOT NULL DEFAULT 'FUNGUS',
  description           TEXT NULL,
  symptoms              TEXT NULL,
  favourable_conditions TEXT NULL,
  prevention_methods    TEXT NULL,
  control_methods       TEXT NULL,
  image                 VARCHAR(500) NULL,
  status                ENUM('ACTIVE','INACTIVE','DRAFT') NOT NULL DEFAULT 'ACTIVE',
  verified_by           CHAR(36) NULL,
  verified_at           DATETIME NULL,
  updated_by            CHAR(36) NULL,
  updated_at            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (disease_id),
  UNIQUE KEY uq_disease_name (disease_name),
  CONSTRAINT fk_dis_ver FOREIGN KEY (verified_by) REFERENCES users(user_id) ON DELETE SET NULL,
  CONSTRAINT fk_dis_upd FOREIGN KEY (updated_by)  REFERENCES users(user_id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- POTENTIAL RISK links (knowledge base). NULL stage_id = risk applies across stages.
CREATE TABLE crop_pests (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  crop_id     SMALLINT UNSIGNED NOT NULL,
  pest_id     INT UNSIGNED NOT NULL,
  stage_id    INT UNSIGNED NULL,
  risk_level  ENUM('LOW','MEDIUM','HIGH') NOT NULL DEFAULT 'MEDIUM',
  description VARCHAR(500) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_crop_pest_stage (crop_id, pest_id, stage_id),
  KEY ix_cp_stage (crop_id, stage_id),
  CONSTRAINT fk_cp_crop  FOREIGN KEY (crop_id) REFERENCES crops(crop_id),
  CONSTRAINT fk_cp_pest  FOREIGN KEY (pest_id) REFERENCES pests(pest_id),
  CONSTRAINT fk_cp_stage FOREIGN KEY (stage_id, crop_id) REFERENCES crop_growth_stages(stage_id, crop_id)
) ENGINE=InnoDB;

CREATE TABLE crop_diseases (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  crop_id     SMALLINT UNSIGNED NOT NULL,
  disease_id  INT UNSIGNED NOT NULL,
  stage_id    INT UNSIGNED NULL,
  risk_level  ENUM('LOW','MEDIUM','HIGH') NOT NULL DEFAULT 'MEDIUM',
  description VARCHAR(500) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_crop_disease_stage (crop_id, disease_id, stage_id),
  KEY ix_cd_stage (crop_id, stage_id),
  CONSTRAINT fk_cd_crop    FOREIGN KEY (crop_id) REFERENCES crops(crop_id),
  CONSTRAINT fk_cd_disease FOREIGN KEY (disease_id) REFERENCES diseases(disease_id),
  CONSTRAINT fk_cd_stage   FOREIGN KEY (stage_id, crop_id) REFERENCES crop_growth_stages(stage_id, crop_id)
) ENGINE=InnoDB;

CREATE TABLE agronomic_advisories (
  advisory_id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  crop_id              SMALLINT UNSIGNED NOT NULL,
  stage_id             INT UNSIGNED NULL,
  advisory_category    ENUM('SCOUTING','PEST_MANAGEMENT','DISEASE_MANAGEMENT','NUTRITION','IRRIGATION','WEED_MANAGEMENT',
                            'HARVEST','POST_HARVEST','SAFETY','GENERAL') NOT NULL,
  advisory_title       VARCHAR(180) NOT NULL,
  advisory_description TEXT NULL,
  recommended_action   TEXT NULL,
  application_method   TEXT NULL,
  recommended_timing   VARCHAR(255) NULL,
  severity             ENUM('INFO','ADVISORY','WARNING','CRITICAL') NOT NULL DEFAULT 'ADVISORY',
  source_reference     VARCHAR(500) NULL,
  status               ENUM('ACTIVE','INACTIVE','DRAFT') NOT NULL DEFAULT 'ACTIVE',
  verified_by          CHAR(36) NULL,
  verified_at          DATETIME NULL,
  created_by           CHAR(36) NULL,
  created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (advisory_id),
  KEY ix_adv_crop_stage (crop_id, stage_id, status),
  CONSTRAINT fk_adv_crop  FOREIGN KEY (crop_id) REFERENCES crops(crop_id),
  CONSTRAINT fk_adv_stage FOREIGN KEY (stage_id, crop_id) REFERENCES crop_growth_stages(stage_id, crop_id),
  CONSTRAINT fk_adv_ver   FOREIGN KEY (verified_by) REFERENCES users(user_id) ON DELETE SET NULL,
  CONSTRAINT fk_adv_user  FOREIGN KEY (created_by)  REFERENCES users(user_id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE pesticide_products (                       -- ADDED: register of PCPB-registered products. Intentionally EMPTY at install:
  product_id           INT UNSIGNED NOT NULL AUTO_INCREMENT,   -- rates & PHIs must be copied from the product label, never guessed.
  product_name         VARCHAR(150) NOT NULL,
  active_ingredient    VARCHAR(200) NOT NULL,
  product_type         ENUM('INSECTICIDE','FUNGICIDE','HERBICIDE','ACARICIDE','NEMATICIDE','BIOPESTICIDE','ADJUVANT','OTHER') NOT NULL,
  pcpb_registration_no VARCHAR(60) NULL,
  resistance_group     VARCHAR(40) NULL,                  -- IRAC / FRAC / HRAC code for resistance rotation
  label_dosage_text    TEXT NULL,                         -- transcribed from the label
  pre_harvest_interval_days SMALLINT UNSIGNED NULL,
  re_entry_interval_hours   SMALLINT UNSIGNED NULL,
  safety_precautions   TEXT NULL,
  ppe_required         VARCHAR(255) NULL,
  label_verified_by    CHAR(36) NULL,
  label_verified_at    DATETIME NULL,
  status               ENUM('ACTIVE','INACTIVE','WITHDRAWN') NOT NULL DEFAULT 'ACTIVE',
  created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (product_id),
  UNIQUE KEY uq_product (product_name, active_ingredient),
  CONSTRAINT fk_prod_ver FOREIGN KEY (label_verified_by) REFERENCES users(user_id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ACTUAL field findings. status separates suspected / confirmed / ruled-out; NONE_OBSERVED records a clean scouting round.
CREATE TABLE crop_scouting_records (
  scouting_id            CHAR(36) NOT NULL DEFAULT (UUID()),
  cycle_id               CHAR(36) NOT NULL,
  farm_id                CHAR(36) NOT NULL,
  block_id               CHAR(36) NOT NULL,
  scouting_date          DATE NOT NULL,
  crop_stage_id          INT UNSIGNED NULL,
  crop_id                SMALLINT UNSIGNED NOT NULL,
  finding_type           ENUM('PEST','DISEASE','NUTRIENT_DEFICIENCY','WEED','PHYSIOLOGICAL','OTHER','NONE_OBSERVED') NOT NULL,
  pest_id                INT UNSIGNED NULL,
  disease_id             INT UNSIGNED NULL,
  finding_status         ENUM('SUSPECTED','CONFIRMED','RULED_OUT','NONE_OBSERVED') NOT NULL DEFAULT 'SUSPECTED',
  confirmed_by           CHAR(36) NULL,
  confirmed_at           DATETIME NULL,
  affected_plants        INT UNSIGNED NULL,
  total_plants_inspected INT UNSIGNED NULL,
  incidence_percentage   DECIMAL(5,2) GENERATED ALWAYS AS (
                           CASE WHEN total_plants_inspected > 0 AND affected_plants IS NOT NULL
                                THEN ROUND(affected_plants * 100 / total_plants_inspected, 2) END) STORED,
  severity               ENUM('NONE','LOW','MODERATE','HIGH','SEVERE') NOT NULL DEFAULT 'NONE',
  affected_area          DECIMAL(10,2) NULL,
  symptoms_observed      TEXT NULL,
  photograph             VARCHAR(500) NULL,
  recommended_action     TEXT NULL,
  scouted_by             CHAR(36) NOT NULL,
  created_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at             DATETIME NULL,
  PRIMARY KEY (scouting_id),
  UNIQUE KEY uq_scout_farm (scouting_id, farm_id),
  KEY ix_scout_cycle (cycle_id, scouting_date),
  KEY ix_scout_farm (farm_id, scouting_date),
  KEY ix_scout_pest (pest_id), KEY ix_scout_disease (disease_id),
  CONSTRAINT fk_scout_cycle FOREIGN KEY (cycle_id, farm_id) REFERENCES production_cycles(cycle_id, farm_id),
  CONSTRAINT fk_scout_cycle_crop FOREIGN KEY (cycle_id, crop_id) REFERENCES production_cycles(cycle_id, crop_id),
  CONSTRAINT fk_scout_block FOREIGN KEY (block_id, farm_id) REFERENCES farm_blocks(block_id, farm_id),
  CONSTRAINT fk_scout_stage FOREIGN KEY (crop_stage_id, crop_id) REFERENCES crop_growth_stages(stage_id, crop_id),
  CONSTRAINT fk_scout_pest  FOREIGN KEY (pest_id) REFERENCES pests(pest_id),
  CONSTRAINT fk_scout_dis   FOREIGN KEY (disease_id) REFERENCES diseases(disease_id),
  CONSTRAINT fk_scout_conf  FOREIGN KEY (confirmed_by) REFERENCES users(user_id),
  CONSTRAINT fk_scout_user  FOREIGN KEY (scouted_by) REFERENCES users(user_id),
  CONSTRAINT ck_scout_one   CHECK (pest_id IS NULL OR disease_id IS NULL),
  CONSTRAINT ck_scout_plants CHECK (affected_plants IS NULL OR total_plants_inspected IS NULL OR affected_plants <= total_plants_inspected),
  CONSTRAINT ck_scout_type  CHECK ((finding_type = 'PEST' AND pest_id IS NOT NULL OR finding_type <> 'PEST')
                               AND (finding_type = 'DISEASE' AND disease_id IS NOT NULL OR finding_type <> 'DISEASE')),
  CONSTRAINT ck_scout_conf  CHECK (finding_status <> 'CONFIRMED' OR (confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL))
) ENGINE=InnoDB;

CREATE TABLE crop_treatments (
  treatment_id              CHAR(36) NOT NULL DEFAULT (UUID()),
  scouting_id               CHAR(36) NULL,
  cycle_id                  CHAR(36) NOT NULL,
  farm_id                   CHAR(36) NOT NULL,
  production_record_id      CHAR(36) NULL,                 -- the spraying/pest-control production record, if any
  treatment_date            DATE NOT NULL,
  treatment_type            ENUM('CULTURAL','MECHANICAL','BIOLOGICAL','CHEMICAL','OTHER') NOT NULL,
  product_id                INT UNSIGNED NULL,
  product_name              VARCHAR(150) NULL,
  active_ingredient         VARCHAR(200) NULL,
  dosage                    DECIMAL(12,4) NULL,            -- as stated on the product label
  application_unit          VARCHAR(30) NULL,              -- e.g. 'ml per 20 L', 'g per ha'
  water_volume              DECIMAL(10,2) NULL,
  water_volume_unit         VARCHAR(10) NULL DEFAULT 'L',
  target_pest_or_disease    VARCHAR(150) NULL,
  pre_harvest_interval_days SMALLINT UNSIGNED NULL,
  earliest_harvest_date     DATE GENERATED ALWAYS AS (DATE_ADD(treatment_date, INTERVAL pre_harvest_interval_days DAY)) STORED,
  label_followed            TINYINT(1) NOT NULL DEFAULT 1,
  ppe_used                  VARCHAR(255) NULL,
  applied_by                CHAR(36) NOT NULL,
  remarks                   TEXT NULL,
  created_at                DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted_at                DATETIME NULL,
  PRIMARY KEY (treatment_id),
  KEY ix_treat_cycle (cycle_id, treatment_date),
  KEY ix_treat_farm (farm_id, treatment_date),
  CONSTRAINT fk_treat_scout FOREIGN KEY (scouting_id) REFERENCES crop_scouting_records(scouting_id),
  CONSTRAINT fk_treat_cycle FOREIGN KEY (cycle_id, farm_id) REFERENCES production_cycles(cycle_id, farm_id),
  CONSTRAINT fk_treat_pr    FOREIGN KEY (production_record_id) REFERENCES production_records(record_id),
  CONSTRAINT fk_treat_prod  FOREIGN KEY (product_id) REFERENCES pesticide_products(product_id),
  CONSTRAINT fk_treat_user  FOREIGN KEY (applied_by) REFERENCES users(user_id),
  CONSTRAINT ck_treat_chem  CHECK (treatment_type <> 'CHEMICAL' OR (product_name IS NOT NULL OR product_id IS NOT NULL))
) ENGINE=InnoDB;

-- =====================================================================
-- MODULE 9 : NOTIFICATIONS & AUDIT
-- =====================================================================
CREATE TABLE notifications (
  notification_id    CHAR(36) NOT NULL DEFAULT (UUID()),
  user_id            CHAR(36) NOT NULL,
  farm_id            CHAR(36) NULL,
  notification_type  ENUM('LOW_STOCK','EXPIRING_INPUT','WEATHER_ALERT','PRODUCTION_UPDATE','PENDING_APPROVAL',
                          'HARVEST_REMINDER','PEST_DISEASE_ALERT','TASK_ASSIGNED','TASK_OVERDUE','SYSTEM') NOT NULL,
  title              VARCHAR(180) NOT NULL,
  message            TEXT NOT NULL,
  priority           ENUM('LOW','NORMAL','HIGH','URGENT') NOT NULL DEFAULT 'NORMAL',
  related_entity     VARCHAR(40) NULL,
  related_id         CHAR(36) NULL,
  is_read            TINYINT(1) NOT NULL DEFAULT 0,
  read_at            DATETIME NULL,
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (notification_id),
  KEY ix_notif_user (user_id, is_read, created_at),
  KEY ix_notif_farm (farm_id),
  CONSTRAINT fk_notif_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
  CONSTRAINT fk_notif_farm FOREIGN KEY (farm_id) REFERENCES farms(farm_id)
) ENGINE=InnoDB;

CREATE TABLE notification_deliveries (                  -- ADDED: channel-per-notification so email/SMS/WhatsApp can be plugged in later
  delivery_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  notification_id  CHAR(36) NOT NULL,
  channel          ENUM('IN_APP','EMAIL','SMS','WHATSAPP') NOT NULL,
  status           ENUM('PENDING','SENT','FAILED','SKIPPED') NOT NULL DEFAULT 'PENDING',
  attempts         TINYINT UNSIGNED NOT NULL DEFAULT 0,
  last_error       VARCHAR(255) NULL,
  sent_at          DATETIME NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (delivery_id),
  UNIQUE KEY uq_nd (notification_id, channel),
  KEY ix_nd_pending (status, channel),
  CONSTRAINT fk_nd_notif FOREIGN KEY (notification_id) REFERENCES notifications(notification_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE audit_logs (
  audit_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id          CHAR(36) NULL,
  farm_id          CHAR(36) NULL,
  action           ENUM('CREATE','UPDATE','DELETE','RESTORE','APPROVE','REJECT','LOGIN','LOGOUT','LOGIN_FAILED',
                        'PASSWORD_CHANGE','PASSWORD_RESET','STOCK_ADJUSTMENT','ROLE_CHANGE','STATUS_CHANGE','EXPORT') NOT NULL,
  module_name      VARCHAR(40) NOT NULL,
  record_id        VARCHAR(40) NULL,
  previous_values  JSON NULL,
  new_values       JSON NULL,
  ip_address       VARCHAR(45) NULL,
  user_agent       VARCHAR(255) NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (audit_id),
  KEY ix_audit_user (user_id, created_at),
  KEY ix_audit_farm (farm_id, created_at),
  KEY ix_audit_record (module_name, record_id),
  CONSTRAINT fk_audit_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE SET NULL,
  CONSTRAINT fk_audit_farm FOREIGN KEY (farm_id) REFERENCES farms(farm_id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- =====================================================================
-- ADDITIONAL FEATURES : TASKS, CALENDAR, FILE ATTACHMENTS
-- =====================================================================
CREATE TABLE tasks (
  task_id           CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id           CHAR(36) NOT NULL,
  block_id          CHAR(36) NULL,
  cycle_id          CHAR(36) NULL,
  title             VARCHAR(180) NOT NULL,
  description       TEXT NULL,
  assigned_to       CHAR(36) NOT NULL,
  assigned_by       CHAR(36) NOT NULL,
  due_date          DATE NOT NULL,
  priority          ENUM('LOW','MEDIUM','HIGH','URGENT') NOT NULL DEFAULT 'MEDIUM',
  status            ENUM('PENDING','IN_PROGRESS','COMPLETED','CANCELLED') NOT NULL DEFAULT 'PENDING',
  completed_at      DATETIME NULL,
  completion_notes  TEXT NULL,
  created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at        DATETIME NULL,
  PRIMARY KEY (task_id),
  KEY ix_task_assignee (assigned_to, status, due_date),
  KEY ix_task_farm (farm_id, status, due_date),
  CONSTRAINT fk_task_farm  FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT fk_task_block FOREIGN KEY (block_id, farm_id) REFERENCES farm_blocks(block_id, farm_id),
  CONSTRAINT fk_task_cycle FOREIGN KEY (cycle_id, farm_id) REFERENCES production_cycles(cycle_id, farm_id),
  CONSTRAINT fk_task_to    FOREIGN KEY (assigned_to) REFERENCES users(user_id),
  CONSTRAINT fk_task_by    FOREIGN KEY (assigned_by) REFERENCES users(user_id)
) ENGINE=InnoDB;

CREATE TABLE calendar_events (
  event_id         CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id          CHAR(36) NOT NULL,
  block_id         CHAR(36) NULL,
  cycle_id         CHAR(36) NULL,
  event_type       ENUM('PLANTING','FERTILIZER_APPLICATION','SPRAYING','IRRIGATION','SCOUTING','WEEDING','PRUNING','EXPECTED_HARVEST','TASK','OTHER') NOT NULL,
  title            VARCHAR(180) NOT NULL,
  description      TEXT NULL,
  scheduled_date   DATE NOT NULL,
  status           ENUM('SCHEDULED','COMPLETED','SKIPPED','CANCELLED') NOT NULL DEFAULT 'SCHEDULED',
  completed_at     DATETIME NULL,
  production_record_id CHAR(36) NULL,                      -- link to the record that fulfilled the schedule
  task_id          CHAR(36) NULL,
  auto_generated   TINYINT(1) NOT NULL DEFAULT 0,           -- e.g. expected harvest date derived from the cycle
  created_by       CHAR(36) NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted_at       DATETIME NULL,
  PRIMARY KEY (event_id),
  KEY ix_cal_farm_date (farm_id, scheduled_date, status),
  KEY ix_cal_cycle (cycle_id),
  CONSTRAINT fk_cal_farm  FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT fk_cal_block FOREIGN KEY (block_id, farm_id) REFERENCES farm_blocks(block_id, farm_id),
  CONSTRAINT fk_cal_cycle FOREIGN KEY (cycle_id, farm_id) REFERENCES production_cycles(cycle_id, farm_id),
  CONSTRAINT fk_cal_pr    FOREIGN KEY (production_record_id) REFERENCES production_records(record_id),
  CONSTRAINT fk_cal_task  FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE SET NULL,
  CONSTRAINT fk_cal_user  FOREIGN KEY (created_by) REFERENCES users(user_id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE file_attachments (                         -- ADDED: metadata for every upload (paths only - no binaries in MySQL)
  file_id          CHAR(36) NOT NULL DEFAULT (UUID()),
  farm_id          CHAR(36) NULL,
  entity_type      ENUM('CROP_STAGE_LOG','FIELD_OBSERVATION','SCOUTING','HARVEST','EXPENSE_RECEIPT','PEST','DISEASE',
                        'CROP','PRODUCTION_RECORD','USER_PROFILE','OTHER') NOT NULL,
  entity_id        CHAR(36) NOT NULL,                      -- polymorphic reference (no FK by design)
  file_category    ENUM('PHOTO','RECEIPT','DOCUMENT') NOT NULL DEFAULT 'PHOTO',
  stored_name      VARCHAR(120) NOT NULL,                  -- unique, server-generated
  original_name    VARCHAR(255) NOT NULL,
  file_path        VARCHAR(500) NOT NULL,                  -- relative to UPLOAD_FOLDER
  mime_type        VARCHAR(100) NOT NULL,
  size_bytes       INT UNSIGNED NOT NULL,
  checksum_sha256  CHAR(64) NULL,
  uploaded_by      CHAR(36) NOT NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted_at       DATETIME NULL,
  PRIMARY KEY (file_id),
  UNIQUE KEY uq_file_stored (stored_name),
  KEY ix_file_entity (entity_type, entity_id),
  CONSTRAINT fk_file_farm FOREIGN KEY (farm_id) REFERENCES farms(farm_id),
  CONSTRAINT fk_file_user FOREIGN KEY (uploaded_by) REFERENCES users(user_id)
) ENGINE=InnoDB;

SET FOREIGN_KEY_CHECKS = 1;

-- =====================================================================
-- REPORTING VIEWS  (single source of truth for the financial maths - see docs/ACCOUNTING_MODEL.md)
-- =====================================================================

-- Every cost that belongs to a cycle, one row per cost line. A cost can only enter through ONE of these sources.
CREATE OR REPLACE VIEW v_cycle_cost_lines AS
SELECT pr.cycle_id, pr.farm_id, pr.activity_date AS cost_date, 'INPUT_CONSUMED' AS cost_source,
       COALESCE(ec.category_code,'OTHER') AS category_code, pri.total_cost AS amount, pri.id AS source_id
  FROM production_record_inputs pri
  JOIN production_records pr ON pr.record_id = pri.record_id AND pr.deleted_at IS NULL AND pr.approval_status = 'APPROVED'
  JOIN inventory_items ii ON ii.item_id = pri.inventory_item_id
  JOIN inventory_categories ic ON ic.category_id = ii.category_id AND ic.is_consumable = 1
  LEFT JOIN expense_categories ec ON ec.category_id = ic.expense_category_id
 WHERE pri.total_cost IS NOT NULL
UNION ALL
SELECT pr.cycle_id, pr.farm_id, pr.activity_date, 'ACTIVITY_LABOUR',
       COALESCE(at.rollup_category_code,'LABOUR'), pr.labour_cost, NULL
  FROM production_records pr JOIN activity_types at ON at.activity_type_id = pr.activity_type_id
 WHERE pr.deleted_at IS NULL AND pr.approval_status = 'APPROVED' AND pr.labour_cost > 0
UNION ALL
SELECT pr.cycle_id, pr.farm_id, pr.activity_date, 'ACTIVITY_EQUIPMENT',
       COALESCE(at.rollup_category_code,'MACHINERY'), pr.equipment_cost, NULL
  FROM production_records pr JOIN activity_types at ON at.activity_type_id = pr.activity_type_id
 WHERE pr.deleted_at IS NULL AND pr.approval_status = 'APPROVED' AND pr.equipment_cost > 0
UNION ALL
SELECT pr.cycle_id, pr.farm_id, pr.activity_date, 'ACTIVITY_OTHER',
       COALESCE(at.rollup_category_code,'OTHER'), pr.other_cost, NULL
  FROM production_records pr JOIN activity_types at ON at.activity_type_id = pr.activity_type_id
 WHERE pr.deleted_at IS NULL AND pr.approval_status = 'APPROVED' AND pr.other_cost > 0
UNION ALL
SELECT hr.cycle_id, hr.farm_id, hr.harvest_date, 'HARVEST_LABOUR', 'HARVESTING', hr.harvesting_labour_cost, NULL
  FROM harvest_records hr
 WHERE hr.deleted_at IS NULL AND hr.harvesting_labour_cost > 0
UNION ALL
SELECT fe.cycle_id, fe.farm_id, fe.payment_date, 'DIRECT_EXPENSE', ec.category_code, fe.amount, NULL
  FROM farm_expenses fe JOIN expense_categories ec ON ec.category_id = fe.category_id
 WHERE fe.deleted_at IS NULL AND fe.expense_type = 'DIRECT';

CREATE OR REPLACE VIEW v_cycle_cost_by_category AS
SELECT cycle_id, farm_id, category_code, ROUND(SUM(amount),2) AS total_cost
  FROM v_cycle_cost_lines GROUP BY cycle_id, farm_id, category_code;

CREATE OR REPLACE VIEW v_cycle_cost_summary AS
SELECT cycle_id, farm_id, ROUND(SUM(amount),2) AS total_direct_cost
  FROM v_cycle_cost_lines GROUP BY cycle_id, farm_id;

-- General farm overheads (not attributable to a cycle) - used for NET profit at farm level
CREATE OR REPLACE VIEW v_farm_overheads AS
SELECT fe.farm_id, fe.payment_date, ec.category_code, fe.amount
  FROM farm_expenses fe JOIN expense_categories ec ON ec.category_id = fe.category_id
 WHERE fe.deleted_at IS NULL AND fe.expense_type = 'OVERHEAD';

CREATE OR REPLACE VIEW v_cycle_harvest_summary AS
SELECT cycle_id, farm_id, COUNT(*) AS harvest_sessions, ROUND(SUM(quantity_kg),3) AS total_harvest_kg,
       ROUND(SUM(rejected_quantity),3) AS total_rejected, MIN(harvest_date) AS first_harvest, MAX(harvest_date) AS last_harvest
  FROM harvest_records WHERE deleted_at IS NULL GROUP BY cycle_id, farm_id;

CREATE OR REPLACE VIEW v_cycle_revenue_summary AS
SELECT cycle_id, farm_id, ROUND(SUM(total_amount),2) AS total_revenue
  FROM farm_revenue WHERE deleted_at IS NULL AND cycle_id IS NOT NULL GROUP BY cycle_id, farm_id;

-- Cycle profitability. GROSS profit = revenue - direct cycle costs. NET profit (after overheads) is computed
-- at farm/period level by finance_service because overheads are period-based, not cycle-based.
CREATE OR REPLACE VIEW v_cycle_profitability AS
SELECT c.cycle_id, c.farm_id, c.block_id, c.crop_id, c.season_id, c.cycle_status, c.planted_area,
       c.expected_yield, COALESCE(h.total_harvest_kg,0) AS actual_yield_kg,
       COALESCE(k.total_direct_cost,0) AS total_cost,
       COALESCE(r.total_revenue,0)     AS total_revenue,
       ROUND(COALESCE(r.total_revenue,0) - COALESCE(k.total_direct_cost,0), 2) AS gross_profit,
       ROUND(CASE WHEN COALESCE(r.total_revenue,0) > 0
                  THEN (r.total_revenue - COALESCE(k.total_direct_cost,0)) * 100 / r.total_revenue END, 2) AS gross_margin_pct,
       ROUND(COALESCE(k.total_direct_cost,0) / c.planted_area, 2) AS cost_per_acre,
       ROUND(COALESCE(r.total_revenue,0) / c.planted_area, 2)     AS revenue_per_acre,
       ROUND(CASE WHEN h.total_harvest_kg > 0 THEN COALESCE(k.total_direct_cost,0) / h.total_harvest_kg END, 2) AS cost_per_kg,
       ROUND(COALESCE(h.total_harvest_kg,0) / c.planted_area, 2)  AS yield_kg_per_acre
  FROM production_cycles c
  LEFT JOIN v_cycle_cost_summary k    ON k.cycle_id = c.cycle_id
  LEFT JOIN v_cycle_revenue_summary r ON r.cycle_id = c.cycle_id
  LEFT JOIN v_cycle_harvest_summary h ON h.cycle_id = c.cycle_id
 WHERE c.deleted_at IS NULL;

CREATE OR REPLACE VIEW v_harvest_sales_balance AS
SELECT hr.harvest_id, hr.cycle_id, hr.farm_id, hr.unit, hr.saleable_quantity,
       COALESCE(SUM(CASE WHEN hs.cancelled_at IS NULL THEN hs.quantity_sold END),0) AS quantity_sold,
       hr.saleable_quantity - COALESCE(SUM(CASE WHEN hs.cancelled_at IS NULL THEN hs.quantity_sold END),0) AS quantity_available
  FROM harvest_records hr LEFT JOIN harvest_sales hs ON hs.harvest_id = hr.harvest_id
 WHERE hr.deleted_at IS NULL GROUP BY hr.harvest_id, hr.cycle_id, hr.farm_id, hr.unit, hr.saleable_quantity;

CREATE OR REPLACE VIEW v_inventory_status AS
SELECT i.item_id, i.farm_id, i.category_id, i.item_name, i.brand_name, i.unit_of_measure, i.current_quantity,
       i.reorder_level, i.average_unit_cost, ROUND(i.current_quantity * i.average_unit_cost, 2) AS stock_value,
       (i.current_quantity <= i.reorder_level) AS is_low_stock,
       i.expiry_date, DATEDIFF(i.expiry_date, CURDATE()) AS days_to_expiry
  FROM inventory_items i WHERE i.deleted_at IS NULL AND i.status = 'ACTIVE';

-- Integrity check: should always return ZERO rows.
CREATE OR REPLACE VIEW v_inventory_reconciliation AS
SELECT i.item_id, i.item_name, i.current_quantity, COALESCE(SUM(t.quantity_delta),0) AS ledger_quantity
  FROM inventory_items i LEFT JOIN inventory_transactions t ON t.item_id = i.item_id
 GROUP BY i.item_id, i.item_name, i.current_quantity
HAVING ABS(i.current_quantity - COALESCE(SUM(t.quantity_delta),0)) > 0.0005;
