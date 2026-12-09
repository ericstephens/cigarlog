# Per-user tables: RLS requirements

Applies to any table with a FK to `app_user.id`. Enforced by `src/db/tests/test_rls_coverage.py`.

## In the migration

```python
op.execute("ALTER TABLE <t> ENABLE ROW LEVEL SECURITY")
op.execute("ALTER TABLE <t> FORCE ROW LEVEL SECURITY")

op.execute("""
    CREATE POLICY <t>_owner ON <t> FOR ALL
      USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
      WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
""")
# Optional elevated read:
op.execute("""
    CREATE POLICY <t>_admin_select ON <t> FOR SELECT
      USING (current_setting('app.current_role', true) IN ('curator', 'admin'))
""")
```

- Always `NULLIF(..., '')::uuid` — an unset GUC is `''`, and a bare cast errors.
- Grants to `cigarlog_app` are automatic (default privileges from 0008). Do not add GRANTs.
- Downgrade: `drop_table` drops the policies.

## Tests

Add an integration test modeled on `src/db/tests/test_app_role.py`, connecting as `cigarlog_app`:

1. No identity set → zero rows visible.
2. User A sees only A's rows.
3. User A cannot INSERT/UPDATE a row with `user_id` = B (WITH CHECK fails).

## Limits

`cigarlog_app` can set any GUC value. RLS catches app bugs (missing `WHERE`), not an attacker with SQL execution. The router must still scope by `current_user.id`.

## What `test_rls_coverage.py` enforces

- Per-user = `app_user` + any table with an FK to a per-user table, transitively. Child tables (e.g. `tasting_note` → `tasting`) need their own RLS and policies.
- At least one policy for `cigarlog_app`/PUBLIC that references `app.current_user_id` or `app.current_role`. No permissive `USING (true)` SELECT/ALL policy.
- Columns named `user_id`, `owner_id`, `created_by`, `author_id`, `app_user_id` must have an FK.
- Views over per-user data: `CREATE VIEW v WITH (security_invoker = true) AS ...`. No materialized views over per-user data.
- New `SECURITY DEFINER` functions fail until reviewed and added to `REVIEWED_SECURITY_DEFINER`. Pin `search_path` on them.
- Intentional exceptions go in `EXEMPT_TABLES` with a reason.
