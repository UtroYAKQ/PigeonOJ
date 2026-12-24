"""Snapshot authorized titles for history without a live-title fallback."""
import sqlalchemy as sa
from alembic import op

revision = "0083_problem_title_snapshots"
down_revision = "0082_personal_practice"


# Freeze migration-time permission semantics instead of importing mutable application
# policies into the migration. A baseline can only be copied for a user who could
# independently read the title at migration time. Old invite tokens cannot prove
# identity or continued access. Do not infer access from the historical row alone.
BACKFILL_TITLES = """
WITH
active_team_roles AS MATERIALIZED (
    SELECT ur.user_id, t.id AS team_id, t.org_id, r.code
    FROM user_roles ur
    JOIN roles r ON r.id = ur.role_id
    JOIN teams t ON t.id = ur.object_id AND t.status = 'active'
    JOIN team_members tm ON tm.team_id = t.id AND tm.user_id = ur.user_id
                       AND tm.status = 'active'
    WHERE ur.scope = 'team' AND r.code IN ('team_creator', 'team_admin', 'team_member')
),
history_keys AS MATERIALIZED (
    SELECT h.user_id, h.problem_id
    FROM (
        SELECT user_id, problem_id FROM user_problem_bookmarks
        UNION
        SELECT user_id, problem_id FROM submissions
    ) h
    JOIN users u ON u.id = h.user_id AND u.status = 'active'
),
direct_and_team AS (
    SELECT h.user_id, h.problem_id
    FROM history_keys h
    JOIN problems p ON p.id = h.problem_id
    WHERE
        (p.org_id IS NULL AND (
            p.owner_id = h.user_id OR (p.status = 'published' AND p.visibility = 'public')
        ))
        OR EXISTS (
            SELECT 1 FROM user_roles ur JOIN roles r ON r.id = ur.role_id
            WHERE ur.user_id = h.user_id AND (
                (ur.scope = 'global' AND ur.object_id IS NULL AND r.code = 'admin')
                OR (ur.scope = 'org' AND ur.object_id = p.org_id
                    AND r.code IN ('org_admin', 'org_member'))
            )
        )
        OR (p.status = 'published' AND EXISTS (
            SELECT 1 FROM team_problem_refs ref
            JOIN active_team_roles ar ON ar.team_id = ref.team_id AND ar.user_id = h.user_id
            WHERE ref.problem_id = p.id AND (p.org_id IS NULL OR ar.org_id = p.org_id)
        ))
),
contest_access AS (
    SELECT h.user_id, h.problem_id
    FROM history_keys h
    JOIN problems p ON p.id = h.problem_id
    JOIN contest_problems cp ON cp.problem_id = p.id
    JOIN contests c ON c.id = cp.contest_id
    WHERE p.status = 'published' AND p.org_id IS NULL
        -- For ended contests the current practice-source union is sufficient.
        -- Before end, only an actual submission's own contest is considered.
        AND (c.end_time <= CURRENT_TIMESTAMP OR EXISTS (
            SELECT 1 FROM submissions s
            WHERE s.user_id = h.user_id AND s.problem_id = p.id
              AND s.submit_type = 'contest' AND s.contest_id = c.id
        ))
        AND (c.contest_type = 'public' OR (
            c.contest_type = 'team' AND EXISTS (
                SELECT 1 FROM active_team_roles ar
                WHERE ar.user_id = h.user_id AND ar.team_id = c.team_id
            )
        ))
        AND (
            (c.contest_type = 'public' AND c.owner_id = h.user_id)
            OR (c.contest_type = 'team' AND EXISTS (
                SELECT 1 FROM active_team_roles ar
                WHERE ar.user_id = h.user_id AND ar.team_id = c.team_id
                  AND ar.code IN ('team_creator', 'team_admin')
            ))
            OR (c.start_time <= CURRENT_TIMESTAMP AND EXISTS (
                SELECT 1 FROM contest_registrations cr
                WHERE cr.contest_id = c.id AND cr.user_id = h.user_id
                  AND cr.status = 'registered'
            ))
        )
),
homework_access AS (
    SELECT h.user_id, h.problem_id
    FROM history_keys h
    JOIN problems p ON p.id = h.problem_id
    JOIN submissions s ON s.user_id = h.user_id AND s.problem_id = p.id
                       AND s.submit_type = 'homework'
    JOIN homeworks hw ON hw.id = s.homework_id
    JOIN homework_problems hp ON hp.homework_id = hw.id AND hp.problem_id = p.id
    JOIN homework_members hm ON hm.homework_id = hw.id AND hm.user_id = h.user_id
    JOIN active_team_roles ar ON ar.team_id = hw.team_id AND ar.user_id = h.user_id
    WHERE p.status = 'published'
      AND (hw.starts_at <= CURRENT_TIMESTAMP OR ar.code IN ('team_creator', 'team_admin'))
      -- Organization problems are covered only by a current same-org team
      -- reference in direct_and_team, not by stale homework attribution.
      AND p.org_id IS NULL
),
allowed_keys AS MATERIALIZED (
    SELECT user_id, problem_id FROM direct_and_team
    UNION
    SELECT user_id, problem_id FROM contest_access
    UNION
    SELECT user_id, problem_id FROM homework_access
),
bookmarks_updated AS (
    UPDATE user_problem_bookmarks b SET problem_title_snapshot = p.title
    FROM allowed_keys a JOIN problems p ON p.id = a.problem_id
    WHERE b.user_id = a.user_id AND b.problem_id = a.problem_id
      AND b.problem_title_snapshot IS NULL
    RETURNING b.id
)
UPDATE submissions s SET problem_title_snapshot = p.title
FROM allowed_keys a JOIN problems p ON p.id = a.problem_id
WHERE s.user_id = a.user_id AND s.problem_id = a.problem_id
  AND s.problem_title_snapshot IS NULL
"""


def upgrade():
    for table in ("user_problem_bookmarks", "submissions"):
        op.add_column(table, sa.Column("problem_title_snapshot", sa.String(length=255), nullable=True))
    op.execute(sa.text(BACKFILL_TITLES))


def downgrade():
    for table in ("submissions", "user_problem_bookmarks"):
        op.drop_column(table, "problem_title_snapshot")
