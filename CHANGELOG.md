# Changelog — `sql-systems-eval-lab`

## [1.0.0] — 2026-12-18

## SQL-Systems-Eval-Lab v1.0.0

Initial stable release of the reproducible SQL and relational data-integrity evaluation benchmark.

### Verified Highlights
- **15 original SQL tasks** (`30` evaluated runs: `15` reference PASS + `15` subtle flawed CAUGHT)
- **49 database assertions** (`31/31` pytest passing in `0.03s`) covering outer-join filter placement, three-valued `NULL`/`NOT IN` traps, window frame tie-breaking, `EXPLAIN QUERY PLAN` covering index verification, ACID wallet transfer rollbacks, multi-tenant SQL isolation, and SQLi/wildcard parameterization
- Zero external runtime dependencies (pure Python stdlib `sqlite3`) with green GitHub Actions CI across Python 3.11 & 3.13.
