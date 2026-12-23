/* ---------------------------------------------------------------------------------------------------------
   Two new KPIs (Meter Installations Blocked by Hindrances, Open Hindrance Ageing) and the 8-KPI persona list
   for CPM, CI, DI and SDI.   Safe to run more than once.   Database: genus_tool

   1. table hindrance_area            open installation hindrances per month / area / reason (filled by the app)
   2. Data API  'hindrance'           measures the two KPIs read
   3. KPI Library + KPI master        GEN_013, GEN_014 (main) and GEN_014A, GEN_014B (sub-KPIs of GEN_014, never shown to users)
   4. Persona KPIs                    CPM / CI / DI / SDI see only the 8 main KPIs below; the other KPIs stay in the KPI Library
        GEN_001 MI Achievement             GEN_013 Meter Installations Blocked by Hindrances
        GEN_014 Open Hindrance Ageing      GEN_009 Installer Productivity
        GEN_003 Meter Devolution           GEN_004 Never-Communicating Meters
        GEN_010 Non-Communicating Meters   GEN_002 SAT Achievement
   5. Weightage                       equal weights (12.5 % each) over the 8 KPIs for every active CPM / CI / DI / SDI; the old
                                      weights are kept in bk_20261223_kpi_person_weight
   After running it: upload the WC Consumer Exception Form for TN-95 again (this fills hindrance_area month by month,
   basis FILE) and run the meter KPI recalculation.
--------------------------------------------------------------------------------------------------------- */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRAN;

/* 1. snapshot table ------------------------------------------------------------------------------------- */
IF OBJECT_ID('dbo.hindrance_area') IS NULL
BEGIN
    CREATE TABLE dbo.hindrance_area (
        id BIGINT IDENTITY(1,1) PRIMARY KEY,
        month_start DATE NOT NULL, cutoff_date DATE NOT NULL,
        tender_no VARCHAR(20) NOT NULL, discom VARCHAR(30) NULL,
        circle_code VARCHAR(40) NOT NULL DEFAULT '', division_code VARCHAR(40) NOT NULL DEFAULT '', subdivision_code VARCHAR(40) NOT NULL DEFAULT '',
        reason VARCHAR(120) NOT NULL,
        blocked_mi INT NOT NULL DEFAULT 0, age_meter_days BIGINT NOT NULL DEFAULT 0, max_age_days INT NOT NULL DEFAULT 0,
        b0_7 INT NOT NULL DEFAULT 0, b8_15 INT NOT NULL DEFAULT 0, b16_30 INT NOT NULL DEFAULT 0, b31_60 INT NOT NULL DEFAULT 0, b_gt60 INT NOT NULL DEFAULT 0,
        basis VARCHAR(10) NOT NULL DEFAULT 'GROUPS'   -- FILE = month by month from the consumer rows of the form; GROUPS = today's snapshot
    );
    CREATE INDEX ix_hindrance_area_month ON dbo.hindrance_area (month_start, tender_no);
END;
IF COL_LENGTH('dbo.hindrance_area', 'basis') IS NULL
    ALTER TABLE dbo.hindrance_area ADD basis VARCHAR(10) NOT NULL CONSTRAINT df_hindrance_basis DEFAULT 'GROUPS';

/* 2. Data API ------------------------------------------------------------------------------------------- */
DECLARE @measures NVARCHAR(MAX) = N'[
 {"name":"blocked_mi","agg":"SUM","field":"blocked_mi"},
 {"name":"age_sum","agg":"SUM","field":"age_meter_days"},
 {"name":"avg_age","expr":"age_sum / blocked_mi"},
 {"name":"max_age","agg":"MAX","field":"max_age_days"},
 {"name":"age_0_7","agg":"SUM","field":"b0_7"},
 {"name":"age_8_15","agg":"SUM","field":"b8_15"},
 {"name":"age_16_30","agg":"SUM","field":"b16_30"},
 {"name":"age_31_60","agg":"SUM","field":"b31_60"},
 {"name":"age_gt_60","agg":"SUM","field":"b_gt60"}]';
