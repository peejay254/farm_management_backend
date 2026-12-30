# Entity Relationship Diagrams

Generated from the live MySQL schema (50 tables). Only primary keys and foreign keys are drawn to keep the diagrams readable; see `database/schema.sql` for all columns.
Legend: `||--o{` = one parent to many children. Tables from other modules appear as plain boxes (their keys only) when referenced.

The complete one-page diagram is in `ERD_full.svg` / `ERD_full.png`.

## M0 Lookups & settings

```mermaid
erDiagram
  counties {
    smallint county_id PK
  }
  crops {
    smallint crop_id PK
    varchar default_yield_unit FK
  }
  farms {
    char farm_id PK
    char owner_user_id FK
    smallint county_id FK
  }
  harvest_records {
    char harvest_id PK
    char cycle_id FK
    char farm_id FK
    smallint crop_id FK
    varchar unit FK
    char recorded_by FK
  }
  inventory_items {
    char item_id PK
    char farm_id FK
    smallint category_id FK
    varchar unit_of_measure FK
    char created_by FK
  }
  suppliers {
    char supplier_id PK
    char farm_id FK
    smallint county_id FK
    char created_by FK
  }
  system_settings {
    varchar setting_key PK
    char updated_by FK
  }
  units_of_measure {
    varchar unit_code PK
  }
  users {
    char user_id PK
    tinyint role_id FK
    char created_by FK
  }
  units_of_measure ||--o{ crops : "units_of_measure→crops"
  counties ||--o{ farms : "counties→farms"
  units_of_measure ||--o{ harvest_records : "units_of_measure→harvest_records"
  units_of_measure ||--o{ inventory_items : "units_of_measure→inventory_items"
  counties ||--o{ suppliers : "counties→suppliers"
  users ||--o{ system_settings : "users→system_settings"
```

## M1 Users, roles & farms

