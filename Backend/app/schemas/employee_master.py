from pydantic import BaseModel, Field


class EmployeeMasterIn(BaseModel):
    """Payload for create/update. Values are validated and normalised by EmployeeMasterService."""
    employee_code: str | None = None
    prefix: str | None = None
    full_name: str | None = None
    state: str | None = None
    work_email: str | None = None
    mobile_number: str | None = None
    company: str | None = None
    business_unit: str | None = None
    department: str | None = None
    sub_department: str | None = None
    designation: str | None = None
    branch_name: str | None = None
    sub_branch_name: str | None = None
    region: str | None = None
    grade: str | None = None
    project: str | None = None
    reporting_manager_code: str | None = None
    reporting_manager: str | None = None
    functional_manager_code: str | None = None
    functional_manager: str | None = None
    location: str | None = None
    date_of_joining: str | None = None
    # HR details (Setup › Master Data lists). `designation` above is the system role (CPM, CI ...);
    # hr_designation is the HR designation (Junior Engineer, Manager ...).
    job_role: str | None = None
    hr_designation: str | None = None
    job_description: str | None = None
    country: str | None = None
    date_of_birth: str | None = None
    gender: str | None = None
    blood_group: str | None = None
    nationality: str | None = None
    employment_type: str | None = None
    employment_status: str | None = None
    roles: list[str] = Field(default_factory=list)
    status: str | None = 'Active'
    password: str | None = Field(default=None, description='Optional initial/reset password (min 8 chars)')


class StatusChange(BaseModel):
    is_active: bool
