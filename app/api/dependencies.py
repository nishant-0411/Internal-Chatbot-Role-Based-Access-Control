from fastapi import Request, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from app.core.audit import actor_id
from app.core.access import ALLOWED, normalize_role
from app.core.security import decode_token
from app.core.logger import logger

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

def get_current_user(request: Request, token: str = Depends(oauth2_scheme)):
    data = decode_token(token)
    if data is None:
        logger.warning("Invalid or expired token attempt detected.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token"
        )
    
    username = data.get("sub")
    role = normalize_role(data.get("role"))
    if not isinstance(username, str) or not username.strip():
        raise HTTPException(status_code=401, detail="Invalid subject")
    request.state.actor = actor_id(username)
    if role not in ALLOWED:
        raise HTTPException(status_code=403, detail="Unknown role")
    data["role"] = role
    request.state.role = role
    return data
