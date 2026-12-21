# High-Level Architecture and Design Decisions

## Logical layers

1. **Presentation/API**: versioned FastAPI routers, Pydantic validation, OpenAPI documentation.
2. **Identity**: local username/password login, bcrypt hashing, signed JWT access token.
3. **Authorization**: permission plus module/state/hierarchy scope evaluation.
4. **Business services**: KPI calculation, target assignment, achievement capture, Blob upload.
5. **Persistence**: repositories and SQLAlchemy 2 async sessions against Microsoft SQL Server.
6. **Infrastructure**: Azure Blob Storage, request correlation middleware, Docker, Alembic.

## Core database relationships

```text
State 1---* Site 1---* Customer
  |          |
  +---* Employee *---* Role *---* Permission
             |          |
             |          +---* RoleScope(module/state/hierarchy)
             |
             +---* KPITarget *---1 KPI *---* Role
                       |
                       +---* KPIAchievement
```

## Access decision

```text
Request -> Validate JWT -> Load active employee -> Load roles and permissions
        -> Check permission code -> Check module scope -> Check state scope
        -> Check hierarchy scope -> Execute endpoint
```

## Recommended next production increments

- Azure Entra ID/OIDC instead of local passwords for workforce identity.
- Azure Key Vault references and workload/managed identity.
- Recursive CTE or closure table for deep employee hierarchy authorization.
- Audit-event table for permission, target, and achievement changes.
- Outbox plus background worker for large imports and Blob event processing.
- Optimistic concurrency/version columns for target updates.
- Idempotency keys for achievement ingestion.
- Row-level tenant/customer scope if this becomes multi-tenant.
