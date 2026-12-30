-- DB-level integrity tests. Run on a THROWAWAY database:  mysql -u root -p farm_management < tests/db_integrity_tests.sql
-- Every "EXPECT FAIL" statement must produce an error; the final SELECTs show the numbers.
USE farm_management;
SET @owner = UUID(); SET @farmA = UUID(); SET @farmB = UUID(); SET @blockA = UUID(); SET @blockB = UUID(); SET @cycle = UUID();
SET @item = UUID(); SET @h = UUID();
INSERT INTO users (user_id, full_name, username, email, password_hash, role_id) VALUES (@owner,'Test Owner','t_owner','t_owner@example.com','x',(SELECT role_id FROM roles WHERE role_name='OWNER'));
INSERT INTO farms (farm_id, farm_name, farm_code, owner_user_id, county_id, total_acreage) VALUES (@farmA,'Farm A','TA',@owner,22,50),(@farmB,'Farm B','TB',@owner,32,20);
INSERT INTO farm_blocks (block_id, farm_id, block_name, block_code, acreage) VALUES (@blockA,@farmA,'A1','A1',10),(@blockB,@farmB,'B1','B1',10);
-- 1. cycle whose block belongs to a DIFFERENT farm  (EXPECT FAIL: composite FK)
INSERT INTO production_cycles (farm_id, block_id, crop_id, planting_date, planted_area, created_by) VALUES (@farmA,@blockB,1,'2026-10-01',2,@owner);
-- valid cycle
INSERT INTO production_cycles (cycle_id, farm_id, block_id, crop_id, planting_date, planted_area, expected_yield, created_by) VALUES (@cycle,@farmA,@blockA,1,'2026-10-01',2,20000,@owner);
-- 2. harvest crop differing from the cycle's crop  (EXPECT FAIL)
INSERT INTO harvest_records (cycle_id, farm_id, crop_id, harvest_date, quantity_harvested, quantity_kg, recorded_by) VALUES (@cycle,@farmA,2,'2026-12-01',100,100,@owner);
-- 3. grades exceeding quantity (EXPECT FAIL)
INSERT INTO harvest_records (cycle_id, farm_id, crop_id, harvest_date, quantity_harvested, quantity_kg, grade_a_quantity, grade_b_quantity, recorded_by) VALUES (@cycle,@farmA,1,'2026-12-01',100,100,80,40,@owner);
-- valid harvest: 1000 kg, 100 rejected => 900 saleable
INSERT INTO harvest_records (harvest_id, cycle_id, farm_id, crop_id, harvest_date, quantity_harvested, quantity_kg, grade_a_quantity, grade_b_quantity, rejected_quantity, harvesting_labour_cost, recorded_by)
VALUES (@h,@cycle,@farmA,1,'2026-12-01',1000,1000,600,300,100,2000,@owner);
INSERT INTO harvest_sales (harvest_id, unit, customer_name, quantity_sold, selling_price_per_unit, sale_date, recorded_by) VALUES (@h,'KG','Market',500,60,'2026-12-02',@owner);
-- 4. over-selling: 500 + 450 > 900 (EXPECT FAIL: trigger)
INSERT INTO harvest_sales (harvest_id, unit, customer_name, quantity_sold, selling_price_per_unit, sale_date, recorded_by) VALUES (@h,'KG','Market',450,60,'2026-12-03',@owner);
-- 5. sale in wrong unit (EXPECT FAIL: composite FK)
INSERT INTO harvest_sales (harvest_id, unit, customer_name, quantity_sold, selling_price_per_unit, sale_date, recorded_by) VALUES (@h,'TONNE','Market',1,60,'2026-12-03',@owner);
-- 6. negative stock (EXPECT FAIL: CHECK)
INSERT INTO inventory_items (item_id, farm_id, category_id, item_name, unit_of_measure, current_quantity) VALUES (@item,@farmA,1,'CAN Fertilizer','KG',10);
UPDATE inventory_items SET current_quantity = current_quantity - 15 WHERE item_id=@item;
-- 7. ADJUSTMENT without approver/reason (EXPECT FAIL)
INSERT INTO inventory_transactions (farm_id,item_id,transaction_type,quantity,quantity_delta,balance_after,transaction_date,recorded_by) VALUES (@farmA,@item,'ADJUSTMENT',1,-1,9,'2026-12-01',@owner);
-- 8. STOCK_OUT recorded with a positive delta (EXPECT FAIL: sign check)
INSERT INTO inventory_transactions (farm_id,item_id,transaction_type,quantity,quantity_delta,balance_after,transaction_date,recorded_by) VALUES (@farmA,@item,'STOCK_OUT',1,1,11,'2026-12-01',@owner);
-- 9. DIRECT expense without a cycle (EXPECT FAIL) ; OVERHEAD with a cycle (EXPECT FAIL)
INSERT INTO farm_expenses (farm_id,expense_type,category_id,expense_description,amount,payment_date,recorded_by) VALUES (@farmA,'DIRECT',(SELECT category_id FROM expense_categories WHERE category_code='TRANSPORT'),'x',100,'2026-12-01',@owner);
INSERT INTO farm_expenses (farm_id,expense_type,cycle_id,category_id,expense_description,amount,payment_date,recorded_by) VALUES (@farmA,'OVERHEAD',@cycle,(SELECT category_id FROM expense_categories WHERE category_code='ADMINISTRATION'),'x',100,'2026-12-01',@owner);
-- 10. two revenue rows for the same sale (EXPECT FAIL on 2nd: UNIQUE sale_id)
SET @sale = (SELECT sale_id FROM harvest_sales WHERE harvest_id=@h LIMIT 1);
INSERT INTO farm_revenue (farm_id,cycle_id,harvest_id,sale_id,revenue_source,quantity,unit_price,total_amount,transaction_date,recorded_by) VALUES (@farmA,@cycle,@h,@sale,'CROP_SALE',500,60,30000,'2026-12-02',@owner);
INSERT INTO farm_revenue (farm_id,cycle_id,harvest_id,sale_id,revenue_source,quantity,unit_price,total_amount,transaction_date,recorded_by) VALUES (@farmA,@cycle,@h,@sale,'CROP_SALE',500,60,30000,'2026-12-02',@owner);
-- 11. cycle-linked overhead-style costs: a valid direct expense (transport 1,500) and an approved production record (labour 3,000, equipment 4,000 on a land-prep activity)
INSERT INTO farm_expenses (farm_id,expense_type,cycle_id,category_id,expense_description,amount,payment_date,recorded_by) VALUES (@farmA,'DIRECT',@cycle,(SELECT category_id FROM expense_categories WHERE category_code='TRANSPORT'),'Transport to market',1500,'2026-12-02',@owner);
INSERT INTO farm_expenses (farm_id,expense_type,category_id,expense_description,amount,payment_date,recorded_by) VALUES (@farmA,'OVERHEAD',(SELECT category_id FROM expense_categories WHERE category_code='ADMINISTRATION'),'Office',1000,'2026-12-02',@owner);
INSERT INTO production_records (cycle_id,farm_id,activity_type_id,activity_date,labour_cost,equipment_cost,recorded_by,approval_status) VALUES (@cycle,@farmA,(SELECT activity_type_id FROM activity_types WHERE activity_code='PLOUGHING'),'2026-09-28',3000,4000,@owner,'APPROVED');
-- 12. scouting that finds nothing is valid; incidence % is computed (5/50 = 10.00); (a CONFIRMED finding without confirmed_by would be rejected by ck_scout_conf)
INSERT INTO crop_scouting_records (cycle_id,farm_id,block_id,scouting_date,crop_id,finding_type,finding_status,scouted_by) VALUES (@cycle,@farmA,@blockA,'2026-11-01',1,'NONE_OBSERVED','NONE_OBSERVED',@owner);
INSERT INTO crop_scouting_records (cycle_id,farm_id,block_id,scouting_date,crop_id,finding_type,pest_id,finding_status,confirmed_by,confirmed_at,affected_plants,total_plants_inspected,scouted_by) VALUES (@cycle,@farmA,@blockA,'2026-11-02',1,'PEST',1,'CONFIRMED',@owner,NOW(),5,50,@owner);

SELECT '--- cost lines (expect 3 lines: 7000 land prep, 1500 transport, 2000 harvest labour)' AS info;
SELECT category_code, cost_source, amount FROM v_cycle_cost_lines WHERE cycle_id=@cycle;
SELECT '--- profitability (revenue 30000, cost 10500 => gross 19500)' AS info;
SELECT total_cost,total_revenue,gross_profit,gross_margin_pct,cost_per_acre,cost_per_kg,yield_kg_per_acre FROM v_cycle_profitability WHERE cycle_id=@cycle;
SELECT '--- available to sell (expect 400)' AS info; SELECT quantity_available FROM v_harvest_sales_balance WHERE harvest_id=@h;
SELECT '--- scouting' AS info; SELECT finding_status, incidence_percentage FROM crop_scouting_records WHERE cycle_id=@cycle;
