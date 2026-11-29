
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db_session import get_db
from app.core.logging import log
from app.models.database_models import Song, User
from app.models.schemas import SongCreate, SongResponse

router = APIRouter()

@router.get("/songs", response_model=list[SongResponse])
async def list_songs(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Song).filter(Song.user_id == current_user.id).order_by(Song.updated_at.desc()).all()

@router.post("/songs", response_model=SongResponse)
async def create_or_update_song(req: SongCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        song = None
        if req.id:
            song = db.query(Song).filter(Song.id == req.id, Song.user_id == current_user.id).first()

        if song:
            # Update existing
            log.info("song.update user_id=%s song_id=%s", current_user.id, song.id)
            update_data = req.model_dump(exclude_unset=True, exclude={"id"})
            for key, value in update_data.items():
                setattr(song, key, value)
        else:
            # Create new
            song_data = req.model_dump(exclude={"id"})
            song = Song(
                **song_data,
                user_id=current_user.id
            )
            # If a specific ID was requested and it's not "null"/"undefined"
            if req.id and req.id not in ["null", "undefined"]:
                song.id = req.id
            db.add(song)
            log.info("song.create user_id=%s", current_user.id)

        db.commit()
        db.refresh(song)
        log.debug("song.saved user_id=%s song_id=%s", current_user.id, song.id)
        return song
    except Exception as exc:
        db.rollback()
        # Текст исключения БД остаётся в логе, клиент получает нейтральный ответ:
        # раньше в detail уезжали имена таблиц/ограничений SQLite.
        log.exception("song.save_failed user_id=%s", current_user.id)
        raise HTTPException(status_code=500, detail="Не удалось сохранить песню") from exc

@router.get("/songs/{song_id}", response_model=SongResponse)
async def get_song(song_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    song = db.query(Song).filter(Song.id == song_id, Song.user_id == current_user.id).first()
    if not song:
        raise HTTPException(status_code=404, detail="Song not found")
    return song

@router.delete("/songs/{song_id}")
async def delete_song(song_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    song = db.query(Song).filter(Song.id == song_id, Song.user_id == current_user.id).first()
    if not song:
        raise HTTPException(status_code=404, detail="Song not found")
    
    db.delete(song)
    db.commit()
    return {"status": "deleted"}
