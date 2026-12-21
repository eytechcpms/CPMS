-- ==============================================================================================================
-- CPMS Genus Installer Pulse - Today and actions: Questions (the Action Tracker / ATR) (12 Dec 2026)
-- Run in the app database (change the USE line if it is not genus_tool). Safe to re-run: creates / inserts only
-- when missing; the retired Job card and Coach modules are only switched off, and dk_question is dropped only when empty.
--   1. dk_question (employee questions, removed) dropped if an earlier run created it and it is empty
--   2. NEW module dk_questions, given to every role that already opens Hindrances (dk_hindrances).
--      Change them per role in Setup > Module Access Master. The Tasks and Action Taken Report tabs of Questions show
--      for roles that have the existing action_tracker module (no SQL needed for that; the sidebar entry is code only).
--   3. dk_jobcard (Job card) and dk_coach (Coach) switched off if they were created earlier.
-- Local development: `python scripts/add_today_modules.py` does the same.
-- ==============================================================================================================
USE genus_tool;
GO
SET XACT_ABORT ON;
GO
-- Employee questions were removed: drop dk_question if an earlier run created it, but only when it is empty
IF OBJECT_ID('dbo.dk_question', 'U') IS NOT NULL
    EXEC('IF NOT EXISTS (SELECT 1 FROM dbo.dk_question) DROP TABLE dbo.dk_question;');
GO

DECLARE @m TABLE (code varchar(80), name varchar(120), sort_order int);
INSERT INTO @m VALUES ('dk_questions', 'Questions', 322);

-- the roles that open Hindrances, before the new modules exist (an existing module keeps its roles)
DECLARE @new TABLE (code varchar(80));
INSERT INTO @new SELECT m.code FROM @m m WHERE NOT EXISTS (SELECT 1 FROM module_master x WHERE x.code = m.code);

INSERT INTO module_master (id, code, name, category, view_code, anchor, action_type, icon, badge_text, badge_color,
                           sort_order, requires_direct_reports, is_active, created_at, updated_at)
SELECT LOWER(CONVERT(varchar(36), NEWID())), m.code, m.name, 'DK ACTIONS', m.code, NULL, NULL, 'LayoutDashboard', 'DK',
       'bg-orange-500/20 text-orange-300', m.sort_order, 0, 1, SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET()
FROM @m m WHERE m.code IN (SELECT code FROM @new);

INSERT INTO role_module (role_id, module_id, can_view)
SELECT rm.role_id, nm.id, 1
FROM role_module rm
JOIN module_master h ON h.id = rm.module_id AND h.code = 'dk_hindrances'
JOIN module_master nm ON nm.code IN (SELECT code FROM @new)
WHERE rm.can_view = 1
  AND NOT EXISTS (SELECT 1 FROM role_module x WHERE x.role_id = rm.role_id AND x.module_id = nm.id);

-- Job card and Coach were removed from the pages: switch their modules off if an earlier run created them
UPDATE module_master SET is_active = 0, updated_at = SYSDATETIMEOFFSET() WHERE code IN ('dk_jobcard', 'dk_coach') AND is_active = 1;
GO

-- Check: roles that open each new page
SELECT m.code, r.code AS role_code FROM role_module rm
JOIN module_master m ON m.id = rm.module_id JOIN role_master r ON r.id = rm.role_id
WHERE m.code = 'dk_questions' AND m.is_active = 1 ORDER BY m.code, r.code;
GO
