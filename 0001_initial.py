"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-06

NOTE: this first revision builds the schema from the model metadata as it exists at v0.1.0.
It was written without a database available, so run `alembic upgrade head` against a
scratch Postgres first. Every later revision must be an explicit, hand-reviewed
op.create_table / op.add_column migration (use `alembic revision --autogenerate`), never
create_all, so history stays reproducible.
"""
from alembic import op

from app.models import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())
