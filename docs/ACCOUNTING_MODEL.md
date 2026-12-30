# Accounting model (no double counting)

A cost may enter the system through exactly **one** door.

| Event | Where recorded | Cost or asset? |
|---|---|---|
| Buy seed, fertilizer, chemicals, packaging | `inventory_transactions` `STOCK_IN` | **Asset (inventory)**, not yet a cost |
| Use that input on a crop | `production_record_inputs` + `STOCK_OUT` (posted when the record is **APPROVED**) at the item's weighted-average cost | **Cost of the cycle** (`INPUT_CONSUMED`) |
| Labour, machinery, other cost of an activity | `production_records.labour_cost / equipment_cost / other_cost` (APPROVED only) | Cost of the cycle |
| Harvest labour | `harvest_records.harvesting_labour_cost` | Cost of the cycle |
| Other cycle-specific bills not stocked (e.g. transport, hired water) | `farm_expenses` with `expense_type = DIRECT` and `cycle_id` | Cost of the cycle |
| General costs (admin, office, permanent staff, insurance) | `farm_expenses` with `expense_type = OVERHEAD`, `cycle_id` NULL | Farm overhead |
| Crop sale | `harvest_sales` then **one** `farm_revenue` row (`sale_id` UNIQUE) | Revenue |
| Other income (by-products, grants) | `farm_revenue` | Revenue |

**Guards** (enforced by `expense_categories` flags in the API, and by CHECKs where possible):
- Categories flagged `is_inventory_backed` (Seeds, Fertilizers, Chemicals, Packaging) **cannot** be entered as `farm_expenses`; use inventory.
- Categories flagged `is_activity_backed` (Labour, Land preparation, Irrigation, Harvesting) **cannot** be entered as a `DIRECT` expense; use the production/harvest record. (`OVERHEAD` labour such as permanent management staff is allowed.)
- `farm_expenses`: `DIRECT` requires a cycle; `OVERHEAD` must have none (CHECK).
- Land-preparation and irrigation activities roll all their costs up to those categories; other activities split into Labour / Machinery / Other (`activity_types.rollup_category_code`). This is how the "land preparation, labour, irrigation..." breakdown is produced.

**Formulas** (implemented in `v_cycle_profitability`; overheads in `finance_service`)
- Total cost of production = sum of `v_cycle_cost_lines`.
- Cost per acre = total cost / `planted_area`; cost per kg = total cost / total harvested kg (`quantity_kg`, including rejected produce).
- Revenue per acre = revenue / `planted_area`.
- **Gross profit = revenue - direct cycle costs.** Gross margin % = gross profit / revenue.
- **Net profit (farm, period) = revenue - direct cycle costs - overheads** (`v_farm_overheads`). Overheads are time-based, so net profit is calculated at farm/period level; for a single cycle an optional allocation by planted area share is applied in the service.
- Revenue is recognised when the sale is recorded (accrual); `payment_status` / `amount_received` track cash collection.


## Implementation notes (Batch 3)

* **Who may do what in the ledger.** STOCK_IN, STOCK_OUT, RETURN and STOCK_TRANSFER need ADMIN permissions (`inventory.stock_in`, `inventory.issue`); ADJUSTMENT needs `inventory.adjust` (OWNER by default; delegate to ADMIN by adding the permission to the role). Adjustments always carry a reason and are audited as `STOCK_ADJUSTMENT`.
* **Manual issues are not crop costs.** A manual STOCK_OUT (with an optional `cycle_id` for traceability) moves stock but does not add cost to the cycle. Crop costs come from production records: approval issues the inputs automatically at the weighted-average cost. Deleting an approved record returns the stock with linked RETURN transactions.
* **Returns** go back at the cost of the STOCK_OUT they reverse, never above the quantity issued. Transfers leave at the weighted-average cost and arrive as a linked STOCK_IN.
* **Concurrency.** Every movement locks the item row (`SELECT ... FOR UPDATE`) inside a database transaction; a test fires four simultaneous issues at 10 units of stock and exactly one succeeds. `v_inventory_reconciliation` (ledger vs balance) is asserted empty after every inventory test.
* **Receivables.** Revenue is recognised when a sale is recorded. `harvest_sales.amount_received` tracks cash; `receivables_outstanding` in the summary is the unpaid part of non-cancelled sales.
* **Financial year.** `financial_year=2026` means 1 July 2026 - 30 June 2027 (setting `financial_year_start_month`, default 7).
* **Per-acre and per-kg metrics in the period summary** use the cycles that had a cost or revenue in the period. The cycle-based figures in `/financial/crop-profitability` use whole cycles (planting date in the period) and report gross profit only.
* **Overheads are period costs.** With a cycle/crop/block/season filter they are excluded from net profit unless `allocate_overheads=true`, which allocates them by planted-area share of the cycles overlapping the period.
