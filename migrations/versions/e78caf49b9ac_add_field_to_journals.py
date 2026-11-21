"""add field to journals

Revision ID: e78caf49b9ac
Revises: 805ed54e77fe
Create Date: 2026-09-25 18:13:35.134404

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e78caf49b9ac'
down_revision: Union[str, None] = '805ed54e77fe'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = [c['name'] for c in inspector.get_columns('journals')]
    if 'field' not in columns:
        op.add_column('journals', sa.Column('field', sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column('journals', 'field')
