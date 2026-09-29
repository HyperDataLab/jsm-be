"""Add manuscript evaluation history

Revision ID: f7e5bfe99cea
Revises: 805ed54e77fe
Create Date: 2026-09-27 13:13:02.813062

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'f7e5bfe99cea'
down_revision: Union[str, None] = '805ed54e77fe'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def upgrade() -> None:
    op.create_table(
        'manuscript_evaluations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=True),
        sa.Column('journal_id', sa.String(length=255), nullable=False),
        sa.Column('journal_name', sa.String(length=500), nullable=False),
        sa.Column('file_name', sa.String(length=500), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False, server_default='COMPLETED'),
        sa.Column('overall_score', sa.Float(), nullable=False),
        sa.Column('compatibility_level', sa.String(length=50), nullable=False),
        sa.Column('recommendation', sa.String(length=100), nullable=False),
        sa.Column('critical_mismatch_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('result_snapshot', JSON_TYPE, nullable=False),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_manuscript_evaluations_user_id'), 'manuscript_evaluations', ['user_id'], unique=False)
    op.create_index(op.f('ix_manuscript_evaluations_journal_id'), 'manuscript_evaluations', ['journal_id'], unique=False)
    op.create_index(op.f('ix_manuscript_evaluations_status'), 'manuscript_evaluations', ['status'], unique=False)
    op.create_index(op.f('ix_manuscript_evaluations_created_at'), 'manuscript_evaluations', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_manuscript_evaluations_created_at'), table_name='manuscript_evaluations')
    op.drop_index(op.f('ix_manuscript_evaluations_status'), table_name='manuscript_evaluations')
    op.drop_index(op.f('ix_manuscript_evaluations_journal_id'), table_name='manuscript_evaluations')
    op.drop_index(op.f('ix_manuscript_evaluations_user_id'), table_name='manuscript_evaluations')
    op.drop_table('manuscript_evaluations')

