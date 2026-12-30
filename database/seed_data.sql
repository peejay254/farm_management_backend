-- FMS seed data (reference content only). Safe to re-run on an empty database.
-- Run:  mysql -u root -p farm_management < database/seed_data.sql
USE farm_management;
SET NAMES utf8mb4;


-- ====================================================================
-- COUNTIES (47, official codes)
-- ====================================================================
INSERT INTO counties (county_id, county_name) VALUES
  (1, 'Mombasa'),
  (2, 'Kwale'),
  (3, 'Kilifi'),
  (4, 'Tana River'),
  (5, 'Lamu'),
  (6, 'Taita-Taveta'),
  (7, 'Garissa'),
  (8, 'Wajir'),
  (9, 'Mandera'),
  (10, 'Marsabit'),
  (11, 'Isiolo'),
  (12, 'Meru'),
  (13, 'Tharaka-Nithi'),
  (14, 'Embu'),
  (15, 'Kitui'),
  (16, 'Machakos'),
  (17, 'Makueni'),
  (18, 'Nyandarua'),
  (19, 'Nyeri'),
  (20, 'Kirinyaga'),
  (21, 'Murang''a'),
  (22, 'Kiambu'),
  (23, 'Turkana'),
  (24, 'West Pokot'),
  (25, 'Samburu'),
  (26, 'Trans Nzoia'),
  (27, 'Uasin Gishu'),
  (28, 'Elgeyo-Marakwet'),
  (29, 'Nandi'),
  (30, 'Baringo'),
  (31, 'Laikipia'),
  (32, 'Nakuru'),
  (33, 'Narok'),
  (34, 'Kajiado'),
  (35, 'Kericho'),
  (36, 'Bomet'),
  (37, 'Kakamega'),
  (38, 'Vihiga'),
  (39, 'Bungoma'),
  (40, 'Busia'),
  (41, 'Siaya'),
  (42, 'Kisumu'),
  (43, 'Homa Bay'),
  (44, 'Migori'),
  (45, 'Kisii'),
  (46, 'Nyamira'),
  (47, 'Nairobi');


-- ====================================================================
-- UNITS OF MEASURE
-- ====================================================================
INSERT INTO units_of_measure (unit_code, unit_name, unit_type, to_base_factor) VALUES
  ('KG', 'Kilogram', 'MASS', 1),
  ('G', 'Gram', 'MASS', 0.001),
  ('TONNE', 'Metric tonne', 'MASS', 1000),
  ('BAG_50KG', '50 kg bag', 'MASS', 50),
  ('BAG_90KG', '90 kg bag', 'MASS', 90),
  ('L', 'Litre', 'VOLUME', 1),
  ('ML', 'Millilitre', 'VOLUME', 0.001),
  ('PIECE', 'Piece', 'COUNT', NULL),
  ('CRATE', 'Crate', 'COUNT', NULL),
  ('BUNCH', 'Bunch', 'COUNT', NULL),
  ('PACKET', 'Packet', 'COUNT', NULL),
  ('BOTTLE', 'Bottle', 'COUNT', NULL),
  ('SACHET', 'Sachet', 'COUNT', NULL),
  ('ROLL', 'Roll', 'COUNT', NULL),
  ('ACRE', 'Acre', 'AREA', NULL),
  ('HECTARE', 'Hectare', 'AREA', NULL),
  ('M', 'Metre', 'LENGTH', 1);


-- ====================================================================
-- ROLES
-- ====================================================================
INSERT INTO roles (role_name, description) VALUES
  ('OWNER', 'Farm owner: full oversight, creates users and farms, configures the system'),
  ('ADMIN', 'Farm administrator: inventory, suppliers, review of production records, operational finance'),
  ('AGRONOMIST', 'Technical officer: crop production, scouting, harvest records');


-- ====================================================================
-- PERMISSIONS
-- ====================================================================
INSERT INTO permissions (permission_name, module_name, description) VALUES
  ('users.create', 'users', 'Create user accounts'),
  ('users.view', 'users', 'View users'),
  ('users.update', 'users', 'Update users'),
  ('users.assign_role', 'users', 'Assign roles'),
  ('users.change_status', 'users', 'Activate/deactivate/suspend users'),
  ('users.reset_password', 'users', 'Reset passwords'),
  ('farms.create', 'farms', 'Create farms'),
  ('farms.view', 'farms', 'View assigned farms'),
  ('farms.update', 'farms', 'Update farm details'),
  ('farms.assign_users', 'farms', 'Assign users to farms'),
  ('blocks.view', 'farms', 'View blocks'),
  ('blocks.manage', 'farms', 'Create/edit/archive blocks'),
  ('crops.view', 'crops', 'View crops, varieties, stages'),
  ('crops.manage', 'crops', 'Manage crop catalogue'),
  ('cycles.view', 'crops', 'View production cycles'),
  ('cycles.create', 'crops', 'Create production cycles'),
  ('cycles.update', 'crops', 'Update cycles and status'),
  ('stage_logs.create', 'crops', 'Record growth-stage observations'),
  ('stage_logs.view', 'crops', 'View stage logs'),
  ('production.view', 'production', 'View production records'),
  ('production.create', 'production', 'Create production records'),
  ('production.edit_own', 'production', 'Edit own draft production records'),
  ('production.edit_any', 'production', 'Edit any production record'),
  ('production.approve', 'production', 'Approve/reject production records'),
  ('production.delete', 'production', 'Soft-delete production records'),
  ('observations.create', 'production', 'Record field observations'),
  ('harvest.view', 'harvest', 'View harvests'),
  ('harvest.create', 'harvest', 'Record harvests'),
  ('harvest.update', 'harvest', 'Edit harvests'),
  ('sales.view', 'harvest', 'View harvest sales'),
  ('sales.create', 'harvest', 'Record harvest sales'),
  ('inventory.view', 'inventory', 'View inventory'),
  ('inventory.manage_items', 'inventory', 'Create/edit inventory items'),
  ('inventory.stock_in', 'inventory', 'Record purchases and stock received'),
  ('inventory.issue', 'inventory', 'Issue stock / record consumption'),
  ('inventory.adjust', 'inventory', 'Authorised stock adjustments'),
  ('suppliers.manage', 'inventory', 'Manage suppliers'),
  ('expenses.view', 'finance', 'View expenses'),
  ('expenses.create', 'finance', 'Record operational expenses'),
  ('expenses.update', 'finance', 'Edit expenses'),
  ('revenue.view', 'finance', 'View revenue'),
  ('revenue.create', 'finance', 'Record non-sale revenue'),
  ('finance.view_summary', 'finance', 'View financial summaries and profitability'),
  ('weather.view', 'weather', 'View weather'),
  ('weather.refresh', 'weather', 'Trigger weather refresh'),
  ('pest_disease.view', 'crop_health', 'View pest/disease knowledge base'),
  ('advisory.manage', 'crop_health', 'Edit pests, diseases and advisories'),
  ('scouting.create', 'crop_health', 'Record scouting'),
  ('scouting.view', 'crop_health', 'View scouting'),
  ('scouting.update', 'crop_health', 'Edit scouting / confirm findings'),
  ('treatments.create', 'crop_health', 'Record treatments'),
  ('treatments.view', 'crop_health', 'View treatments'),
  ('tasks.view', 'tasks', 'View tasks'),
  ('tasks.manage', 'tasks', 'Create and assign tasks'),
  ('tasks.update_own', 'tasks', 'Update own tasks'),
  ('calendar.view', 'tasks', 'View calendar'),
  ('calendar.manage', 'tasks', 'Manage calendar events'),
  ('dashboard.view', 'dashboard', 'View dashboards'),
  ('reports.view', 'reports', 'View reports'),
  ('reports.export', 'reports', 'Export reports (PDF/XLSX/CSV)'),
  ('audit.view', 'system', 'View audit logs'),
  ('settings.manage', 'system', 'Manage system settings'),
  ('uploads.create', 'system', 'Upload photographs and receipts'),
  ('notifications.view', 'system', 'View own notifications');

