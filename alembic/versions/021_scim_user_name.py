"""021 – Store the SCIM userName separately from the email address.

Revision ID: 021
Revises: 020
Create Date: 2026-12-25

Identity providers look accounts up by userName, which can differ from the
email address (in Microsoft Entra, the sign-in name and the mail address).
NULL means that the email address is the userName, as before.
"""

from alembic import op

revision = "021"
down_revision = "020"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE users ADD COLUMN IF NOT EXISTS scim_user_name TEXT NULL;

        CREATE UNIQUE INDEX IF NOT EXISTS idx_users_scim_user_name
            ON users (lower(scim_user_name))
            WHERE scim_user_name IS NOT NULL;
    """)


def downgrade():
    op.execute("""
        DROP INDEX IF EXISTS idx_users_scim_user_name;
        ALTER TABLE users DROP COLUMN IF EXISTS scim_user_name;
    """)