```mermaid
erDiagram
  agronomic_advisories {
    int advisory_id PK
    smallint crop_id FK
    int stage_id FK
    char verified_by FK
    char created_by FK
  }
  audit_logs {
    bigint audit_id PK
    char user_id FK
    char farm_id FK
  }
  calendar_events {
    char event_id PK
    char farm_id FK
    char block_id FK
    char cycle_id FK
    char production_record_id FK
    char task_id FK
    char created_by FK
  }
  counties {
    smallint county_id PK
  }
  crop_scouting_records {
    char scouting_id PK
    char cycle_id FK
    char farm_id FK
    char block_id FK
    int crop_stage_id FK
    smallint crop_id FK
    int pest_id FK
    int disease_id FK
    char confirmed_by FK
    char scouted_by FK
  }
  crop_stage_logs {
    char log_id PK
    char cycle_id FK
    smallint crop_id FK
    int stage_id FK
    char observed_by FK
  }
  crop_treatments {
    char treatment_id PK
    char scouting_id FK
    char cycle_id FK
    char farm_id FK
    char production_record_id FK
    int product_id FK
    char applied_by FK
  }
  diseases {
    int disease_id PK
    char verified_by FK
    char updated_by FK
  }
  farm_blocks {
    char block_id PK
    char farm_id FK
    char created_by FK
  }
  farm_expenses {
    char expense_id PK
    char farm_id FK
    char cycle_id FK
    char block_id FK
    smallint category_id FK
    char recorded_by FK
  }
  farm_revenue {
    char revenue_id PK
    char farm_id FK
    char cycle_id FK
    char harvest_id FK
    char sale_id FK
    char recorded_by FK
  }
  farm_users {
    bigint id PK
    char farm_id FK
    char user_id FK
    tinyint role_id FK
    char assigned_by FK
  }
  farms {
    char farm_id PK
    char owner_user_id FK
    smallint county_id FK
  }
  field_observations {
    char observation_id PK
    char cycle_id FK
    char block_id FK
    int growth_stage_id FK
    char recorded_by FK
  }
  file_attachments {
    char file_id PK
    char farm_id FK
    char uploaded_by FK
  }
  harvest_records {
    char harvest_id PK
    char cycle_id FK
    char farm_id FK
    smallint crop_id FK
    varchar unit FK
    char recorded_by FK
  }
  harvest_sales {
    char sale_id PK
    char harvest_id FK
    varchar unit FK
    char recorded_by FK
  }
  inventory_items {
    char item_id PK
    char farm_id FK
    smallint category_id FK
    varchar unit_of_measure FK
    char created_by FK
  }
  inventory_transactions {
    char transaction_id PK
    char farm_id FK
    char item_id FK
    char supplier_id FK
    char cycle_id FK
    char production_record_id FK
    char destination_farm_id FK
    char linked_transaction_id FK
    char approved_by FK
    char recorded_by FK
  }
  notifications {
    char notification_id PK
    char user_id FK
    char farm_id FK
  }
  password_reset_tokens {
    bigint id PK
    char user_id FK
  }
  permissions {
    smallint permission_id PK
  }
  pesticide_products {
    int product_id PK
    char label_verified_by FK
  }
  pests {
    int pest_id PK
    char verified_by FK
    char updated_by FK
  }
  production_cycles {
    char cycle_id PK
    char farm_id FK
    char block_id FK
    smallint crop_id FK
    int variety_id FK
    char season_id FK
    char weather_location_id FK
    char created_by FK
  }
  production_records {
    char record_id PK
    char cycle_id FK
    char farm_id FK
    smallint activity_type_id FK
    char recorded_by FK
    char reviewed_by FK
  }
  refresh_tokens {
    char token_id PK
    char user_id FK
  }
  role_permissions {
    int id PK
    tinyint role_id FK
    smallint permission_id FK
  }
  roles {
    tinyint role_id PK
  }
  seasons {
    char season_id PK
    char farm_id FK
  }
  suppliers {
    char supplier_id PK
    char farm_id FK
    smallint county_id FK
    char created_by FK
  }
  system_settings {
    varchar setting_key PK
    char updated_by FK
  }
  tasks {
    char task_id PK
    char farm_id FK
    char block_id FK
    char cycle_id FK
    char assigned_to FK
    char assigned_by FK
  }
  token_blocklist {
    char jti PK
  }
  users {
    char user_id PK
    tinyint role_id FK
    char created_by FK
  }
  weather_alerts {
    char alert_id PK
    char farm_id FK
    char cycle_id FK
    smallint crop_id FK
  }
  weather_locations {
    char location_id PK
    char farm_id FK
  }
  users ||--o{ agronomic_advisories : "users→agronomic_advisories"
  farms ||--o{ audit_logs : "farms→audit_logs"
  users ||--o{ audit_logs : "users→audit_logs"
  farms ||--o{ calendar_events : "farms→calendar_events"
  users ||--o{ calendar_events : "users→calendar_events"
  users ||--o{ crop_scouting_records : "users→crop_scouting_records"
  users ||--o{ crop_stage_logs : "users→crop_stage_logs"
  users ||--o{ crop_treatments : "users→crop_treatments"
  users ||--o{ diseases : "users→diseases"
  farms ||--o{ farm_blocks : "farms→farm_blocks"
  users ||--o{ farm_blocks : "users→farm_blocks"
  farms ||--o{ farm_expenses : "farms→farm_expenses"
  users ||--o{ farm_expenses : "users→farm_expenses"
  farms ||--o{ farm_revenue : "farms→farm_revenue"
  users ||--o{ farm_revenue : "users→farm_revenue"
  farms ||--o{ farm_users : "farms→farm_users"
  roles ||--o{ farm_users : "roles→farm_users"
  users ||--o{ farm_users : "users→farm_users"
  counties ||--o{ farms : "counties→farms"
  users ||--o{ farms : "users→farms"
  users ||--o{ field_observations : "users→field_observations"
  farms ||--o{ file_attachments : "farms→file_attachments"
  users ||--o{ file_attachments : "users→file_attachments"
  users ||--o{ harvest_records : "users→harvest_records"
  users ||--o{ harvest_sales : "users→harvest_sales"
  farms ||--o{ inventory_items : "farms→inventory_items"
  users ||--o{ inventory_items : "users→inventory_items"
  farms ||--o{ inventory_transactions : "farms→inventory_transactions"
  users ||--o{ inventory_transactions : "users→inventory_transactions"
  farms ||--o{ notifications : "farms→notifications"
  users ||--o{ notifications : "users→notifications"
  users ||--o{ password_reset_tokens : "users→password_reset_tokens"
  users ||--o{ pesticide_products : "users→pesticide_products"
  users ||--o{ pests : "users→pests"
  users ||--o{ production_cycles : "users→production_cycles"
  users ||--o{ production_records : "users→production_records"
  users ||--o{ refresh_tokens : "users→refresh_tokens"
  permissions ||--o{ role_permissions : "permissions→role_permissions"
  roles ||--o{ role_permissions : "roles→role_permissions"
  farms ||--o{ seasons : "farms→seasons"
  farms ||--o{ suppliers : "farms→suppliers"
  users ||--o{ suppliers : "users→suppliers"
  users ||--o{ system_settings : "users→system_settings"
  farms ||--o{ tasks : "farms→tasks"
  users ||--o{ tasks : "users→tasks"
  roles ||--o{ users : "roles→users"
  users }o--o| users : "self"
  farms ||--o{ weather_alerts : "farms→weather_alerts"
  farms ||--o{ weather_locations : "farms→weather_locations"
```

