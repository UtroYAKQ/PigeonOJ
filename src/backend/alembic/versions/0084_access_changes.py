"""Constrain scoped grants and preserve permission changes in the writing transaction."""
import sqlalchemy as sa
from alembic import op

revision = "0084_access_changes"
down_revision = "0083_problem_title_snapshots"

# Static role ids seeded by 0001 / 0039.
ROLE_SCOPE = """(scope = 'global' AND object_id IS NULL AND role_id IN ('11111111-1111-1111-1111-111111111111', '33333333-3333-3333-3333-333333333333'))
 OR (scope = 'org' AND object_id IS NOT NULL AND role_id IN ('77777777-7777-7777-7777-777777777777', '88888888-8888-8888-8888-888888888888'))
 OR (scope = 'team' AND object_id IS NOT NULL AND role_id IN ('44444444-4444-4444-4444-444444444444', '55555555-5555-5555-5555-555555555555', '66666666-6666-6666-6666-666666666666'))"""

FIELDS = {
    "user_roles": "user_id role_id scope object_id",
    "team_problem_refs": "team_id problem_id",
    "org_members": "org_id user_id status",
    "team_members": "team_id user_id status",
    "problems": "org_id status visibility",
}


def upgrade():
    op.create_check_constraint("ck_user_roles_scope", "user_roles", ROLE_SCOPE)
    op.create_index("uq_user_roles_global", "user_roles", ["user_id"], unique=True,
                    postgresql_where=sa.text("scope = 'global'"))
    for scope, table in (("team", "teams"), ("org", "organizations")):
        column = scope + "_target"
        op.add_column("user_roles", sa.Column(column, sa.Uuid(),
                      sa.Computed(f"CASE WHEN scope = '{scope}' THEN object_id END")))
        op.create_foreign_key("fk_user_roles_" + scope, "user_roles", table, [column], ["id"])

    op.execute("""
        CREATE TABLE access_changes (
            id serial PRIMARY KEY, actor_id uuid, request_id text,
            resource text NOT NULL, resource_id uuid NOT NULL, operation text NOT NULL,
            before_state jsonb, after_state jsonb, created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.create_index("ix_access_changes_actor_time", "access_changes", ["actor_id", "created_at"])
    op.execute("""
        CREATE FUNCTION record_access_change() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            prior jsonb;
            following jsonb;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                SELECT jsonb_object_agg(k, to_jsonb(OLD) -> k) INTO prior FROM unnest(TG_ARGV) AS k;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                SELECT jsonb_object_agg(k, to_jsonb(NEW) -> k) INTO following FROM unnest(TG_ARGV) AS k;
            END IF;
            IF prior IS DISTINCT FROM following THEN
                INSERT INTO access_changes(actor_id, request_id, resource, resource_id,
                                           operation, before_state, after_state)
                VALUES (nullif(current_setting('pigeon.actor', true), '')::uuid,
                        nullif(current_setting('pigeon.request', true), ''),
                        TG_TABLE_NAME, coalesce(NEW.id, OLD.id), TG_OP, prior, following);
            END IF;
            RETURN NULL;
        END $$;
    """)
    for table, fields in FIELDS.items():
        args = ", ".join(f"'{key}'" for key in fields.split())
        op.execute(f"CREATE TRIGGER audit_access AFTER INSERT OR UPDATE OF {', '.join(fields.split())} "
                   f"OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION record_access_change({args})")


def downgrade():
    for table in FIELDS:
        op.execute(f"DROP TRIGGER audit_access ON {table}")
    op.execute("DROP FUNCTION record_access_change()")
    op.drop_table("access_changes")
    for scope in ("team", "org"):
        op.drop_column("user_roles", scope + "_target")
    op.drop_index("uq_user_roles_global", table_name="user_roles")
    op.drop_constraint("ck_user_roles_scope", "user_roles", type_="check")
