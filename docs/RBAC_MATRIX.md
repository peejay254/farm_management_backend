# Role-permission matrix

Generated from `database/seed_data.sql`. Edit `role_permissions` to change behaviour; no code change is needed.
Owner = oversight (read) + user/farm/system management + stock adjustments + knowledge-base editing. The OWNER role deliberately has **no** production/harvest/inventory/scouting write permissions, so it cannot modify records created by others (spec 3.1). Later schema versions added: cycles.create/update (1.1.0), harvest.update and revenue.create (1.2.0), calendar.manage for agronomists (1.3.0).

| Module | Permission | Owner | Admin | Agronomist |
|---|---|:-:|:-:|:-:|
| users | `users.create` | ✔ |  |  |
| users | `users.view` | ✔ |  |  |
| users | `users.update` | ✔ |  |  |
| users | `users.assign_role` | ✔ |  |  |
| users | `users.change_status` | ✔ |  |  |
| users | `users.reset_password` | ✔ |  |  |
| farms | `farms.create` | ✔ |  |  |
| farms | `farms.view` | ✔ | ✔ | ✔ |
| farms | `farms.update` | ✔ |  |  |
| farms | `farms.assign_users` | ✔ |  |  |
| farms | `blocks.view` | ✔ | ✔ | ✔ |
| farms | `blocks.manage` | ✔ |  |  |
| crops | `crops.view` | ✔ | ✔ | ✔ |
| crops | `crops.manage` | ✔ |  |  |
| crops | `cycles.view` | ✔ | ✔ | ✔ |
| crops | `cycles.create` |  | ✔ | ✔ |
| crops | `cycles.update` |  | ✔ | ✔ |
| crops | `stage_logs.create` |  |  | ✔ |
| crops | `stage_logs.view` | ✔ | ✔ | ✔ |
| production | `production.view` | ✔ | ✔ | ✔ |
| production | `production.create` |  |  | ✔ |
| production | `production.edit_own` |  |  | ✔ |
| production | `production.edit_any` |  | ✔ |  |
| production | `production.approve` |  | ✔ |  |
| production | `production.delete` |  | ✔ |  |
| production | `observations.create` |  | ✔ | ✔ |
| harvest | `harvest.view` | ✔ | ✔ | ✔ |
| harvest | `harvest.create` |  |  | ✔ |
| harvest | `harvest.update` |  | ✔ | ✔ |
| harvest | `sales.view` | ✔ | ✔ |  |
| harvest | `sales.create` |  | ✔ |  |
| inventory | `inventory.view` | ✔ | ✔ |  |
| inventory | `inventory.manage_items` |  | ✔ |  |
| inventory | `inventory.stock_in` |  | ✔ |  |
| inventory | `inventory.issue` |  | ✔ |  |
| inventory | `inventory.adjust` | ✔ |  |  |
| inventory | `suppliers.manage` |  | ✔ |  |
| finance | `expenses.view` | ✔ | ✔ |  |
| finance | `expenses.create` |  | ✔ |  |
| finance | `expenses.update` |  | ✔ |  |
| finance | `revenue.view` | ✔ | ✔ |  |
| finance | `revenue.create` |  | ✔ |  |
| finance | `finance.view_summary` | ✔ | ✔ |  |
| weather | `weather.view` | ✔ | ✔ | ✔ |
| weather | `weather.refresh` |  |  | ✔ |
| crop_health | `pest_disease.view` | ✔ | ✔ | ✔ |
| crop_health | `advisory.manage` | ✔ |  |  |
| crop_health | `scouting.create` |  |  | ✔ |
| crop_health | `scouting.view` | ✔ | ✔ | ✔ |
| crop_health | `scouting.update` |  |  | ✔ |
| crop_health | `treatments.create` |  |  | ✔ |
| crop_health | `treatments.view` | ✔ | ✔ | ✔ |
| tasks | `tasks.view` | ✔ | ✔ | ✔ |
| tasks | `tasks.manage` | ✔ | ✔ |  |
| tasks | `tasks.update_own` |  |  | ✔ |
| tasks | `calendar.view` | ✔ | ✔ | ✔ |
| tasks | `calendar.manage` | ✔ | ✔ | ✔ |
| dashboard | `dashboard.view` | ✔ | ✔ | ✔ |
| reports | `reports.view` | ✔ | ✔ |  |
| reports | `reports.export` | ✔ | ✔ |  |
| system | `audit.view` | ✔ |  |  |
| system | `settings.manage` | ✔ |  |  |
| system | `uploads.create` |  | ✔ | ✔ |
| system | `notifications.view` | ✔ | ✔ | ✔ |
