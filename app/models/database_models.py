"""Schema constants shared by routes/services. This project deliberately uses plain SQL (PyMySQL), not an ORM;
this module holds the enumerations and the metadata that the security layer needs."""

# ---- Role names (seeded in roles table)
OWNER, ADMIN, AGRONOMIST = "OWNER", "ADMIN", "AGRONOMIST"
ROLES = (OWNER, ADMIN, AGRONOMIST)
ASSIGNABLE_ROLES = (ADMIN, AGRONOMIST)          # an owner can create ADMIN / AGRONOMIST users

ACCOUNT_STATUSES = ("PENDING", "ACTIVE", "INACTIVE", "SUSPENDED")
APPROVAL_STATUSES = ("DRAFT", "SUBMITTED", "APPROVED", "REJECTED")
CYCLE_STATUSES = ("PLANNED", "ACTIVE", "HARVESTING", "COMPLETED", "CANCELLED")
TRANSACTION_TYPES = ("STOCK_IN", "STOCK_OUT", "ADJUSTMENT", "RETURN", "STOCK_TRANSFER")
PAYMENT_METHODS = ("CASH", "MPESA", "BANK_TRANSFER", "CHEQUE", "CREDIT", "OTHER")
PAYMENT_STATUSES = ("PENDING", "PARTIAL", "PAID")
SEVERITIES = ("NONE", "LOW", "MODERATE", "HIGH", "SEVERE")

# ---- Entities that belong to exactly one farm.  entity -> (table, primary key, farm column, has deleted_at)
# Used by permissions.resolve_farm_id() so that every record-level endpoint (e.g. PUT /harvests/<id>)
# is authorised against the farm the RECORD belongs to, never against a farm id supplied by the client.
FARM_SCOPED_ENTITIES = {
    "farm":               ("farms", "farm_id", "farm_id", True),
    "block":              ("farm_blocks", "block_id", "farm_id", True),
    "cycle":              ("production_cycles", "cycle_id", "farm_id", True),
    "production_record":  ("production_records", "record_id", "farm_id", True),
    "harvest":            ("harvest_records", "harvest_id", "farm_id", True),
    "inventory_item":     ("inventory_items", "item_id", "farm_id", True),
    "supplier":           ("suppliers", "supplier_id", "farm_id", True),
    "expense":            ("farm_expenses", "expense_id", "farm_id", True),
    "revenue":            ("farm_revenue", "revenue_id", "farm_id", True),
    "scouting":           ("crop_scouting_records", "scouting_id", "farm_id", True),
    "treatment":          ("crop_treatments", "treatment_id", "farm_id", True),
    "task":               ("tasks", "task_id", "farm_id", True),
    "calendar_event":     ("calendar_events", "event_id", "farm_id", True),
    "weather_location":   ("weather_locations", "location_id", "farm_id", False),
    "season":             ("seasons", "season_id", "farm_id", False),
}

# Columns that must never be returned by the API
SENSITIVE_USER_COLUMNS = ("password_hash", "failed_login_attempts", "locked_until", "deleted_at")
