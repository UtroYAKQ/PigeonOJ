"""组织预设题单 + 团队导入来源。

Revision ID: 0060
Revises: 0059

- problem_sets 增加 org_id（组织题单归属）、source_org_id / source_set_id（团队导入溯源）；
- 可见性约束扩为三分支：全站 public/private、团队 team_visible、组织 org_visible；
- 同团队同来源题单部分唯一约束，防止一键导入重复落库。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0060"
down_revision = "0059"
branch_labels = None
depends_on = None

_CHECK = (
    "("
    "(team_id IS NULL     AND org_id IS NULL     AND visibility IN ('public','private')) OR"
    "(team_id IS NOT NULL AND org_id IS NULL     AND visibility = 'team_visible') OR"
    "(team_id IS NULL     AND org_id IS NOT NULL AND visibility = 'org_visible')"
    ")"
)


def upgrade() -> None:
    op.add_column(
        "problem_sets",
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "problem_sets",
        sa.Column("source_org_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "problem_sets",
        sa.Column("source_set_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_problem_sets_org", "problem_sets", "organizations", ["org_id"], ["id"]
    )
    op.create_foreign_key(
        "fk_problem_sets_source_org",
        "problem_sets",
        "organizations",
        ["source_org_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_problem_sets_source_set",
        "problem_sets",
        "problem_sets",
        ["source_set_id"],
        ["id"],
    )

    op.drop_constraint("ck_problem_sets_owner_visibility", "problem_sets", type_="check")
    op.create_check_constraint(
        "ck_problem_sets_owner_visibility", "problem_sets", _CHECK
    )
    op.create_check_constraint(
        "ck_problem_sets_source_scope",
        "problem_sets",
        "source_org_id IS NULL OR team_id IS NOT NULL",
    )

    op.create_index(
        "ix_problem_sets_org_status", "problem_sets", ["org_id", "status"]
    )
    op.create_index(
        "ix_problem_sets_source_org", "problem_sets", ["source_org_id"]
    )
    op.create_index(
        "uq_problem_sets_team_source",
        "problem_sets",
        ["team_id", "source_set_id"],
        unique=True,
        postgresql_where=sa.text("source_set_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_problem_sets_team_source", table_name="problem_sets")
    op.drop_index("ix_problem_sets_source_org", table_name="problem_sets")
    op.drop_index("ix_problem_sets_org_status", table_name="problem_sets")
    op.drop_constraint("ck_problem_sets_source_scope", "problem_sets", type_="check")
    op.drop_constraint("ck_problem_sets_owner_visibility", "problem_sets", type_="check")
    op.create_check_constraint(
        "ck_problem_sets_owner_visibility",
        "problem_sets",
        "("
        "(team_id IS NULL     AND visibility IN ('public','private')) OR"
        "(team_id IS NOT NULL AND visibility IN ('team_visible'))"
        ")",
    )
    op.drop_constraint("fk_problem_sets_source_set", "problem_sets", type_="foreignkey")
    op.drop_constraint("fk_problem_sets_source_org", "problem_sets", type_="foreignkey")
    op.drop_constraint("fk_problem_sets_org", "problem_sets", type_="foreignkey")
    op.drop_column("problem_sets", "source_set_id")
    op.drop_column("problem_sets", "source_org_id")
    op.drop_column("problem_sets", "org_id")