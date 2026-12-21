import logging
from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail
from app.core.config import settings
from app.services.key_vault import KeyVaultService
logger=logging.getLogger(__name__)
class SendGridEmailService:
    async def _api_key(self):
        if settings.sendgrid_api_key: return settings.sendgrid_api_key
        async with KeyVaultService() as akv: return await akv.get_secret_value(settings.akv_sendgrid_api_key_secret_name)
    async def check_connectivity(self):
        try:
            client=SendGridAPIClient(await self._api_key()); response=client.client.scopes.get()
            return {'status':'connected','http_status':response.status_code}
        except Exception as exc:
            logger.exception('SendGrid connectivity check failed'); return {'status':'disconnected','message':str(exc)}
    async def send(self,to_email:str,subject:str,html_content:str):
        message=Mail(from_email=settings.sendgrid_from_email,to_emails=to_email,subject=subject,html_content=html_content)
        response=SendGridAPIClient(await self._api_key()).send(message)
        logger.info('SendGrid accepted email to %s with status %s',to_email,response.status_code)
        return {'status':'accepted','status_code':response.status_code,'message_id':response.headers.get('X-Message-Id')}
