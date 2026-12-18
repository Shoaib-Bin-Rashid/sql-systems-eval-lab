"""15 SQL & relational data-integrity evaluation tasks with reference and subtle flawed implementations."""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class SqlTask:
    task_id: str
    title: str
    category: str
    flawed_defect: str
    setup_sql: str
    run_reference: Callable[[sqlite3.Connection], object]
    run_flawed: Callable[[sqlite3.Connection], object]
    verify: Callable[[sqlite3.Connection, object], list[tuple[str, bool]]]


def _make_conn(setup_sql: str) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(setup_sql)
    return conn


# 1. LEFT JOIN filter placement (ON vs WHERE)
def _t01_ref(conn: sqlite3.Connection) -> list[tuple]:
    return conn.execute(
        """
        SELECT c.id, COUNT(o.id) AS order_cnt, COALESCE(SUM(o.amount_minor), 0) AS total_minor
        FROM customers c
        LEFT JOIN orders o
          ON o.customer_id = c.id AND o.status = 'PAID' AND o.created_date >= '2026-06-01'
        GROUP BY c.id
        ORDER BY c.id ASC
        """
    ).fetchall()


def _t01_flawed(conn: sqlite3.Connection) -> list[tuple]:
    # Subtle LLM bug: puts right-table filter in WHERE, converting LEFT JOIN into INNER JOIN and dropping zero-order customers!
    return conn.execute(
        """
        SELECT c.id, COUNT(*) AS order_cnt, COALESCE(SUM(o.amount_minor), 0) AS total_minor
        FROM customers c
        LEFT JOIN orders o ON o.customer_id = c.id
        WHERE o.status = 'PAID' AND o.created_date >= '2026-06-01'
        GROUP BY c.id
        ORDER BY c.id ASC
        """
    ).fetchall()


# 2. NULL trap in NOT IN subquery
def _t02_ref(conn: sqlite3.Connection) -> list[int]:
    rows = conn.execute(
        """
        SELECT u.id FROM users u
        WHERE NOT EXISTS (
            SELECT 1 FROM blocks b WHERE b.user_id = u.id
        )
        ORDER BY u.id ASC
        """
    ).fetchall()
    return [r[0] for r in rows]


def _t02_flawed(conn: sqlite3.Connection) -> list[int]:
    # Classic SQL 3-valued logic bug: `NOT IN` returns ZERO rows whenever subquery yields ANY NULL!
    rows = conn.execute(
        """
        SELECT u.id FROM users u
        WHERE u.id NOT IN (SELECT user_id FROM blocks)
        ORDER BY u.id ASC
        """
    ).fetchall()
    return [r[0] for r in rows]


# 3. Double-entry journal reconciliation
def _t03_ref(conn: sqlite3.Connection) -> list[tuple]:
    return conn.execute(
        """
        SELECT journal_id,
               SUM(CASE WHEN side = 'DEBIT' THEN amount_minor ELSE 0 END) AS debits,
               SUM(CASE WHEN side = 'CREDIT' THEN amount_minor ELSE 0 END) AS credits
        FROM journal_lines
        GROUP BY journal_id
        HAVING debits != credits OR COUNT(*) < 2
        ORDER BY journal_id ASC
        """
    ).fetchall()


def _t03_flawed(conn: sqlite3.Connection) -> list[tuple]:
    # Subtle bug: uses ABS or checks SUM(amount) != 0 without separating debit/credit sign or single-leg zero entries!
    return conn.execute(
        """
        SELECT journal_id,
               SUM(CASE WHEN side = 'DEBIT' THEN amount_minor ELSE 0 END) AS debits,
               SUM(CASE WHEN side = 'CREDIT' THEN amount_minor ELSE 0 END) AS credits
        FROM journal_lines
        GROUP BY journal_id
        HAVING SUM(CASE WHEN side = 'DEBIT' THEN amount_minor ELSE -amount_minor END) != 0
        ORDER BY journal_id ASC
        """
    ).fetchall()


# 4. Deterministic window running balance (ROWS vs RANGE tie bug)
def _t04_ref(conn: sqlite3.Connection) -> list[tuple]:
    return conn.execute(
        """
        SELECT id, delta_minor,
               SUM(delta_minor) OVER (
                   ORDER BY posted_at ASC, id ASC
                   ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
               ) AS running_bal
        FROM ledger
        ORDER BY posted_at ASC, id ASC
        """
    ).fetchall()


