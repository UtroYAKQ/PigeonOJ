"""题目二元化收口：清理团队壳行并删除 problems 旧团队列，可见性 CHECK 收为两态。

依赖 0056 已把历史壳行提交 remap 到源题。本迁移：
1) 题单条目 / 比赛题目中引用"团队壳行"的，改指其源题（同名题单/比赛内先去重）；
2) 删除残留团队壳行（problems.team_id 非空且 source_problem_id 非空）；
3) 删除 problems.team_id / source_problem_id / referenced_at 列与团队相关索引；
4) ck_problems_owner_visibility 收为两分支（全站 / 组织）。

⚠️ 破坏性迁移：须在真实库先做一次演练（含题单/比赛引用的壳行数据）再上生产。

Revision ID: 0057
Revises: 0056
"""
from __future__ import annotations

from alembic import op

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1) 题单条目：引用壳行 → 源题（先删去重项，避免唯一约束冲突）
    op.execute(
        """
        DELETE FROM problem_set_items i
        USING problems p
        WHERE i.problem_id = p.id
          AND p.team_id IS NOT NULL AND p.source_problem_id IS NOT NULL
          AND EXISTS (
              SELECT 1 FROM problem_set_items j
              WHERE j.problem_set_id = i.problem_set_id AND j.problem_id = p.source_problem_id
          )
        """
    )
    op.execute(
        """
        UPDATE problem_set_items i
        SET problem_id = p.source_problem_id
        FROM problems p
        WHERE i.problem_id = p.id
          AND p.team_id IS NOT NULL AND p.source_problem_id IS NOT NULL
        """
    )
    # 2) 比赛题目：引用壳行 → 源题（同上）
    op.execute(
        """
        DELETE FROM contest_problems c
        USING problems p
        WHERE c.problem_id = p.id
          AND p.team_id IS NOT NULL AND p.source_problem_id IS NOT NULL
          AND EXISTS (
              SELECT 1 FROM contest_problems d
              WHERE d.contest_id = c.contest_id AND d.problem_id = p.source_problem_id
          )
        """
    )
    op.execute(
        """
        UPDATE contest_problems c
        SET problem_id = p.source_problem_id
        FROM problems p
        WHERE c.problem_id = p.id
          AND p.team_id IS NOT NULL AND p.source_problem_id IS NOT NULL
        """
    )
    # 3) 删除残留团队壳行（problem_counters 等 CASCADE 子表随之清理）
    op.execute(
        "DELETE FROM problems WHERE team_id IS NOT NULL AND source_problem_id IS NOT NULL"
    )

    # 4) CHECK 收两态（先替换再删列）
    op.drop_constraint("ck_problems_owner_visibility", "problems", type_="check")
    op.create_check_constraint(
        "ck_problems_owner_visibility",
        "problems",
        "(org_id IS NULL AND visibility IN ('private','public')) OR "
        "(org_id IS NOT NULL AND visibility = 'org_visible')",
    )
    op.drop_index("uq_problems_team_source", table_name="problems")
    op.drop_index("ix_problems_team_visibility_status", table_name="problems")
    op.drop_column("problems", "source_problem_id")
    op.drop_column("problems", "referenced_at")
    op.drop_column("problems", "team_id")


def downgrade() -> None:
    # 不可逆：团队列与壳行数据已按二元化收敛，不回退。
    pass