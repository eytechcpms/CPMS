"""The Master Data lists (Setup › Master Data): one entry per tab.

key           the `kind` stored in hr_master ('state' is the existing state_master table)
label         the tab's name
group         the heading the tab sits under
parent        the list this one hangs under (a sub-department is under a department), or None
employee_col  the employee_master column that holds the value, so a list shows how many people use each value,
              a rename is carried to them, and a value in use cannot be deleted
upload        the employee upload column validated against this list
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Kind:
    key: str
    label: str
    group: str
    employee_col: str
    upload: str
    parent: str | None = None
    hint: str = ''


KINDS: list[Kind] = [
    Kind('department', 'Department', 'Organisation', 'department', 'department', hint='Departments of the company'),
    Kind('sub_department', 'Sub-department', 'Organisation', 'sub_department', 'sub_department', 'department',
         'Each sub-department sits under one department'),
    Kind('job_role', 'Job Role', 'Organisation', 'function_name', 'job_role',
         hint='The job a person does. Its system role (CPM, CI, DI ...) decides their dashboards and KPIs'),
    Kind('designation', 'Designation', 'Organisation', 'designation_name', 'designation',
         hint='HR designation: Junior Engineer, Manager, Chief General Manager ...'),
    Kind('grade', 'Grade', 'Organisation', 'grade', 'grade', hint='Pay grade: MS 0 Level 1 ...'),
    Kind('business_unit', 'Business Unit', 'Organisation', 'business_unit', 'business_unit'),
    Kind('company', 'Company', 'Organisation', 'company', 'company'),
    Kind('project', 'Project', 'Location', 'project', 'project', hint='Projects people are deployed on'),
    Kind('state', 'State', 'Location', 'state_id', 'state', hint='States and union territories (shared with the Location Master)'),
    Kind('branch', 'Branch', 'Location', 'branch_name', 'branch_name'),
    Kind('sub_branch', 'Sub Branch', 'Location', 'sub_branch_name', 'sub_branch_name', 'branch', 'Each sub-branch sits under one branch'),
    Kind('region', 'Region', 'Location', 'region', 'region', 'sub_branch', 'Each region sits under one sub-branch'),
    Kind('prefix', 'Prefix', 'Personal', 'title', 'prefix'),
    Kind('gender', 'Gender', 'Personal', 'gender', 'gender'),
    Kind('blood_group', 'Blood Group', 'Personal', 'blood_group', 'blood_group'),
    Kind('nationality', 'Nationality', 'Personal', 'nationality', 'nationality'),
    Kind('country', 'Country', 'Personal', 'country', 'country'),
    Kind('employment_type', 'Employment Type', 'Employment', 'employment_type', 'employment_type'),
    Kind('employment_status', 'Employment Status', 'Employment', 'employment_status', 'employment_status'),
]
KIND_BY_KEY = {k.key: k for k in KINDS}
STORED = [k.key for k in KINDS if k.key != 'state']       # lists kept in hr_master
BY_UPLOAD = {k.upload: k for k in KINDS}                   # upload column -> list