-- Role -> permission mapping (OWNER has oversight/read access + user/farm/system management; it does NOT get production.edit_*, harvest.create, inventory.issue etc.)
INSERT INTO role_permissions (role_id, permission_id)
SELECT r.role_id, p.permission_id FROM roles r JOIN permissions p
 WHERE r.role_name = 'OWNER' AND p.permission_name IN ('advisory.manage', 'audit.view', 'blocks.manage', 'blocks.view', 'calendar.manage', 'calendar.view', 'crops.manage', 'crops.view', 'cycles.view', 'dashboard.view', 'expenses.view', 'farms.assign_users', 'farms.create', 'farms.update', 'farms.view', 'finance.view_summary', 'harvest.view', 'inventory.adjust', 'inventory.view', 'notifications.view', 'pest_disease.view', 'production.view', 'reports.export', 'reports.view', 'revenue.view', 'sales.view', 'scouting.view', 'settings.manage', 'stage_logs.view', 'tasks.manage', 'tasks.view', 'treatments.view', 'users.assign_role', 'users.change_status', 'users.create', 'users.reset_password', 'users.update', 'users.view', 'weather.view');

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.role_id, p.permission_id FROM roles r JOIN permissions p
 WHERE r.role_name = 'ADMIN' AND p.permission_name IN ('harvest.update', 'revenue.create', 'cycles.create', 'cycles.update', 'production.delete', 'farms.view', 'blocks.view', 'crops.view', 'cycles.view', 'stage_logs.view', 'production.view', 'production.edit_any', 'production.approve', 'observations.create', 'harvest.view', 'sales.view', 'sales.create', 'inventory.view', 'inventory.manage_items', 'inventory.stock_in', 'inventory.issue', 'suppliers.manage', 'expenses.view', 'expenses.create', 'expenses.update', 'revenue.view', 'finance.view_summary', 'weather.view', 'pest_disease.view', 'scouting.view', 'treatments.view', 'tasks.view', 'tasks.manage', 'calendar.view', 'calendar.manage', 'dashboard.view', 'reports.view', 'reports.export', 'uploads.create', 'notifications.view');

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.role_id, p.permission_id FROM roles r JOIN permissions p
 WHERE r.role_name = 'AGRONOMIST' AND p.permission_name IN ('calendar.manage', 'harvest.update', 'cycles.create', 'cycles.update', 'farms.view', 'blocks.view', 'crops.view', 'cycles.view', 'stage_logs.create', 'stage_logs.view', 'production.view', 'production.create', 'production.edit_own', 'observations.create', 'harvest.view', 'harvest.create', 'weather.view', 'weather.refresh', 'pest_disease.view', 'scouting.create', 'scouting.view', 'scouting.update', 'treatments.create', 'treatments.view', 'tasks.view', 'tasks.update_own', 'calendar.view', 'dashboard.view', 'uploads.create', 'notifications.view');


-- ====================================================================
-- EXPENSE CATEGORIES (flags drive the anti-double-counting rules)
-- ====================================================================
INSERT INTO expense_categories (category_code, category_name, description, is_inventory_backed, is_activity_backed) VALUES
  ('SEEDS', 'Seeds', 'Seed and seedlings purchased into stock', 1, 0),
  ('FERTILIZERS', 'Fertilizers', 'Soil and foliar fertilizers, manure', 1, 0),
  ('CHEMICALS', 'Chemicals', 'Pesticides, fungicides, herbicides', 1, 0),
  ('LABOUR', 'Labour', 'Wages for farm labour', 0, 1),
  ('MACHINERY', 'Machinery', 'Machinery hire, repairs and maintenance', 0, 0),
  ('FUEL', 'Fuel', 'Fuel and lubricants', 0, 0),
  ('IRRIGATION', 'Irrigation', 'Water charges, pumping, irrigation maintenance', 0, 1),
  ('LAND_PREP', 'Land preparation', 'Ploughing, harrowing, land clearing', 0, 1),
  ('PACKAGING', 'Packaging', 'Crates, bags and packaging materials', 1, 0),
  ('TRANSPORT', 'Transport', 'Transport of inputs or produce', 0, 0),
  ('HARVESTING', 'Harvesting', 'Harvest labour and handling', 0, 1),
  ('ADMINISTRATION', 'Administration', 'Management, licences, insurance, utilities (overhead)', 0, 0),
  ('OTHER', 'Other expenses', 'Other expenses', 0, 0);


-- ====================================================================
-- INVENTORY CATEGORIES (each maps to the expense category recognised on consumption)
-- ====================================================================
INSERT INTO inventory_categories (category_name, description, expense_category_id, is_consumable) VALUES
  ('Fertilizers', 'Basal and top-dressing fertilizers', (SELECT category_id FROM expense_categories WHERE category_code='FERTILIZERS'), 1),
  ('Foliar fertilizers', 'Foliar feeds and micronutrients', (SELECT category_id FROM expense_categories WHERE category_code='FERTILIZERS'), 1),
  ('Pesticides', 'Insecticides and acaricides', (SELECT category_id FROM expense_categories WHERE category_code='CHEMICALS'), 1),
  ('Fungicides', 'Fungicides and bactericides', (SELECT category_id FROM expense_categories WHERE category_code='CHEMICALS'), 1),
  ('Herbicides', 'Herbicides', (SELECT category_id FROM expense_categories WHERE category_code='CHEMICALS'), 1),
  ('Seeds', 'Seeds and planting material', (SELECT category_id FROM expense_categories WHERE category_code='SEEDS'), 1),
  ('Packaging materials', 'Crates, bags, labels', (SELECT category_id FROM expense_categories WHERE category_code='PACKAGING'), 1),
  ('Irrigation supplies', 'Pipes, drippers, fittings', (SELECT category_id FROM expense_categories WHERE category_code='IRRIGATION'), 1),
  ('Farm equipment', 'Tools and equipment (durable)', NULL, 0),
  ('Protective equipment', 'PPE (durable or consumable)', NULL, 0),
  ('Other supplies', 'Miscellaneous supplies', (SELECT category_id FROM expense_categories WHERE category_code='OTHER'), 1);


-- ====================================================================
-- ACTIVITY TYPES (rollup_category_code NULL = costs split into labour / machinery / other)
-- ====================================================================
INSERT INTO activity_types (activity_code, activity_name, activity_group, rollup_category_code) VALUES
  ('LAND_PREPARATION', 'Land preparation', 'LAND_PREPARATION', 'LAND_PREP'),
  ('PLOUGHING', 'Ploughing', 'LAND_PREPARATION', 'LAND_PREP'),
  ('HARROWING', 'Harrowing', 'LAND_PREPARATION', 'LAND_PREP'),
  ('PLANTING', 'Planting', 'PLANTING', NULL),
  ('TRANSPLANTING', 'Transplanting', 'PLANTING', NULL),
  ('FERTILIZER_APPLICATION', 'Fertilizer application', 'NUTRITION', NULL),
  ('MANURE_APPLICATION', 'Manure application', 'NUTRITION', NULL),
  ('IRRIGATION', 'Irrigation', 'IRRIGATION', 'IRRIGATION'),
  ('WEEDING', 'Weeding', 'CROP_CARE', NULL),
  ('PRUNING', 'Pruning', 'CROP_CARE', NULL),
  ('SPRAYING', 'Spraying', 'CROP_PROTECTION', NULL),
  ('PEST_CONTROL', 'Pest control', 'CROP_PROTECTION', NULL),
  ('DISEASE_CONTROL', 'Disease control', 'CROP_PROTECTION', NULL),
  ('SCOUTING', 'Scouting', 'MONITORING', NULL),
  ('MULCHING', 'Mulching', 'CROP_CARE', NULL),
  ('EARTHING_UP', 'Earthing up', 'CROP_CARE', NULL),
  ('TRAINING', 'Training (staking, trellising)', 'CROP_CARE', NULL),
  ('OTHER_OPERATIONS', 'Other farm operations', 'OTHER', NULL);


