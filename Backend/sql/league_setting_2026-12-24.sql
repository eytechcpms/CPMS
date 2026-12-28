/* ---------------------------------------------------------------------------------------------------------
   League (Meter Installation) settings an admin can change on the League page.   Safe to run more than once.
   MI Achievement = actual MI / planned MI x 100 (GEN_001)
     Leading  >= leading_min     Steady  steady_min .. leading_min - 0.01     Lagging  < steady_min
   The app creates this table itself on the first save; run this script to have it (and the defaults) ready.
--------------------------------------------------------------------------------------------------------- */
IF OBJECT_ID('dbo.league_setting') IS NULL
    CREATE TABLE dbo.league_setting (
        [key]      VARCHAR(40)  NOT NULL PRIMARY KEY,   -- leading_min, steady_min, top_n, page_size
        value      FLOAT        NOT NULL,
        updated_by VARCHAR(150) NULL,
        updated_at DATETIMEOFFSET NULL
    );

INSERT INTO dbo.league_setting ([key], value, updated_by, updated_at)
SELECT v.k, v.val, 'system', SYSDATETIMEOFFSET()
FROM (VALUES ('leading_min', 105.0), ('steady_min', 95.0), ('top_n', 3.0), ('page_size', 10.0)) AS v(k, val)
WHERE NOT EXISTS (SELECT 1 FROM dbo.league_setting s WHERE s.[key] = v.k);

/* The Setup > League Settings page: module + menu entry for the ADMIN role (other roles via Module Access Master) */
IF NOT EXISTS (SELECT 1 FROM module_master WHERE code = 'league_settings')
    INSERT INTO module_master (id, code, name, category, view_code, anchor, action_type, icon, badge_text, badge_color, sort_order,
                               requires_direct_reports, is_active, created_at, updated_at)
    VALUES (CONVERT(VARCHAR(36), NEWID()), 'league_settings', 'League Settings', 'Setup', 'league_settings', NULL, NULL, 'Medal', 'League',
            'bg-amber-500/20 text-amber-300', -488, 0, 1, SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET());

INSERT INTO role_module (role_id, module_id, can_view)
SELECT r.id, m.id, 1 FROM role_master r CROSS JOIN module_master m
WHERE r.code = 'ADMIN' AND m.code = 'league_settings'
  AND NOT EXISTS (SELECT 1 FROM role_module x WHERE x.role_id = r.id AND x.module_id = m.id);

SELECT [key], value FROM dbo.league_setting ORDER BY [key];
