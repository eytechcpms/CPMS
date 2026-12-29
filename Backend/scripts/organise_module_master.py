"""Group the Module Access Master by the side-bar places and add the whole-place "Hide" switches.

Each place (Today and Actions, Command Centre, My Performance, My Team Performance, Plan and Target, Setup) becomes
one group; its pages are the sub-modules, and a "Hide: <place>" module (where the place can be hidden) comes first.
Only category / sort order / names of the hide modules change; no role loses or gains access. Safe to run again.

    python scripts/organise_module_master.py
"""
import asyncio
import os
import sys

from sqlalchemy import select

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.db.session import SessionLocal, engine  # noqa: E402
from app.models.entities import ModuleMaster  # noqa: E402

GROUPS = [
    ('Today and Actions', ['dk_hindrances', 'action_tracker']),
    ('Command Centre', ['hide_command', 'dk_centre']),
    ('My Performance', ['hide_performance', 'dk_mine', 'dk_mycard', 'dk_profile', 'dk_kpi_tree', 'dk_scoreboard', 'dk_briefing', 'my_plan']),
    ('My Team Performance', ['hide_team', 'dk_overview', 'dk_scorecards', 'dk_league', 'dk_hierarchy', 'dk_team', 'team_kpi_access', 'team_tree']),
    ('Plan and Target', ['hide_plan', 'dk_plan_setting', 'dk_month_plan', 'dk_next_week', 'dk_year', 'team_targets']),
    ('Setup', ['hide_setup', 'employee_master', 'master_data', 'location_master', 'kpi_library', 'data_apis', 'kpi_access', 'install_data',
               'kpi_call', 'week_calendar', 'month_calendar', 'page_data']),
]
NEW_HIDE = {'hide_performance': 'Hide: My Performance', 'hide_team': 'Hide: My Team Performance'}
RENAME = {'hide_command': 'Hide: Command Centre', 'hide_plan': 'Hide: Plan and Target', 'hide_setup': 'Hide: Setup'}


async def main():
    async with SessionLocal() as db:
        have = {m.code: m for m in (await db.scalars(select(ModuleMaster))).all()}
        for code, name in NEW_HIDE.items():
            if code not in have:
                have[code] = ModuleMaster(code=code, name=name, category='HIDE FOR ROLE', icon='EyeOff', is_active=True)
                db.add(have[code])
        for code, name in RENAME.items():
            if code in have:
                have[code].name = name
        for gi, (cat, codes) in enumerate(GROUPS):
            for i, code in enumerate(codes):
                m = have.get(code)
                if m:
                    m.category, m.sort_order = cat, -1000 + gi * 100 + i
        await db.commit()
        print('done:', ', '.join(f'{c} ({len([x for x in cs if x in have])})' for c, cs in GROUPS))
    await engine.dispose()


asyncio.run(main())