IF NOT EXISTS (SELECT 1 FROM kl_data_api WHERE code = 'hindrance')
    INSERT INTO kl_data_api (id, code, name, description, dataset, group_by, filters, measures, is_active, updated_by, created_at, updated_at)
    VALUES (CONVERT(VARCHAR(36), NEWID()), 'hindrance', 'Open installation hindrances and ageing',
            'Meter installations blocked by open Installation exceptions (WC Consumer Exception Form) and how long they have been open, per project / circle / division / sub-division / reason, at the cutoff.',
            'hindrance_area', 'tender_no', '[]', @measures, 1, 'system', SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET());
ELSE
    UPDATE kl_data_api SET dataset = 'hindrance_area', measures = @measures, is_active = 1, updated_at = SYSDATETIMEOFFSET() WHERE code = 'hindrance';

/* 3. KPI Library versions + KPI master ------------------------------------------------------------------ */
DECLARE @k TABLE (code VARCHAR(50), name VARCHAR(200), unit VARCHAR(30), parent VARCHAR(50), scorecard BIT, formula VARCHAR(400),
                  operands VARCHAR(2000), vagg VARCHAR(30), hagg VARCHAR(30), definition VARCHAR(2000), sort INT);
INSERT INTO @k VALUES
 ('GEN_013', 'Meter Installations Blocked by Hindrances', '#', NULL, 1, 'HB',
  '{"HB": {"api": "hindrance", "measure": "blocked_mi", "rollup": "SUM"}}', 'SUM', 'LAST',
  'Number of meter installations delayed by unresolved blockers. Count of consumers with an open Installation exception (WC Consumer Exception Type = Installation, Is Active = 1, Survey Date <= Cutoff Date), one per consumer, latest response.', 1),
 ('GEN_014', 'Open Hindrance Ageing', 'Days', NULL, 1, 'GEN_014A / GEN_014B',
  '{"GEN_014A": {"api": "hindrance", "measure": "age_sum", "rollup": "SUM"}, "GEN_014B": {"api": "hindrance", "measure": "blocked_mi", "rollup": "SUM"}}', 'RATIO_OF_SUMS', 'LAST',
  'Days installation blockers have remained open at cutoff. Average Ageing = SUM(Ageing Days) / number of open consumers, where Ageing Days = Cutoff Date - earliest Survey Date. Maximum ageing and the buckets 0-7, 8-15, 16-30, 31-60, >60 days are in the hindrance Data API.', 2),
 ('GEN_014A', 'Open Hindrance Ageing Days (Total)', 'Days', 'GEN_014', 0, 'AGE',
  '{"AGE": {"api": "hindrance", "measure": "age_sum", "rollup": "SUM"}}', 'SUM', 'LAST',
  'Sum of Ageing Days of all open hindrances (Cutoff Date - earliest Survey Date per consumer).', 3),
 ('GEN_014B', 'Open Hindrances', '#', 'GEN_014', 0, 'HC',
  '{"HC": {"api": "hindrance", "measure": "blocked_mi", "rollup": "SUM"}}', 'SUM', 'LAST',
  'Number of consumers with an open Installation exception at cutoff.', 4);

INSERT INTO kl_kpi_version (id, kpi_code, version_no, status, name, definition, unit, category, frequency, effective_from, source_mode, operands,
                            plan_mode, actual_formula, precision, rounding, missing_data_rule, zero_denominator_rule, direction, polarity_type,
                            lower_limit, upper_limit, boundary_inclusive, horizontal_aggregation, vertical_aggregation, parent_code, in_scorecard,
                            remarks, published_at, publication_ref, editors, created_at, updated_at)
SELECT CONVERT(VARCHAR(36), NEWID()), k.code, 1, 'PUBLISHED', k.name, k.definition, k.unit, 'Installation', 'MONTHLY', '2026-12-01', 'FORMULA', k.operands,
       'NONE', k.formula, CASE WHEN k.unit = '#' THEN 0 ELSE 1 END, 'HALF_UP', 'NO_RESULT', 'NO_RESULT', 'LOWER', 'Limit Loss-',
       0.9, 1.0, 1, k.hagg, k.vagg, k.parent, k.scorecard,
       'Data source: WC Consumer Exception Form (Installation exceptions). Hindrance Data API.', SYSDATETIMEOFFSET(), 'HIND-' + k.code + '-V1', '[]', SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET()
