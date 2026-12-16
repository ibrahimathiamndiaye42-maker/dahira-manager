"""v4.2 inscription automatique des nouveaux membres dans les caisses

Revision ID: c4e8a1d92f60
Revises: 9a41c6e2b5d7
Create Date: 2026-12-15 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4e8a1d92f60'
down_revision = '9a41c6e2b5d7'
branch_labels = None
depends_on = None


def upgrade():
    # Sans danger si le serveur a déjà ajouté la colonne lui-même au démarrage (ensure_schema).
    if 'auto_rule' in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('funds')}:
        return
    with op.batch_alter_table('funds', schema=None) as batch_op:
        batch_op.add_column(sa.Column('auto_rule', sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table('funds', schema=None) as batch_op:
        batch_op.drop_column('auto_rule')
