"""Per-person access exceptions (Setup > Module Access Master > Effective Access by User).

A person's access = what their roles give, plus the capabilities an administrator granted to them personally,
minus the ones denied to them personally. Deny wins. Roles stay the baseline, so a role change still flows through.
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.module_access import UserAccessOverride


async def load_overrides(db: AsyncSession, employee_id: str) -> list[tuple[str, str, str]]:
    """[(module_code, capability, 'grant'|'deny')]; empty if the table does not exist yet."""
    try:
        rows = (await db.execute(select(UserAccessOverride.module_code, UserAccessOverride.capability, UserAccessOverride.effect)
                                 .where(UserAccessOverride.employee_id == employee_id))).all()
    except Exception:  # table not created yet on this database: behave as if nobody has exceptions
        await db.rollback()
        return []
    return [(m, c, e) for m, c, e in rows]


def apply_permissions(perms, overrides) -> set[str]:
    """Roles' permission codes -> this person's permission codes."""
    from app.management.module_access.service import caps_of  # late import: that module imports access_control
    out = set(perms)
    for module, cap, effect in overrides:
        if effect == 'grant':
            out |= set(caps_of(module).get(cap, ([], ''))[0])
    for module, cap, effect in overrides:
        if effect == 'deny':
            out -= set(caps_of(module).get(cap, ([], ''))[0])
    return out


def menu_changes(overrides) -> tuple[set[str], set[str]]:
    """(modules to add to the menu, modules to remove): a granted / denied View."""
    add = {m for m, c, e in overrides if c == 'view' and e == 'grant'}
    drop = {m for m, c, e in overrides if c == 'view' and e == 'deny'}
    return add - drop, drop
