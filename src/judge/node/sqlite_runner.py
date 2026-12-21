"""Trusted SQLite entry point. Run only inside isolate, never in the daemon."""
import re
import sqlite3 as sql
import struct
import sys
from contextlib import closing
from pathlib import Path

MAX_SNAPSHOT = 8 * 1024 * 1024
MAX_ROWS = 200_000
_LIST_REAL_BATCH = 128
_LIST_BATCH_ROWS = 128
_LIST_BATCH_BYTES = 64 * 1024
# SQLite renders a binary64 as decimal/scientific text, well within this bound.
_REAL_TEXT_MAX = 64
# For unsupported *features* only. Never compare the spelling of two CREATEs.
_TOKENS = re.compile(
    r"""--[^\n]*|/\*.*?(?:\*/|\Z)|'(?:''|[^'])*'|"(?:""|[^"])*"|"""
    r"\x60(?:\x60\x60|[^\x60])*\x60|\[[^\]]*\]|[\w$]+|[^\s]", re.S
)
_UNSUPPORTED = {"CHECK", "COLLATE", "DEFERRABLE", "MATCH", "CONFLICT", "AUTOINCREMENT"}
_ALLOWED = {
    sql.SQLITE_READ, sql.SQLITE_SELECT, sql.SQLITE_RECURSIVE,
    sql.SQLITE_INSERT, sql.SQLITE_UPDATE, sql.SQLITE_DELETE,
    sql.SQLITE_CREATE_TABLE, sql.SQLITE_DROP_TABLE, sql.SQLITE_ALTER_TABLE,
    sql.SQLITE_CREATE_INDEX, sql.SQLITE_DROP_INDEX, sql.SQLITE_REINDEX,
    sql.SQLITE_TRANSACTION, sql.SQLITE_SAVEPOINT,
}
_FORBIDDEN_FUNCTIONS = {"load_extension", "readfile", "writefile", "fts3_tokenizer",
                        "sqlite_readfile", "sqlite_writefile", "edit", "shell", "eval"}


class Unsupported(Exception):
    pass


class TooLarge(Exception):
    pass


def authorize(action, first, second, database, source):
    if action == sql.SQLITE_FUNCTION:
        return sql.SQLITE_DENY if (second or "").lower() in _FORBIDDEN_FUNCTIONS else sql.SQLITE_OK
    # ALTER TABLE internally updates sqlite_temp_master. No TEMP object can be created.
    if action not in _ALLOWED or database not in (None, "main", "temp"):
        return sql.SQLITE_DENY
    if database == "temp" and first not in ("sqlite_temp_master", "sqlite_master"):
        return sql.SQLITE_DENY
    if action == sql.SQLITE_READ and (first or "").lower().startswith(("pragma_", "sqlite_db")):
        return sql.SQLITE_DENY
    return sql.SQLITE_OK


def configure(db):
    db.setconfig(sql.SQLITE_DBCONFIG_DEFENSIVE, True)
    db.setconfig(sql.SQLITE_DBCONFIG_TRUSTED_SCHEMA, False)
    db.setconfig(sql.SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION, False)
    db.setlimit(sql.SQLITE_LIMIT_ATTACHED, 0)
    db.setlimit(sql.SQLITE_LIMIT_LENGTH, MAX_SNAPSHOT)
    db.setlimit(sql.SQLITE_LIMIT_SQL_LENGTH, MAX_SNAPSHOT)
    db.setlimit(sql.SQLITE_LIMIT_COLUMN, 256)
    db.setlimit(sql.SQLITE_LIMIT_EXPR_DEPTH, 128)
    db.setlimit(sql.SQLITE_LIMIT_COMPOUND_SELECT, 64)
    db.setlimit(sql.SQLITE_LIMIT_VDBE_OP, 100_000)
    db.setlimit(sql.SQLITE_LIMIT_WORKER_THREADS, 0)
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA page_size=4096")
    db.execute("PRAGMA max_page_count=4096")


