# Known Limitations — SQL-Systems-Eval-Lab

1. **SQLite Dialect Engine:** Uses Python's stdlib `sqlite3` for zero-daemon deterministic execution; PostgreSQL-specific concurrency anomalies (`SSI`, `SELECT FOR UPDATE SKIP LOCKED`, `MVCC` vacuum behavior) are out of scope for v1.0.0.
2. **In-Memory Scale:** Fixtures focus on correctness, query-plan index selection (`EXPLAIN QUERY PLAN`), and transactional semantics rather than multi-gigabyte disk I/O benchmarking.
