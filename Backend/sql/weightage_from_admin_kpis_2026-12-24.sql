/* ---------------------------------------------------------------------------------------------------------
   2026-12-24  Weightage follows the KPIs chosen in the admin (KPI Library > designation KPIs, KPI Access > person grants)

   Why: kpi_person_weight held 12.5 % on a fixed list of 8 KPIs (incl. GEN_002 and GEN_014) while the KPIs picked in the
   admin for a CPM are GEN_001, 003, 004, 006, 009, 010, 013. A KPI without a weight row (GEN_006 Inventory Days) was hidden
   on My Profile / My Scorecard / Team Scorecard, while My Plan (which reads the admin list) showed it.

   What it does, for every active CPM / CI / DI / SDI:
     - the KPIs of the person = KPIs of the designation (kpi_designation, active) + person GRANTs - person REVOKEs (kpi_user_access)
     - the weights become equal over exactly those KPIs (100 / number of KPIs), so they add up to 100
   Old weights are kept in bk_20261224_kpi_person_weight. Safe to run again (it recomputes from the admin lists).
   Change a KPI in the admin later, run this again (or set weights in KPI Access) - nothing else is hard-coded.
--------------------------------------------------------------------------------------------------------- */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRAN;

IF OBJECT_ID('dbo.bk_20261224_kpi_person_weight') IS NULL
    SELECT w.* INTO dbo.bk_20261224_kpi_person_weight
    FROM kpi_person_weight w JOIN employee_master e ON e.id = w.employee_id WHERE e.designation_code IN ('CPM','CI','DI','SDI');

DECLARE @set TABLE (employee_id VARCHAR(36), kpi_id VARCHAR(36));
INSERT INTO @set (employee_id, kpi_id)
SELECT e.id, kd.kpi_id
FROM employee_master e
JOIN designation_master d ON d.code = e.designation_code
JOIN kpi_designation kd ON kd.designation_id = d.id
JOIN kpi_master k ON k.id = kd.kpi_id AND k.is_active = 1
WHERE e.is_active = 1 AND e.designation_code IN ('CPM','CI','DI','SDI')
UNION
SELECT u.employee_id, u.kpi_id FROM kpi_user_access u
JOIN employee_master e ON e.id = u.employee_id JOIN kpi_master k ON k.id = u.kpi_id AND k.is_active = 1
WHERE u.mode = 'GRANT' AND e.is_active = 1 AND e.designation_code IN ('CPM','CI','DI','SDI');

DELETE s FROM @set s JOIN kpi_user_access u ON u.employee_id = s.employee_id AND u.kpi_id = s.kpi_id AND u.mode = 'REVOKE';

DELETE w FROM kpi_person_weight w JOIN employee_master e ON e.id = w.employee_id WHERE e.is_active = 1 AND e.designation_code IN ('CPM','CI','DI','SDI');

DECLARE @admin VARCHAR(36) = (SELECT TOP 1 id FROM employee_master WHERE username = 'admin');
INSERT INTO kpi_person_weight (id, employee_id, kpi_id, weight, set_by_id, created_at, updated_at)
SELECT CONVERT(VARCHAR(36), NEWID()), s.employee_id, s.kpi_id,
       CAST(100.0 / COUNT(*) OVER (PARTITION BY s.employee_id) AS DECIMAL(6,2)), @admin, SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET()
FROM @set s;

COMMIT;
SELECT e.designation_code, COUNT(DISTINCT e.id) AS people, COUNT(*) / COUNT(DISTINCT e.id) AS kpis_each, MIN(w.weight) AS weight_each
FROM kpi_person_weight w JOIN employee_master e ON e.id = w.employee_id
WHERE e.is_active = 1 AND e.designation_code IN ('CPM','CI','DI','SDI') GROUP BY e.designation_code;
