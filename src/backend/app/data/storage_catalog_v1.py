"""Frozen projection definition for migration 0088, live triggers and its resumable backfill.

Add a new migration (including a backfill) when introducing a resource-bearing source.
The SQL runs in PostgreSQL in the same transaction as business writes, including
bulk SQL/imports; no after-commit cache or object-store scan is authoritative.
"""

from __future__ import annotations

from sqlalchemy import text

# Only declared columns are read. Arbitrary Markdown is NOT allowed to claim
# another user's private-message attachments, judge inputs, or SPJ programs.
# A source row is counted once even when multiple fields mention the same blob.
SOURCES = {
    "problems": {
        "public": "background description input_description output_description note solution samples",
        "stored": "spj_oss_id pending_spj_oss_id sqlite_standards pending_sqlite_standards",
    },
    "test_cases": {"stored": "input_oss_id expected_output_oss_id"},
    "messages": {"public": "content", "stored": "image_keys"},
    "solutions": {"public": "content"},
    "plaza_posts": {"public": "description"},
    "comments": {"public": "content"},
    "contests": {"public": "description announcement logo"},
    "organizations": {"public": "description avatar_url"},
    "teams": {"public": "description avatar_url"},
    "problem_sets": {"public": "description"},
    "problem_verifications": {"public": "comment"},
    "system_configs": {"public": "config_value"},
    "users": {"public": "signature avatar_url"},
    "homeworks": {"public": "instructions"},
    "system_events": {"public": "content"},
    "contest_board_snapshots": {"public": "rows"},
}

_KEYS = r"""
CREATE OR REPLACE FUNCTION storage_v1_keys(raw text, realm text, origins text[])
RETURNS SETOF text LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE token text; origin text; key text; part text[]; dec text;
BEGIN
    IF strpos(raw,'blobs')=0 AND raw !~ '%[[:xdigit:]]{2}' THEN RETURN; END IF;
    -- Typed object-key fields address our bucket, never fetch a foreign URL.
    -- Match storage.normalize_key (including legacy absolute/bare keys), not
    -- the stricter public Markdown origin rules. Protect cross-realm old keys.
    IF realm='stored' AND (starts_with(raw,'/api/v1/files/') OR
            starts_with(raw,'http://') OR starts_with(raw,'https://')) THEN
        raw := regexp_replace(raw, '^https?://[^/?#]*', '');
        raw := regexp_replace(raw, '[?#].*$', '');
    END IF;
    IF strpos(raw, '%') <> 0 THEN
        -- Decode URL-escaped ASCII (including / and hashes) exactly once.
        -- Leave non-ASCII escapes alone: managed routes and keys are ASCII.
        SELECT string_agg(CASE WHEN m[1] ~ '^%[2-7][[:xdigit:]]$'
                             THEN chr(get_byte(decode(substr(m[1],2),'hex'),0))
                             ELSE m[1] END, '' ORDER BY n)
        INTO dec FROM regexp_matches(raw, '(%[[:xdigit:]]{2}|[^%]+|%)','g')
                      WITH ORDINALITY AS parts(m,n);
        raw := dec;
    END IF;
    IF realm='stored' THEN
        token := trim(both '/' from regexp_replace(raw, '^/api/v1/files/', ''));
        IF token ~ '^blobs/(public|private|inbox)/[0-9a-f]{64}$' THEN RETURN NEXT token; END IF;
        RETURN;
    END IF;
    FOR token IN SELECT regexp_split_to_table(raw, $sep$[[:space:]()<>"'`\[\]]+$sep$) LOOP
        -- Consider the whole URL, never a matching substring of a foreign host/path.
        part := regexp_match(token, '^(https?://[^/?#]+|//[^/?#]+)(/.*)$', 'i');
        IF part IS NOT NULL THEN
            origin := lower(part[1]);
            IF left(origin,2)='//' THEN
                IF NOT EXISTS (SELECT FROM unnest(origins) v WHERE
                    substring(v FROM '://(.*)$') = substring(origin FROM 3)) THEN CONTINUE; END IF;
            ELSIF NOT origin=ANY(origins) THEN CONTINUE; END IF;
            token := part[2];
            IF NOT starts_with(token, '/api/v1/files/') THEN CONTINUE; END IF;
        END IF;
        token := regexp_replace(token, '[?#].*$', '');
        token := regexp_replace(token, '^/api/v1/files/', '');
        key := substring(token FROM ('^(blobs/' || realm || '/[0-9a-f]{64})$'));
        IF key IS NULL AND realm='public' THEN
            key := substring(token FROM '^(blobs/public/[0-9a-f]{64})@w(?:96|192|384|640|960|1280)\.webp$');
        END IF;
        IF key IS NOT NULL THEN RETURN NEXT key; END IF;
    END LOOP;
END $$
"""

