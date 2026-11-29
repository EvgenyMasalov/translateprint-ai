"""Add composite index for song listing

Revision ID: 9c1f4b7a2e30
Revises: 3fce2d233542
Create Date: 2026-11-29 21:25:00.000000

Список песен всегда фильтруется по user_id и сортируется по updated_at:
    SELECT * FROM songs WHERE user_id = ? ORDER BY updated_at DESC
Индекс только по user_id заставлял SQLite строить временное B-дерево для
сортировки (USE TEMP B-TREE FOR ORDER BY). Композитный (user_id, updated_at)
закрывает и фильтр, и порядок. Одиночный ix_songs_updated_at больше не нужен:
он не используется ни одним запросом.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9c1f4b7a2e30'
down_revision: Union[str, Sequence[str], None] = '3fce2d233542'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index('ix_songs_user_updated', 'songs', ['user_id', 'updated_at'], unique=False)
    op.drop_index(op.f('ix_songs_updated_at'), table_name='songs')


def downgrade() -> None:
    """Downgrade schema."""
    op.create_index(op.f('ix_songs_updated_at'), 'songs', ['updated_at'], unique=False)
    op.drop_index('ix_songs_user_updated', table_name='songs')