FROM @k k WHERE NOT EXISTS (SELECT 1 FROM kl_kpi_version v WHERE v.kpi_code = k.code);

INSERT INTO kpi_master (id, code, name, description, unit, frequency, polarity, module_code, is_active, in_scorecard, parent_code,
                        polarity_type, lower_limit, upper_limit, horizontal_aggregation, vertical_aggregation, formula, created_at, updated_at)
SELECT CONVERT(VARCHAR(36), NEWID()), k.code, k.name, k.definition, k.unit, 'MONTHLY', 'NEGATIVE', 'KPI', 1, k.scorecard, k.parent,
       'Limit Loss-', 0.9, 1.0, k.hagg, k.vagg, 'Actual = ' + k.formula, SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET()
FROM @k k WHERE NOT EXISTS (SELECT 1 FROM kpi_master m WHERE m.code = k.code);

/* 4. Persona KPIs: CPM, CI, DI, SDI see only the 8 main KPIs ---------------------------------------------- */
DECLARE @main TABLE (code VARCHAR(50));
INSERT INTO @main VALUES ('GEN_001'), ('GEN_013'), ('GEN_014'), ('GEN_009'), ('GEN_003'), ('GEN_004'), ('GEN_010'), ('GEN_002');
DECLARE @pers TABLE (code VARCHAR(50));
INSERT INTO @pers VALUES ('CPM'), ('CI'), ('DI'), ('SDI');

DELETE kd FROM kpi_designation kd
  JOIN designation_master d ON d.id = kd.designation_id AND d.code IN (SELECT code FROM @pers);
INSERT INTO kpi_designation (kpi_id, designation_id)
SELECT k.id, d.id FROM designation_master d CROSS JOIN kpi_master k
WHERE d.code IN (SELECT code FROM @pers) AND k.code IN (SELECT code FROM @main);

/* personal grants of other KPIs to people with these designations are removed as well */
DELETE u FROM kpi_user_access u
  JOIN employee_master e ON e.id = u.employee_id AND e.designation_code IN (SELECT code FROM @pers)
  JOIN kpi_master k ON k.id = u.kpi_id
WHERE u.mode = 'GRANT' AND k.code NOT IN (SELECT code FROM @main);

/* 5. Weightage: every CPM / CI / DI / SDI gets equal weights over their KPIs (8 KPIs = 12.5 % each, adding up to 100).
      The previous weights are kept in bk_20261223_kpi_person_weight. */
IF OBJECT_ID('dbo.bk_20261223_kpi_person_weight') IS NULL
    SELECT w.* INTO dbo.bk_20261223_kpi_person_weight
    FROM kpi_person_weight w JOIN employee_master e ON e.id = w.employee_id WHERE e.designation_code IN (SELECT code FROM @pers);

DELETE w FROM kpi_person_weight w JOIN employee_master e ON e.id = w.employee_id WHERE e.designation_code IN (SELECT code FROM @pers);

DECLARE @n INT = (SELECT COUNT(*) FROM @main);
DECLARE @admin VARCHAR(36) = (SELECT TOP 1 id FROM employee_master WHERE username = 'admin');
INSERT INTO kpi_person_weight (id, employee_id, kpi_id, weight, set_by_id, created_at, updated_at)
SELECT CONVERT(VARCHAR(36), NEWID()), e.id, k.id, CAST(100.0 / @n AS DECIMAL(6,2)), @admin, SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET()
FROM employee_master e CROSS JOIN kpi_master k
WHERE e.is_active = 1 AND e.designation_code IN (SELECT code FROM @pers) AND k.code IN (SELECT code FROM @main);

COMMIT;
SELECT 'KPIs per persona' AS info, d.code AS designation, COUNT(*) AS kpis
FROM kpi_designation kd JOIN designation_master d ON d.id = kd.designation_id WHERE d.code IN ('CPM','CI','DI','SDI') GROUP BY d.code;
