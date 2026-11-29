"""Initial schema: users and songs

Revision ID: ceb1eed75d4d
Revises:
Create Date: 2026-05-10 02:03:22.876686

Исходная ревизия создавала только ALTER для contribution_level: схему на самом
деле делал Base.metadata.create_all, поэтому на пустой БД `alembic upgrade head`
падал на отсутствующей таблице users. Здесь схема создаётся целиком и совпадает
с app/models/database_models.py.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ceb1eed75d4d'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'users',
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('first_name', sa.String(), nullable=False),
        sa.Column('last_name', sa.String(), nullable=False),
        sa.Column('email', sa.String(), nullable=False),
        sa.Column('hashed_password', sa.String(), nullable=True),
        sa.Column('google_id', sa.String(), nullable=True),
        sa.Column('avatar_url', sa.String(), nullable=True),
        sa.Column('contribution_level', sa.String(), nullable=True),
        sa.Column('is_premium', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_users_email', 'users', ['email'], unique=True)
    op.create_index('ix_users_google_id', 'users', ['google_id'], unique=True)

    op.create_table(
        'songs',
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('user_id', sa.String(), nullable=False),
        sa.Column('title', sa.String(), nullable=False),
        sa.Column('lyrics', sa.Text(), nullable=False),
        sa.Column('structure', sa.Text(), nullable=True),
        sa.Column('metaphors', sa.Text(), nullable=True),
        sa.Column('mood', sa.Text(), nullable=True),
        sa.Column('translation', sa.Text(), nullable=True),
        sa.Column('refined_lyrics', sa.Text(), nullable=True),
        sa.Column('target_language', sa.String(), nullable=True),
        sa.Column('musical_key', sa.String(), nullable=True),
        sa.Column('bpm', sa.String(), nullable=True),
        sa.Column('chords_verse', sa.Text(), nullable=True),
        sa.Column('chords_chorus', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_songs_user_id', 'songs', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_songs_user_id', table_name='songs')
    op.drop_table('songs')
    op.drop_index('ix_users_google_id', table_name='users')
    op.drop_index('ix_users_email', table_name='users')
    op.drop_table('users')