## M2 Land, crops & cycles

```mermaid
erDiagram
  agronomic_advisories {
    int advisory_id PK
    smallint crop_id FK
    int stage_id FK
    char verified_by FK
    char created_by FK
  }
  calendar_events {
    char event_id PK
    char farm_id FK
    char block_id FK
    char cycle_id FK
    char production_record_id FK
    char task_id FK
    char created_by FK
  }
  crop_diseases {
    int id PK
    smallint crop_id FK
    int disease_id FK
    int stage_id FK
  }
  crop_growth_stages {
    int stage_id PK
    smallint crop_id FK
  }
  crop_pests {
    int id PK
    smallint crop_id FK
    int pest_id FK
    int stage_id FK
  }
  crop_scouting_records {
    char scouting_id PK
    char cycle_id FK
    char farm_id FK
    char block_id FK
    int crop_stage_id FK
    smallint crop_id FK
    int pest_id FK
    int disease_id FK
    char confirmed_by FK
    char scouted_by FK
  }
  crop_stage_logs {
    char log_id PK
    char cycle_id FK
    smallint crop_id FK
    int stage_id FK
    char observed_by FK
  }
  crop_treatments {
    char treatment_id PK
    char scouting_id FK
    char cycle_id FK
    char farm_id FK
    char production_record_id FK
    int product_id FK
    char applied_by FK
  }
  crop_varieties {
    int variety_id PK
    smallint crop_id FK
  }
  crops {
    smallint crop_id PK
    varchar default_yield_unit FK
  }
  farm_blocks {
    char block_id PK
    char farm_id FK
    char created_by FK
  }
  farm_expenses {
    char expense_id PK
    char farm_id FK
    char cycle_id FK
    char block_id FK
    smallint category_id FK
    char recorded_by FK
  }
  farm_revenue {
    char revenue_id PK
    char farm_id FK
    char cycle_id FK
    char harvest_id FK
    char sale_id FK
    char recorded_by FK
  }
  farms {
    char farm_id PK
    char owner_user_id FK
    smallint county_id FK
  }
  field_observations {
    char observation_id PK
    char cycle_id FK
    char block_id FK
    int growth_stage_id FK
    char recorded_by FK
  }
  harvest_records {
    char harvest_id PK
    char cycle_id FK
    char farm_id FK
    smallint crop_id FK
    varchar unit FK
    char recorded_by FK
  }
  inventory_transactions {
    char transaction_id PK
    char farm_id FK
    char item_id FK
    char supplier_id FK
    char cycle_id FK
    char production_record_id FK
    char destination_farm_id FK
    char linked_transaction_id FK
    char approved_by FK
    char recorded_by FK
  }
  production_cycles {
    char cycle_id PK
    char farm_id FK
    char block_id FK
    smallint crop_id FK
    int variety_id FK
    char season_id FK
    char weather_location_id FK
    char created_by FK
  }
  production_records {
    char record_id PK
    char cycle_id FK
    char farm_id FK
    smallint activity_type_id FK
    char recorded_by FK
    char reviewed_by FK
  }
  seasons {
    char season_id PK
    char farm_id FK
  }
  tasks {
    char task_id PK
    char farm_id FK
    char block_id FK
    char cycle_id FK
    char assigned_to FK
    char assigned_by FK
  }
  units_of_measure {
    varchar unit_code PK
  }
  users {
    char user_id PK
    tinyint role_id FK
    char created_by FK
  }
  weather_alerts {
    char alert_id PK
    char farm_id FK
    char cycle_id FK
    smallint crop_id FK
  }
  weather_forecasts {
    bigint forecast_id PK
    char location_id FK
  }
  weather_locations {
    char location_id PK
    char farm_id FK
  }
  weather_observations {
    bigint observation_id PK
    char location_id FK
  }
  crop_growth_stages ||--o{ agronomic_advisories : "crop_growth_stages→agronomic_advisories"
  crops ||--o{ agronomic_advisories : "crops→agronomic_advisories"
  farm_blocks ||--o{ calendar_events : "farm_blocks→calendar_events"
  production_cycles ||--o{ calendar_events : "production_cycles→calendar_events"
  crop_growth_stages ||--o{ crop_diseases : "crop_growth_stages→crop_diseases"
  crops ||--o{ crop_diseases : "crops→crop_diseases"
  crops ||--o{ crop_growth_stages : "crops→crop_growth_stages"
  crop_growth_stages ||--o{ crop_pests : "crop_growth_stages→crop_pests"
  crops ||--o{ crop_pests : "crops→crop_pests"
  crop_growth_stages ||--o{ crop_scouting_records : "crop_growth_stages→crop_scouting_records"
  farm_blocks ||--o{ crop_scouting_records : "farm_blocks→crop_scouting_records"
  production_cycles ||--o{ crop_scouting_records : "production_cycles→crop_scouting_records"
  crop_growth_stages ||--o{ crop_stage_logs : "crop_growth_stages→crop_stage_logs"
  production_cycles ||--o{ crop_stage_logs : "production_cycles→crop_stage_logs"
  users ||--o{ crop_stage_logs : "users→crop_stage_logs"
  production_cycles ||--o{ crop_treatments : "production_cycles→crop_treatments"
  crops ||--o{ crop_varieties : "crops→crop_varieties"
  units_of_measure ||--o{ crops : "units_of_measure→crops"
  farms ||--o{ farm_blocks : "farms→farm_blocks"
  users ||--o{ farm_blocks : "users→farm_blocks"
  farm_blocks ||--o{ farm_expenses : "farm_blocks→farm_expenses"
  production_cycles ||--o{ farm_expenses : "production_cycles→farm_expenses"
  production_cycles ||--o{ farm_revenue : "production_cycles→farm_revenue"
  crop_growth_stages ||--o{ field_observations : "crop_growth_stages→field_observations"
  farm_blocks ||--o{ field_observations : "farm_blocks→field_observations"
  production_cycles ||--o{ field_observations : "production_cycles→field_observations"
  production_cycles ||--o{ harvest_records : "production_cycles→harvest_records"
  production_cycles ||--o{ inventory_transactions : "production_cycles→inventory_transactions"
  crop_varieties ||--o{ production_cycles : "crop_varieties→production_cycles"
  crops ||--o{ production_cycles : "crops→production_cycles"
  farm_blocks ||--o{ production_cycles : "farm_blocks→production_cycles"
  seasons ||--o{ production_cycles : "seasons→production_cycles"
  users ||--o{ production_cycles : "users→production_cycles"
  weather_locations ||--o{ production_cycles : "weather_locations→production_cycles"
  production_cycles ||--o{ production_records : "production_cycles→production_records"
  farms ||--o{ seasons : "farms→seasons"
  farm_blocks ||--o{ tasks : "farm_blocks→tasks"
  production_cycles ||--o{ tasks : "production_cycles→tasks"
  crops ||--o{ weather_alerts : "crops→weather_alerts"
  production_cycles ||--o{ weather_alerts : "production_cycles→weather_alerts"
  weather_locations ||--o{ weather_forecasts : "weather_locations→weather_forecasts"
  farms ||--o{ weather_locations : "farms→weather_locations"
  weather_locations ||--o{ weather_observations : "weather_locations→weather_observations"
```

