from datetime import datetime, timedelta, timezone
import hashlib, secrets, jwt
from passlib.context import CryptContext
from app.core.config import settings

pwd_context = CryptContext(schemes=['bcrypt'], deprecated='auto')
def hash_password(password: str) -> str: return pwd_context.hash(password)
def verify_password(plain: str, hashed: str) -> bool: return pwd_context.verify(plain, hashed)
def create_access_token(subject: str, extra: dict | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {'sub': subject, 'iat': now, 'exp': now + timedelta(minutes=settings.access_token_expire_minutes), **(extra or {})}
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
def decode_token(token: str) -> dict: return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
def new_refresh_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(48); return raw, hashlib.sha256(raw.encode()).hexdigest()
