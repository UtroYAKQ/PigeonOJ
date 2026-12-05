"""广场表结构彻底去代码化：code_shares → plaza_posts，清理历史代码字段与目标类型。

Revision ID: 0062
Revises: 0061

- 表 / 索引 / 约束重命名为 plaza_posts 语义；
- 删除历史 language / code 列；
- comments / reports 的历史 target_type='code_share' 迁移为 'plaza_post'；
- 社区功能开关 JSONB 键 codes → plaza。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0062"
down_revision = "0061"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.rename_table("code_shares", "plaza_posts")
    op.drop_index("ix_code_shares_status_created", table_name="plaza_posts")
    op.drop_index("ix_code_shares_user_status", table_name="plaza_posts")
    op.create_index("ix_plaza_posts_status_created", "plaza_posts", ["status", "created_at"])
    op.create_index("ix_plaza_posts_user_status", "plaza_posts", ["user_id", "status"])
    op.drop_constraint("ck_code_shares_status", "plaza_posts", type_="check")
    op.create_check_constraint(
        "ck_plaza_posts_status", "plaza_posts", "status IN ('published','removed')"
    )
    op.drop_column("plaza_posts", "language")
    op.drop_column("plaza_posts", "code")
    # 先放行 plaza_post，再迁移历史评论目标类型（旧约束仅允许 code_share）
    op.drop_constraint("ck_comments_target_type", "comments", type_="check")
    op.create_check_constraint(
        "ck_comments_target_type",
        "comments",
        "target_type IN ('solution','plaza_post','problem','post','submission')",
    )
    op.execute("UPDATE comments SET target_type = 'plaza_post' WHERE target_type = 'code_share'")
    op.execute("UPDATE reports SET target_type = 'plaza_post' WHERE target_type = 'code_share'")
    op.execute(
        "UPDATE system_configs SET config_value = "
        "(config_value - 'codes') || jsonb_build_object('plaza', COALESCE(config_value->'codes', 'true'::jsonb)) "
        "WHERE category = 'community' AND config_key = 'community.feature_switches' "
        "AND config_value ? 'codes'"
    )


def downgrade() -> None:
    op.add_column("plaza_posts", sa.Column("language", sa.String(32), nullable=True))
    op.add_column("plaza_posts", sa.Column("code", sa.Text(), nullable=True))
    op.drop_constraint("ck_plaza_posts_status", "plaza_posts", type_="check")
    op.create_check_constraint(
        "ck_code_shares_status", "plaza_posts", "status IN ('published','removed')"
    )
    op.drop_index("ix_plaza_posts_user_status", table_name="plaza_posts")
    op.drop_index("ix_plaza_posts_status_created", table_name="plaza_posts")
    op.create_index("ix_code_shares_user_status", "plaza_posts", ["user_id", "status"])
    op.create_index("ix_code_shares_status_created", "plaza_posts", ["status", "created_at"])
    op.rename_table("plaza_posts", "code_shares")
    op.execute("UPDATE comments SET target_type = 'code_share' WHERE target_type = 'plaza_post'")
    op.execute("UPDATE reports SET target_type = 'code_share' WHERE target_type = 'plaza_post'")
    op.execute(
        "UPDATE system_configs SET config_value = "
        "(config_value - 'plaza') || jsonb_build_object('codes', COALESCE(config_value->'plaza', 'true'::jsonb)) "
        "WHERE category = 'community' AND config_key = 'community.feature_switches' "
        "AND config_value ? 'plaza'"
    )