## M3 Production records

```mermaid
erDiagram
  activity_types {
    smallint activity_type_id PK
  }
  calendar_events {
    char event_id PK
    char farm_id FK
    char block_id FK
    char cycle_id FK
    char production_record_id FK
    char task_id FK
    char created_by FK
  }
  crop_growth_stages {
    int stage_id PK
    smallint crop_id FK
  }
  crop_treatments {
    char treatment_id PK
    char scouting_id FK
    char cycle_id FK
    char farm_id FK
    char production_record_id FK
    int product_id FK
    char applied_by FK
  }
  farm_blocks {
    char block_id PK
    char farm_id FK
    char created_by FK
  }
  field_observations {
    char observation_id PK
    char cycle_id FK
    char block_id FK
    int growth_stage_id FK
    char recorded_by FK
  }
  inventory_items {
    char item_id PK
    char farm_id FK
    smallint category_id FK
    varchar unit_of_measure FK
    char created_by FK
  }
  inventory_transactions {
    char transaction_id PK
    char farm_id FK
    char item_id FK
    char supplier_id FK
    char cycle_id FK
    char production_record_id FK
    char destination_farm_id FK
    char linked_transaction_id FK
    char approved_by FK
    char recorded_by FK
  }
  production_cycles {
    char cycle_id PK
    char farm_id FK
    char block_id FK
    smallint crop_id FK
    int variety_id FK
    char season_id FK
    char weather_location_id FK
    char created_by FK
  }
  production_record_inputs {
    bigint id PK
    char record_id FK
    char inventory_item_id FK
    char inventory_transaction_id FK
  }
  production_records {
    char record_id PK
    char cycle_id FK
    char farm_id FK
    smallint activity_type_id FK
    char recorded_by FK
    char reviewed_by FK
  }
  users {
    char user_id PK
    tinyint role_id FK
    char created_by FK
  }
  production_records ||--o{ calendar_events : "production_records→calendar_events"
  production_records ||--o{ crop_treatments : "production_records→crop_treatments"
  crop_growth_stages ||--o{ field_observations : "crop_growth_stages→field_observations"
  farm_blocks ||--o{ field_observations : "farm_blocks→field_observations"
  production_cycles ||--o{ field_observations : "production_cycles→field_observations"
  users ||--o{ field_observations : "users→field_observations"
  production_records ||--o{ inventory_transactions : "production_records→inventory_transactions"
  inventory_items ||--o{ production_record_inputs : "inventory_items→production_record_inputs"
  inventory_transactions ||--o{ production_record_inputs : "inventory_transactions→production_record_inputs"
  production_records ||--o{ production_record_inputs : "production_records→production_record_inputs"
  activity_types ||--o{ production_records : "activity_types→production_records"
  production_cycles ||--o{ production_records : "production_cycles→production_records"
  users ||--o{ production_records : "users→production_records"
```