_SYNC = """
CREATE OR REPLACE FUNCTION storage_v1_sync(source text, owner uuid, wanted text[])
RETURNS void LANGUAGE plpgsql AS $$
DECLARE k text; lifecycle text;
BEGIN
    FOR k IN
        WITH old_keys AS (SELECT object_key FROM storage_references
                           WHERE source_type=source AND source_id=owner),
             new_keys AS (SELECT DISTINCT unnest(wanted) AS object_key)
        SELECT coalesce(o.object_key,n.object_key) FROM old_keys o FULL JOIN new_keys n USING (object_key)
        WHERE n.object_key IS NULL OR o.object_key IS NULL ORDER BY 1
    LOOP
        PERFORM pg_advisory_xact_lock(hashtextextended(k,0));
        IF k=ANY(wanted) THEN
            INSERT INTO storage_objects(object_key,base_key,kind) VALUES (k,k,split_part(k,'/',2))
                ON CONFLICT (object_key) DO NOTHING;
            SELECT state INTO STRICT lifecycle FROM storage_objects WHERE object_key=k FOR UPDATE;
            IF lifecycle IN ('deleting','deleted') THEN
                RAISE EXCEPTION 'Resource is no longer available' USING ERRCODE='23514';
            END IF;
            INSERT INTO storage_references(object_key,source_type,source_id) VALUES (k,source,owner);
        ELSE
            DELETE FROM storage_references WHERE source_type=source AND source_id=owner AND object_key=k;
            UPDATE storage_objects SET touched_at=clock_timestamp() WHERE object_key=k;
        END IF;
    END LOOP;
END $$
"""


def key_array(table: str, alias: str, origins: str) -> str:
    """SQL from static identifiers. JSON traversal visits string values, never keys."""
    realms = []
    for realm, columns in SOURCES[table].items():
        values = []
        for column in columns.split():
            value = f"{alias}.{column}"
            if column == "config_value":
                value = (
                    f"CASE WHEN {alias}.category='site' OR {alias}.config_key="
                    f"'email.template.code_html' THEN {value} END"
                )
            if column in {"sqlite_standards", "pending_sqlite_standards"}:
                value = f"jsonb_path_query_array({value}, '$.*.key')"
            values.append(value)
        realms.append(f"(jsonb_build_array({','.join(values)}),'{realm}')")
    return f"""ARRAY(SELECT DISTINCT k FROM (VALUES {",".join(realms)}) fields(data,realm)
        CROSS JOIN LATERAL jsonb_path_query(fields.data, 'strict $.** ? (@.type() == "string")') leaf
        CROSS JOIN LATERAL storage_v1_keys(leaf #>> '{{}}', fields.realm, {origins}) k)"""


def install(connection) -> None:
    """Install fenced source projections; no mass updates to business records."""
    connection.exec_driver_sql(_KEYS)
    connection.exec_driver_sql(_SYNC)
    for table, realms in SOURCES.items():
        watch = ",".join([c for fields in realms.values() for c in fields.split()] + ["id"])
        if table == "system_configs":
            watch += ",category,config_key"
        connection.exec_driver_sql(f"""
            CREATE OR REPLACE FUNCTION storage_v1_trg_{table}() RETURNS trigger LANGUAGE plpgsql AS $$
            DECLARE origins text[];
            BEGIN
                IF TG_OP='DELETE' THEN
                    PERFORM storage_v1_sync('{table}',OLD.id,ARRAY[]::text[]); RETURN OLD;
                END IF;
                IF TG_OP='UPDATE' AND OLD.id<>NEW.id THEN
                    PERFORM storage_v1_sync('{table}',OLD.id,ARRAY[]::text[]);
                END IF;
                SELECT owned_origins INTO STRICT origins FROM storage_catalog_state WHERE id=1;
                PERFORM storage_v1_sync('{table}',NEW.id,{key_array(table, "NEW", "origins")});
                RETURN NEW;
            END $$""")
        connection.exec_driver_sql(f"""CREATE TRIGGER track_storage_refs AFTER
            INSERT OR UPDATE OF {watch} OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION storage_v1_trg_{table}()""")


def initialize_state(connection, origins: list[str], *, empty_database: bool = False) -> None:
    connection.execute(
        text("""INSERT INTO storage_catalog_state(id,owned_origins,references_complete)
        VALUES (1,CAST(:origins AS text[]),:ready) ON CONFLICT (id) DO NOTHING"""),
        {"origins": origins, "ready": empty_database},
    )


def uninstall(connection) -> None:
    for table in reversed(SOURCES):
        connection.exec_driver_sql(f"DROP TRIGGER IF EXISTS track_storage_refs ON {table}")
        connection.exec_driver_sql(f"DROP FUNCTION IF EXISTS storage_v1_trg_{table}()")
    connection.exec_driver_sql("DROP FUNCTION IF EXISTS storage_v1_sync(text,uuid,text[])")
    connection.exec_driver_sql("DROP FUNCTION IF EXISTS storage_v1_keys(text,text,text[])")
