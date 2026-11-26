"""v4 signature du membre (image importée, affichée sur la carte)

Revision ID: 7d2f9c41a8b3
Revises: 0c57b417a0ab
Create Date: 2026-11-26 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '7d2f9c41a8b3'
down_revision = '0c57b417a0ab'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('members', schema=None) as batch_op:
        batch_op.add_column(sa.Column('signature_file_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_members_signature_file', 'stored_files', ['signature_file_id'], ['id'])


def downgrade():
    with op.batch_alter_table('members', schema=None) as batch_op:
        batch_op.drop_constraint('fk_members_signature_file', type_='foreignkey')
        batch_op.drop_column('signature_file_id')
