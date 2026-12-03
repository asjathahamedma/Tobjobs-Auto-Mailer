import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from .config import get_settings

security = HTTPBearer(auto_error=False)

def verify_token(credentials: HTTPAuthorizationCredentials | None = Depends(security)) -> dict:
    if credentials is None:
        raise HTTPException(401,'Missing bearer token')
    settings = get_settings()
    try:
        payload = jwt.decode(credentials.credentials, settings.supabase_jwt_secret,
                             algorithms=['HS256','RS256'], audience='authenticated', options={'verify_aud': True})
    except jwt.PyJWTError as exc:
        raise HTTPException(401,'Invalid or expired token') from exc
    if not payload.get('sub'):
        raise HTTPException(401,'Token has no subject')
    return payload

def current_user(token: dict = Depends(verify_token)) -> str:
    return token['sub']