def statements(script):
    # complete_statement understands quoted semicolons, comments and trigger bodies.
    start = 0
    for match in re.finditer(";", script):
        part = script[start:match.end()]
        if sql.complete_statement(part):
            yield part
            start = match.end()
    if start < len(script):
        yield script[start:]


def list_field(value):
    # Native Linux sqlite3 list mode reads each field as a C string.
    if value is None:
        return b""
    if isinstance(value, int):
        return str(value).encode("ascii")
    end = value.find(b"\0")
    return value if end < 0 else value[:end]


def list_output(db, cursor, limit):
    output = bytearray()
    columns = cursor.description
    pending = []
    reals = []
    selects = {}
    upper = 0

    def append_row(fields):
        for index, field in enumerate(fields, 1):
            if len(output) + len(field) + 1 > limit:
                raise TooLarge
            output.extend(field)
            output.extend(b"\n" if index == len(columns) else b"|")

    def flush():
        nonlocal upper
        native = []
        for offset in range(0, len(reals), _LIST_REAL_BATCH):
            values = reals[offset:offset + _LIST_REAL_BATCH]
            width = len(values)
            query = selects.get(width)
            if query is None:
                selects[width] = query = "SELECT " + ",".join(["CAST(? AS TEXT)"] * width)
            # Same SQLite connection and native conversion, with bound values only.
            native.extend(db.execute(query, values).fetchone())
        converted = iter(native)
        for fields in pending:
            append_row(next(converted) if isinstance(field, float) else field for field in fields)
        pending.clear()
        reals.clear()
        upper = 0

    # Keep TEXT bytes exactly as emitted by SQLite. Restore the factory before
    # reading the schema and typed snapshot, which use the usual Python values.
    text_factory = db.text_factory
    db.text_factory = bytes
    try:
        for index, row in enumerate(cursor):
            if index >= MAX_ROWS:
                raise TooLarge
            if index == 0:
                # sqlite3 -header -list emits names only when there is a first row.
                append_row(column[0].encode("utf-8") for column in columns)
            floats = [value for value in row if isinstance(value, float)]
            if not floats and not pending:
                append_row(map(list_field, row))
                continue
            fields = []
            for value in row:
                if isinstance(value, float):
                    fields.append(value)
                    upper += _REAL_TEXT_MAX + 1
                else:
                    field = list_field(value)
                    fields.append(field)
                    upper += len(field) + 1
            pending.append(fields)
            reals.extend(floats)
            # Resolve any possible overflow before fetching another user result row.
            if (len(reals) >= _LIST_REAL_BATCH or len(pending) >= _LIST_BATCH_ROWS
                    or upper >= _LIST_BATCH_BYTES or len(output) + upper > limit):
                flush()
        if pending:
            flush()
    finally:
        db.text_factory = text_factory
    return output


def effective_statements(script):
    for statement in statements(script):
        if any(not m[0].startswith(("--", "/*", ";")) for m in _TOKENS.finditer(statement)):
            yield statement


