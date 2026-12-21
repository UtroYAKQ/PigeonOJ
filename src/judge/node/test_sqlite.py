"""SQLite output unit tests and optional real-isolate integration tests."""
import hashlib
import os
import shutil
import sqlite3
from contextlib import closing

import pytest

from executor import IsolateExecutor, JudgeCase, JudgeWorker, ResourceLimits
from sqlite_judge import SQLiteCase, SnapshotBudget, same_output
from sqlite_runner import TooLarge, configure, run_script

LIMITS = ResourceLimits(time_limit_ms=2000, memory_limit_mb=256, output_limit_kb=64)
INIT = "CREATE TABLE t(a,b); INSERT INTO t VALUES(2,NULL),(1,'a'),(1,'a');"


def test_exact_rows():
    actual = "1|题目 \n".encode()
    assert same_output(actual, actual)
    assert not same_output(actual, actual.replace(b"\n", b"\r\n"))
    assert not same_output(actual, actual[:-1])
    assert not same_output(actual, actual.replace(b" ", b""))
    assert not same_output(actual, actual.replace(b"|", b"\t"))
    assert not same_output(b"1\n2\n", b"2\n1\n")
    assert not same_output(b"1\n2\n", b"2\n1\n1\n")
    assert same_output(b"", b"")
    assert not same_output(b"\n", b"")


def test_native_list_output():
    with closing(sqlite3.connect(":memory:", isolation_level=None, cached_statements=0)) as db:
        configure(db)
        float_text = db.execute("SELECT CAST(1.2345678901234567 AS TEXT)").fetchone()[0].encode()
        result = run_script(
            db,
            r"SELECT 'ignored'; SELECT 9223372036854775807 AS id, NULL AS n, '' AS empty, "
            r"1.2345678901234567 AS f, 'a'||char(9,10,13,0)||'ignored' AS raw, "
            r"x'410042' AS blob, 'b|c\d' AS delimiters, '中文 ' AS '列 名'; -- tail",
            65536,
        )
        assert result == (
            "id|n|empty|f|raw|blob|delimiters|列 名\n".encode()
            + b"9223372036854775807|||" + float_text + b"|a\t\n\r|A|b|c\\d|" + "中文 \n".encode()
        )
        assert run_script(db, "SELECT 1+2, 'text';", 80) == b"1+2|'text'\n3|text\n"
        assert run_script(db, "SELECT x'ff' AS raw;", 20) == b"raw\n\xff\n"
        assert run_script(db, "SELECT 1 AS value WHERE 0;", 10) == b""
        assert run_script(db, "SELECT NULL AS n;", 10) == b"n\n\n"
        assert run_script(db, "CREATE TABLE t(x);", 10) is None
        assert run_script(db, "SELECT 'a|b' AS c;", 6) == b"c\na|b\n"
        with pytest.raises(TooLarge):
            run_script(db, "SELECT 'a|b' AS c;", 5)
        assert db.text_factory is str


def test_native_real_batches():
    with closing(sqlite3.connect(":memory:", isolation_level=None, cached_statements=0)) as db:
        configure(db)
        seed = ("CREATE TABLE t(i INTEGER PRIMARY KEY, a REAL, b REAL);"
                "WITH RECURSIVE nums(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM nums WHERE i<300)"
                " INSERT INTO t SELECT i, i/101.0, -i/113.0 FROM nums;")
        run_script(db, seed, 65536, init=True)
        query = "SELECT a, i, b, NULL AS missing, 'a|'||char(9, 10) AS raw FROM t ORDER BY i"
        control = ("SELECT CAST(a AS TEXT) AS a, i, CAST(b AS TEXT) AS b,"
                   " NULL AS missing, 'a|'||char(9, 10) AS raw FROM t ORDER BY i")
        expected = run_script(db, control, 65536)
        trace = []
        db.set_trace_callback(trace.append)
        try:
            assert run_script(db, query, 65536) == expected
        finally:
            db.set_trace_callback(None)
        assert trace.count(query) == 1
        assert 1 < sum(statement.startswith("SELECT CAST(") for statement in trace) < 20
        assert run_script(db, query, len(expected)) == expected
        with pytest.raises(TooLarge):
            run_script(db, query, len(expected) - 1)
        assert db.text_factory is str