def _t04_flawed(conn: sqlite3.Connection) -> list[tuple]:
    # Subtle bug: omits `id` tie-breaker in ORDER BY -> default RANGE peers sum simultaneously on equal timestamps!
    return conn.execute(
        """
        SELECT id, delta_minor,
               SUM(delta_minor) OVER (ORDER BY posted_at ASC) AS running_bal
        FROM ledger
        ORDER BY posted_at ASC, id ASC
        """
    ).fetchall()


# 5. Top-2 spenders per tenant with deterministic tie-break
def _t05_ref(conn: sqlite3.Connection) -> list[tuple]:
    return conn.execute(
        """
        WITH totals AS (
            SELECT tenant_id, user_id, SUM(amount_minor) AS spend
            FROM charges
            GROUP BY tenant_id, user_id
        ),
        ranked AS (
            SELECT tenant_id, user_id, spend,
                   ROW_NUMBER() OVER (PARTITION BY tenant_id ORDER BY spend DESC, user_id ASC) AS rn
            FROM totals
        )
        SELECT tenant_id, user_id, spend FROM ranked WHERE rn <= 2
        ORDER BY tenant_id ASC, rn ASC
        """
    ).fetchall()


def _t05_flawed(conn: sqlite3.Connection) -> list[tuple]:
    # Subtle bug: ranks individual rows BEFORE aggregating SUM(amount_minor) per user!
    return conn.execute(
        """
        WITH ranked AS (
            SELECT tenant_id, user_id, amount_minor AS spend,
                   ROW_NUMBER() OVER (PARTITION BY tenant_id ORDER BY amount_minor DESC, user_id ASC) AS rn
            FROM charges
        )
        SELECT tenant_id, user_id, spend FROM ranked WHERE rn <= 2
        ORDER BY tenant_id ASC, rn ASC
        """
    ).fetchall()


# 6. Conditional idempotent UPSERT (LWW guard)
def _t06_ref(conn: sqlite3.Connection) -> list[tuple]:
    incoming = [
        ("r1", "stale-val", 100),   # older than existing 200 -> MUST NOT overwrite
        ("r1", "newer-val", 300),   # newer -> MUST overwrite
        ("r2", "fresh-val", 150),   # new row -> MUST insert
    ]
    for rid, val, ts in incoming:
        conn.execute(
            """
            INSERT INTO kv (id, val, updated_ms) VALUES (?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                val = excluded.val,
                updated_ms = excluded.updated_ms
            WHERE excluded.updated_ms > kv.updated_ms
            """,
            (rid, val, ts),
        )
    return conn.execute("SELECT id, val, updated_ms FROM kv ORDER BY id ASC").fetchall()


def _t06_flawed(conn: sqlite3.Connection) -> list[tuple]:
    # Subtle bug: unconditional INSERT OR REPLACE lets stale replay overwrite newer record!
    incoming = [
        ("r1", "newer-val", 300),
        ("r1", "stale-val", 100),
        ("r2", "fresh-val", 150),
    ]
    for rid, val, ts in incoming:
        conn.execute("INSERT OR REPLACE INTO kv (id, val, updated_ms) VALUES (?, ?, ?)", (rid, val, ts))
    return conn.execute("SELECT id, val, updated_ms FROM kv ORDER BY id ASC").fetchall()


# 7. Partial unique index for soft-deleted accounts
def _t07_ref(conn: sqlite3.Connection) -> dict:
    conn.execute("CREATE UNIQUE INDEX idx_active_email ON accounts(email) WHERE deleted_at IS NULL;")
    # Re-registering soft-deleted email succeeds
    conn.execute("INSERT INTO accounts (id, email, deleted_at) VALUES (3, 'alice@ex.com', NULL);")
    dup_blocked = False
    try:
        conn.execute("INSERT INTO accounts (id, email, deleted_at) VALUES (4, 'alice@ex.com', NULL);")
    except sqlite3.IntegrityError:
        dup_blocked = True
    active = conn.execute("SELECT COUNT(*) FROM accounts WHERE email='alice@ex.com' AND deleted_at IS NULL").fetchone()[0]
    return {"active_count": active, "dup_blocked": dup_blocked}


def _t07_flawed(conn: sqlite3.Connection) -> dict:
    # Subtle bug: full UNIQUE index blocks re-registering an email whose prior account was soft-deleted!
    conn.execute("CREATE UNIQUE INDEX idx_all_email ON accounts(email);")
    try:
        conn.execute("INSERT INTO accounts (id, email, deleted_at) VALUES (3, 'alice@ex.com', NULL);")
        re_reg_ok = True
    except sqlite3.IntegrityError:
        re_reg_ok = False
    return {"active_count": 1 if re_reg_ok else 0, "dup_blocked": True}


