-- Hide Plan, Check-in and Engagement for the CPMs (Setup > Module Access Master). Safe to run again.
-- A role cannot take a page away (every person keeps the base role USER), so three "hide" modules do: a role given one
-- of them does not see the pages it names (HIDE_MODULES in app/management/auth/service.py). Deploy the backend first.
SET NOCOUNT ON;
IF NOT EXISTS (SELECT 1 FROM role_master WHERE code = 'CPM')
    INSERT INTO role_master (id, code, name, description, is_active, [rank], created_at, updated_at)
    VALUES (LOWER(CONVERT(varchar(36), NEWID())), 'CPM', 'CPM', 'Chief Project Manager: hides the pages given by its "Hide" modules', 1, 70, SYSDATETIME(), SYSDATETIME());
DECLARE @role varchar(36) = (SELECT id FROM role_master WHERE code = 'CPM');
DECLARE @m TABLE (code varchar(50), name varchar(100), ord int);
INSERT INTO @m VALUES ('hide_plan', 'Hide: Plan', 901), ('hide_checkin', 'Hide: Check-in', 902), ('hide_engagement', 'Hide: Engagement', 903),
  ('hide_command', 'Hide: Command centre', 904), ('hide_approvals', 'Hide: Approvals', 905), ('hide_setup', 'Hide: Setup', 906);
INSERT INTO module_master (id, code, name, category, view_code, anchor, action_type, icon, badge_text, badge_color, sort_order, requires_direct_reports, is_active, created_at, updated_at)
SELECT LOWER(CONVERT(varchar(36), NEWID())), m.code, m.name, 'HIDE FOR ROLE', NULL, NULL, NULL, 'EyeOff', 'Hide', 'bg-slate-500/20 text-slate-300', m.ord, 0, 1, SYSDATETIME(), SYSDATETIME()
FROM @m m WHERE NOT EXISTS (SELECT 1 FROM module_master x WHERE x.code = m.code);
INSERT INTO role_module (role_id, module_id, can_view)
SELECT @role, x.id, 1 FROM module_master x JOIN @m m ON m.code = x.code
WHERE NOT EXISTS (SELECT 1 FROM role_module r WHERE r.role_id = @role AND r.module_id = x.id)
  AND NOT EXISTS (SELECT 1 FROM role_module r2 JOIN module_master y ON y.id = r2.module_id WHERE y.code = x.code AND r2.role_id = @role);
INSERT INTO employee_role (employee_id, role_id)
SELECT e.id, @role FROM employee_master e WHERE e.designation_code = 'CPM' AND e.is_active = 1
  AND NOT EXISTS (SELECT 1 FROM employee_role er WHERE er.employee_id = e.id AND er.role_id = @role);


-- The same for the other line roles: CI, DI and SDI (each its own role with the six hide modules, given to everyone of that designation).
DECLARE @lv TABLE (code varchar(50), rnk int);
INSERT INTO @lv VALUES ('CI', 71), ('DI', 72), ('SDI', 73);
INSERT INTO role_master (id, code, name, description, is_active, [rank], created_at, updated_at)
SELECT LOWER(CONVERT(varchar(36), NEWID())), l.code, l.code, l.code + ': hides the pages given by its "Hide" modules', 1, l.rnk, SYSDATETIME(), SYSDATETIME()
FROM @lv l WHERE NOT EXISTS (SELECT 1 FROM role_master r WHERE r.code = l.code);
INSERT INTO role_module (role_id, module_id, can_view)
SELECT r.id, m.id, 1 FROM role_master r JOIN @lv l ON l.code = r.code CROSS JOIN module_master m
WHERE m.category = 'HIDE FOR ROLE' AND NOT EXISTS (SELECT 1 FROM role_module x WHERE x.role_id = r.id AND x.module_id = m.id)
  AND NOT EXISTS (SELECT 1 FROM employee_role er WHERE er.role_id = r.id);   -- only on the first run (before anyone holds the role)
INSERT INTO employee_role (employee_id, role_id)
SELECT e.id, r.id FROM employee_master e JOIN role_master r ON r.code = e.designation_code JOIN @lv l ON l.code = r.code
WHERE e.is_active = 1 AND NOT EXISTS (SELECT 1 FROM employee_role er WHERE er.employee_id = e.id AND er.role_id = r.id);


-- SH (designation EH): the same pages as the CPM. A seventh hide module (Month end: Month close, Figures, Money, Scoring) and a role EH.
IF NOT EXISTS (SELECT 1 FROM module_master WHERE code = 'hide_monthend')
    INSERT INTO module_master (id, code, name, category, view_code, anchor, action_type, icon, badge_text, badge_color, sort_order, requires_direct_reports, is_active, created_at, updated_at)
    VALUES (LOWER(CONVERT(varchar(36), NEWID())), 'hide_monthend', 'Hide: Month end', 'HIDE FOR ROLE', NULL, NULL, NULL, 'EyeOff', 'Hide', 'bg-slate-500/20 text-slate-300', 907, 0, 1, SYSDATETIME(), SYSDATETIME());
IF NOT EXISTS (SELECT 1 FROM role_master WHERE code = 'EH')
    INSERT INTO role_master (id, code, name, description, is_active, [rank], created_at, updated_at)
    VALUES (LOWER(CONVERT(varchar(36), NEWID())), 'EH', 'SH', 'SH: hides the pages given by its "Hide" modules', 1, 69, SYSDATETIME(), SYSDATETIME());
DECLARE @sh varchar(36) = (SELECT id FROM role_master WHERE code = 'EH');
INSERT INTO role_module (role_id, module_id, can_view)
SELECT @sh, x.id, 1 FROM module_master x
WHERE x.category = 'HIDE FOR ROLE' AND NOT EXISTS (SELECT 1 FROM role_module r WHERE r.role_id = @sh AND r.module_id = x.id)
  AND NOT EXISTS (SELECT 1 FROM employee_role e2 WHERE e2.role_id = @sh);   -- only the first time; a later change in Module Access Master is kept
INSERT INTO employee_role (employee_id, role_id)
SELECT e.id, @sh FROM employee_master e WHERE e.designation_code = 'EH' AND e.is_active = 1
  AND NOT EXISTS (SELECT 1 FROM employee_role er WHERE er.employee_id = e.id AND er.role_id = @sh);
