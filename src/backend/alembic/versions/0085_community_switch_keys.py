"""Normalize the community feature switches seeded before plural keys and plaza."""

from alembic import op

revision = "0085_community_switch_keys"
down_revision = "0084_access_changes"
branch_labels = None
depends_on = None

# Canonical values already control the service (including explicit false).
# codes was the pre-0062 name of plaza, and post was the original seed.
# Preserve other keys, row identity, and the previous admin/update metadata.
NORMALIZE_SWITCHES = """
UPDATE system_configs
SET config_value = CASE
    WHEN jsonb_typeof(config_value) = 'object' THEN
        (config_value - ARRAY['post', 'codes', 'comment', 'solution']::text[])
        || jsonb_build_object(
            'plaza', COALESCE(config_value->'plaza', config_value->'codes', config_value->'post', 'true'::jsonb),
            'comments', COALESCE(config_value->'comments', config_value->'comment', 'true'::jsonb),
            'solutions', COALESCE(config_value->'solutions', config_value->'solution', 'true'::jsonb)
        )
    ELSE '{"plaza": true, "comments": true, "solutions": true}'::jsonb
END
WHERE category = 'community' AND config_key = 'community.feature_switches'
  AND (
      jsonb_typeof(config_value) <> 'object'
      OR config_value ?| ARRAY['post', 'codes', 'comment', 'solution']
      OR NOT (config_value ?& ARRAY['plaza', 'comments', 'solutions'])
  )
"""


def upgrade() -> None:
    op.execute(NORMALIZE_SWITCHES)


def downgrade() -> None:
    # 0084 already reads these canonical keys. Retain the repaired configuration:
    # the previous alias layout is not recoverable in general, and recreating it
    # would make switches silently ineffective on rollback.
    pass
