# SQL-Systems-Eval-Lab — Reproducible SQL & Data Integrity Evaluation Benchmark

[![CI](https://github.com/Shoaib-Bin-Rashid/sql-systems-eval-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/Shoaib-Bin-Rashid/sql-systems-eval-lab/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**SQL-Systems-Eval-Lab** is a reproducible, zero-daemon SQL and data-integrity evaluation benchmark built on Python's stdlib `sqlite3`. It tests **15 original SQL & relational engineering tasks** spanning joins, three-valued `NULL` traps, window functions, composite indexing (`EXPLAIN QUERY PLAN`), double-entry ledger reconciliation, migration idempotency, multi-tenant isolation, and SQL-injection defense.

Every task enforces **discriminative validity** across two SQL/data implementations:
1. **`reference` MUST PASS 100%** of automated database assertions.
2. **`flawed_subtle` MUST FAIL >= 1 targeted edge-case assertion** (while passing happy-path queries), proving the harness catches realistic LLM SQL mistakes such as `NOT IN (SELECT nullable_col)` empty-set traps, `LEFT JOIN` filter placement turning an outer join into an inner join, `COUNT(*)` vs. `COUNT(col)` zero-row distortion, missing index full-table scans, and string-interpolated SQL injection.

## Quick Start

```bash
python3 runner/evaluate_sql.py --output results/summary.json --report BENCHMARK_REPORT.md
pytest -v
```

## Task Coverage (15 Tasks)
1. `sql_01_left_join_filter_trap` — Preserving zero-order customers while filtering recent orders (`ON` vs. `WHERE` placement)
2. `sql_02_null_not_in_trap` — Excluding suspended users safely when subqueries contain `NULL` (`NOT EXISTS` vs. `NOT IN`)
3. `sql_03_double_entry_reconciliation` — Detecting imbalanced multi-leg journal entries (`SUM(debit) != SUM(credit)`)
4. `sql_04_window_running_balance` — Deterministic running balance with tie-breaking `(posted_at, entry_id)` frame bounds
5. `sql_05_top_n_per_group_ties` — Top-2 highest spenders per tenant using `DENSE_RANK` / deterministic tie-break
6. `sql_06_idempotent_upsert_lww` — Conditional `ON CONFLICT DO UPDATE` preventing stale timestamp overwrite
7. `sql_07_soft_delete_unique_index` — Partial unique index allowing email reuse after soft deletion while blocking active duplicates
8. `sql_08_composite_index_query_plan` — Verified `EXPLAIN QUERY PLAN` index usage (`SEARCH ... USING INDEX` instead of `SCAN`)
9. `sql_09_active_session_overlap` — Detecting overlapping booking/maintenance windows with strict half-open intervals `[start, end)`
10. `sql_10_retention_cohort_zero_div` — Safe cohort retention percentage with integer-division & zero-denominator guards
11. `sql_11_multitenant_join_leak` — Preventing cross-tenant row leakage across multi-table joins
12. `sql_12_atomic_wallet_transfer` — Atomic `BEGIN IMMEDIATE` debit/credit transfer with insufficient-balance rollback
13. `sql_13_parameterized_search_sqli` — Parameterized query + `ESCAPE` wildcard hardening against SQLi and `%`/`_` injection
14. `sql_14_dedup_latest_snapshot` — Selecting latest audit status per finding without SQLite non-deterministic `GROUP BY` bare columns
15. `sql_15_idempotent_schema_migration` — Checksum-verified, re-runnable schema migration runner with transactional rollback on failure

## License
MIT License — see [LICENSE](LICENSE).