def test_native_real_wide_row_and_limit_precedence(monkeypatch):
    with closing(sqlite3.connect(":memory:", isolation_level=None, cached_statements=0)) as db:
        configure(db)
        expressions = ["1.2345678901234567", "1e999", "-1e999", "-0.0", "5e-324", "1e300"] * 42
        query = "SELECT " + ",".join(f"{expr} AS f{i}" for i, expr in enumerate(expressions))
        control = "SELECT " + ",".join(f"CAST({expr} AS TEXT) AS f{i}" for i, expr in enumerate(expressions))
        assert run_script(db, query, 65536) == run_script(db, control, 65536)

        # An early output overflow is classified before an error on a later row.
        late_error = ("WITH rows(i) AS (VALUES(1),(2),(3),(4)) SELECT "
                      "CASE WHEN i=4 THEN abs(-9223372036854775808) ELSE i/3.0 END AS n FROM rows;")
        with pytest.raises(TooLarge):
            run_script(db, late_error, 10)
        with pytest.raises(sqlite3.OperationalError, match="integer overflow"):
            run_script(db, late_error, 65536)

        monkeypatch.setattr("sqlite_runner.MAX_ROWS", 2)
        with pytest.raises(TooLarge):
            run_script(db, "SELECT 1.0 AS a UNION ALL SELECT 2.0 UNION ALL SELECT 3.0;", 65536)


@pytest.fixture(scope="module")
def worker(tmp_path_factory):
    if os.getenv("ISOLATE_INTEGRATION") != "1" or not shutil.which("isolate"):
        pytest.skip("requires isolate")
    worker = JudgeWorker(IsolateExecutor(pool_size=2, box_id_base=940), str(tmp_path_factory.mktemp("sql")))
    worker.start()
    try:
        yield worker
    finally:
        worker.close()


def run(worker, code, init=INIT, expected=None, *, standard=None, self_test=False):
    case = None if self_test else SQLiteCase(
        standard, hashlib.sha256(standard.read_bytes()).digest() if standard else b"",
        None if standard else SnapshotBudget(),
    )
    return worker.execute_case(JudgeCase("sqlite", code.encode(), init.encode(), expected, LIMITS, sqlite=case))


def test_reference_and_compare(worker, tmp_path):
    ref = run(worker, "ALTER TABLE t ADD COLUMN n INT NOT NULL DEFAULT 3;")
    assert ref.status == "accepted", ref
    path = tmp_path / "ref"
    path.write_bytes(ref.sqlite_standard)
    ok = run(worker, "DROP TABLE t; create table t(a,b,n int default 3 not null);"
             "insert into t(a,b) values (1,'a'),(2,null),(1,'a');", standard=path)
    assert ok.status == "accepted", ok
    assert not ok.sqlite_standard and not ok.stdout
    for code, category in [
        ("alter table t add n int default 3", b"schema"),
        ("alter table t add n int not null default 3; delete from t", b"data"),
        ("alter table t add n int not null default 3; create table x(a)", b"schema"),
    ]:
        bad = run(worker, code, standard=path)
        assert bad.status == "wrong_answer" and category in bad.message, bad
    path.write_bytes(b"invalid")
    assert run(worker, "SELECT 1", standard=path).status == "system_error"


def test_types_constraints_and_other_tables(worker, tmp_path):
    init = "CREATE TABLE u(a PRIMARY KEY); INSERT INTO u VALUES (1);"
    ddl = "CREATE TABLE t(k INTEGER REFERENCES u(a), v UNIQUE);"
    ref = run(worker, ddl + "INSERT INTO t VALUES (1, 0);", init)
    assert ref.status == "accepted", ref
    path = tmp_path / "ref"
    path.write_bytes(ref.sqlite_standard)
    for variant in [ddl.replace(" UNIQUE", ""), ddl.replace(" REFERENCES u(a)", ""),
                    ddl.replace("INTEGER", "TEXT"), ddl.replace("v UNIQUE", "v UNIQUE NOT NULL")]:
        assert run(worker, variant, init, standard=path).status == "wrong_answer"
    for value in ["'0'", "NULL", "''", "0.0", "x'30'"]:
        assert run(worker, ddl + f"INSERT INTO t VALUES(1,{value})", init, standard=path).status == "wrong_answer"
    assert run(worker, ddl + "INSERT INTO u VALUES(2); INSERT INTO t VALUES(1,0)", init,
               standard=path).status == "wrong_answer"


