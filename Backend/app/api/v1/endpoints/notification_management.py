from fastapi import APIRouter,Depends,HTTPException
from app.schemas.master import EmailRequest
from app.services.sendgrid_email import SendGridEmailService
from app.services.access_control import require,Principal
router=APIRouter(prefix='/notifications',tags=['Email Notifications'])
_conn={'at':0.0,'val':None}   # the (slow, external) SendGrid check: its answer is kept for 5 minutes
@router.get('/email/connectivity')
async def connectivity(_:Principal=Depends(require('notification:send','NOTIFICATIONS'))):
 import time
 if _conn['val'] is None or time.monotonic()-_conn['at']>300:
  _conn['val']=await SendGridEmailService().check_connectivity(); _conn['at']=time.monotonic()
 return _conn['val']
@router.post('/email/send')
async def send(body:EmailRequest,_:Principal=Depends(require('notification:send','NOTIFICATIONS'))):
 try: return await SendGridEmailService().send(body.to_email,body.subject,body.html_content)
 except Exception as exc: raise HTTPException(502,'SendGrid could not accept the email') from exc