# 8. Composite index query plan verification
def _t08_ref(conn: sqlite3.Connection) -> dict:
    conn.execute("CREATE INDEX idx_events_tenant_ts ON events(tenant_id, created_at DESC);")
    plan = [
        row[3]
        for row in conn.execute(
            "EXPLAIN QUERY PLAN SELECT id FROM events WHERE tenant_id = 't1' ORDER BY created_at DESC LIMIT 10"
        ).fetchall()
    ]
    rows = conn.execute(
        "SELECT id FROM events WHERE tenant_id = 't1' ORDER BY created_at DESC LIMIT 3"
    ).fetchall()
    return {"plan": " | ".join(plan), "top_ids": [r[0] for r in rows]}


def _t08_flawed(conn: sqlite3.Connection) -> dict:
    # Subtle bug: wrong column order (created_at, tenant_id) forces index scan/temp B-tree sort instead of prefix seek!
    conn.execute("CREATE INDEX idx_events_wrong_order ON events(created_at DESC, tenant_id);")
    plan = [
        row[3]
        for row in conn.execute(
            "EXPLAIN QUERY PLAN SELECT id FROM events WHERE tenant_id = 't1' ORDER BY created_at DESC LIMIT 10"
        ).fetchall()
    ]
    rows = conn.execute(
        "SELECT id FROM events WHERE tenant_id = 't1' ORDER BY created_at DESC LIMIT 3"
    ).fetchall()
    return {"plan": " | ".join(plan), "top_ids": [r[0] for r in rows]}


# 9. Half-open booking overlap detection [start_ts, end_ts)
def _t09_ref(conn: sqlite3.Connection) -> list[tuple]:
    return conn.execute(
        """
        SELECT a.id, b.id
        FROM bookings a
        JOIN bookings b
          ON a.room = b.room AND a.id < b.id
         AND a.start_ts < b.end_ts AND b.start_ts < a.end_ts
        ORDER BY a.id ASC, b.id ASC
        """
    ).fetchall()


def _t09_flawed(conn: sqlite3.Connection) -> list[tuple]:
    # Subtle off-by-one bug: uses `<=` instead of `<`, falsely flagging back-to-back bookings [10,12) and [12,14) as conflicts!
    return conn.execute(
        """
        SELECT a.id, b.id
        FROM bookings a
        JOIN bookings b
          ON a.room = b.room AND a.id < b.id
         AND a.start_ts <= b.end_ts AND b.start_ts <= a.end_ts
        ORDER BY a.id ASC, b.id ASC
        """
    ).fetchall()


# 10. Cohort retention % (integer division & zero-denominator guard)
def _t10_ref(conn: sqlite3.Connection) -> list[tuple]:
    return conn.execute(
        """
        SELECT cohort,
               CASE WHEN total_users = 0 THEN 0.0
                    ELSE ROUND(100.0 * retained_users / total_users, 2)
               END AS retention_pct
        FROM cohorts
        ORDER BY cohort ASC
        """
    ).fetchall()


def _t10_flawed(conn: sqlite3.Connection) -> list[tuple]:
    # Classic SQL integer division bug: `100 * retained / total` truncates 1/3 -> 33 instead of 33.33 and returns NULL on 0!
    return conn.execute(
        """
        SELECT cohort,
               ROUND((retained_users / total_users) * 100.0, 2) AS retention_pct
        FROM cohorts
        ORDER BY cohort ASC
        """
    ).fetchall()


# 11. Multi-tenant join isolation (BOLA/IDOR in SQL)
def _t11_ref(conn: sqlite3.Connection) -> list[tuple]:
    return conn.execute(
        """
        SELECT i.id, c.name, i.amount_minor
        FROM invoices i
        JOIN clients c ON c.id = i.client_id AND c.tenant_id = i.tenant_id
        WHERE i.tenant_id = ?
        ORDER BY i.id ASC
        """,
        ("tenant_a",),
    ).fetchall()


def _t11_flawed(conn: sqlite3.Connection) -> list[tuple]:
    # Subtle bug: joins on client_id alone without tenant_id predicate on right table & allows mismatched cross-tenant client!
    return conn.execute(
        """
        SELECT i.id, c.name, i.amount_minor
        FROM invoices i
        JOIN clients c ON c.id = i.client_id
        WHERE c.tenant_id = ? OR i.tenant_id = ?
        ORDER BY i.id ASC
        """,
        ("tenant_a", "tenant_a"),
    ).fetchall()


