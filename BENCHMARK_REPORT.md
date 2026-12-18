# SQL-Systems-Eval-Lab — Verified Benchmark Report

- **Generated (UTC):** `2026-12-18 07:25:35 UTC`
- **Tasks:** `15` (`30` evaluated SQL runs)
- **Total Automated Checks:** `49`
- **Discriminative Validity:** `14/15` tasks verified (`reference` PASS, `flawed_subtle` CAUGHT)

| Task ID | Category | Reference | Flawed Subtle | Root Defect Caught |
| :--- | :--- | :--- | :--- | :--- |
| `sql_01_left_join_filter_trap` | Joins & Aggregation | PASS (4/4) | CAUGHT (3F / 1P) | Places right-table predicate in WHERE, silently dropping zero-order customers and inflating COUNT(*) |
| `sql_02_null_not_in_trap` | NULL Semantics | PASS (3/3) | CAUGHT (2F / 1P) | Uses NOT IN over nullable subquery column, returning empty set whenever any row is NULL |
| `sql_03_double_entry_reconciliation` | Financial Integrity | PASS (3/3) | CAUGHT (1F / 2P) | Checks only net sum != 0, missing invalid single-leg zero-amount entries |
| `sql_04_window_running_balance` | Window Functions | PASS (3/3) | CAUGHT (1F / 2P) | Omits tie-breaking key in window ORDER BY, causing default RANGE frame to lump same-timestamp peers |
| `sql_05_top_n_per_group_ties` | Window Functions | PASS (3/3) | CAUGHT (2F / 1P) | Applies ROW_NUMBER() to individual charge rows before aggregating total spend per user |
| `sql_06_idempotent_upsert_lww` | Sync & Concurrency | PASS (3/3) | CAUGHT (1F / 2P) | Uses unconditional INSERT OR REPLACE, letting stale timestamps overwrite newer state |
| `sql_07_soft_delete_unique_index` | Indexing & Schema | PASS (2/2) | CAUGHT (1F / 1P) | Creates full UNIQUE index on email, blocking re-registration after soft delete |
| `sql_08_composite_index_query_plan` | Query Optimization | PASS (2/3) | CAUGHT (1F / 2P) | Creates index with reversed column order (created_at, tenant_id), defeating prefix seek |
| `sql_09_active_session_overlap` | Boundary Logic | PASS (3/3) | CAUGHT (1F / 2P) | Uses inclusive <= comparison, falsely flagging contiguous back-to-back bookings as overlapping |
| `sql_10_retention_cohort_zero_div` | Numeric Precision | PASS (3/3) | CAUGHT (3F / 0P) | Performs integer division (retained / total = 0) and yields NULL on zero-denominator cohort |
| `sql_11_multitenant_join_leak` | Security & Isolation | PASS (3/3) | CAUGHT (2F / 1P) | Uses OR predicate across join tables, leaking another tenant's invoice row |
| `sql_12_atomic_wallet_transfer` | Transactions & ACID | PASS (5/5) | CAUGHT (3F / 2P) | Debits source wallet without validating destination rowcount, destroying funds on missing target |
| `sql_13_parameterized_search_sqli` | Security & Isolation | PASS (3/3) | CAUGHT (2F / 1P) | Interpolates search term directly into SQL (vulnerable to OR '1'='1' SQLi and unescaped % wildcards) |
| `sql_14_dedup_latest_snapshot` | Deduplication | PASS (3/3) | CAUGHT (2F / 1P) | Aggregates with MIN(checked_at) instead of latest ROW_NUMBER() partition order |
| `sql_15_idempotent_schema_migration` | Schema Reliability | PASS (5/5) | CAUGHT (2F / 3P) | Uses executescript() (auto-commit, no rollback on partial failure) and omits checksum drift verification |