## M4 Harvest

```mermaid
erDiagram
  farm_revenue {
    char revenue_id PK
    char farm_id FK
    char cycle_id FK
    char harvest_id FK
    char sale_id FK
    char recorded_by FK
  }
  harvest_records {
    char harvest_id PK
    char cycle_id FK
    char farm_id FK
    smallint crop_id FK
    varchar unit FK
    char recorded_by FK
  }
  harvest_sales {
    char sale_id PK
    char harvest_id FK
    varchar unit FK
    char recorded_by FK
  }
  production_cycles {
    char cycle_id PK
    char farm_id FK
    char block_id FK
    smallint crop_id FK
    int variety_id FK
    char season_id FK
    char weather_location_id FK
    char created_by FK
  }
  units_of_measure {
    varchar unit_code PK
  }
  users {
    char user_id PK
    tinyint role_id FK
    char created_by FK
  }
  harvest_records ||--o{ farm_revenue : "harvest_records→farm_revenue"
  harvest_sales ||--o{ farm_revenue : "harvest_sales→farm_revenue"
  production_cycles ||--o{ harvest_records : "production_cycles→harvest_records"
  units_of_measure ||--o{ harvest_records : "units_of_measure→harvest_records"
  users ||--o{ harvest_records : "users→harvest_records"
  harvest_records ||--o{ harvest_sales : "harvest_records→harvest_sales"
  users ||--o{ harvest_sales : "users→harvest_sales"
```

## M5 Inventory

