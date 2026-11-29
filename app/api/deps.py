from typing import Generator
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.core.db_session import get_db
from app.core.rate_limit import check_ai_rate_limit
from app.core.security import decode_access_token
from app.models.database_models import User

reusable_oauth2 = OAuth2PasswordBearer(
    tokenUrl="/login" # Should match auth router
)

def get_current_user(
    db: Session = Depends(get_db), token: str = Depends(reusable_oauth2)
) -> User:
    decoded = decode_access_token(token)
    if not decoded or not decoded.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )
    user = db.query(User).filter(User.email == decoded.get("sub")).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )
    return user

def get_rate_limited_user(current_user: User = Depends(get_current_user)) -> User:
    """Аутентификация + лимит на дорогие AI-вызовы для текущего пользователя."""
    check_ai_rate_limit(current_user.id)
    return current_user