def run_script(db, script, limit, *, init=False):
    unsupported = False

    def check(action, first, second, database, source):
        nonlocal unsupported
        if action in (sql.SQLITE_CREATE_VIEW, sql.SQLITE_CREATE_TRIGGER, sql.SQLITE_CREATE_VTABLE):
            unsupported = True
            return sql.SQLITE_DENY
        return authorize(action, first, second, database, source)

    result = None
    db.set_authorizer(check)
    try:
        parts = effective_statements(script)
        statement = next(parts, None)
        while statement is not None:
            cursor = db.execute(statement)
            statement = next(parts, None)
            # Drain intermediate result sets (including RETURNING), but only encode
            # the final effective statement. A zero-row cursor still has a description.
            if init or statement is not None:
                for _ in cursor:
                    pass
            elif cursor.description is not None:
                result = list_output(db, cursor, limit)
        if db.in_transaction:
            raise ValueError("unclosed transaction")
    except sql.Error as exc:
        if unsupported:
            raise Unsupported from exc
        raise
    finally:
        db.set_authorizer(None)
    return result


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def schema(db):
    tables = []
    table_flags = {r[1]: r[4:] for r in db.execute("PRAGMA main.table_list")}
    for kind, name, ddl in db.execute(
        "SELECT type, name, sql FROM main.sqlite_schema WHERE sql IS NOT NULL ORDER BY name"
    ):
        if kind != "table" or name.lower().startswith("sqlite_"):
            raise Unsupported
        if any(m[0].upper() in _UNSUPPORTED for m in _TOKENS.finditer(ddl)):
            raise Unsupported
        table = quote(name)
        columns = []
        for _, col, decl, required, default, pk, hidden in db.execute(f"PRAGMA main.table_xinfo({table})"):
            if hidden:
                raise Unsupported
            # Preserve literal contents and expression spelling, fold only SQL constants.
            if default is not None and default.upper() in {
                "TRUE", "FALSE", "NULL", "CURRENT_DATE", "CURRENT_TIME", "CURRENT_TIMESTAMP"
            }:
                default = default.upper()
            columns.append((col, " ".join(decl.upper().split()), required, default, pk))
        indexes = []
        for _, key, unique, origin, partial in db.execute(f"PRAGMA main.index_list({table})"):
            if not unique or origin not in ("pk", "u") or partial:
                raise Unsupported
            keys = tuple((col, desc, coll) for _, _, col, desc, coll, used in
                         db.execute(f"PRAGMA main.index_xinfo({quote(key)})") if used)
            indexes.append((origin, keys))
        foreign = {}
        for ident, seq, target, col, dest, update, delete, match in db.execute(
            f"PRAGMA main.foreign_key_list({table})"
        ):
            foreign.setdefault(ident, []).append((seq, target, col, dest, update, delete, match))
        flags = table_flags[name]
        tables.append((name, columns, sorted(indexes), sorted(foreign.values(), key=repr), flags))
    return tables


def frame(data):
    return struct.pack(">I", len(data)) + data


def encode(value):
    if value is None:
        return b"N"
    if isinstance(value, int):
        return b"I" + struct.pack(">q", value)
    if isinstance(value, float):
        return b"R" + struct.pack(">d", value)
    if isinstance(value, bytes):
        return b"B" + frame(value)
    return b"T" + frame(value.encode())


def snapshot(db, tables):
    # Length-framed, type-tagged records. Sorting retains duplicate rows without rowid.
    data = bytearray(b"PSQ1" + frame(repr(tables).encode()))
    count = 0
    size = len(data)
    for name, columns, *_ in tables:
        rows = []
        names = ", ".join(quote(col[0]) for col in columns)
        for row in db.execute(f"SELECT {names} FROM main.{quote(name)}"):
            record = frame(b"".join(map(encode, row)))
            size += len(record)
            count += 1
            if size > MAX_SNAPSHOT or count > MAX_ROWS:
                raise TooLarge
            rows.append(record)
        rows.sort()
        data.extend(struct.pack(">I", len(rows)))
        data.extend(b"".join(rows))
    if len(data) > MAX_SNAPSHOT:
        raise TooLarge
    return data


def main():
    with closing(sql.connect(":memory:", isolation_level=None, cached_statements=0)) as db:
        configure(db)
        limit = int(sys.argv[1])
        run_script(db, sys.stdin.buffer.read().decode("utf-8-sig"), limit, init=True)
        schema(db)
        print("ready", file=sys.stderr, flush=True)
        result = run_script(db, Path("/box/prog/Main.sql").read_bytes().decode("utf-8-sig"), limit)
        data = snapshot(db, schema(db))
        sys.stdout.buffer.write(frame(data))
        sys.stdout.buffer.write(b"0" if result is None else b"1" + result)


if __name__ == "__main__":
    try:
        main()
    except Unsupported:
        print("unsupported", file=sys.stderr)
        sys.exit(2)
    except TooLarge:
        print("limit", file=sys.stderr)
        sys.exit(3)
    except (sql.Error, ValueError) as exc:
        print("sql", str(exc)[:1000], file=sys.stderr)
        sys.exit(1)