def test_output_order_after_database_check(worker, tmp_path):
    expected = b"a\n1\n1\n2\n"
    query = "SELECT a FROM t ORDER BY a"
    ref = run(worker, query, expected=expected)
    assert ref.status == "accepted"
    path = tmp_path / "ref"
    path.write_bytes(ref.sqlite_standard)
    reverse = query + " DESC"
    bad = run(worker, reverse, expected=expected, standard=path)
    assert bad.status == "wrong_answer" and bad.message == b"SQLite output mismatch"
    assert not bad.stdout and not bad.stderr
    changed = run(worker, "DELETE FROM t;" + reverse, expected=expected, standard=path)
    assert changed.message == b"SQLite data mismatch"
    assert run(worker, query, expected=None, standard=path).status == "system_error"


def test_results(worker):
    assert run(worker, "CREATE TABLE t(a INT PRIMARY KEY)", "").status == "accepted"
    assert run(worker, "select 1; update t set a=4", expected=b"").status == "wrong_answer"
    assert run(worker, "select 1 where 0; ; -- hi", expected=b"").status == "accepted"
    result = run(worker, r"select ';'; SELECT NULL AS n,'a'||char(9,10,13,0) AS raw,x'4142' AS blob,'\c' AS path;",
                 self_test=True)
    assert result.status == "ok", result
    assert result.stdout == b"n|raw|blob|path\n|a\t\n\r|AB|\\c\n"
    binary = run(worker, "SELECT x'ff';", self_test=True)
    assert binary.status == "runtime_error" and not binary.stdout
    assert binary.stderr == b"SQLite output is not valid UTF-8 text"
    assert run(worker, "SELECT a FROM t ORDER BY a", expected=b"a\n1\n1\n2\n").status == "accepted"
    assert run(worker, "SELECT a FROM t ORDER BY a", expected=b"a\n1\n1\n2").status == "wrong_answer"
    assert run(worker, "SELECT a FROM t ORDER BY a", expected=b"a\r\n1\r\n1\r\n2\r\n").status == "wrong_answer"
    assert run(worker, "SELECT a FROM t", expected=b"a\n1\n1\n2\n").status == "wrong_answer"
    assert run(worker, "SELECT 1", init="invalid").status == "system_error"
    assert run(worker, "SELECT 1", init="CREATE TABLE x(a CHECK(a>0))").message.startswith(b"Unsupported")
    assert run(worker, "CREATE INDEX idx ON t(a)").message.startswith(b"Unsupported")
    assert run(worker, "-- prefix\nCREATE /*x*/ VIEW v AS SELECT 1").message.startswith(b"Unsupported")
    assert run(worker, "SELECT hex(zeroblob(64000)); SELECT 1; /*tail*/", expected=b"1\n1\n").status == "accepted"
    assert run(worker, "SELECT hex(zeroblob(64000))").status == "output_limit_exceeded"


@pytest.mark.parametrize("code", [
    "ATTACH ':memory:' AS other", "VACUUM INTO '/tmp/test.db'", "SELECT load_extension('x')",
    "PRAGMA writable_schema=ON", "CREATE TEMP TABLE x(a)", "CREATE VIRTUAL TABLE f USING fts5(a)",
    "CREATE VIEW v AS SELECT 1", ".shell echo x", "SELECT readfile('/etc/passwd')",
])
def test_one_database(worker, code):
    assert run(worker, code, self_test=True).status == "runtime_error"
    assert run(worker, "SELECT 1", init=code).status == "system_error"
