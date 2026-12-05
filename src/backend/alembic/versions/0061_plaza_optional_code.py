"""广场泛化：code_shares 的历史代码 / 语言字段改为可空并移除语言白名单约束。

Revision ID: 0061
Revises: 0060

广场不再承载“代码分享”输入：新内容只有标题 + Markdown 说明。
历史行的 language / code 保留但不对外暴露，迁移只放宽约束，不删除数据。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0061"
down_revision = "0060"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("code_shares", "language", existing_type=sa.String(32), nullable=True)
    op.alter_column("code_shares", "code", existing_type=sa.Text(), nullable=True)
    op.drop_constraint("ck_code_shares_language", "code_shares", type_="check")


def downgrade() -> None:
    op.create_check_constraint(
        "ck_code_shares_language",
        "code_shares",
        "language IN ('cpp17','python3.12','java21')",
    )
    op.alter_column("code_shares", "code", existing_type=sa.Text(), nullable=False)
    op.alter_column("code_shares", "language", existing_type=sa.String(32), nullable=False)