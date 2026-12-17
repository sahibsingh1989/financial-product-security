# Meridian

**AI-Assisted Financial Product Security & Transaction Platform · v0.2.0**

Meridian follows a simulated USD payment from a customer's request to its two ledger entries, then into an analyst's investigation. The same PostgreSQL transaction records the payment, its balance changes and the evidence behind any alert. A human can request a structured review and decide what to do next.

[Run locally](#run-locally) · [Host a demo](docs/HOSTING.md) · [Two-minute demo](#two-minute-demo) · [Security model](SECURITY.md) · [Verification](VERIFICATION.md) · [Learning guide](LEARNING_GUIDE.md)

![Financial overview with simulated account balances, transaction volume and posted activity](docs/overview.png)

Use synthetic data only. It has no banking connections, real money movement or validated fraud model. The default investigation provider is deterministic and makes no external model calls.

## Public demo

The [hosted walkthrough](docs/HOSTING.md) opens a fresh analyst workspace without a password. Simulate a $7,500 transfer, open its alert and compare the investigation with the ledger. Each browser session can reset its own data. Sessions expire after 20 minutes by default.

Only the [dedicated image](Dockerfile.demo) is designed for this disposable walkthrough. Keep the development server and the shared Compose demo on loopback.

## Run locally

Use a checkout containing v0.2.0, Python 3.12 and Docker with Compose. Run these commands from the repository root. The first starts a local configuration with randomly generated passwords and preserves an existing `.env`. The second builds the React client, starts PostgreSQL, applies migrations and seeds the explicitly enabled development demo.

```sh
python scripts/configure_demo.py
docker compose up --build --wait
```

Open [Meridian](http://127.0.0.1:8000) and choose **Open analyst demo**. The API and built frontend share one origin. Only the web port is published, on loopback. [API explorer](http://127.0.0.1:8000/docs) · [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)

```sh
docker compose ps
docker compose exec web python -m alembic current
docker compose exec web python -m alembic upgrade head
docker compose exec web python -m app.seed
docker compose down
```

The database lives in a named volume. Repeating the seed preserves existing activity. Keep `.env` with the volume. Changing an initialization password in the file does not change an existing database role. For a second, clean rehearsal, start with a separate Compose project name using `docker compose -p meridian-review up --build --wait` after stopping the first stack. Use the same `-p` option for subsequent commands.

The [original Compose workflow passed on GitHub](https://github.com/sahibsingh1989/financial-product-security/actions/runs/50023841003). Check the [workflow for your exact revision](https://github.com/sahibsingh1989/financial-product-security/actions/workflows/tests.yml) before publishing. See the [verification record](VERIFICATION.md).

### Native development

Use Python 3.12, Node.js 24 with npm, and PostgreSQL 17. Provision a login that owns two local databases, `meridian` and `meridian_test`, with permission to create schemas and functions. Use separate, disposable data for tests. These Bash commands use an existing PostgreSQL password file or another local libpq credential mechanism. Supply the matching database role and port for your own server. Keep passwords out of command history.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-lock.txt
npm --prefix frontend ci
npm --prefix frontend run build
export DATABASE_URL=postgresql+psycopg://meridian@127.0.0.1:5432/meridian
export TEST_DATABASE_URL=postgresql+psycopg://meridian@127.0.0.1:5432/meridian_test
export APP_ENV=development DEMO_MODE=true AI_PROVIDER=demo
python -m scripts.start
```

In PowerShell, use `.\.venv\Scripts\Activate.ps1`, `npm.cmd`, and assignments such as `$env:APP_ENV = "development"`. Native startup reads the process environment. Compose reads `.env`. To run the pieces separately use `python -m alembic upgrade head`, `python -m app.seed` and `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log`. For frontend work, run `npm --prefix frontend run dev` in a second terminal. The dev server proxies API requests to port 8000.

## Two-minute demo

Use a fresh seed and the supplied thresholds. Initial fixture amounts and relative dates are deterministic. Event IDs, credentials and absolute timestamps vary. Opening the demo signs in as the synthetic analyst Alex Morgan. There is no shared demo password.

1. **Overview** shows three accounts totaling **$58,883.00**, 37 postings and five initial alerts. Change the chart period or inspect a point with the arrow keys. Gross volume counts each visible posting once, including transfers between your own accounts.
2. Select **New transfer**, leave **Operating account** and **Treasury reserve** selected, enter `12.50` and confirm. Open the new row in **Recent activity**. Verify −$12.50 and +$12.50 with $0.00 net change. Close the dialog.
3. Choose **Simulate large transfer** and confirm **$7,500**. This posts a real entry in the simulation and opens the newly generated **Large transaction** alert. The $5,000 rule contributes 70 points, giving high severity. Extra activity within the same minute may trigger additional rules.
4. Expand the evidence event. Use **Ledger** to compare the transaction with the signed entries. Change the status to **Investigating**.
5. Choose **Run investigation**. The demo report cites the event and transaction. Compare its suggested checks with its stated uncertainty. Generating a report leaves balances and case status alone.
6. Visit **Operations**, **Event timeline** and **Investigations** to find the saved review. Use **Alerts** to filter by severity or status, or paste the full copied ID into search.

The screenshots below came from the browser test against seeded PostgreSQL data. The first overview predates the two new transfers. The operations and case views follow them.

![Operations dashboard with severity counts, flagged transfers and audit events](docs/operations.png)

![Investigation showing the source transaction, risk score, cited evidence and demo provider](docs/investigation.png)

## Architecture

```mermaid
flowchart LR
    B["React + TypeScript"] -->|"Same origin, HttpOnly cookie"| A["FastAPI + request validation"]
    A --> U["Session, ownership and role checks"]
    U --> P["Posting service"]
    P -->|"Actor and wallet locks"| D[("PostgreSQL 17")]
    P --> E["Audit events and deterministic rules"]
    U --> E
    E -->|"Events and alerts"| D
    U --> S["Analyst case workspace"]
    S -->|"Read evidence"| D
    S --> M["Minimized context"]
    M --> T["Keyless demo"]
    M -.->|"Optional HTTPS"| L["Compatible LLM endpoint"]
    T --> V["Schema and citation validation"]
    L --> V
    V -->|"Recheck session, save report"| D
```

One FastAPI process serves the Vite build and synchronous API. SQLAlchemy manages transactions over psycopg. Alembic owns the schema and PostgreSQL triggers. The risk engine runs locally and never waits on a model. The analyst initiates the optional outbound request after the database transaction has closed.

| Repository path | What lives there |
| --- | --- |
| [app/main.py](app/main.py), [middleware.py](app/middleware.py), [models.py](app/models.py) | Application factory, trusted hosts, shared errors, body parsing and account schemas |
| [app/auth.py](app/auth.py), [config.py](app/config.py) | Registration, session lifecycle, roles and environment gates |
| [app/db.py](app/db.py), [repository.py](app/repository.py), [migrations/](migrations/) | Relational model, scoped account queries, initial schema and deferred integrity checks |
| [app/payments.py](app/payments.py), [seed.py](app/seed.py) | Idempotent deposits and transfers, history, ledger details and synthetic fixtures |
| [app/audit.py](app/audit.py), [detection.py](app/detection.py) | Structured events, rejection logging, time windows, scoring and deduplication |
| [app/security.py](app/security.py), [investigation.py](app/investigation.py) | Case review, administrator reconciliation, provider adapter and validation |
| [frontend/src/](frontend/src/) | Session and dashboard shell, finance views, volume chart, security workspace, API client and styles |
| [tests/](tests/), [frontend/e2e/](frontend/e2e/), [scripts/](scripts/) | PostgreSQL fixtures, API and browser tests, setup, smoke and scan utilities |
| [Dockerfile](Dockerfile), [compose.yaml](compose.yaml), [workflow](.github/workflows/tests.yml) | Multi-stage build, local services and CI |
| [app/hosted.py](app/hosted.py), [launcher](scripts/public_demo.py), [Dockerfile.demo](Dockerfile.demo), [render.yaml](render.yaml) | Temporary PostgreSQL cluster, per-session schemas, request limits and hosting configuration |
| [app/store.py](app/store.py) | Original process-local example retained for comparison. Runtime storage uses PostgreSQL. |

### Data model and transaction integrity

The eight application tables are `users`, `sessions`, `accounts`, `transactions`, `ledger_entries`, `security_events`, `security_alerts` and `investigations`. Foreign keys bind sessions and accounts to users, postings to the actor and accounts, and signed legs to postings. Alerts reference their triggering event, optionally an account and transaction, plus a bounded set of evidence IDs. Reports retain the analyst, provider, model, timestamp and validated JSON.

- **Amounts** use integer USD cents. The API accepts 1 through 100,000,000 cents per posting and caps a customer balance at 9,000,000,000,000 cents. The `owner` label is descriptive. The authenticated user ID controls access.
- **Concurrency** uses an actor row lock for the idempotency decision, then locks both account rows in ID order before checking funds. Unrelated users can still contend on the shared simulated funding account.
- **Idempotency** uses a unique actor and key digest. A successful repeat returns the original transaction with `replayed: true`. Changing the amount, destination or source under that key returns 409. Rejected attempts do not reserve a key. Keep the retry dialog open if the confirmation is lost.
- **Double entry** subtracts from the source and adds to the destination. Deposits debit `system_funding`, the only account allowed a negative balance. Deferred triggers require the exact two opposite legs and check each touched balance against the sum of its ledger. Posted transactions and ledger entries reject ordinary updates and deletes.
- **Rollback** discards partial financial work. A separate transaction records recognized business rejections and posting failures when the database is available. A full database outage can also prevent audit writes.

### Threat model and investigation boundary

Customers may supply arbitrary IDs, replay requests or send conflicting instructions concurrently. A browser may submit malformed or cross-origin requests. The database operator and application host are trusted. The optional model endpoint is a separate disclosure boundary. Its output is untrusted.

The service uses Argon2id password hashes, expiring opaque sessions stored as digests, ownership checks and distinct analyst and administrator gates. Non-UTF-8 input, invalid JSON, unsafe name characters and oversized bodies are rejected without echoing their contents. The API disables slash redirects, restricts Host values and returns relative account locations. See [SECURITY.md](SECURITY.md) for the role matrix, controls and remaining risks.

**Default detection rules** use a 60-second window. Scores add up to a maximum of 100. Low is below 40, medium starts at 40, high at 65 and critical at 90. These are review priorities with no calibrated probability interpretation.

| Rule | Default condition | Points |
| --- | --- | ---: |
| Large amount | Deposit or transfer of at least $5,000 | 70 |
| Rapid transfers | Third transfer by one actor in the window | 45 |
| Failed logins | Third failure for one normalized username digest | 55 |
| Repeated denials | Third denied account or transaction lookup by one actor | 65 |
| Fast outflow | Outgoing transfer at least 80% of that account's latest in-window deposit | 55 |
| Replay / key conflict | Successful instruction repeated / changed under its existing key | 25 / 50 |

Repeated matches with the same subject and rule list are suppressed within the window. Replay and conflict suppression also uses the payment ID. Large postings remain individually reviewable. The audit retains repeated events. Configure thresholds with [the environment example](.env.example).

**Provider choice** defaults to `AI_PROVIDER=demo`. The hosted demo allows only this labeled deterministic report. For private use, an operator can explicitly configure `AI_PROVIDER=compatible`, a complete HTTPS chat-completions endpoint in `AI_URL`, `AI_MODEL` and a server-only `AI_API_KEY`. This mode can transmit data and incur charges. The demo requires none of those credentials. Use an approved provider that accepts JSON-object mode and `max_tokens`. Never place secrets in a frontend variable.

Only allowlisted rule names, scores, categories, timestamps, amounts, currency and opaque evidence IDs enter the context. The adapter caps context at 4,096 bytes, requests at most 1,000 output tokens, allows two total attempts on transient failure and bounds the response size. Pydantic checks the report and verifies every citation against supplied evidence. The server rechecks session and privilege before saving. A failed review returns 503 and leaves the evidence accessible for manual review. A human controls case status. Neither provider has access to financial tools.

## HTTP API

The table describes the local API. Hosted mode disables registration, password sign-in, account creation and interactive API documentation. `GET /ready` checks the hosted database. Hosted capacity limits can return 429 with `Retry-After`.

Use UTF-8 JSON, keep the session cookie, and set `X-Requested-With: Meridian` on every write. Deposits and transfers also require an `Idempotency-Key` of 8–128 letters, digits or `_ . : -` characters. Generate a fresh random key for each new instruction. The [interactive schema](http://127.0.0.1:8000/docs) describes the headers and errors.

| Method and route | Scope and result |
| --- | --- |
| `GET /health`, `GET /config` | Public process liveness and non-secret UI settings |
| `POST /auth/register`, `POST /auth/login` | Username and password. Sets a session cookie. Registration creates a customer and returns 201 |
| `POST /auth/demo` | Shared analyst with explicit development opt-in, or a fresh isolated analyst in hosted mode |
| `GET /auth/me`, `POST /auth/logout` | Current identity or revoke the current session with 204 |
| `POST /accounts`, `GET /accounts` | Create with `owner` and `currency: "USD"`, returning 201 plus `Location`, or list owned accounts |
| `GET /accounts/{id}`, `GET /accounts/{id}/balance` | Owner only |
| `POST /deposits`, `POST /transfers` | `amount_cents` and `destination_id`, plus `source_id` for transfers. Returns the posting and replay flag |
| `GET /transactions`, `GET /transactions/{id}` | Participant history or transaction plus both signed entries |
| `GET /security/overview` | Analyst or admin. Alerts, last 100 events and last 50 reports |
| `GET /security/alerts/{id}`, `PATCH /security/alerts/{id}` | Evidence and reports, or set `status` to `open`, `investigating` or `resolved` |
| `GET /security/alerts/{id}/transactions/{payment_id}` | Analyst or admin. Ledger for a transaction in that case only |
| `POST /security/alerts/{id}/investigate` | Analyst or admin. Save an advisory report and return 201 |
| `POST /security/reconcile` | Admin only. Compare account balances with ledger sums and record the check |

Expect 400 for bad encoding or Host, 401 for a missing or expired session or invalid login, 403 for a failed role or write-header check, 404 for an unavailable resource, 409 for state conflicts, 413 above 4,096 bytes, 422 for malformed or invalid input and 503 for service failures.

## Tests and next steps

**Local result on December 17, 2026** — 125 pytest cases and five Playwright browser scenarios passed, including two over HTTPS in hosted mode. The optimized live HTTP smoke test, migration checks, TypeScript/Vite build, Ruff, Bandit, package consistency, dependency audits and tracked-file scan passed. [VERIFICATION.md](VERIFICATION.md) gives the reproduction commands, observed outcomes and exclusions.

```sh
docker compose exec web python -m pytest -q -p no:cacheprovider
docker compose exec web python -m alembic check
docker compose exec web python -O scripts/smoke_test.py
```

The smoke test adds a synthetic customer to the development database. Browser tests post funds and change case state. Use a disposable demo for those tests. The pytest fixtures use an isolated schema in a separate database ending in `_test`.

Current tradeoffs include a shared local demo identity, broad analyst visibility inside each workspace, unpaginated account and transaction lists, a single simulated funding account, and synchronous model requests. Future work includes tighter case assignment, MFA, stronger abuse controls, isolated migration credentials, tamper-resistant audit export, pagination, reversal workflows and measured model evaluation. See the [learning guide](LEARNING_GUIDE.md) for exercises and design tradeoffs.

[MIT license](LICENSE)