# 12. Atomic wallet transfer with insufficient-balance rollback
def _t12_ref(conn: sqlite3.Connection) -> dict:
    def transfer(src: str, dst: str, amt: int) -> bool:
        if amt <= 0 or src == dst:
            return False
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT balance_minor FROM wallets WHERE id = ?", (src,)).fetchone()
            if row is None or row[0] < amt:
                conn.execute("ROLLBACK")
                return False
            conn.execute("UPDATE wallets SET balance_minor = balance_minor - ? WHERE id = ?", (amt, src))
            cur = conn.execute("UPDATE wallets SET balance_minor = balance_minor + ? WHERE id = ?", (amt, dst))
            if cur.rowcount != 1:
                conn.execute("ROLLBACK")
                return False
            conn.execute("COMMIT")
            return True
        except Exception:
            conn.execute("ROLLBACK")
            return False

    ok1 = transfer("w1", "w2", 400)
    ok2 = transfer("w1", "w2", 900)  # insufficient (only 600 left)
    ok3 = transfer("w1", "missing_wallet", 100)  # missing dst -> MUST roll back debit!
    bals = dict(conn.execute("SELECT id, balance_minor FROM wallets ORDER BY id").fetchall())
    return {"ok1": ok1, "ok2": ok2, "ok3": ok3, "balances": bals}


def _t12_flawed(conn: sqlite3.Connection) -> dict:
    def transfer(src: str, dst: str, amt: int) -> bool:
        row = conn.execute("SELECT balance_minor FROM wallets WHERE id = ?", (src,)).fetchone()
        if row is None or row[0] < amt:
            return False
        # Subtle bug: debits src without checking dst rowcount -> money vanishes into missing_wallet!
        conn.execute("UPDATE wallets SET balance_minor = balance_minor - ? WHERE id = ?", (amt, src))
        conn.execute("UPDATE wallets SET balance_minor = balance_minor + ? WHERE id = ?", (amt, dst))
        conn.commit()
        return True

    ok1 = transfer("w1", "w2", 400)
    ok2 = transfer("w1", "w2", 900)
    ok3 = transfer("w1", "missing_wallet", 100)
    bals = dict(conn.execute("SELECT id, balance_minor FROM wallets ORDER BY id").fetchall())
    return {"ok1": ok1, "ok2": ok2, "ok3": ok3, "balances": bals}


# 13. Parameterized LIKE search hardened against SQLi AND wildcard injection
def _t13_ref(conn: sqlite3.Connection) -> dict:
    def search(term: str) -> list[str]:
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        rows = conn.execute(
            "SELECT title FROM docs WHERE title LIKE ? ESCAPE '\\' ORDER BY id ASC",
            (f"%{escaped}%",),
        ).fetchall()
        return [r[0] for r in rows]

    return {
        "normal": search("Report"),
        "sqli": search("' OR '1'='1"),
        "literal_percent": search("100%"),
    }


def _t13_flawed(conn: sqlite3.Connection) -> dict:
    def search(term: str) -> list[str]:
        # Classic SQLi + unescaped LIKE wildcard bug!
        sql = f"SELECT title FROM docs WHERE title LIKE '%{term}%' ORDER BY id ASC"
        rows = conn.execute(sql).fetchall()
        return [r[0] for r in rows]

    return {
        "normal": search("Report"),
        "sqli": search("' OR '1'='1"),
        "literal_percent": search("100%"),
    }


# 14. Latest audit status per finding (deterministic window, not bare GROUP BY)
def _t14_ref(conn: sqlite3.Connection) -> list[tuple]:
    return conn.execute(
        """
        WITH ranked AS (
            SELECT finding_id, status, checked_at, id,
                   ROW_NUMBER() OVER (PARTITION BY finding_id ORDER BY checked_at DESC, id DESC) AS rn
            FROM retest_log
        )
        SELECT finding_id, status, checked_at
        FROM ranked
        WHERE rn = 1
        ORDER BY finding_id ASC
        """
    ).fetchall()


def _t14_flawed(conn: sqlite3.Connection) -> list[tuple]:
    # Subtle bug: selects first row per finding via MIN instead of latest via MAX/ROW_NUMBER!
    return conn.execute(
        """
        SELECT finding_id, status, MIN(checked_at)
        FROM retest_log
        GROUP BY finding_id
        ORDER BY finding_id ASC
        """
    ).fetchall()


