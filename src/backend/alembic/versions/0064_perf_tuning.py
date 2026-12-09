"""性能调优：管理端提交列表索引 + 提高全局判题并发默认值。

Revision ID: 0064
Revises: 0063

- submissions(context_type, created_at)：管理端全站提交按来源过滤后按时间倒序分页；
- submissions(submit_type, created_at)：按提交类型（练习 / 比赛 / 验题）过滤 + 分页；
- sandbox.judge_concurrency 默认 8 → 32：8 往往低于多节点的实际 capacity 之和，
  会让提交无谓地卡在 pending。仅当值仍为旧默认 8 时升级，不覆盖管理员已自定义的值。
"""
from __future__ import annotations

from alembic import op

revision = "0064"
down_revision = "0063"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_submissions_context_created",
        "submissions",
        ["context_type", "created_at"],
    )
    op.create_index(
        "ix_submissions_submit_type_created",
        "submissions",
        ["submit_type", "created_at"],
    )
    op.execute(
        """
        UPDATE system_configs
        SET config_value = '32'::jsonb
        WHERE category = 'sandbox'
          AND config_key = 'sandbox.judge_concurrency'
          AND config_value = '8'::jsonb
        """
    )


def downgrade() -> None:
    op.drop_index("ix_submissions_submit_type_created", table_name="submissions")
    op.drop_index("ix_submissions_context_created", table_name="submissions")
    # 不回落并发配置：升级后管理员可能已按实际节点容量调整，降级不应覆盖。
