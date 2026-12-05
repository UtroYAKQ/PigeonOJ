"""评论目标约束去 code_share：允许 plaza_post。

Revision ID: 0063
Revises: 0062
"""
from __future__ import annotations

from alembic import op

revision = "0063"
down_revision = "0062"
branch_labels = None
depends_on = None

_NEW = "target_type IN ('solution','plaza_post','problem','post','submission')"
_OLD = "target_type IN ('solution','code_share','problem','post','submission')"


def upgrade() -> None:
    op.drop_constraint("ck_comments_target_type", "comments", type_="check")
    op.create_check_constraint("ck_comments_target_type", "comments", _NEW)


def downgrade() -> None:
    op.drop_constraint("ck_comments_target_type", "comments", type_="check")
    op.create_check_constraint("ck_comments_target_type", "comments", _OLD)