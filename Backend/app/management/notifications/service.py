from app.services.sendgrid_email import SendGridEmailService
class NotificationManagementService:
    def __init__(self): self.email=SendGridEmailService()
    async def send_target_assigned(self,to_email,kpi_name,target,period):
        return await self.email.send(to_email,f'KPI target assigned: {kpi_name}',f'<p>Your target is <b>{target}</b> for {period}.</p>')
    async def send_achievement_update(self,to_email,kpi_name,achievement):
        return await self.email.send(to_email,f'KPI achievement updated: {kpi_name}',f'<p>Your recorded achievement is <b>{achievement}</b>.</p>')
