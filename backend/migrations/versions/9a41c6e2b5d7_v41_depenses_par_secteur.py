"""v4.1 dépenses rattachées à un secteur (caisses par secteur)

Revision ID: 9a41c6e2b5d7
Revises: 7d2f9c41a8b3
Create Date: 2026-11-28 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '9a41c6e2b5d7'
down_revision = '7d2f9c41a8b3'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('expenses', schema=None) as batch_op:
        batch_op.add_column(sa.Column('sector_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_expenses_sector', 'sectors', ['sector_id'], ['id'])


def downgrade():
    with op.batch_alter_table('expenses', schema=None) as batch_op:
        batch_op.drop_constraint('fk_expenses_sector', type_='foreignkey')
        batch_op.drop_column('sector_id')
