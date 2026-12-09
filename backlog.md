1. as an admin / elevated user, I can import catalog and lounge information via a csv file
2. as an admin / elevated user, I can add events (e.g., Rocky's Little Big Smoke) and associate with a particular lounge or other location
3. as a devops / po, I can continually release software via a devops pipeline
4. as a non-elevated user, I can register for an account and be validated via an email confirmation
5. ...

---

## Security & tech debt (from 2026-12-08 security review)

Context: commits `553f4ca`..`890a00a` fixed the email-merge account takeover, moved the API to a least-privilege DB role with RLS, bound tokens to our client, and moved ECS DB creds to Secrets Manager. These items remain.

### Must do before any AWS deployment

- [ ] **Apply infra against the emulator.** `secrets.tf` / migrate task were only checked with `tofu validate`; the emulator (`127.0.0.1:9297`) was down. Confirm it supports Secrets Manager: `source src/infra/localENV && ./manage.sh infra:apply`.
- [ ] **Set real `src/infra/localENV` values.** The file is now gitignored; `src/infra/localENV.example` is the template. Local copy still holds values copied from another project (`db_password`, `notify_from_email` on `instructor-system.local`). The migration secret is built from `db_password`, so a wrong value means the migrate task can't connect.
- [ ] **Verify migration 0009 on real RDS.** It runs `GRANT cigarlog_login TO CURRENT_USER` + `ALTER FUNCTION ... OWNER TO cigarlog_login` so a non-superuser (RDS master) can hand off ownership. Only tested as a local superuser.
- [ ] **Build/push/run the migrate image.** `src/db/Dockerfile` exists, but nothing builds it, pushes to the `migrate_ecr_repository_url` output, or runs `aws ecs run-task --task-definition <app>-migrate`. Add a `manage.sh` command (and fold into story 3's pipeline).

### Verify / small fixes

- [ ] **Keycloak dev user changed.** History rewrite (2026-12-09) replaced the realm's dev user with `admin@cigarlog.local` / `changeme-dev`. Existing `keycloak_data` volume still has the old user; `podman volume rm` to re-import if wanted.

- [ ] **Compose `api` service + mock OIDC.** `podman-compose.yml` points the API at `http://oidc:8080/local`. The API now requires `aud` to contain `cigarlog`; not checked whether mock-oauth2-server tokens include it. Verify, or point the compose API at Keycloak. (`./manage.sh api` + Keycloak is verified.)
- [ ] **Keycloak realm changes no longer re-import automatically.** Keycloak data now persists (`keycloak_data` volume), and `--import-realm` skips an existing realm. Changes to `keycloak/cigarlog-realm.json` need the admin API, or `podman volume rm` to re-import. The `cigarlog-audience` mapper was added both ways on 2026-12-08.
- [ ] **Real email verification (story 4).** `/v1/auth/register` now creates users with `emailVerified=false`, but the realm has `verifyEmail=false` and no SMTP, so nothing verifies anything. Configure SMTP + `verifyEmail=true`; then consider requiring `email_verified` for Keycloak tokens too (today it's only enforced on the Cognito/userinfo path).
- [ ] **`tofu fmt` on `src/infra/cognito.tf`.** Formatting drift predates the review; `tofu fmt -check` fails.

### Design follow-ups

- [ ] **RLS for per-user tables.** Only `app_user` has policies. Every new per-user table (tastings, humidor, ...) needs `ENABLE` + `FORCE ROW LEVEL SECURITY` and policies on `app.current_user_id` / `app.current_role`, plus a `test_app_role.py`-style test. Grants are automatic (default privileges from 0008).
- [ ] **Know the limits of RLS here.** The identity is a GUC the app sets itself; `cigarlog_app` can set any value. RLS catches app bugs (missing `WHERE`), not an attacker with SQL execution. Don't rely on it as the only check.
- [ ] **One transaction per request (optional).** The `after_begin` listener (`RLSSession`) re-applies identity after each commit. A cleaner model is one transaction per request (no mid-request commits); touches every router.
- [ ] **Blocking HTTP in async path.** `app/auth/jwt.py` uses sync `httpx.get` for discovery/JWKS/userinfo; on a cache miss it blocks the event loop. Switch to `httpx.AsyncClient`.
- [ ] **Cognito email via token instead of userinfo (optional).** A pre-token-generation Lambda could put `email` in the access token and remove the userinfo round trip (cached 5 min per user today).
- [ ] **Dev defaults in `app/config.py`.** `DATABASE_URL`, `KEYCLOAK_ADMIN_USER/PASSWORD` default to local dev values. Fail fast if they're unset outside dev rather than silently using them.
- [ ] **Dedicated schema-owner role.** Migrations run as `postgres` / RDS master. Consider a `cigarlog_owner` role that owns the schema, so the master credentials aren't used routinely.

### Test hygiene

- [ ] `npm test` fails 2 files: vitest picks up Playwright `src/tests/e2e/auth.spec.ts` (exclude e2e in `vite.config.ts`), and `AuthProvider.test.tsx` throws a TypeError at load. `./manage.sh test` stops at ui.

- [ ] Router unit tests emit `coroutine ... was never awaited` warnings (`db.add` mocked as `AsyncMock`). Use `MagicMock` for sync session methods.
- [ ] Alembic `path_separator` deprecation warning in `src/db/alembic.ini`.
- [ ] `src/db/requirements.txt` mixes runtime and test deps (pytest ships in the migrate image). Split into `requirements.txt` / `requirements-dev.txt`.
