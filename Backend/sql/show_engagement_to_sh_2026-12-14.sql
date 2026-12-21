-- Show the Engagement pages (Quests, Wall, Recognition, Points, Best practices) to the SH (role EH):
-- take the "Hide: Engagement" module off that role. Safe to run again.
DELETE rm
FROM role_module rm
JOIN role_master r ON r.id = rm.role_id AND r.code = 'EH'
JOIN module_master m ON m.id = rm.module_id AND m.code = 'hide_engagement';
SELECT @@ROWCOUNT AS removed;
