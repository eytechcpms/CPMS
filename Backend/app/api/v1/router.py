from fastapi import APIRouter
from app.api.v1.endpoints import (
    auth_management, user_management, role_management, permission_management, kpi_management,
    customer_management, employee_management, notification_management, health, blobs, key_vault, operations, analytics,
    action_tracker, checkins, kpi_library, kpi_access, module_access, week_calendar, installations, targets,
    locations, dk, kpi_call, roles, approvals, team_tree, periods, month_calendar, master_data
)

api_router = APIRouter()
for router in (
    auth_management.router, user_management.router, role_management.router, permission_management.router,
    kpi_management.router, customer_management.router, employee_management.router,
    notification_management.router, blobs.router, key_vault.router, operations.router, analytics.router,
    action_tracker.router, checkins.router, checkins.inbox_router, kpi_library.router, kpi_library.api_router,
    kpi_access.router, module_access.router, week_calendar.router, installations.router, targets.router,
    locations.router, dk.data_router, dk.router, kpi_call.router, roles.router, approvals.router, team_tree.router,
    periods.router, month_calendar.router, master_data.router
):
    api_router.include_router(router)
health_router = health.router
