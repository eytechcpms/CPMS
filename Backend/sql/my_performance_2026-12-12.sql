-- ==============================================================================================================
-- CPMS Genus Installer Pulse - My performance: My performance, My card, My profile (12 Dec 2026)
-- Run in the app database (change the USE line if it is not genus_tool). Safe to re-run: inserts only when missing.
--   NEW modules dk_mine, dk_mycard, dk_profile, given to every role that already opens the Scoreboard (dk_scoreboard).
--   Change them per role in Setup > Module Access Master. The front end shows them only to CPMs (designation CPM),
--   for whom they are the only tabs of My performance; the other Performance pages move to My team performance.
-- Also deploy the backend (scoreboard now sends `days`, the day by day list) and the frontend build.
-- Local development: `python scripts/add_my_performance_modules.py` does the same.
-- ==============================================================================================================
USE genus_tool;
GO
SET XACT_ABORT ON;
GO

DECLARE @m TABLE (code varchar(80), name varchar(120), sort_order int);
INSERT INTO @m VALUES ('dk_mine', 'My performance', 297), ('dk_mycard', 'My card', 298), ('dk_profile', 'My profile', 299);

-- the modules that do not exist yet (an existing module keeps the roles an administrator set)
DECLARE @new TABLE (code varchar(80));
INSERT INTO @new SELECT m.code FROM @m m WHERE NOT EXISTS (SELECT 1 FROM module_master x WHERE x.code = m.code);

INSERT INTO module_master (id, code, name, category, view_code, anchor, action_type, icon, badge_text, badge_color,
                           sort_order, requires_direct_reports, is_active, created_at, updated_at)
SELECT LOWER(CONVERT(varchar(36), NEWID())), m.code, m.name, 'DK PERFORMANCE', m.code, NULL, NULL, 'LayoutDashboard', 'DK',
       'bg-orange-500/20 text-orange-300', m.sort_order, 0, 1, SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET()
FROM @m m WHERE m.code IN (SELECT code FROM @new);

INSERT INTO role_module (role_id, module_id, can_view)
SELECT rm.role_id, nm.id, 1
FROM role_module rm
JOIN module_master s ON s.id = rm.module_id AND s.code = 'dk_scoreboard'
JOIN module_master nm ON nm.code IN (SELECT code FROM @new)
WHERE rm.can_view = 1
  AND NOT EXISTS (SELECT 1 FROM role_module x WHERE x.role_id = rm.role_id AND x.module_id = nm.id);
GO

-- Check: roles that open each new page
SELECT m.code, r.code AS role_code FROM role_module rm
JOIN module_master m ON m.id = rm.module_id JOIN role_master r ON r.id = rm.role_id
WHERE m.code IN ('dk_mine', 'dk_mycard', 'dk_profile') AND m.is_active = 1 ORDER BY m.code, r.code;
GO
