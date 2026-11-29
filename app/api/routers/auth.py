from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db_session import get_db
from app.core.security import create_access_token, get_password_hash, verify_password
from app.models.database_models import User
from app.models.schemas import Token, UserLogin, UserRegister, UserResponse, UserUpdate

router = APIRouter()


@router.post("/register", response_model=Token, status_code=status.HTTP_201_CREATED)
def register_user(req: UserRegister, db: Session = Depends(get_db)):
    """Регистрация без предварительного SELECT по email.

    Проверка «такой email уже есть» отдельным запросом — классический TOCTOU:
    между SELECT и INSERT параллельный запрос успевает вставить ту же строку.
    Атомарность обеспечивает уникальный индекс users.email: проигравший
    получает IntegrityError и возвращает 409 вместо 500.
    """
    user = User(
        first_name=req.first_name.strip(),
        last_name=req.last_name.strip(),
        email=req.email,
        hashed_password=get_password_hash(req.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        ) from exc
    db.refresh(user)

    access_token = create_access_token(subject=user.email)
    return {"access_token": access_token, "token_type": "bearer"}


@router.post("/login", response_model=Token)
def login_user(req: UserLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email).first()

    # Один и тот же ответ для «нет такого email» и «неверный пароль»:
    # разные сообщения превращают логин в оракул существования аккаунта.
    if not user or not user.hashed_password or not verify_password(req.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(subject=user.email)
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/me", response_model=UserResponse)
async def read_users_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.models.database_models import Song
    song_count = db.query(Song).filter(Song.user_id == current_user.id).count()

    return {
        "id": current_user.id,
        "first_name": current_user.first_name,
        "last_name": current_user.last_name,
        "email": current_user.email,
        "avatar_url": current_user.avatar_url,
        "contribution_level": current_user.contribution_level,
        "stats": {
            "total_songs": song_count
        }
    }

@router.put("/me", response_model=UserResponse)
async def update_user_me(req: UserUpdate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if req.first_name is not None:
        current_user.first_name = req.first_name
    if req.last_name is not None:
        current_user.last_name = req.last_name

    db.commit()
    db.refresh(current_user)

    from app.models.database_models import Song
    song_count = db.query(Song).filter(Song.user_id == current_user.id).count()

    return {
        "id": current_user.id,
        "first_name": current_user.first_name,
        "last_name": current_user.last_name,
        "email": current_user.email,
        "avatar_url": current_user.avatar_url,
        "contribution_level": current_user.contribution_level,
        "stats": {
            "total_songs": song_count
        }
    }
