-- Speeds up the installer dashboard (one installer's rows). Safe to run again.
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_wfm_iid_installer_date' AND object_id = OBJECT_ID('wfm_install_installer_day'))
    CREATE INDEX ix_wfm_iid_installer_date ON wfm_install_installer_day (installer_id, work_date) INCLUDE (valid_mi, check_mi, dt_mi, htct_mi, ltct_mi, wc_mi, tender_no, subdivision_code);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_wfm_iid_tender_sub_date' AND object_id = OBJECT_ID('wfm_install_installer_day'))
    CREATE INDEX ix_wfm_iid_tender_sub_date ON wfm_install_installer_day (tender_no, subdivision_code, work_date) INCLUDE (installer_id, valid_mi);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_wfm_mi_installer_installed' AND object_id = OBJECT_ID('wfm_meter_installation'))
    CREATE INDEX ix_wfm_mi_installer_installed ON wfm_meter_installation (installer_id, installed_at DESC);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_wfm_iid_cover_area_date' AND object_id = OBJECT_ID('wfm_install_installer_day'))
    CREATE INDEX ix_wfm_iid_cover_area_date ON wfm_install_installer_day (tender_no, circle_code, division_code, subdivision_code, work_date) INCLUDE (installer_id, valid_mi, check_mi, dt_mi, htct_mi, ltct_mi, wc_mi);
