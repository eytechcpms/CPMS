from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.entities import KPI, KPITarget, KPIAchievement, Polarity
async def dashboard(db:AsyncSession,employee_id:str):
    ach_sub = (
        select(
            KPIAchievement.target_id,
            func.coalesce(func.sum(KPIAchievement.actual_value), 0).label('actual_total'),
        )
        .group_by(KPIAchievement.target_id)
        .subquery()
    )
    q=(select(KPITarget,KPI,func.coalesce(ach_sub.c.actual_total,0))
       .join(KPI,KPI.id==KPITarget.kpi_id).outerjoin(ach_sub,ach_sub.c.target_id==KPITarget.id)
       .where(KPITarget.employee_id==employee_id).order_by(KPI.code.asc()))
    rows=(await db.execute(q)).all(); out=[]
    for target,kpi,actual in rows:
        actual=Decimal(actual); target_value=Decimal(target.target_value)
        if kpi.polarity==Polarity.POSITIVE: pct=(actual/target_value*100) if target_value else Decimal(0)
        else: pct=(target_value/actual*100) if actual else Decimal(100)
        out.append({'kpi_code':kpi.code,'kpi_name':kpi.name,'target':target_value,'actual':actual,'achievement_percent':pct.quantize(Decimal('.01'),rounding=ROUND_HALF_UP),'polarity':kpi.polarity,'period_start':target.period_start,'period_end':target.period_end})
    return out
