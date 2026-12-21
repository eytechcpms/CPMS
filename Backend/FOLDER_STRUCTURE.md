# Management-oriented folder structure

- `app/management/kpi`: KPI definitions, day/week/month/quarter/year targets, polarity and achievement.
- `app/management/roles`: role lifecycle, permission mappings and access scopes.
- `app/management/permissions`: module/action permission lifecycle.
- `app/management/auth`: authentication business logic.
- `app/management/users`: user creation and role assignment.
- `app/management/customers`: customer master operations.
- `app/management/employees`: SI, CI, DI and Technician queries.
- `app/management/notifications`: target and achievement notification orchestration.
- `app/middleware`: cross-cutting HTTP middleware.
- `app/models/entities.py`: SQLAlchemy ORM tables for customer, employee, KPI, role, permission, site, state, targets and achievements.
- `app/api/v1/endpoints`: separate REST API adapters for every management module.
- `app/services/key_vault.py`: Azure Key Vault integration.
- `app/services/sendgrid_email.py`: SendGrid connectivity and delivery.