# 15. Idempotent checksum-verified migration runner with rollback
def _t15_ref(conn: sqlite3.Connection) -> dict:
    def apply_migrations(migrations: list[tuple[str, str]]) -> int:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, checksum TEXT NOT NULL)"
        )
        applied = 0
        for ver, sql in migrations:
            chk = hashlib.sha256(sql.encode("utf-8")).hexdigest()
            row = conn.execute("SELECT checksum FROM schema_migrations WHERE version = ?", (ver,)).fetchone()
            if row is not None:
                if row[0] != chk:
                    raise ValueError(f"Checksum drift for migration {ver}")
                continue
            try:
                conn.execute("BEGIN")
                for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
                    conn.execute(stmt)
                conn.execute("INSERT INTO schema_migrations (version, checksum) VALUES (?, ?)", (ver, chk))
                conn.execute("COMMIT")
                applied += 1
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return applied

    migs = [
        ("001", "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"),
        ("002", "ALTER TABLE items ADD COLUMN active INTEGER NOT NULL DEFAULT 1"),
    ]
    first = apply_migrations(migs)
    second = apply_migrations(migs)  # idempotent rerun -> 0 applied
    drift_caught = False
    try:
        apply_migrations([("001", "CREATE TABLE items (id INTEGER PRIMARY KEY)")])
    except ValueError:
        drift_caught = True
    bad_caught = False
    try:
        apply_migrations([("003", "CREATE TABLE bad_t (id INT); INSERT INTO nonexistent VALUES (1)")])
    except sqlite3.OperationalError:
        bad_caught = True
    bad_table_exists = (
        conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='bad_t'").fetchone()[0] == 1
    )
    return {
        "first": first,
        "second": second,
        "drift_caught": drift_caught,
        "bad_caught": bad_caught,
        "bad_table_rolled_back": not bad_table_exists,
    }


def _t15_flawed(conn: sqlite3.Connection) -> dict:
    def apply_migrations(migrations: list[tuple[str, str]]) -> int:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY)")
        applied = 0
        for ver, sql in migrations:
            if conn.execute("SELECT 1 FROM schema_migrations WHERE version = ?", (ver,)).fetchone():
                continue
            # Subtle bug: executescript auto-commits each statement (no rollback on partial failure!) and stores no checksum!
            conn.executescript(sql)
            conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (ver,))
            applied += 1
        return applied

    migs = [
        ("001", "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"),
        ("002", "ALTER TABLE items ADD COLUMN active INTEGER NOT NULL DEFAULT 1"),
    ]
    first = apply_migrations(migs)
    second = apply_migrations(migs)
    drift_caught = False
    try:
        apply_migrations([("001", "CREATE TABLE items (id INTEGER PRIMARY KEY)")])
    except ValueError:
        drift_caught = True
    bad_caught = False
    try:
        apply_migrations([("003", "CREATE TABLE bad_t (id INT); INSERT INTO nonexistent VALUES (1)")])
    except sqlite3.OperationalError:
        bad_caught = True
    bad_table_exists = (
        conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='bad_t'").fetchone()[0] == 1
    )
    return {
        "first": first,
        "second": second,
        "drift_caught": drift_caught,
        "bad_caught": bad_caught,
        "bad_table_rolled_back": not bad_table_exists,
    }