-- ====================================================================
-- CROPS
-- ====================================================================
INSERT INTO crops (crop_id, crop_name, scientific_name, crop_category) VALUES
  (1, 'Tomatoes', 'Solanum lycopersicum', 'VEGETABLE'),
  (2, 'Potatoes', 'Solanum tuberosum', 'ROOT_TUBER'),
  (3, 'Cabbages', 'Brassica oleracea var. capitata', 'VEGETABLE'),
  (4, 'Maize', 'Zea mays', 'CEREAL'),
  (5, 'Beans', 'Phaseolus vulgaris', 'LEGUME'),
  (6, 'Rice', 'Oryza sativa', 'CEREAL'),
  (7, 'Mangoes', 'Mangifera indica', 'FRUIT');


-- ====================================================================
-- CROP GROWTH STAGES (names/order only; day ranges left NULL = configurable, because reliable values vary by variety and altitude)
-- ====================================================================
INSERT INTO crop_growth_stages (crop_id, stage_name, stage_order, description, key_agronomic_requirements) VALUES
  (1, 'Nursery & Germination', 1, 'Seed sown and seedlings raised in nursery.', 'Fine seedbed, clean media, consistent moisture, protection from pests.'),
  (1, 'Transplanting & Establishment', 2, 'Seedlings moved to the field and establish roots.', 'Hardened seedlings, adequate moisture at transplanting, weed-free field.'),
  (1, 'Vegetative Growth', 3, 'Rapid leaf and shoot growth before flowering.', 'Balanced nutrition, staking/training where applicable, regular moisture.'),
  (1, 'Flowering', 4, 'Flower clusters open and pollination occurs.', 'Avoid water stress; protect flowers from pests and disease; adequate nutrition.'),
  (1, 'Fruit Set & Development', 5, 'Fruits set and enlarge.', 'Consistent moisture, nutrition and crop protection; maintain canopy health.'),
  (1, 'Ripening & Harvesting', 6, 'Fruits colour and are picked in repeated rounds.', 'Observe pre-harvest intervals; gentle handling; regular picking.'),
  (2, 'Sprouting & Emergence', 1, 'Seed tubers sprout and shoots emerge.', 'Healthy certified seed, well-prepared ridges, adequate soil moisture.'),
  (2, 'Vegetative Growth', 2, 'Haulm develops.', 'Weeding, nutrition and disease monitoring.'),
  (2, 'Tuber Initiation', 3, 'Stolons swell to form tubers.', 'Even soil moisture; avoid stress.'),
  (2, 'Tuber Bulking', 4, 'Tubers enlarge.', 'Earthing up, steady moisture, disease protection of foliage.'),
  (2, 'Maturity & Haulm Senescence', 5, 'Haulm yellows and dies back; skins set.', 'Reduce irrigation; allow skin set.'),
  (2, 'Harvesting', 6, 'Tubers lifted and sorted.', 'Handle gently to avoid wounds; avoid harvesting in wet soil.'),
  (3, 'Nursery', 1, 'Seedlings raised in beds or trays.', 'Clean seedbed, moisture control, damping-off prevention.'),
  (3, 'Transplanting & Establishment', 2, 'Seedlings established in field.', 'Moisture at transplanting; cutworm and weed control.'),
  (3, 'Vegetative (Leaf) Growth', 3, 'Leaf canopy builds.', 'Nitrogen nutrition, scouting for caterpillars and aphids.'),
  (3, 'Head Formation', 4, 'Heads form and firm up.', 'Even moisture to limit splitting; pest control before heads close.'),
  (3, 'Head Maturity & Harvest', 5, 'Heads firm and are cut.', 'Harvest at market maturity; observe pre-harvest intervals.'),
  (4, 'Germination & Emergence', 1, 'Seed germinates and seedlings emerge.', 'Good seedbed, correct planting depth, soil moisture.'),
  (4, 'Vegetative Growth', 2, 'Leaf and stem growth.', 'Weeding, top-dressing, scouting for armyworm and stalk borers.'),
  (4, 'Tasseling & Silking', 3, 'Pollination period.', 'Avoid moisture stress; this is the most sensitive stage.'),
  (4, 'Grain Filling', 4, 'Kernels develop.', 'Moisture and disease monitoring.'),
  (4, 'Maturity & Dry-down', 5, 'Physiological maturity and field drying.', 'Monitor for ear rots; prepare for timely harvest.'),
  (4, 'Harvesting', 6, 'Cobs harvested and grain dried.', 'Dry quickly to safe moisture; hygienic storage.'),
  (5, 'Germination & Emergence', 1, 'Seed germinates and seedlings emerge.', 'Moist seedbed, seed quality, bean fly monitoring.'),
  (5, 'Vegetative Growth', 2, 'Leaf development.', 'Weeding and monitoring for aphids and leaf diseases.'),
  (5, 'Flowering', 3, 'Flowers open.', 'Avoid water stress; scout for thrips and pod borers.'),
  (5, 'Pod Formation & Filling', 4, 'Pods set and seeds fill.', 'Moisture and disease protection.'),
  (5, 'Maturity', 5, 'Pods dry and leaves yellow.', 'Stop irrigation; monitor weather for harvest timing.'),
  (5, 'Harvesting', 6, 'Pods harvested and threshed.', 'Harvest when dry; avoid shattering losses; dry and store properly.'),
  (6, 'Nursery', 1, 'Seedlings raised in nursery.', 'Level seedbed and water management.'),
  (6, 'Transplanting & Establishment', 2, 'Seedlings established in the paddy.', 'Careful transplanting; shallow flooding; weed control.'),
  (6, 'Tillering', 3, 'Tillers multiply.', 'Nutrition, water management and weed control.'),
  (6, 'Panicle Initiation & Booting', 4, 'Panicle develops inside the sheath.', 'Avoid water stress; monitor for blast and stem borers.'),
  (6, 'Flowering & Heading', 5, 'Panicles emerge and flower.', 'Avoid water stress and cold or hot extremes.'),
  (6, 'Grain Filling & Ripening', 6, 'Grains fill and ripen.', 'Bird protection; drain field as advised before harvest.'),
  (6, 'Harvesting', 7, 'Crop harvested and threshed.', 'Harvest at maturity; dry grain properly.'),
  (7, 'Vegetative Flush', 1, 'New shoots and leaves develop.', 'Pruning and nutrition; monitor mealybugs and diseases.'),
  (7, 'Flower Induction & Panicle Emergence', 2, 'Panicles emerge.', 'Scout for powdery mildew and anthracnose.'),
  (7, 'Flowering', 3, 'Flowers open and are pollinated.', 'Protect pollinators; scout for disease and thrips.'),
  (7, 'Fruit Set', 4, 'Fruitlets form.', 'Avoid moisture stress; monitor pests.'),
  (7, 'Fruit Development', 5, 'Fruit enlarge.', 'Orchard sanitation for fruit flies and seed weevil.'),
  (7, 'Maturity & Harvest', 6, 'Fruit reach harvest maturity.', 'Harvest at correct maturity; careful handling.'),
  (7, 'Post-harvest Pruning & Recovery', 7, 'Trees pruned and recover.', 'Sanitary pruning, nutrition, disease management.');


