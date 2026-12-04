"""性能专项索引：判题巡检、用户提交列表、在线会话与题库标题搜索。

Revision ID: 0059
Revises: 0058

索引依据（docs/architecture.md §4：查询显式列出所需列；表结构唯一来源迁移）：
- submissions(status, updated_at)：判题维护循环按 status + updated_at 过滤排序；
- submissions(user_id, created_at)：个人提交列表按用户 + 时间分页；
- user_sessions(last_active_at) WHERE revoked_at IS NULL：后台在线用户窗口查询；
- problems.title gin_trgm_ops：题库标题 ILIKE '%kw%' 模糊搜索。

pg_trgm 扩展需要数据库用户具备 CREATE EXTENSION 权限；迁移在创建索引前显式安装。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_index(
        "ix_submissions_status_updated",
        "submissions",
        ["status", "updated_at"],
    )
    op.create_index(
        "ix_submissions_user_created",
        "submissions",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_user_sessions_last_active",
        "user_sessions",
        ["last_active_at"],
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_index(
        "ix_problems_title_trgm",
        "problems",
        ["title"],
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_problems_title_trgm", table_name="problems")
    op.drop_index("ix_user_sessions_last_active", table_name="user_sessions")
    op.drop_index("ix_submissions_user_created", table_name="submissions")
    op.drop_index("ix_submissions_status_updated", table_name="submissions")