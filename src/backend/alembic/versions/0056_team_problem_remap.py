"""题目二元化：历史团队壳行提交 remap 到源真实题（阶段 B1 数据迁移）。

背景：团队题库退化为 team_problem_refs 引用真实题（全站 / 组织），不再有独立壳行。
本迁移做数据纠正：
1) submissions.problem_id 由"团队壳行 id" remap 为壳行指向的源题 id（source_problem_id）。
2) 无 source_problem_id 的存量"直建"团队题（0041 前历史）并入团队所属组织题库
   （补 org_id / org_visible、清 team_id），保住题目内容，不丢失。
3) team_problem_refs 已于 0055 从壳行回填（problem_id=source_problem_id），此处无需处理。

本阶段**不删除** problems 旧团队列与壳行本身（避免 problem_set_items / contest_problems /
submissions 外键连锁），旧列与孤儿壳行留待后续收口迁移清理。

Revision ID: 0056
Revises: 0055
"""
from __future__ import annotations

from alembic import op

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1) 历史团队壳行提交 → 真实题 id（团队上下文 context_type 已在 0055 回填，保留不变）
    op.execute(
        """
        UPDATE submissions AS s
        SET problem_id = p.source_problem_id
        FROM problems p
        WHERE s.problem_id = p.id
          AND p.team_id IS NOT NULL
          AND p.source_problem_id IS NOT NULL
        """
    )

    # 2) 无源的直建团队题 → 并入团队所属组织题库（保留内容，不再作为团队题）
    op.execute(
        """
        UPDATE problems AS p
        SET org_id = t.org_id,
            visibility = 'org_visible',
            team_id = NULL,
            source_problem_id = NULL,
            referenced_at = NULL
        FROM teams t
        WHERE p.team_id = t.id
          AND p.source_problem_id IS NULL
          AND t.org_id IS NOT NULL
        """
    )


def downgrade() -> None:
    # 数据迁移不可逆（壳行→源题映射信息在迁移后不再保留），不回退。
    pass