-- ====================================================================
-- PESTS (starter reference content: verified_by/verified_at are NULL until an agronomist reviews each entry)
-- ====================================================================
INSERT INTO pests (pest_id, pest_name, scientific_name, pest_type, description, symptoms, favourable_conditions, prevention_methods, control_methods) VALUES
  (1, 'Tomato leafminer', 'Tuta absoluta', 'INSECT', 'Moth whose larvae mine leaves, stems and fruits of tomato and other solanaceous crops; can cause very high losses if unmanaged.', 'Irregular blotch mines in leaves; tunnels in stems; small holes with frass on fruits and calyx.', 'Warm, dry conditions; continuous tomato cropping; volunteer solanaceous hosts.', 'Clean seedlings; remove and destroy infested plant debris; crop rotation away from solanaceous crops; pheromone traps for monitoring; screened nurseries.', 'Integrated approach: pheromone trapping, removal of infested leaves, biological agents where available. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (2, 'African bollworm', 'Helicoverpa armigera', 'INSECT', 'Polyphagous moth; larvae feed on flowers, fruits and pods of tomato, beans, maize cobs and others.', 'Bore holes in fruits, pods or cobs; frass at entry hole; damaged flower buds.', 'Warm weather; flowering and fruiting crops; nearby alternative hosts.', 'Regular scouting; hand-pick larvae on small plots; remove damaged fruits; avoid planting next to heavily infested crops.', 'Scout and treat at threshold levels. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (3, 'Whitefly', 'Bemisia tabaci', 'INSECT', 'Sap-sucking insect and vector of viruses such as tomato yellow leaf curl virus; also causes sooty mould via honeydew.', 'Tiny white insects on underside of leaves that fly up when disturbed; yellowing; honeydew and sooty mould.', 'Warm, dry weather; dense, weedy crops; neighbouring infected crops.', 'Use clean seedlings; yellow sticky traps for monitoring; weed control; remove infected plants early; reflective mulches.', 'Integrated approach combining traps, sanitation and biological control. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (4, 'Aphids', 'Aphididae (e.g. Myzus persicae, Aphis fabae)', 'INSECT', 'Soft-bodied sap-sucking insects that weaken plants and transmit plant viruses.', 'Clusters on young shoots and leaf undersides; curled or distorted leaves; sticky honeydew.', 'Warm dry spells; lush nitrogen-rich growth; absence of natural enemies.', 'Conserve natural enemies (ladybirds, parasitoids); avoid excess nitrogen; control weeds; early scouting.', 'Spot treatment at threshold where colonies build up. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (5, 'Red spider mite', 'Tetranychus urticae', 'MITE', 'Tiny mites that feed on leaf cells, thriving in hot dry conditions and multiplying rapidly.', 'Fine stippling or bronzing of leaves; webbing on undersides; leaf drying and drop.', 'Hot, dry, dusty conditions; drought-stressed plants; overuse of broad-spectrum pesticides.', 'Maintain adequate irrigation; reduce dust; protect predatory mites; remove heavily infested leaves.', 'Acaricide use only when scouting shows build-up. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (6, 'Thrips', 'Thripidae (e.g. Frankliniella occidentalis, Thrips tabaci)', 'INSECT', 'Tiny slender insects that rasp tissue; some species transmit tospoviruses.', 'Silvery streaks on leaves or petals; flower and fruit scarring; distorted growth; black specks.', 'Hot dry weather; flowering crops; weedy borders.', 'Blue sticky traps for monitoring; weed management; overhead irrigation can suppress populations; remove crop residues.', 'Treat according to scouting thresholds. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (7, 'Fall armyworm', 'Spodoptera frugiperda', 'INSECT', 'Invasive moth whose larvae feed on whorls, leaves and cobs of maize and other cereals; established across Kenya.', 'Ragged leaf feeding; window-pane damage; frass in whorl; damaged tassels and cobs; larvae with inverted Y on head.', 'Warm weather; staggered planting of maize; drought stress; neighbouring infested fields.', 'Early planting; uniform planting dates in an area; scout weekly from emergence; conserve natural enemies; destroy egg masses; intercropping options as advised locally.', 'Scout and treat at threshold; target young larvae. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (8, 'Maize stalk borers', 'Busseola fusca, Chilo partellus', 'INSECT', 'Moth larvae that bore into maize stems, reducing yield and causing lodging.', 'Pin-hole leaf damage; dead heart in young plants; bore holes and sawdust-like frass on stems; broken tassels.', 'Residues of previous maize crop left in field; late planting; low-altitude warm areas (C. partellus).', 'Destroy or bury stalk residues; crop rotation; timely planting; push-pull technology where applicable.', 'Cultural control first; chemical control only at whorl stage per label. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (9, 'Diamondback moth', 'Plutella xylostella', 'INSECT', 'Major pest of brassicas; larvae feed on leaves and heads and readily develop insecticide resistance.', 'Small holes and window-panes in leaves; larvae wriggle when touched; contamination of heads.', 'Warm dry weather; continuous brassica cropping; overuse of broad-spectrum insecticides.', 'Rotate with non-brassicas; destroy residues after harvest; conserve parasitoids; trap crops where advised; scouting.', 'Resistance management is critical - rotate modes of action. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (10, 'Cutworms', 'Agrotis spp.', 'INSECT', 'Soil-dwelling caterpillars that cut seedlings at or just below ground level at night.', 'Seedlings cut off at soil level; wilting seedlings; caterpillars curled in soil near damaged plants.', 'Weedy fields; ploughed grassland or recently cleared land; cool nights.', 'Clean weed-free land preparation; early digging around damaged plants to find larvae; plough early to expose larvae to predators.', 'Targeted soil/base treatment only where damage is confirmed. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (11, 'Potato tuber moth', 'Phthorimaea operculella', 'INSECT', 'Moth whose larvae mine potato leaves and tubers in the field and in store.', 'Leaf mines; tunnels in tubers with frass at eyes; exposed tubers infested.', 'Warm dry conditions; cracked soil exposing tubers; stored potatoes.', 'Ridge adequately (earthing up) to cover tubers; timely harvesting; sort and store clean tubers; use clean seed.', 'Field and store sanitation; label-approved treatments only. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (12, 'Bean fly (bean stem maggot)', 'Ophiomyia spp.', 'INSECT', 'Small flies whose larvae tunnel in seedling stems of beans, causing seedling death.', 'Small puncture marks on leaves; yellowing and wilting seedlings; swelling and cracking at stem base; maggots in stem.', 'Early crop stages; dry spells after emergence; low soil fertility.', 'Early planting; earthing up seedlings; good soil fertility; crop rotation; use of treated seed where recommended.', 'Seed or early foliar protection as per label. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (13, 'Legume pod borer', 'Maruca vitrata', 'INSECT', 'Caterpillar that webs flowers and bores into pods of beans and other legumes.', 'Webbed flowers and buds; bore holes in pods; frass; damaged seeds.', 'Warm humid weather; extended flowering; alternate legume hosts.', 'Crop rotation; early planting; field sanitation; scouting at flowering.', 'Treat at flowering if threshold is reached. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (14, 'Rice stem borers', 'Chilo spp., Sesamia spp.', 'INSECT', 'Moth larvae that bore into rice stems.', 'Dead hearts in vegetative stage; whiteheads (empty panicles) at heading; bore holes in stems.', 'Rice stubble left in fields; staggered planting; nitrogen excess.', 'Destroy stubble after harvest; synchronized planting; balanced fertilizer; remove egg masses in nursery.', 'Cultural control; chemical option only per label. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (15, 'African rice gall midge', 'Orseolia oryzivora', 'INSECT', 'Midge whose larvae induce silvery-white tubular galls (''onion shoots'') in rice tillers.', 'Silver shoot galls replacing tillers; stunted plants; reduced panicle number.', 'Irrigated/lowland rice with continuous cropping; wet season; rice ratoon and wild rice hosts.', 'Synchronized planting; early planting; remove volunteer and wild rice; tolerant varieties where available.', 'Cultural and varietal control are primary. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (16, 'Quelea birds', 'Quelea quelea', 'BIRD', 'Flocking seed-eating birds that can destroy ripening rice and other cereals.', 'Whole panicles stripped of grain; large flocks at dawn and dusk.', 'Ripening cereals near roosting sites; synchronised ripening of large fields.', 'Synchronised planting; bird scaring; harvesting promptly; community-level coordination.', 'Coordinate with county/national authorities for large-scale control; do not use unregistered poisons.'),
  (17, 'Mango seed weevil', 'Sternochetus mangiferae', 'INSECT', 'Weevil whose larvae develop inside the mango seed; quarantine pest limiting export.', 'Adult feeding scars and oviposition marks on fruit skin; larvae or damage inside seed.', 'Fruit development stage; fallen infested fruit and stones left in orchard.', 'Orchard sanitation: collect and destroy fallen fruits and stones; tidy orchard floor.', 'Sanitation is the main control; consult an agronomist for approved options. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (18, 'Oriental fruit fly', 'Bactrocera dorsalis', 'INSECT', 'Invasive fruit fly that lays eggs in ripening fruit; maggots cause rot and rejection in markets.', 'Oviposition punctures; soft rotting patches; maggots in pulp; premature fruit drop.', 'Ripening fruit; warm humid weather; fallen fruit left in orchard; many alternative hosts.', 'Area-wide sanitation: collect and bury/destroy fallen fruit; monitoring traps; timely harvest; bait or parasitoid-based programmes where available.', 'Integrated fruit fly management using traps, sanitation and registered baits. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (19, 'Mealybugs', 'Pseudococcidae (e.g. Rastrococcus iceryoides)', 'INSECT', 'Sap-sucking insects covered in white waxy secretion that infest shoots, inflorescences and fruits.', 'White cottony masses on shoots and fruit; honeydew and sooty mould; leaf distortion.', 'Warm dry conditions; ant presence protecting colonies.', 'Ant control; prune infested shoots; conserve parasitoids and predators.', 'Targeted treatment if infestation persists. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (20, 'Root-knot nematodes', 'Meloidogyne spp.', 'NEMATODE', 'Microscopic soil worms that form galls on roots, impairing water and nutrient uptake.', 'Galls on roots; stunted, yellowing plants in patches; wilting in warm part of day.', 'Warm sandy soils; continuous susceptible crops; infected seedlings.', 'Crop rotation with non-hosts; use nematode-free seedlings; organic matter additions; deep ploughing in dry season; resistant rootstocks where available.', 'Rotation and soil health are primary; seek agronomist advice before any soil treatment.'),
  (21, 'Cabbage aphid', 'Brevicoryne brassicae', 'INSECT', 'Grey-green waxy aphid forming dense colonies in brassica heads and leaves.', 'Grey powdery colonies in leaf folds and heads; distorted leaves; contaminated heads.', 'Warm dry weather; lush growth; absence of natural enemies.', 'Conserve natural enemies; remove infested outer leaves; early scouting; avoid excess nitrogen.', 'Spot-treat before head closure. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (22, 'African armyworm', 'Spodoptera exempta', 'INSECT', 'Migratory moth whose caterpillars appear in outbreaks and rapidly strip cereals and grasses.', 'Sudden heavy leaf stripping; dense groups of caterpillars; defoliated fields.', 'Outbreaks follow early rains after dry spells; synchronised moth migrations.', 'Monitor early-warning bulletins; scout fields after first rains; notify extension services of outbreaks.', 'Prompt targeted control during outbreaks. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.');


-- ====================================================================
-- DISEASES
-- ====================================================================
INSERT INTO diseases (disease_id, disease_name, causal_organism, pathogen_type, description, symptoms, favourable_conditions, prevention_methods, control_methods) VALUES
  (1, 'Late blight', 'Phytophthora infestans', 'OOMYCETE', 'Destructive foliar and tuber disease of potato and tomato.', 'Water-soaked dark lesions on leaves, stems and fruits; white fluffy growth on leaf undersides in humid conditions; rapid plant collapse; tuber rot with brown firm decay.', 'Cool (about 10-25 C), wet, humid weather; prolonged leaf wetness; fog, drizzle.', 'Certified clean seed; resistant varieties; avoid overhead irrigation late in day; adequate spacing; destroy volunteer plants and cull piles.', 'Preventive protectant programme during favourable weather and rotation of modes of action. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (2, 'Early blight', 'Alternaria solani', 'FUNGUS', 'Common leaf spot disease of tomato and potato, worse on stressed plants.', 'Brown spots with concentric rings (target-like) on older leaves; yellowing and leaf drop; dark sunken lesions on stems or fruit shoulders.', 'Warm weather with alternating wet and dry periods; plant stress, low nutrition; heavy fruit load.', 'Crop rotation; balanced nutrition; mulching; remove infected debris; avoid overhead irrigation.', 'Remove lower infected leaves; fungicide programme when disease pressure is high. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (3, 'Bacterial wilt', 'Ralstonia solanacearum', 'BACTERIUM', 'Soil-borne bacterial disease causing sudden wilt of solanaceous crops; persists in soil for long periods.', 'Sudden wilting of green plants; brown vascular tissue; milky bacterial ooze from cut stems in water; brown ring in tubers with ooze.', 'Warm, wet soils; infested land; contaminated water, tools and seed tubers.', 'Rotate with non-host crops (e.g. cereals) for several seasons; certified seed; clean tools; avoid water from infested fields; resistant rootstocks/varieties where available; uproot and destroy wilted plants.', 'No effective curative treatment; prevention and sanitation are key.'),
  (4, 'Fusarium wilt of tomato', 'Fusarium oxysporum f.sp. lycopersici', 'FUNGUS', 'Soil-borne fungal disease blocking water transport in tomato.', 'Yellowing of lower leaves often on one side; wilting in warm part of day; brown discolouration in vascular tissue.', 'Warm soils; acidic, light soils; infested fields.', 'Resistant varieties/rootstocks; crop rotation; clean seedlings; avoid moving soil between fields; correct soil pH.', 'No curative treatment; remove infected plants and rotate.'),
  (5, 'Tomato yellow leaf curl virus', 'Tomato yellow leaf curl virus (TYLCV, Begomovirus)', 'VIRUS', 'Whitefly-transmitted virus causing severe yield loss in tomato.', 'Upward curling and yellowing of leaf margins; stunting; flower drop and poor fruit set.', 'High whitefly populations; warm dry weather; infected nearby crops and weeds.', 'Tolerant varieties; clean seedlings raised under nets; whitefly control; remove infected plants early; weed control.', 'No cure; manage the vector and remove infected plants.'),
  (6, 'Blossom end rot', 'Calcium disorder (physiological)', 'PHYSIOLOGICAL', 'Non-infectious disorder of tomato fruit linked to poor calcium uptake and irregular water supply.', 'Dark, sunken, leathery patch at blossom end of developing fruit.', 'Irregular irrigation; drought then heavy watering; excess nitrogen; root damage; high salinity.', 'Consistent soil moisture; mulching; balanced nutrition; soil testing and correct pH.', 'Correct water and nutrition management; remove affected fruit.'),
  (7, 'Black rot of brassicas', 'Xanthomonas campestris pv. campestris', 'BACTERIUM', 'Seed- and residue-borne bacterial disease of cabbage and other brassicas.', 'V-shaped yellow lesions from leaf margin with blackened veins; stunted heads; dry rot of head bases.', 'Warm, wet, humid conditions; splashing rain or irrigation; contaminated seed.', 'Use clean or hot-water-treated seed; rotation with non-brassicas; avoid working in wet crop; destroy residues.', 'No curative option; sanitation and prevention. Copper-based products only if registered for the use.'),
  (8, 'Downy mildew of brassicas', 'Hyaloperonospora brassicae', 'OOMYCETE', 'Foliar disease of brassica seedlings and young plants.', 'Yellow patches on upper leaf surface with white-grey downy growth underneath; seedling damping off.', 'Cool, humid, cloudy weather; dense nursery beds; prolonged leaf wetness.', 'Good nursery ventilation and spacing; avoid overhead watering late in day; rotation; clean seed.', 'Protectant fungicide in nursery if pressure is high. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (9, 'Clubroot', 'Plasmodiophora brassicae', 'OTHER', 'Soil-borne disease forming swollen, distorted roots in brassicas.', 'Stunting and wilting in warm part of day; swollen club-shaped roots.', 'Acidic, wet soils; infested land; contaminated transplants and tools.', 'Long rotation; liming acidic soils (guided by soil test); clean transplants; avoid spread of soil on equipment.', 'No curative treatment; prevention only.'),
  (10, 'Maize lethal necrosis (MLN)', 'Maize chlorotic mottle virus with a cereal potyvirus (e.g. Sugarcane mosaic virus)', 'VIRUS', 'Disease caused by co-infection of two viruses, first reported in Kenya in 2011; can cause severe loss.', 'Chlorotic mottling from leaf base; leaf drying from margins; ''dead heart''; poorly filled or barren cobs; premature plant death.', 'Presence of insect vectors (thrips, beetles); continuous maize cropping; infected seed and volunteer maize.', 'Certified clean seed; rotation with non-cereals; avoid overlapping maize crops; control vectors and weeds; uproot and destroy infected plants early; tolerant varieties when available.', 'No cure; prevention, rotation and sanitation. Report outbreaks to extension services.'),
  (11, 'Grey leaf spot', 'Cercospora zeae-maydis / C. zeina', 'FUNGUS', 'Foliar fungal disease of maize favoured by humid highland conditions.', 'Narrow rectangular grey-tan lesions running parallel to veins; severe leaf blighting.', 'Warm humid weather; high rainfall and long dew periods; maize residue and continuous maize.', 'Resistant/tolerant varieties; rotation; residue management; adequate spacing.', 'Fungicide where pressure is high on susceptible varieties. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (12, 'Northern corn leaf blight', 'Exserohilum turcicum', 'FUNGUS', 'Foliar disease of maize common in cooler, humid highland areas.', 'Long cigar-shaped grey-green to tan lesions on leaves.', 'Moderate temperatures with heavy dew and humidity; residue-borne inoculum.', 'Resistant varieties; rotation; residue burial.', 'Fungicide only for high-value crops under pressure. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (13, 'Maize streak virus', 'Maize streak virus (Mastrevirus)', 'VIRUS', 'Leafhopper-transmitted virus common in Africa.', 'Narrow broken yellow streaks along veins; stunting; poor cob development.', 'Leafhopper (Cicadulina) migration; late planting; grassy weeds.', 'Tolerant/resistant varieties; early planting; weed control; destroy volunteer maize.', 'No cure; vector avoidance and variety choice.'),
  (14, 'Common rust of maize', 'Puccinia sorghi', 'FUNGUS', 'Rust disease of maize, worse in cool moist weather.', 'Small brick-red to brown powdery pustules on both leaf surfaces.', 'Cool, humid conditions; susceptible varieties.', 'Resistant varieties; timely planting.', 'Rarely needs spraying; fungicide only under severe early pressure. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (15, 'Angular leaf spot of beans', 'Pseudocercospora griseola', 'FUNGUS', 'Common seed- and residue-borne disease of beans.', 'Angular grey-brown leaf spots limited by veins; premature leaf drop; elongated spots on pods.', 'Warm, humid conditions; splashing rain; infected seed and residue.', 'Clean seed; rotation; resistant varieties; destroy residues.', 'Preventive measures first; fungicide if registered and necessary. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (16, 'Bean anthracnose', 'Colletotrichum lindemuthianum', 'FUNGUS', 'Seed-borne fungal disease of beans.', 'Dark sunken lesions on pods and stems; brick-red to black veins on leaf undersides.', 'Cool, wet weather; infected seed; working in wet crop.', 'Clean certified seed; rotation; avoid handling wet plants; resistant varieties.', 'Prevention and clean seed; fungicide per label only if needed. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (17, 'Bean rust', 'Uromyces appendiculatus', 'FUNGUS', 'Rust disease of beans causing leaf damage.', 'Small reddish-brown powdery pustules on leaves and pods.', 'Moderate temperatures with high humidity and dew.', 'Resistant varieties; rotation; destroy residues.', 'Fungicide if severe on susceptible varieties. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (18, 'Bean common mosaic virus', 'Bean common mosaic virus (BCMV)', 'VIRUS', 'Seed- and aphid-transmitted virus of beans.', 'Mosaic of light and dark green on leaves; leaf curling; stunting; reduced yield.', 'Infected seed; aphid populations.', 'Clean certified seed; resistant varieties; aphid management; rogue infected plants.', 'No cure; use clean seed and resistant varieties.'),
  (19, 'Rice blast', 'Magnaporthe oryzae', 'FUNGUS', 'Major fungal disease of rice affecting leaves, nodes and panicles.', 'Diamond-shaped grey-centred leaf lesions; broken neck (neck blast); empty panicles.', 'High nitrogen; long dew periods; cool nights; upland or water-stressed rice; infected seed.', 'Resistant varieties; balanced (not excessive) nitrogen; clean seed; avoid water stress.', 'Fungicide at susceptible stages where pressure is high. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (20, 'Rice bacterial leaf blight', 'Xanthomonas oryzae pv. oryzae', 'BACTERIUM', 'Bacterial disease causing leaf drying in rice.', 'Water-soaked streaks from leaf tips that turn yellow-white and dry; milky ooze in early morning.', 'Warm humid weather; strong winds and rain; excess nitrogen; infected seed and stubble.', 'Resistant varieties; clean seed; balanced fertilization; field sanitation.', 'No effective curative chemical; cultural control.'),
  (21, 'Rice yellow mottle virus', 'Rice yellow mottle virus (RYMV, Sobemovirus)', 'VIRUS', 'Virus widespread in African irrigated and lowland rice.', 'Yellow-orange mottling; stunting; reduced tillering; poor panicle emergence and sterile grains.', 'Transmitted by beetles and by mechanical contact; infected stubble and wild rice; continuous irrigated rice.', 'Resistant/tolerant varieties; destroy stubble and volunteers; avoid transplant root damage; rotation.', 'No cure; sanitation and varietal resistance.'),
  (22, 'Rice brown spot', 'Bipolaris oryzae', 'FUNGUS', 'Fungal disease common in nutrient-deficient or water-stressed rice.', 'Oval brown spots with grey centres on leaves and glumes; discoloured grains.', 'Poor soil fertility; water stress; infected seed.', 'Balanced nutrition; clean seed; correct water management.', 'Improve nutrition; fungicide if severe. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (23, 'Mango anthracnose', 'Colletotrichum gloeosporioides', 'FUNGUS', 'Most important disease of mango affecting flowers, leaves and fruit.', 'Black spots on leaves and panicles; flower blight and poor fruit set; sunken black lesions on ripening fruit.', 'Warm, wet weather during flowering and fruit development; dense canopy.', 'Prune for open canopy; remove dead twigs; orchard sanitation; careful harvesting and post-harvest handling.', 'Protectant programme during flowering when weather is wet. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (24, 'Mango powdery mildew', 'Oidium mangiferae', 'FUNGUS', 'Fungal disease of mango panicles and young fruit.', 'White powdery growth on panicles and young fruit; flower drop and poor fruit set.', 'Cool nights with warm days and humid conditions at flowering.', 'Pruning for airflow; scouting at panicle emergence.', 'Timely protectant treatment at flowering when disease is present. Use only products registered by PCPB (Kenya) for this crop; follow the label for dose, PPE, re-entry and pre-harvest interval; rotate modes of action to manage resistance.'),
  (25, 'Mango bacterial black spot', 'Xanthomonas citri pv. mangiferaeindicae', 'BACTERIUM', 'Bacterial disease of mango leaves and fruit.', 'Angular black leaf spots with yellow halo; raised black cankers on fruit.', 'Wet, windy weather; infected planting material and tools.', 'Clean grafted plants; pruning and sanitation; windbreaks.', 'Prevention and sanitation; copper-based products only where registered.'),
  (26, 'Blackleg and soft rot', 'Pectobacterium spp., Dickeya spp.', 'BACTERIUM', 'Bacterial rot of potato seed tubers and stems.', 'Black slimy stem base; wilting; foul-smelling soft rot of tubers.', 'Wet, poorly drained soils; cut or damaged seed; warm weather after emergence.', 'Certified seed; avoid cutting seed or disinfect tools; well-drained ridges; avoid wet harvesting.', 'No cure; remove infected plants and improve drainage.'),
  (27, 'Aspergillus ear rot (aflatoxin risk)', 'Aspergillus flavus', 'FUNGUS', 'Fungus that infects maize cobs and produces aflatoxin, a food-safety hazard; also affects stored grain.', 'Olive-green powdery mould on kernels, often with insect or bird damage; kernel discolouration.', 'Drought and heat stress at grain filling; insect damage; delayed harvest; wet or poorly dried grain.', 'Plant on time; reduce stress and insect damage; harvest promptly; dry grain quickly to safe moisture; hygienic storage; discard mouldy grain.', 'Never feed or sell visibly mouldy grain; seek guidance on aflatoxin testing and biocontrol options.'),
  (28, 'Mango malformation', 'Fusarium mangiferae', 'FUNGUS', 'Disease causing distorted shoots and panicles in mango.', 'Bunchy vegetative malformation; thickened, compact and sterile malformed panicles.', 'Infected planting material; mites may be associated; orchard debris.', 'Clean grafted plants; prune and destroy malformed parts well below the symptoms; orchard sanitation.', 'Sanitary pruning; seek agronomist advice.');


-- ====================================================================
-- POTENTIAL RISK LINKS (knowledge base only - NOT evidence that a pest/disease is present). Risk levels are indicative starter ratings.
-- ====================================================================
INSERT INTO crop_pests (crop_id, pest_id, stage_id, risk_level, description) VALUES
  (1, 1, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (1, 1, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (1, 1, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=5), 'HIGH', 'Potential risk - confirm by scouting'),
  (1, 2, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 2, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=5), 'HIGH', 'Potential risk - confirm by scouting'),
  (1, 3, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 3, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (1, 3, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (1, 4, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 4, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 5, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 5, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 5, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=5), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 6, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 20, NULL, 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 10, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (2, 11, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (2, 11, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=5), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (2, 11, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=6), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (2, 10, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=1), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (2, 10, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (2, 4, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (2, 4, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (3, 9, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=3 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (3, 9, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=3 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (3, 21, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=3 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (3, 21, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=3 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (3, 21, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=3 AND stage_order=5), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (3, 10, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=3 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 7, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=1), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 7, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=2), 'HIGH', 'Potential risk - confirm by scouting'),
  (4, 7, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 7, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 8, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=2), 'HIGH', 'Potential risk - confirm by scouting'),
  (4, 8, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 22, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 10, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=1), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 12, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=1), 'HIGH', 'Potential risk - confirm by scouting'),
  (5, 12, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=2), 'HIGH', 'Potential risk - confirm by scouting'),
  (5, 4, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 4, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 13, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (5, 13, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (5, 6, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 3, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 2, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (6, 14, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (6, 14, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (6, 14, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=5), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (6, 15, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (6, 16, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=5), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (6, 16, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=6), 'HIGH', 'Potential risk - confirm by scouting'),
  (7, 17, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=5), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (7, 17, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=6), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (7, 18, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=5), 'HIGH', 'Potential risk - confirm by scouting'),
  (7, 18, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=6), 'HIGH', 'Potential risk - confirm by scouting'),
  (7, 19, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (7, 19, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (7, 6, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (7, 6, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting');

INSERT INTO crop_diseases (crop_id, disease_id, stage_id, risk_level, description) VALUES
  (1, 1, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (1, 1, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (1, 1, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=5), 'HIGH', 'Potential risk - confirm by scouting'),
  (1, 2, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 2, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 2, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=5), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 3, NULL, 'HIGH', 'Potential risk - confirm by scouting'),
  (1, 4, NULL, 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 5, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 5, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (1, 5, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (1, 6, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=5), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (2, 1, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=2), 'HIGH', 'Potential risk - confirm by scouting'),
  (2, 1, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (2, 1, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (2, 2, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (2, 2, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (2, 2, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (2, 3, NULL, 'HIGH', 'Potential risk - confirm by scouting'),
  (2, 26, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=1), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (3, 7, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=3 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (3, 7, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=3 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (3, 8, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=3 AND stage_order=1), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (3, 8, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=3 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (3, 9, NULL, 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 10, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=2), 'HIGH', 'Potential risk - confirm by scouting'),
  (4, 10, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (4, 10, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 11, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 11, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (4, 11, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (4, 12, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 12, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 13, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=1), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 13, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=2), 'HIGH', 'Potential risk - confirm by scouting'),
  (4, 14, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 14, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 27, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 27, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=5), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (4, 27, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=6), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 15, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 15, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (5, 15, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 16, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 16, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 16, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 17, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 17, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 18, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (5, 18, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (6, 19, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (6, 19, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (6, 19, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=5), 'HIGH', 'Potential risk - confirm by scouting'),
  (6, 20, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (6, 20, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (6, 21, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (6, 21, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (6, 21, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=4), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (6, 22, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (6, 22, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=6), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (7, 23, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (7, 23, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (7, 23, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (7, 23, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=5), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (7, 24, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=2), 'HIGH', 'Potential risk - confirm by scouting'),
  (7, 24, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=3), 'HIGH', 'Potential risk - confirm by scouting'),
  (7, 24, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=4), 'HIGH', 'Potential risk - confirm by scouting'),
  (7, 25, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=5), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (7, 28, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=2), 'MEDIUM', 'Potential risk - confirm by scouting'),
  (7, 28, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=3), 'MEDIUM', 'Potential risk - confirm by scouting');


-- ====================================================================
-- AGRONOMIC ADVISORIES (starter content, flagged for review)
-- ====================================================================
INSERT INTO agronomic_advisories (crop_id, stage_id, advisory_category, advisory_title, advisory_description, recommended_action, application_method, recommended_timing, severity, source_reference) VALUES
  (1, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=1 AND stage_order=4), 'SCOUTING', 'Scout flowering tomatoes for pests and blights', 'Flowering is a stage where leafminer, bollworm, whiteflies, thrips and foliar blights can build up. Their presence is NOT assumed - confirm by scouting.', 'Inspect a representative sample of plants across the block; record any findings in a scouting record; use traps for monitoring; remove and destroy heavily infested leaves.', 'Walk a zig-zag or W pattern; inspect upper, middle and lower leaves, flowers and young fruit.', 'At least weekly; more often in warm dry or cool wet spells.', 'ADVISORY', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.'),
  (1, NULL, 'SAFETY', 'Pesticide safety and pre-harvest intervals for tomatoes', 'Tomatoes are harvested repeatedly, so pre-harvest intervals (PHI) strongly affect picking schedules.', 'Read the label before every application; wear required PPE; record the PHI and earliest harvest date; do not harvest before PHI has elapsed; rotate modes of action.', 'Follow label dose and water volume exactly; calibrate sprayers.', 'Before every spray.', 'WARNING', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.'),
  (2, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=3), 'DISEASE_MANAGEMENT', 'Watch for late blight during cool wet weather', 'Late blight spreads very fast in cool, humid, drizzly weather and can destroy a crop within days.', 'Check the weather forecast; inspect plants for water-soaked lesions and white growth under leaves; act early if conditions are favourable and symptoms appear; destroy infected haulms.', 'Scout lower and canopy leaves after rain or fog.', 'Weekly, and after each prolonged wet spell.', 'WARNING', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.'),
  (2, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=2 AND stage_order=4), 'GENERAL', 'Earth up and protect tubers during bulking', 'Exposed tubers are susceptible to greening and tuber moth damage.', 'Maintain well-covered ridges; keep soil moisture even; avoid wounding tubers.', 'Hilling by hand or implement.', 'During tuber bulking.', 'INFO', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.'),
  (3, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=3 AND stage_order=4), 'PEST_MANAGEMENT', 'Scout cabbages for diamondback moth and aphids before head closure', 'Pests are easiest to manage before heads close; resistance to insecticides is common in diamondback moth.', 'Scout weekly; record counts; remove heavily infested outer leaves; avoid repeated use of the same mode of action.', 'Inspect leaf undersides and the heart of the plant.', 'Weekly from transplanting to head closure.', 'ADVISORY', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.'),
  (4, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=2), 'SCOUTING', 'Scout maize weekly for fall armyworm', 'Fall armyworm is established in Kenya and damages whorls from early vegetative stages. Presence must be confirmed by scouting.', 'Inspect plants for ragged leaf damage and frass in the whorl; record percent plants affected; act while larvae are small and thresholds are reached.', 'Check at least 5 plants at each of 10 points across the field.', 'Weekly from emergence.', 'WARNING', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.'),
  (4, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=4 AND stage_order=5), 'POST_HARVEST', 'Dry maize promptly to reduce aflatoxin risk', 'Mouldy or poorly dried grain can carry aflatoxins, a food-safety hazard.', 'Harvest at maturity; dry grain quickly to a safe moisture level; sort out mouldy cobs; store in clean, dry, ventilated conditions.', 'Use tarpaulins or raised drying platforms; check moisture with a meter.', 'At and after harvest.', 'WARNING', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.'),
  (5, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=5 AND stage_order=3), 'SCOUTING', 'Scout beans at flowering for pod borers, thrips and foliar diseases', 'Flowering and early pod set are critical; damage here directly reduces yield.', 'Inspect flowers and pods; check leaves for angular spots, rust or mosaic; remove diseased plants if few.', 'Sample plants across the block and record findings.', 'Twice weekly during flowering if pressure is observed.', 'ADVISORY', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.'),
  (6, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=4), 'DISEASE_MANAGEMENT', 'Monitor rice for blast at panicle initiation', 'Rice blast risk increases with high nitrogen and long dew periods around panicle initiation.', 'Avoid excess nitrogen; scout leaves for diamond-shaped lesions; keep water management consistent.', 'Inspect several hills across the field.', 'Weekly from tillering to flowering.', 'ADVISORY', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.'),
  (6, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=6 AND stage_order=6), 'PEST_MANAGEMENT', 'Plan bird scaring before grain ripening', 'Birds can strip ripening grain very quickly.', 'Organise scaring at dawn and dusk; harvest promptly when mature.', 'Community coordination where possible.', 'From milk stage to harvest.', 'ADVISORY', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.'),
  (7, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=3), 'DISEASE_MANAGEMENT', 'Protect mango flowers from anthracnose and powdery mildew', 'Wet or humid weather at flowering favours anthracnose; cool humid nights favour powdery mildew.', 'Scout panicles; maintain an open canopy; consult an agronomist on registered protectants if disease appears.', 'Check panicles at emergence and full flowering.', 'During flowering.', 'WARNING', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.'),
  (7, (SELECT stage_id FROM crop_growth_stages WHERE crop_id=7 AND stage_order=5), 'PEST_MANAGEMENT', 'Orchard sanitation for fruit flies and seed weevil', 'Fallen fruit multiplies fruit flies and seed weevils.', 'Collect and destroy fallen fruit regularly; use monitoring traps; harvest at the right maturity.', 'Bury deeply or bag and solarise collected fruit.', 'Weekly from fruit development to harvest.', 'ADVISORY', 'Starter content built on general IPM principles - must be reviewed against current KALRO / KEPHIS / PCPB guidance before operational use.');


-- ====================================================================
-- SYSTEM SETTINGS
-- ====================================================================
INSERT INTO system_settings (setting_key, setting_value, value_type, description) VALUES
  ('default_currency', 'KES', 'STRING', 'Default currency'),
  ('default_timezone', 'Africa/Nairobi', 'STRING', 'Default timezone'),
  ('financial_year_start_month', '7', 'INT', 'Kenyan government financial year starts in July'),
  ('low_stock_check_enabled', 'true', 'BOOL', 'Generate low-stock notifications'),
  ('expiry_alert_days', '30', 'INT', 'Days before expiry to alert'),
  ('weather_provider', 'open-meteo', 'STRING', 'Active weather provider'),
  ('weather_refresh_hours', '6', 'INT', 'Scheduled weather refresh interval'),
  ('weather_heavy_rain_mm', '25', 'DECIMAL', 'Forecast rainfall (mm/day) that triggers a heavy rain alert - configurable default'),
  ('weather_high_temp_c', '32', 'DECIMAL', 'Max temperature (C) that triggers a heat alert - configurable default'),
  ('weather_low_temp_c', '5', 'DECIMAL', 'Min temperature (C) that triggers a cold alert (2 C or less = frost risk) - configurable default'),
  ('weather_strong_wind_kmh', '40', 'DECIMAL', 'Wind speed (km/h) that triggers a strong-wind alert (spray drift) - configurable default'),
  ('weather_dry_spell_mm', '5', 'DECIMAL', '7-day forecast rainfall (mm) below which an irrigation advisory is raised - configurable default'),
  ('weather_spray_rain_prob', '60', 'DECIMAL', 'Rain probability (%) that triggers a ''do not spray'' warning for today/tomorrow - configurable default'),
  ('weather_cache_minutes', '60', 'INT', 'How long cached weather is served before a refresh is attempted'),
  ('resistance_warning_after', '3', 'INT', 'Warn when the same active ingredient is used this many times in one cycle'),
  ('upload_max_mb', '5', 'INT', 'Maximum upload size'),
  ('upload_allowed_ext', 'jpg,jpeg,png,webp,pdf', 'STRING', 'Allowed upload extensions'),
  ('schema_version', '1.3.0', 'STRING', 'Database schema version (see database/CHANGELOG.md)'),
  ('default_page_size', '20', 'INT', 'Default API page size'),
  ('max_page_size', '100', 'INT', 'Maximum API page size');
