import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db_session import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    first_name: Mapped[str] = mapped_column(String, nullable=False)
    last_name: Mapped[str] = mapped_column(String, nullable=False)
    email: Mapped[str] = mapped_column(String, unique=True, index=True, nullable=False)
    hashed_password: Mapped[str | None] = mapped_column(String, nullable=True)  # Null for OAuth-only users
    google_id: Mapped[str | None] = mapped_column(String, unique=True, index=True, nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String, nullable=True)
    contribution_level: Mapped[str | None] = mapped_column(String, default="Free")  # Supporter, Artist, Label
    is_premium: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # Expiry date if applicable
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=_now)

    # Relationship
    songs: Mapped[list["Song"]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class Song(Base):
    __tablename__ = "songs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    lyrics: Mapped[str] = mapped_column(Text, nullable=False)
    structure: Mapped[str | None] = mapped_column(Text, nullable=True)
    metaphors: Mapped[str | None] = mapped_column(Text, nullable=True)
    mood: Mapped[str | None] = mapped_column(Text, nullable=True)
    translation: Mapped[str | None] = mapped_column(Text, nullable=True)
    refined_lyrics: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_language: Mapped[str | None] = mapped_column(String, nullable=True)

    # Musical Harmony Fields
    musical_key: Mapped[str | None] = mapped_column(String, nullable=True)
    bpm: Mapped[str | None] = mapped_column(String, nullable=True)
    chords_verse: Mapped[str | None] = mapped_column(Text, nullable=True)
    chords_chorus: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, default=_now, onupdate=_now, index=True)

    # Relationship
    owner: Mapped["User"] = relationship(back_populates="songs")