```mermaid
erDiagram
  counties {
    smallint county_id PK
  }
  expense_categories {
    smallint category_id PK
  }
  farms {
    char farm_id PK
    char owner_user_id FK
    smallint county_id FK
  }
  inventory_categories {
    smallint category_id PK
    smallint expense_category_id FK
  }
  inventory_items {
    char item_id PK
    char farm_id FK
    smallint category_id FK
    varchar unit_of_measure FK
    char created_by FK
  }
  inventory_transactions {
    char transaction_id PK
    char farm_id FK
    char item_id FK
    char supplier_id FK
    char cycle_id FK
    char production_record_id FK
    char destination_farm_id FK
    char linked_transaction_id FK
    char approved_by FK
    char recorded_by FK
  }
  production_cycles {
    char cycle_id PK
    char farm_id FK
    char block_id FK
    smallint crop_id FK
    int variety_id FK
    char season_id FK
    char weather_location_id FK
    char created_by FK
  }
  production_record_inputs {
    bigint id PK
    char record_id FK
    char inventory_item_id FK
    char inventory_transaction_id FK
  }
  production_records {
    char record_id PK
    char cycle_id FK
    char farm_id FK
    smallint activity_type_id FK
    char recorded_by FK
    char reviewed_by FK
  }
  suppliers {
    char supplier_id PK
    char farm_id FK
    smallint county_id FK
    char created_by FK
  }
  units_of_measure {
    varchar unit_code PK
  }
  users {
    char user_id PK
    tinyint role_id FK
    char created_by FK
  }
  expense_categories ||--o{ inventory_categories : "expense_categories→inventory_categories"
  farms ||--o{ inventory_items : "farms→inventory_items"
  inventory_categories ||--o{ inventory_items : "inventory_categories→inventory_items"
  units_of_measure ||--o{ inventory_items : "units_of_measure→inventory_items"
  users ||--o{ inventory_items : "users→inventory_items"
  farms ||--o{ inventory_transactions : "farms→inventory_transactions"
  inventory_items ||--o{ inventory_transactions : "inventory_items→inventory_transactions"
  inventory_transactions }o--o| inventory_transactions : "self"
  production_cycles ||--o{ inventory_transactions : "production_cycles→inventory_transactions"
  production_records ||--o{ inventory_transactions : "production_records→inventory_transactions"
  suppliers ||--o{ inventory_transactions : "suppliers→inventory_transactions"
  users ||--o{ inventory_transactions : "users→inventory_transactions"
  inventory_items ||--o{ production_record_inputs : "inventory_items→production_record_inputs"
  inventory_transactions ||--o{ production_record_inputs : "inventory_transactions→production_record_inputs"
  counties ||--o{ suppliers : "counties→suppliers"
  farms ||--o{ suppliers : "farms→suppliers"
  users ||--o{ suppliers : "users→suppliers"
```

## M6 Expenses & revenue

```mermaid
erDiagram
  expense_categories {
    smallint category_id PK
  }
  farm_blocks {
    char block_id PK
    char farm_id FK
    char created_by FK
  }
  farm_expenses {
    char expense_id PK
    char farm_id FK
    char cycle_id FK
    char block_id FK
    smallint category_id FK
    char recorded_by FK
  }
  farm_revenue {
    char revenue_id PK
    char farm_id FK
    char cycle_id FK
    char harvest_id FK
    char sale_id FK
    char recorded_by FK
  }
  farms {
    char farm_id PK
    char owner_user_id FK
    smallint county_id FK
  }
  harvest_records {
    char harvest_id PK
    char cycle_id FK
    char farm_id FK
    smallint crop_id FK
    varchar unit FK
    char recorded_by FK
  }
  harvest_sales {
    char sale_id PK
    char harvest_id FK
    varchar unit FK
    char recorded_by FK
  }
  inventory_categories {
    smallint category_id PK
    smallint expense_category_id FK
  }
  production_cycles {
    char cycle_id PK
    char farm_id FK
    char block_id FK
    smallint crop_id FK
    int variety_id FK
    char season_id FK
    char weather_location_id FK
    char created_by FK
  }
  users {
    char user_id PK
    tinyint role_id FK
    char created_by FK
  }
  expense_categories ||--o{ farm_expenses : "expense_categories→farm_expenses"
  farm_blocks ||--o{ farm_expenses : "farm_blocks→farm_expenses"
  farms ||--o{ farm_expenses : "farms→farm_expenses"
  production_cycles ||--o{ farm_expenses : "production_cycles→farm_expenses"
  users ||--o{ farm_expenses : "users→farm_expenses"
  farms ||--o{ farm_revenue : "farms→farm_revenue"
  harvest_records ||--o{ farm_revenue : "harvest_records→farm_revenue"
  harvest_sales ||--o{ farm_revenue : "harvest_sales→farm_revenue"
  production_cycles ||--o{ farm_revenue : "production_cycles→farm_revenue"
  users ||--o{ farm_revenue : "users→farm_revenue"
  expense_categories ||--o{ inventory_categories : "expense_categories→inventory_categories"
```

