-- Plan and target setting (DK place of the same name), given to the role CPM. Safe to run again.
-- Run sql/hide_for_cpm_2026-12-12.sql first (it creates the role CPM). Deploy the backend and front end with it, then run
-- scripts/push_ci_targets.py on the server to share each CPM's meter-installation target among their CIs (for now).
SET NOCOUNT ON;
IF NOT EXISTS (SELECT 1 FROM module_master WHERE code = 'dk_plan_setting')
    INSERT INTO module_master (id, code, name, category, view_code, anchor, action_type, icon, badge_text, badge_color, sort_order, requires_direct_reports, is_active, created_at, updated_at)
    VALUES (LOWER(CONVERT(varchar(36), NEWID())), 'dk_plan_setting', 'Plan and target setting', 'DK PLAN', 'dk_plan_setting', NULL, NULL, 'Crosshair', 'DK', 'bg-orange-500/20 text-orange-300', 320, 0, 1, SYSDATETIME(), SYSDATETIME());
INSERT INTO role_module (role_id, module_id, can_view)
SELECT r.id, m.id, 1 FROM role_master r CROSS JOIN module_master m
WHERE r.code = 'CPM' AND m.code = 'dk_plan_setting'
  AND NOT EXISTS (SELECT 1 FROM role_module x WHERE x.role_id = r.id AND x.module_id = m.id)
  AND NOT EXISTS (SELECT 1 FROM role_module y WHERE y.module_id = m.id);

-- Plan and target setting also for CI and DI (they give a target to the DIs / SDIs under them).
INSERT INTO role_module (role_id, module_id, can_view)
SELECT r.id, m.id, 1 FROM role_master r CROSS JOIN module_master m
WHERE r.code IN ('CI', 'DI') AND m.code = 'dk_plan_setting'
  AND NOT EXISTS (SELECT 1 FROM role_module x WHERE x.role_id = r.id AND x.module_id = m.id);

-- Plan and target setting for the SH (role EH): the SH shares the target among the CPMs.
INSERT INTO role_module (role_id, module_id, can_view)
SELECT r.id, m.id, 1 FROM role_master r CROSS JOIN module_master m
WHERE r.code = 'EH' AND m.code = 'dk_plan_setting'
  AND NOT EXISTS (SELECT 1 FROM role_module x WHERE x.role_id = r.id AND x.module_id = m.id);
