"""题目二元化 + 提交来源标识（阶段 A / expand：只加不删）。

新建团队引用关系（team_problem_refs）与团队统计（team_user_problem_stats）；
submissions 增加来源上下文列 context_type / context_org_id / context_team_id 并回填。
problems 旧团队列（team_id / source_problem_id / referenced_at）与三态可见性本阶段保留，
待后续 migrate / contract 阶段迁移数据后再删除（docs/contracts.md §6/§7/§10）。

Revision ID: 0055
Revises: 0054
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "team_problem_refs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "team_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "problem_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("problems.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "referenced_by", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"), nullable=False,
        ),
        sa.Column("referenced_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("team_id", "problem_id", name="uq_team_problem_ref"),
    )
    op.create_index("ix_team_problem_ref_team", "team_problem_refs", ["team_id"])
    op.create_index("ix_team_problem_ref_problem", "team_problem_refs", ["problem_id"])

    op.create_table(
        "team_user_problem_stats",
        sa.Column(
            "team_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column(
            "problem_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("problems.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column(
            "user_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column("submission_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("accepted_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("first_accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_submitted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_team_user_problem_stat_team", "team_user_problem_stats", ["team_id"])

    op.add_column(
        "submissions",
        sa.Column("context_type", sa.String(16), server_default="global", nullable=False),
    )
    op.add_column("submissions", sa.Column("context_org_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("submissions", sa.Column("context_team_id", postgresql.UUID(as_uuid=True), nullable=True))

    # 存量团队题壳行 → 团队引用关系（无源题的直建题留待 migrate 阶段处理）
    op.execute(
        """
        INSERT INTO team_problem_refs (id, team_id, problem_id, referenced_by, referenced_at)
        SELECT gen_random_uuid(), p.team_id, p.source_problem_id, p.owner_id,
               COALESCE(p.referenced_at, now())
        FROM problems p
        WHERE p.team_id IS NOT NULL AND p.source_problem_id IS NOT NULL
        ON CONFLICT (team_id, problem_id) DO NOTHING
        """
    )

    # 回填提交来源：先按题目归属，再由比赛归属覆盖（比赛提交以比赛为准）
    op.execute(
        """
        UPDATE submissions AS s
        SET context_type = 'team',
            context_team_id = p.team_id,
            context_org_id = (SELECT t.org_id FROM teams t WHERE t.id = p.team_id)
        FROM problems p
        WHERE s.problem_id = p.id AND p.team_id IS NOT NULL
        """
    )
    op.execute(
        """
        UPDATE submissions AS s
        SET context_type = 'org', context_org_id = p.org_id
        FROM problems p
        WHERE s.problem_id = p.id AND p.org_id IS NOT NULL AND p.team_id IS NULL
        """
    )
    op.execute(
        """
        UPDATE submissions AS s
        SET context_type = CASE WHEN c.team_id IS NOT NULL THEN 'team' ELSE 'global' END,
            context_team_id = c.team_id,
            context_org_id = CASE WHEN c.team_id IS NOT NULL
                                  THEN (SELECT t.org_id FROM teams t WHERE t.id = c.team_id)
                                  ELSE NULL END
        FROM contests c
        WHERE s.contest_id = c.id
        """
    )

    op.create_foreign_key(
        "fk_submissions_context_org", "submissions", "organizations", ["context_org_id"], ["id"]
    )
    op.create_foreign_key(
        "fk_submissions_context_team", "submissions", "teams", ["context_team_id"], ["id"]
    )
    op.create_index("ix_submissions_context_org", "submissions", ["context_type", "context_org_id"])
    op.create_index("ix_submissions_context_team", "submissions", ["context_type", "context_team_id"])
    op.create_check_constraint(
        "ck_submissions_context",
        "submissions",
        "(context_type = 'global' AND context_org_id IS NULL AND context_team_id IS NULL) OR "
        "(context_type = 'org' AND context_org_id IS NOT NULL AND context_team_id IS NULL) OR "
        "(context_type = 'team' AND context_team_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_submissions_context", "submissions", type_="check")
    op.drop_index("ix_submissions_context_team", table_name="submissions")
    op.drop_index("ix_submissions_context_org", table_name="submissions")
    op.drop_constraint("fk_submissions_context_team", "submissions", type_="foreignkey")
    op.drop_constraint("fk_submissions_context_org", "submissions", type_="foreignkey")
    op.drop_column("submissions", "context_team_id")
    op.drop_column("submissions", "context_org_id")
    op.drop_column("submissions", "context_type")
    op.drop_index("ix_team_user_problem_stat_team", table_name="team_user_problem_stats")
    op.drop_table("team_user_problem_stats")
    op.drop_index("ix_team_problem_ref_problem", table_name="team_problem_refs")
    op.drop_index("ix_team_problem_ref_team", table_name="team_problem_refs")
    op.drop_table("team_problem_refs")