## M7 Weather

```mermaid
erDiagram
  crops {
    smallint crop_id PK
    varchar default_yield_unit FK
  }
  farms {
    char farm_id PK
    char owner_user_id FK
    smallint county_id FK
  }
  production_cycles {
    char cycle_id PK
    char farm_id FK
    char block_id FK
    smallint crop_id FK
    int variety_id FK
    char season_id FK
    char weather_location_id FK
    char created_by FK
  }
  weather_alerts {
    char alert_id PK
    char farm_id FK
    char cycle_id FK
    smallint crop_id FK
  }
  weather_forecasts {
    bigint forecast_id PK
    char location_id FK
  }
  weather_locations {
    char location_id PK
    char farm_id FK
  }
  weather_observations {
    bigint observation_id PK
    char location_id FK
  }
  weather_locations ||--o{ production_cycles : "weather_locations→production_cycles"
  crops ||--o{ weather_alerts : "crops→weather_alerts"
  farms ||--o{ weather_alerts : "farms→weather_alerts"
  production_cycles ||--o{ weather_alerts : "production_cycles→weather_alerts"
  weather_locations ||--o{ weather_forecasts : "weather_locations→weather_forecasts"
  farms ||--o{ weather_locations : "farms→weather_locations"
  weather_locations ||--o{ weather_observations : "weather_locations→weather_observations"
```

## M8 Pest & disease

```mermaid
erDiagram
  agronomic_advisories {
    int advisory_id PK
    smallint crop_id FK
    int stage_id FK
    char verified_by FK
    char created_by FK
  }
  crop_diseases {
    int id PK
    smallint crop_id FK
    int disease_id FK
    int stage_id FK
  }
  crop_growth_stages {
    int stage_id PK
    smallint crop_id FK
  }
  crop_pests {
    int id PK
    smallint crop_id FK
    int pest_id FK
    int stage_id FK
  }
  crop_scouting_records {
    char scouting_id PK
    char cycle_id FK
    char farm_id FK
    char block_id FK
    int crop_stage_id FK
    smallint crop_id FK
    int pest_id FK
    int disease_id FK
    char confirmed_by FK
    char scouted_by FK
  }
  crop_treatments {
    char treatment_id PK
    char scouting_id FK
    char cycle_id FK
    char farm_id FK
    char production_record_id FK
    int product_id FK
    char applied_by FK
  }
  crops {
    smallint crop_id PK
    varchar default_yield_unit FK
  }
  diseases {
    int disease_id PK
    char verified_by FK
    char updated_by FK
  }
  farm_blocks {
    char block_id PK
    char farm_id FK
    char created_by FK
  }
  pesticide_products {
    int product_id PK
    char label_verified_by FK
  }
  pests {
    int pest_id PK
    char verified_by FK
    char updated_by FK
  }
  production_cycles {
    char cycle_id PK
    char farm_id FK
    char block_id FK
    smallint crop_id FK
    int variety_id FK
    char season_id FK
    char weather_location_id FK
    char created_by FK
  }
  production_records {
    char record_id PK
    char cycle_id FK
    char farm_id FK
    smallint activity_type_id FK
    char recorded_by FK
    char reviewed_by FK
  }
  users {
    char user_id PK
    tinyint role_id FK
    char created_by FK
  }
  crop_growth_stages ||--o{ agronomic_advisories : "crop_growth_stages→agronomic_advisories"
  crops ||--o{ agronomic_advisories : "crops→agronomic_advisories"
  users ||--o{ agronomic_advisories : "users→agronomic_advisories"
  crop_growth_stages ||--o{ crop_diseases : "crop_growth_stages→crop_diseases"
  crops ||--o{ crop_diseases : "crops→crop_diseases"
  diseases ||--o{ crop_diseases : "diseases→crop_diseases"
  crop_growth_stages ||--o{ crop_pests : "crop_growth_stages→crop_pests"
  crops ||--o{ crop_pests : "crops→crop_pests"
  pests ||--o{ crop_pests : "pests→crop_pests"
  crop_growth_stages ||--o{ crop_scouting_records : "crop_growth_stages→crop_scouting_records"
  diseases ||--o{ crop_scouting_records : "diseases→crop_scouting_records"
  farm_blocks ||--o{ crop_scouting_records : "farm_blocks→crop_scouting_records"
  pests ||--o{ crop_scouting_records : "pests→crop_scouting_records"
  production_cycles ||--o{ crop_scouting_records : "production_cycles→crop_scouting_records"
  users ||--o{ crop_scouting_records : "users→crop_scouting_records"
  crop_scouting_records ||--o{ crop_treatments : "crop_scouting_records→crop_treatments"
  pesticide_products ||--o{ crop_treatments : "pesticide_products→crop_treatments"
  production_cycles ||--o{ crop_treatments : "production_cycles→crop_treatments"
  production_records ||--o{ crop_treatments : "production_records→crop_treatments"
  users ||--o{ crop_treatments : "users→crop_treatments"
  users ||--o{ diseases : "users→diseases"
  users ||--o{ pesticide_products : "users→pesticide_products"
  users ||--o{ pests : "users→pests"
```