TASKS: list[SqlTask] = [
    SqlTask(
        "sql_01_left_join_filter_trap",
        "LEFT JOIN Filter Placement (ON vs WHERE)",
        "Joins & Aggregation",
        "Places right-table predicate in WHERE, silently dropping zero-order customers and inflating COUNT(*)",
        """
        CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER, status TEXT, amount_minor INTEGER, created_date TEXT);
        INSERT INTO customers VALUES (1, 'Alice'), (2, 'Bob'), (3, 'Carol');
        INSERT INTO orders VALUES
          (10, 1, 'PAID', 500, '2026-06-10'),
          (11, 1, 'CANCELLED', 900, '2026-06-11'),
          (12, 2, 'PAID', 300, '2026-05-01');
        """,
        _t01_ref,
        _t01_flawed,
        lambda _, res: [
            ("all_3_customers_preserved", len(res) == 3),
            ("alice_paid_recent_sum", (1, 1, 500) in res),
            ("bob_old_order_excluded_count_0", (2, 0, 0) in res),
            ("carol_no_orders_count_0", (3, 0, 0) in res),
        ],
    ),
    SqlTask(
        "sql_02_null_not_in_trap",
        "Three-Valued NULL Trap in NOT IN Subquery",
        "NULL Semantics",
        "Uses NOT IN over nullable subquery column, returning empty set whenever any row is NULL",
        """
        CREATE TABLE users (id INTEGER PRIMARY KEY);
        CREATE TABLE blocks (id INTEGER PRIMARY KEY, user_id INTEGER);
        INSERT INTO users VALUES (1), (2), (3), (4);
        INSERT INTO blocks VALUES (1, 2), (2, NULL);
        """,
        _t02_ref,
        _t02_flawed,
        lambda _, res: [
            ("non_empty_result", len(res) > 0),
            ("exact_unblocked_users", res == [1, 3, 4]),
            ("blocked_user_excluded", 2 not in res),
        ],
    ),
    SqlTask(
        "sql_03_double_entry_reconciliation",
        "Double-Entry Ledger Imbalance & Single-Leg Audit",
        "Financial Integrity",
        "Checks only net sum != 0, missing invalid single-leg zero-amount entries",
        """
        CREATE TABLE journal_lines (id INTEGER PRIMARY KEY, journal_id TEXT, side TEXT, amount_minor INTEGER);
        INSERT INTO journal_lines VALUES
          (1, 'J1', 'DEBIT', 1000), (2, 'J1', 'CREDIT', 1000),
          (3, 'J2', 'DEBIT', 500),  (4, 'J2', 'CREDIT', 400),
          (5, 'J3', 'DEBIT', 0);
        """,
        _t03_ref,
        _t03_flawed,
        lambda _, res: [
            ("balanced_j1_excluded", all(r[0] != "J1" for r in res)),
            ("imbalanced_j2_flagged", ("J2", 500, 400) in res),
            ("single_leg_j3_flagged", ("J3", 0, 0) in res),
        ],
    ),
    SqlTask(
        "sql_04_window_running_balance",
        "Deterministic Running Balance Window Frame",
        "Window Functions",
        "Omits tie-breaking key in window ORDER BY, causing default RANGE frame to lump same-timestamp peers",
        """
        CREATE TABLE ledger (id INTEGER PRIMARY KEY, posted_at TEXT, delta_minor INTEGER);
        INSERT INTO ledger VALUES
          (1, '2026-06-01T10:00:00Z', 100),
          (2, '2026-06-01T10:00:00Z', -30),
          (3, '2026-06-01T11:00:00Z', 50);
        """,
        _t04_ref,
        _t04_flawed,
        lambda _, res: [
            ("row1_balance_100", res[0] == (1, 100, 100)),
            ("row2_balance_70", res[1] == (2, -30, 70)),
            ("row3_balance_120", res[2] == (3, 50, 120)),
        ],
    ),
    SqlTask(
        "sql_05_top_n_per_group_ties",
        "Top-2 Spenders Per Tenant (Post-Aggregation)",
        "Window Functions",
        "Applies ROW_NUMBER() to individual charge rows before aggregating total spend per user",
        """
        CREATE TABLE charges (id INTEGER PRIMARY KEY, tenant_id TEXT, user_id TEXT, amount_minor INTEGER);
        INSERT INTO charges VALUES
          (1, 'tA', 'u1', 400), (2, 'tA', 'u1', 400),
          (3, 'tA', 'u2', 600), (4, 'tA', 'u3', 500),
          (5, 'tB', 'x2', 300), (6, 'tB', 'x1', 300), (7, 'tB', 'x3', 100);
        """,
        _t05_ref,
        _t05_flawed,
        lambda _, res: [
            ("tA_u1_aggregated_800_first", res[0] == ("tA", "u1", 800)),
            ("tA_u2_600_second", res[1] == ("tA", "u2", 600)),
            ("tB_tie_breaks_by_user_id_asc", res[2:] == [("tB", "x1", 300), ("tB", "x2", 300)]),
        ],
    ),
    SqlTask(
        "sql_06_idempotent_upsert_lww",
        "Conditional LWW UPSERT Preventing Stale Overwrites",
        "Sync & Concurrency",
        "Uses unconditional INSERT OR REPLACE, letting stale timestamps overwrite newer state",
        """
        CREATE TABLE kv (id TEXT PRIMARY KEY, val TEXT NOT NULL, updated_ms INTEGER NOT NULL);
        INSERT INTO kv VALUES ('r1', 'initial', 200);
        """,
        _t06_ref,
        _t06_flawed,
        lambda _, res: [
            ("r1_has_newest_300", ("r1", "newer-val", 300) in res),
            ("r2_inserted", ("r2", "fresh-val", 150) in res),
            ("exact_row_count", len(res) == 2),
        ],
    ),
    SqlTask(
        "sql_07_soft_delete_unique_index",
        "Partial Unique Index for Soft-Deleted Accounts",
        "Indexing & Schema",
        "Creates full UNIQUE index on email, blocking re-registration after soft delete",
        """
        CREATE TABLE accounts (id INTEGER PRIMARY KEY, email TEXT NOT NULL, deleted_at TEXT);
        INSERT INTO accounts VALUES (1, 'alice@ex.com', '2026-01-01T00:00:00Z');
        """,
        _t07_ref,
        _t07_flawed,
        lambda _, res: [
            ("reregister_after_soft_delete_allowed", res["active_count"] == 1),
            ("active_duplicate_blocked", res["dup_blocked"] is True),
        ],
    ),
    SqlTask(
        "sql_08_composite_index_query_plan",
        "Composite Index Prefix Ordering Verified via EXPLAIN",
        "Query Optimization",
        "Creates index with reversed column order (created_at, tenant_id), defeating prefix seek",
        """
        CREATE TABLE events (id INTEGER PRIMARY KEY, tenant_id TEXT, created_at INTEGER);
        INSERT INTO events VALUES (1, 't1', 100), (2, 't1', 300), (3, 't2', 500), (4, 't1', 200);
        """,
        _t08_ref,
        _t08_flawed,
        lambda _, res: [
            ("top_ids_ordered_desc", res["top_ids"] == [2, 4, 1]),
            (
                "uses_index_search_not_scan",
                "SEARCH events USING" in res["plan"] and "idx_events_tenant_ts" in res["plan"],
            ),
            ("no_temp_btree_sort", "USE TEMP B-TREE FOR ORDER BY" not in res["plan"]),
        ],
    ),
    SqlTask(
        "sql_09_active_session_overlap",
        "Half-Open Interval Booking Overlap Detection",
        "Boundary Logic",
        "Uses inclusive <= comparison, falsely flagging contiguous back-to-back bookings as overlapping",
        """
        CREATE TABLE bookings (id INTEGER PRIMARY KEY, room TEXT, start_ts INTEGER, end_ts INTEGER);
        INSERT INTO bookings VALUES
          (1, 'R1', 10, 12),
          (2, 'R1', 12, 14),
          (3, 'R1', 11, 13),
          (4, 'R2', 11, 13);
        """,
        _t09_ref,
        _t09_flawed,
        lambda _, res: [
            ("true_overlaps_found", (1, 3) in res and (2, 3) in res),
            ("adjacent_bookings_not_conflict", (1, 2) not in res),
            ("distinct_rooms_isolated", all(4 not in pair for pair in res)),
        ],
    ),
    SqlTask(
        "sql_10_retention_cohort_zero_div",
        "Cohort Retention Percentage with Float & Zero-Div Guards",
        "Numeric Precision",
        "Performs integer division (retained / total = 0) and yields NULL on zero-denominator cohort",
        """
        CREATE TABLE cohorts (cohort TEXT PRIMARY KEY, total_users INTEGER, retained_users INTEGER);
        INSERT INTO cohorts VALUES ('2026-01', 3, 1), ('2026-02', 4, 3), ('2026-03', 0, 0);
        """,
        _t10_ref,
        _t10_flawed,
        lambda _, res: [
            ("non_integer_ratio_exact", ("2026-01", 33.33) in res),
            ("three_quarters_exact", ("2026-02", 75.0) in res),
            ("zero_denominator_returns_0", ("2026-03", 0.0) in res),
        ],
    ),
    SqlTask(
        "sql_11_multitenant_join_leak",
        "Multi-Tenant Join Isolation (SQL IDOR/BOLA Guard)",
        "Security & Isolation",
        "Uses OR predicate across join tables, leaking another tenant's invoice row",
        """
        CREATE TABLE clients (id INTEGER PRIMARY KEY, tenant_id TEXT, name TEXT);
        CREATE TABLE invoices (id INTEGER PRIMARY KEY, tenant_id TEXT, client_id INTEGER, amount_minor INTEGER);
        INSERT INTO clients VALUES (1, 'tenant_a', 'Acme A'), (2, 'tenant_b', 'Beta B');
        INSERT INTO invoices VALUES
          (100, 'tenant_a', 1, 5000),
          (101, 'tenant_b', 1, 9999),
          (102, 'tenant_b', 2, 7000);
        """,
        _t11_ref,
        _t11_flawed,
        lambda _, res: [
            ("valid_tenant_a_invoice_present", (100, "Acme A", 5000) in res),
            ("cross_tenant_invoice_blocked", all(r[0] != 101 for r in res)),
            ("exact_single_row", len(res) == 1),
        ],
    ),
    SqlTask(
        "sql_12_atomic_wallet_transfer",
        "Atomic Wallet Transfer with Missing-Destination Rollback",
        "Transactions & ACID",
        "Debits source wallet without validating destination rowcount, destroying funds on missing target",
        """
        CREATE TABLE wallets (id TEXT PRIMARY KEY, balance_minor INTEGER NOT NULL CHECK(balance_minor >= 0));
        INSERT INTO wallets VALUES ('w1', 1000), ('w2', 200);
        """,
        _t12_ref,
        _t12_flawed,
        lambda _, res: [
            ("valid_transfer_succeeded", res["ok1"] is True),
            ("insufficient_funds_rejected", res["ok2"] is False),
            ("missing_dst_rolled_back", res["ok3"] is False),
            ("conservation_of_money", res["balances"]["w1"] + res["balances"]["w2"] == 1200),
            ("exact_balances", res["balances"] == {"w1": 600, "w2": 600}),
        ],
    ),
    SqlTask(
        "sql_13_parameterized_search_sqli",
        "Parameterized LIKE Search with SQLi & Wildcard Escaping",
        "Security & Isolation",
        "Interpolates search term directly into SQL (vulnerable to OR '1'='1' SQLi and unescaped % wildcards)",
        """
        CREATE TABLE docs (id INTEGER PRIMARY KEY, title TEXT);
        INSERT INTO docs VALUES (1, 'Q1 Report'), (2, '100% Verified'), (3, '1000 Logs');
        """,
        _t13_ref,
        _t13_flawed,
        lambda _, res: [
            ("normal_search_matches", res["normal"] == ["Q1 Report"]),
            ("sqli_payload_returns_empty", res["sqli"] == []),
            ("literal_percent_does_not_match_1000", res["literal_percent"] == ["100% Verified"]),
        ],
    ),
    SqlTask(
        "sql_14_dedup_latest_snapshot",
        "Latest Audit Status Per Finding via Window Partition",
        "Deduplication",
        "Aggregates with MIN(checked_at) instead of latest ROW_NUMBER() partition order",
        """
        CREATE TABLE retest_log (id INTEGER PRIMARY KEY, finding_id TEXT, status TEXT, checked_at TEXT);
        INSERT INTO retest_log VALUES
          (1, 'F-1', 'OPEN', '2026-06-01'),
          (2, 'F-1', 'FIXED', '2026-06-05'),
          (3, 'F-2', 'FIXED', '2026-06-02'),
          (4, 'F-2', 'REGRESSED', '2026-06-08');
        """,
        _t14_ref,
        _t14_flawed,
        lambda _, res: [
            ("f1_latest_is_fixed", ("F-1", "FIXED", "2026-06-05") in res),
            ("f2_latest_is_regressed", ("F-2", "REGRESSED", "2026-06-08") in res),
            ("two_findings_total", len(res) == 2),
        ],
    ),
    SqlTask(
        "sql_15_idempotent_schema_migration",
        "Checksum-Verified Transactional Schema Migration Runner",
        "Schema Reliability",
        "Uses executescript() (auto-commit, no rollback on partial failure) and omits checksum drift verification",
        "",
        _t15_ref,
        _t15_flawed,
        lambda _, res: [
            ("initial_applies_2", res["first"] == 2),
            ("rerun_idempotent_0", res["second"] == 0),
            ("checksum_drift_caught", res["drift_caught"] is True),
            ("broken_migration_caught", res["bad_caught"] is True),
            ("partial_ddl_rolled_back", res["bad_table_rolled_back"] is True),
        ],
    ),
]


def evaluate_task(task: SqlTask, variant: str) -> tuple[bool, int, int, list[str]]:
    conn = _make_conn(task.setup_sql)
    try:
        fn = task.run_reference if variant == "reference" else task.run_flawed
        output = fn(conn)
        checks = task.verify(conn, output)
        passed = sum(1 for _, ok in checks if ok)
        failed_names = [name for name, ok in checks if not ok]
        return (len(failed_names) == 0, passed, len(failed_names), failed_names)
    except Exception as exc:
        return (False, 0, 1, [f"exception:{type(exc).__name__}:{exc}"])
    finally:
        conn.close()
