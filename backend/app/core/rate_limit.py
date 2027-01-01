from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request
import jwt
from jwt import PyJWTError
from typing import Callable, Optional
from contextvars import ContextVar
from app.core.config import get_settings
from app.models.user import UserRole

settings = get_settings()

# slowapi passes only the key (never the request) to a dynamic limit provider,
# so the key function stores the request here for get_role_limit to read.
_current_request: ContextVar[Optional[Request]] = ContextVar("rate_limit_request", default=None)

def user_id_key_func(request: Request) -> str:
    """
    Key function for slowapi that uses user ID from JWT if available,
    otherwise falls back to remote address.
    """
    _current_request.set(request)
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.split(" ")[1]
        try:
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
            email: str = payload.get("sub")
            if email:
                return email
        except (PyJWTError, AttributeError):
            pass
    
    return get_remote_address(request)

limiter = Limiter(key_func=user_id_key_func)

def get_role_limit(
    free_limit: str, 
    pro_limit: str, 
    admin_limit: Optional[str] = None
) -> Callable[[str], str]:
    """
    Returns a dynamic limit string based on the user's role.
    """
    def dynamic_limit(key: str) -> str:
        request = _current_request.get()
        auth_header = request.headers.get("Authorization") if request is not None else None
        role = UserRole.FREE
        
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]
            try:
                payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
                role = payload.get("role", UserRole.FREE)
            except (PyJWTError, AttributeError):
                pass

        if role == UserRole.ADMIN:
            return admin_limit or pro_limit
        if role == UserRole.PRO:
            return pro_limit
        return free_limit
        
    return dynamic_limit