## M9 Notifications & audit

```mermaid
erDiagram
  audit_logs {
    bigint audit_id PK
    char user_id FK
    char farm_id FK
  }
  farms {
    char farm_id PK
    char owner_user_id FK
    smallint county_id FK
  }
  notification_deliveries {
    bigint delivery_id PK
    char notification_id FK
  }
  notifications {
    char notification_id PK
    char user_id FK
    char farm_id FK
  }
  users {
    char user_id PK
    tinyint role_id FK
    char created_by FK
  }
  farms ||--o{ audit_logs : "farms→audit_logs"
  users ||--o{ audit_logs : "users→audit_logs"
  notifications ||--o{ notification_deliveries : "notifications→notification_deliveries"
  farms ||--o{ notifications : "farms→notifications"
  users ||--o{ notifications : "users→notifications"
```

## X Tasks, calendar, files

```mermaid
erDiagram
  calendar_events {
    char event_id PK
    char farm_id FK
    char block_id FK
    char cycle_id FK
    char production_record_id FK
    char task_id FK
    char created_by FK
  }
  farm_blocks {
    char block_id PK
    char farm_id FK
    char created_by FK
  }
  farms {
    char farm_id PK
    char owner_user_id FK
    smallint county_id FK
  }
  file_attachments {
    char file_id PK
    char farm_id FK
    char uploaded_by FK
  }
  production_cycles {
    char cycle_id PK
    char farm_id FK
    char block_id FK
    smallint crop_id FK
    int variety_id FK
    char season_id FK
    char weather_location_id FK
    char created_by FK
  }
  production_records {
    char record_id PK
    char cycle_id FK
    char farm_id FK
    smallint activity_type_id FK
    char recorded_by FK
    char reviewed_by FK
  }
  tasks {
    char task_id PK
    char farm_id FK
    char block_id FK
    char cycle_id FK
    char assigned_to FK
    char assigned_by FK
  }
  users {
    char user_id PK
    tinyint role_id FK
    char created_by FK
  }
  farm_blocks ||--o{ calendar_events : "farm_blocks→calendar_events"
  farms ||--o{ calendar_events : "farms→calendar_events"
  production_cycles ||--o{ calendar_events : "production_cycles→calendar_events"
  production_records ||--o{ calendar_events : "production_records→calendar_events"
  tasks ||--o{ calendar_events : "tasks→calendar_events"
  users ||--o{ calendar_events : "users→calendar_events"
  farms ||--o{ file_attachments : "farms→file_attachments"
  users ||--o{ file_attachments : "users→file_attachments"
  farm_blocks ||--o{ tasks : "farm_blocks→tasks"
  farms ||--o{ tasks : "farms→tasks"
  production_cycles ||--o{ tasks : "production_cycles→tasks"
  users ||--o{ tasks : "users→tasks"
```
