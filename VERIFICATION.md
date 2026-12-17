# Verification record

**December 17, 2026 · Meridian v0.2.0 · Windows x64**

The baseline was commit `8e9b78a`. The earlier account API tests were retained or adapted for authenticated ownership and PostgreSQL. The [original GitHub Actions run](https://github.com/sahibsingh1989/financial-product-security/actions/runs/50023841003) passed for `755aa2c`. The hosted demo changes below were checked locally. The earlier CI result covers only the earlier revision. No public deployment or paid model request was made.

## What actually ran

| Check | Observed result |
| --- | --- |
| Python 3.12, PostgreSQL 17 and pytest | **125 passed** in a freshly migrated test schema under a non-superuser database owner. One Starlette TestClient warning about the current httpx transport |
| Backend live smoke | **Passed** with Python optimization enabled, a real Uvicorn loopback listener, cookie handling and PostgreSQL |
| Alembic | **Passed** upgrade from empty to `0002`, check for schema drift, seed twice, downgrade to `0001` with postings present, re-upgrade and second drift check. No additional upgrade operations detected |
| Native startup | **Passed** with `python -m scripts.start` and a separate local application database. Confirmed the Meridian HTML, demo configuration, analyst login, three accounts, 37 postings, five alerts and logout |
| Frontend | **Passed** clean npm install from lockfile, TypeScript strict check and Vite production build using Node 24 |
| Playwright | **5 passed** with the built client, Uvicorn and PostgreSQL. Three local scenarios covered desktop review, interrupted transfer retry and a 390 × 844 customer session. Two [hosted scenarios](frontend/e2e/hosted.spec.ts) covered separate browser sessions, a guided investigation, evidence links, reset, logout and a 375 × 812 phone viewport |
| [Hosted profile](tests/test_hosted.py) | **Passed** native startup with a fresh PostgreSQL cluster, loopback HTTPS, a secure cookie, isolation under concurrent starts, expiry, fail-closed configuration, rate and capacity limits, and rollback on fixture failure. The browser allowed a test certificate only on loopback |
| Code checks | **Passed** Ruff lint and format for app, tests, scripts and migrations. Bandit reported no findings in `app`. `pip check` found no broken requirements |
| Dependencies | **Passed** pip-audit on the exact Python application/test lockfile and npm audit on the frontend lockfile. Neither reported known vulnerabilities at scan time. Linux x86-64 wheels also resolved for the Python lock |
| Secrets | **Passed** detect-secrets scan of Git-tracked working files with online verification disabled. Fictional test logins now use generated passphrases. The scanner's own pinned package name has one documented line-level exception |
| Infrastructure | **Passed** Compose `config --quiet`, actionlint and validation against [Render’s JSON schema](https://render.com/schema/render.yaml.json). The new Linux image and actual Render proxy, memory ceiling, wake time and hosting behavior require a separate deployment check |
| AI integration | **Passed** deterministic provider and mocked HTTPS transport, including parsing, evidence validation, post-call authorization and failure cases. Live model availability, accuracy, latency and cost remain unverified |

The browser tests use synthetic examples and do not certify accessibility, security, production performance or provider quality. The deprecation warning concerns the Starlette test adapter. A future dependency update should verify the replacement transport and keep the model HTTP client covered.

## Reproduce

See the [hosting checklist](docs/HOSTING.md) for the disposable image and remote HTTPS checks. The remaining commands target the local development environment.

From the [native setup](README.md#native-development), keep the virtual environment active. Set `DATABASE_URL` to a disposable development database and `TEST_DATABASE_URL` to a separate PostgreSQL database whose name ends in `_test`. Do not use a production database. Use `APP_ENV=development`, `DEMO_MODE=true` and `AI_PROVIDER=demo`.

```sh
python -m alembic upgrade head
python -m alembic current
python -m alembic check
python -m app.seed
python -m app.seed
python -m pytest -q -p no:cacheprovider
python -O scripts/smoke_test.py
python -m ruff check app tests scripts migrations
python -m ruff format --check app tests scripts migrations
python -m bandit -r app -q
python -m pip check
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend audit --audit-level=high
```

The [fixture](tests/conftest.py) creates and drops a unique schema in the test database. The smoke test launches its own server and adds synthetic rows in the development database. Only in an isolated copy, the migration rehearsal after seeding was `python -m alembic downgrade 0001`, then `python -m alembic upgrade head` and `python -m alembic check`. The downgraded revision temporarily lacks posting guards. Keep clients disconnected during this check.

For the browser suite, start the built application using `python -m scripts.start` or the [Compose instructions](README.md#run-locally). Use a fresh development seed and default rules. In a separate terminal run the following commands.

```sh
cd frontend
npx playwright install chromium
npm run test:e2e
```

`BASE_URL` defaults to `http://127.0.0.1:8000`. `CHROME_PATH` can select a local Chrome executable. Set `CAPTURE_DOCS=true` only against an isolated synthetic seed when intentionally refreshing the screenshots. The test modifies balances and case status. Repeated runs against the same database can deplete accounts or combine rule matches.

Run scanners from the repository root using separate tooling so they do not alter application dependencies. The example uses Bash. On Windows substitute `.audit\Scripts\python.exe`.

```sh
python -m venv .audit
.audit/bin/python -m pip install -r requirements-audit.txt
.audit/bin/python -m pip_audit --disable-pip --no-deps -r requirements-lock.txt
.audit/bin/python scripts/check_secrets.py
git diff --check
git diff --cached --check
docker compose config --quiet
actionlint .github/workflows/tests.yml
```

The audit scans the complete frozen Python list without resolving dependencies again. It cannot detect unpublished vulnerabilities. The secret check examines files tracked by Git in the checkout. Review new files, commit history, binary assets and ignored material separately.

## Controlled security scenarios

Each row names a real test. To rerun one, use `python -m pytest -q tests/test_posting.py -k concurrent_postgres_spends` or substitute the indicated file and function. Use the browser command above for the UI cases.

| Concern and verification procedure | Expected control | Observed result | Code and test |
| --- | --- | --- | --- |
| Send five simultaneous 800-cent spends from a 1,000-cent account, each with a new key | Serialize the available-funds check | One 200 and four 409 responses. Final balances were 200 and 800 cents | [posting](app/payments.py) · [test_concurrent_postgres_spends](tests/test_posting.py) |
| Repeat the same five requests with one shared key | Commit a single transfer | All five returned the same ID, four marked replayed. Four ledger legs existed in total, including the initial deposit | [posting](app/payments.py) · [same concurrency test](tests/test_posting.py) |
| Let a browser transfer succeed, then discard the response before it reaches the UI | Retry with the original key and typed destination | One $5 transfer in history and exactly 500 cents at the recipient after retry | [Operation](frontend/src/Finance.tsx) · [lost confirmation scenario](frontend/e2e/demo.spec.ts) |
| Fail the ledger insert after tentative balance updates | Roll back partial work and retain a rejection event | HTTP 503. Original 300-cent deposit and two entries remained. A rejected `posting_failed` event persisted | [submit and reject](app/payments.py) · [test_rollback_on_second_stage_failure](tests/test_posting.py) |
| Update a posted leg, change a balance alone or insert a transaction without legs | Database guards reject invalid state | All three raised integrity errors. The previously committed account and posting remained intact | [migration 0002](migrations/versions/0002_posting_guards.py) · [test_commit_guards](tests/test_posting.py) |
| As a second user, read or spend another user's account, then receive a legitimate transfer | Scope reads and debits by authenticated owner | Unauthorized reads and debits returned 404. A permitted incoming transfer appeared in recipient history | [repository](app/repository.py) · [test_cross_user_access_and_no_cookie_only_writes](tests/test_posting.py) |
| Make two ordinary transfers followed by a third and fourth within the window | Trigger on the third, retain evidence, suppress repeated matches | No early alert. One medium 45-point alert linked to the third transfer with three contributing events | [detect](app/detection.py) · [test_ordinary_activity_then_burst_and_dedup](tests/test_security.py) |
| Deposit 600,000 cents and immediately move 500,000 cents | Combine size and rapid outflow evidence | Both rules fired. Score capped at 100, critical. Transfer and alert creation shared a correlation ID | [detect](app/detection.py) · [test_amount_and_outflow_scores_and_evidence](tests/test_security.py) |
| Submit failed logins, denied lookups, exact repeats and a conflicting payment key | Preserve events without raw credentials and suppress repeated alerts | Four rule categories appeared. Both replay events remained. Username, passphrase and key were absent from the response | [audit](app/audit.py) · [test_auth_denials_audit_and_replay](tests/test_security.py) |
| Request another customer's linked and unrelated records as an analyst | Permit only the case-linked ledger and keep the report private | The linked ledger returned ±750,000 cents. Unrelated and direct reads returned 404. The customer received 403 for the case. The mocked compatible report was saved without changing balances | [security](app/security.py) · [test_analyst_can_only_review_a_customers_linked_posting](tests/test_security.py) |
| Add instructions to unused fields and supply unknown evidence IDs or markup in output | Minimize inputs and reject unsupported output | Mock transport saw no injected instructions or secrets. Fabricated references, malformed JSON, stray fields and markup were rejected | [investigation](app/investigation.py) · [provider and malformed-output tests](tests/test_security.py) |
| Simulate read timeouts, a rate limit followed by an oversized response, missing credentials and session revocation | Limit retries, preserve financial access and reauthorize before storage | Two timeout attempts. Size guard rejected the oversized retry. Missing provider returned 503 with no report. Revoked session returned 401 and saved nothing | [provider boundary](app/investigation.py) · [failure and revocation tests](tests/test_security.py) |
| Send invalid UTF-8, UTF-16/32 JSON, non-finite values, invalid names and 4,097 bytes over real HTTP | Return controlled client errors and reject an untrusted Host | Received the expected 400, 413 or 422 with safe details. Host rejection returned 400. No 500 occurred in the tested inputs | [middleware](app/middleware.py) · [live smoke](scripts/smoke_test.py) |

## Evidence and limits

The [hosted browser test](frontend/e2e/hosted.spec.ts) captured the [public entry screen](docs/hosted-entry.png) over local HTTPS. The [local browser test](frontend/e2e/demo.spec.ts) captured [Overview](docs/overview.png), [Operations](docs/operations.png) and [Investigation](docs/investigation.png) after loading real responses. The walkthrough used a $12.50 ordinary transfer followed by a flagged $7,500 transfer, a manual status change and a persisted, explicitly labeled demo investigation. This is a functional check with synthetic data. No inference about real-world fraud detection effectiveness follows from it.
