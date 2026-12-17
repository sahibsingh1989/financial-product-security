# Learning Meridian by tracing a payment

Start with one question. **If a browser loses the response after a $12.50 transfer, how can the customer retry safely and how can an analyst verify what happened?**

Use a disposable local demo from the [README](README.md#run-locally). Keep the browser, your editor and the [verification record](VERIFICATION.md) open. All amounts here are simulated.

## 1. From a button to an HTTP request

Open [frontend/src/Finance.tsx](frontend/src/Finance.tsx). Find `Operation`, then its `submit` function. The form holds the amount as text so it can distinguish an empty input from a valid amount. For `12.50`, it splits the dollars and cents and computes `12 * 100 + 50 = 1250`. Extra decimal places are rejected. Display code later formats cents as currency.

The first submit creates an idempotency key with `crypto.randomUUID()`. The React ref keeps it across renders. The [API client](frontend/src/api.ts) sends JSON to the same origin, so the browser supplies its HttpOnly session cookie automatically. Here is the shape of a transfer using the two seeded account IDs.

```http
POST /transfers HTTP/1.1
Content-Type: application/json
X-Requested-With: Meridian
Idempotency-Key: example-transfer-001

{
  "source_id": "acc_103f0a9481bf48179e966d906b4a4821",
  "destination_id": "acc_103f0a9481bf48179e966d906b4a7092",
  "amount_cents": 1250
}
```

The browser also supplies a cookie, omitted here. The example key is for studying the request. Generate a unique key for each new instruction.

REST-style APIs expose resources through URLs and use HTTP methods to describe an operation. `GET /transactions` reads a collection. `GET /transactions/{id}` reads one posting and its ledger. `POST /transfers` creates a posting. `PATCH /security/alerts/{id}` changes one field on an existing alert. An HTTP status describes the outcome. Read the body for the resource or safe error detail.

**Try it.** Open the browser Network panel, make one ordinary transfer, then inspect only the method, path, amount and HTTP status. Find the subsequent account and history reads. Avoid screenshots of request cookies. Explain why the total across both of your accounts stays constant.

## 2. What FastAPI and Python do

[app/main.py](app/main.py) builds the application in `create_app`. The route decorator above a Python function tells FastAPI which request should invoke it. The payments router in [app/payments.py](app/payments.py) maps `POST /transfers` to `transfer`.

Follow the arguments to that function.

| Argument | Its source and purpose |
| --- | --- |
| `body: Transfer` | A Pydantic model built from JSON. The model requires valid account reference shapes and strict positive integer cents |
| `user: Actor` | FastAPI calls the authentication dependency to resolve the current user |
| `db: DB` | The session dependency supplies a SQLAlchemy session for the request |
| `key: Key` | The validated `Idempotency-Key` HTTP header |

Python type annotations describe data. FastAPI and Pydantic use those annotations to validate requests at runtime. TypeScript checks the client during a build, but anyone can call the server independently. This is why `StrictInt` at the server rejects strings, floating point values and booleans even if the form would never send them.

Before the route runs, [BodyLimitMiddleware](app/middleware.py) receives chunks from the ASGI server. It counts actual bytes and rejects bodies above 4,096 bytes. It explicitly decodes UTF-8 and checks JSON syntax. [The error handler](app/main.py) avoids returning raw input, including malicious field names.

**Exercise.** Read `test_asgi_chunk_limit_without_trusting_length` in [test_hardening.py](tests/test_hardening.py). Predict the outcome when the declared length is one byte and the actual chunks total 4,097. Run the test. Explain why trusting the declared length would miss the problem.

## 3. Identity, ownership and privilege

Authentication answers **Who is making this request?** Authorization answers **May that person perform this operation on this resource?**

In [app/auth.py](app/auth.py), `register` hashes a password with Argon2id. `login` verifies a candidate using the stored hash, with a dummy hash for unknown users. `issue` creates an unpredictable session token and sets a cookie. The database stores a digest and expiry. `current` looks up the digest, checks expiration and resolves the user. Logout deletes the database session. This design supports revocation at the cost of a database lookup.

The browser write header protects against ordinary cross-origin form submissions. It is public and cannot prove identity. A customer with a valid session still cannot debit another user's account.

Find `repository.get` in [app/repository.py](app/repository.py). Its query combines the requested account ID and the authenticated user ID. Guessing or receiving another account's UUID does not satisfy that second condition. The `owner` string is an account label. The foreign key `user_id` determines ownership.

Now compare `history` in [payments.py](app/payments.py) with `linked_ledger` in [security.py](app/security.py). The first permits a participant to inspect a posting. The second lets an authorized reviewer inspect only a posting linked to the selected case. The administrator can also run `reconcile`.

**Exercise.** Read `test_analyst_can_only_review_a_customers_linked_posting` in [test_security.py](tests/test_security.py). Draw three rows for an analyst, a customer who made the transfer and an unrelated customer. Predict who can read the source account, the ordinary transaction URL and the investigation. Explain the difference between a 403 for an unauthorized role and a 404 for an unavailable resource.

## 4. PostgreSQL, SQLAlchemy and Alembic

PostgreSQL stores durable rows and enforces constraints. SQLAlchemy maps Python objects to those rows. [app/db.py](app/db.py) defines the mapping. A `Wallet` object maps to `accounts`, a `Payment` maps to `transactions`, and an `Entry` maps to `ledger_entries`. Each has an ID. A foreign key requires a referenced row to exist.

The session tracks pending changes. `db.add` schedules an object for persistence. `db.flush()` sends pending SQL within the current database transaction. This can allocate IDs and expose constraint errors before commit. `db.commit()` makes the whole transaction durable, subject to database checks. `db.rollback()` discards uncommitted work. A SQLAlchemy session and a user's login session are different objects with different lifetimes.

[Alembic](migrations/env.py) records which schema revision a database has applied. [0001](migrations/versions/0001_financial_platform_records.py) creates the tables, keys and indexes. [0002](migrations/versions/0002_posting_guards.py) inserts the funding account and adds PostgreSQL trigger functions. A model change alone does not alter an existing database.

```sh
python -m alembic current
python -m alembic history
python -m alembic check
```

The current head is `0002`. Schema comparison checks supported metadata differences. Custom trigger behavior needs direct tests. See `test_commit_guards` in [test_posting.py](tests/test_posting.py).

**Exercise.** In a scratch branch, add a nullable internal field to a model. Run `python -m alembic revision --autogenerate -m "practice field"` against a disposable database. Read both generated directions before applying anything. Identify which changes require manually written SQL. Keep this exercise out of the main project.

## 5. Double entry and atomicity

Imagine an empty account A and reserve B. Deposit $20 into A, then move $12.50 into B. Work entirely in cents.

| Posting | System funding | Account A | Account B | Sum of changes |
| --- | ---: | ---: | ---: | ---: |
| Deposit | −2,000 | +2,000 | 0 | 0 |
| Transfer | 0 | −1,250 | +1,250 | 0 |
| Final balance | −2,000 | 750 | 1,250 | 0 |

The system funding row supplies the other side of simulated deposits. Its balance may be negative. Customer balances cannot be negative. Each individual posting has two entries whose signed changes sum to zero. The project uses a simplified signed USD ledger. A commercial general ledger would also model account classifications and additional accounting policies.

Two checks matter. First, each posting must have the correct amount on the correct accounts. A balanced pair of 500-cent entries would still be wrong for a 1,250-cent transfer. Second, the cached balance for each account must equal the sum of all signed entries on that account.

Read `posting` and `submit` in [app/payments.py](app/payments.py). Find the debit, credit, payment, entries and call to `record`. They share one database transaction. The deferred triggers in [0002](migrations/versions/0002_posting_guards.py) inspect the final state at commit, after both entries exist. If a check fails, everything rolls back. The separate rejection event explains the failure without preserving a half-posted transaction.

**Read-only exercise.** In a PostgreSQL client connected to your synthetic database, ask the database to find mismatches. Both queries should return zero rows on a healthy fixture.

```sql
SELECT transaction_id, COUNT(*) AS legs, SUM(change_cents) AS net
FROM ledger_entries
GROUP BY transaction_id
HAVING COUNT(*) <> 2 OR SUM(change_cents) <> 0;

SELECT a.id, a.balance_cents, COALESCE(SUM(e.change_cents), 0) AS ledger_total
FROM accounts a
LEFT JOIN ledger_entries e ON e.account_id = a.id
GROUP BY a.id, a.balance_cents
HAVING a.balance_cents <> COALESCE(SUM(e.change_cents), 0);
```

The first query checks cardinality and net changes. Inspect `verified_posting` to see how the actual guard also matches each leg to its expected account and amount.

## 6. Two different ways money could move twice

### Two intentional requests compete for the same funds

A customer has 1,000 cents. Five clients submit different 800-cent transfers. If each reads the same old balance before any commit, each could decide the payment is affordable.

`posting` first locks the actor's row, then selects both accounts in a consistent order with row locks. A competing writer waits. When the next request sees the committed state, only 200 cents remain. The funds check fails. Consistent account ordering reduces deadlock risk in opposite-direction transfers. Per-actor serialization also limits throughput. Deposits share the funding row, another point of contention.

### One instruction reaches the server twice

Suppose the database commits a transfer and then the response is lost. A new key would look like a second instruction. Reusing the same key lets the server recognize the first posting. The database has a uniqueness constraint on actor and key digest. An identical payload returns the prior result with `replayed: true`. Reusing the key for changed instructions returns 409. Only successful postings bind a key.

The retry form keeps the key and recipient while the outcome is uncertain. It disables edits and offers **Retry same request**. A refresh loses this in-memory retry state. Check history before starting a new payment after closing the dialog.

**Exercise.** Run the tests below and explain the different response patterns.

```sh
python -m pytest -q tests/test_posting.py -k concurrent_postgres_spends
python -m pytest -q tests/test_posting.py -k rollback_on_second_stage_failure
```

Look for `Barrier(5)` in [the concurrency test](tests/test_posting.py). The barrier starts five independent clients together. In the shared-key scenario all receive one posting ID. In the distinct-key scenario one succeeds and four receive a conflict. Then read [the lost-confirmation browser test](frontend/e2e/demo.spec.ts). It deliberately lets the server finish before discarding the response.

## 7. How an event becomes a case

An **event** records something that happened. An **alert** groups evidence when a rule fires. An **investigation** is a saved advisory report requested by an authorized human.

[app/audit.py](app/audit.py) creates a correlation ID per request and stores only selected structured fields. `record` takes a transaction-scoped advisory lock for watched subjects before assigning a current event timestamp. This keeps competing observations for the same subject in order. `reject` rolls back first, commits a rejection event separately and raises the HTTP error.

Walk through `detect` in [app/detection.py](app/detection.py). It considers the current event and earlier events for the same subject within the configured window. The third rapid transfer has two earlier supporting events. A fourth matching transfer within the same window is still audited even if it does not need a new alert.

Use the default 60-second window. A deposit of 600,000 cents followed by an outgoing transfer of 500,000 cents meets both the size threshold and the 80% outflow threshold. The transfer receives 70 + 55 points, capped at 100. That makes it critical. A scheduled treasury movement can produce the same pattern. A score expresses review priority.

**Exercise.** Run `python -m pytest -q tests/test_security.py -k "burst or outflow"`. On a scratch branch, use a test-specific `Settings(burst_count=4)` and design a test that requires four transfers. Include a fifth transfer to check deduplication and verify the underlying event count.

## 8. What the AI assistant can and cannot do

Start at `CaseView` in [Security.tsx](frontend/src/Security.tsx). The **Run investigation** button requests `POST /security/alerts/{id}/investigate`. Follow the server functions in order.

1. [security.investigate](app/security.py) checks reviewer privileges, loads the alert and calls `evidence` for the linked events and postings.
2. [investigation.minimize](app/investigation.py) constructs an allowlist of typed, relevant fields. It omits names, free-form text, passwords, keys and raw logs. An injected instruction in a transaction description never needs to enter the prompt.
3. The server records the start and commits before contacting the provider. A slow network call should not hold financial locks.
4. `demonstration` produces deterministic JSON without a model. `compatible` is the optional HTTPS adapter. It separates instructions from serialized data, limits context and response size, sets timeouts and bounds retries.
5. `Report` and `Finding` define a strict Pydantic contract. `validate` checks that every evidence reference belongs to the supplied event and transaction IDs. Invented or missing citations fail.
6. The server reloads authorization, saves the validated report with its origin and records completion. `Output` renders text. The model never receives a transaction tool, permission editor or status-change command.

A correct reference can still accompany a wrong conclusion. Compare the cited records with every claim and look for an alternative explanation. The demo shows the workflow without making claims about model quality.

**Exercise.** In [test_security.py](tests/test_security.py), read `test_provider_minimization_and_validated_success` and `test_malformed_and_fabricated_provider_output`. Compare excluding untrusted input before a request with validating untrusted output afterward. Run `python -m pytest -q tests/test_security.py -k "provider or revoked"`. Predict which cases return 503, which return 401, and why a payment can still succeed during an AI outage.

## 9. How the dashboard stays connected

[main.tsx](frontend/src/main.tsx) restores identity with `/auth/me`. `Dashboard.refresh` loads owned accounts, participant history and, for reviewers, the security overview. A successful posting refreshes these collections and opens a matching new alert. The server remains the authority even if a user edits their URL or client-side state.

[Volume.tsx](frontend/src/Volume.tsx) groups actual postings by local calendar day. A transfer inside your own accounts adds to volume while total balance remains constant. The graph uses a smoothed line between daily totals. Use the point values for precise amounts. [Security.tsx](frontend/src/Security.tsx) filters the returned data, renders event identifiers and keeps report generation separate from manual status changes. The timeline uses the latest 100 events and the overview returns the latest 50 reports.

**Debugging exercise.** If an alert does not appear, check the transfer response and its posting ID, refresh the overview, examine the rule threshold, review the recent window and look for an existing alert. If the status is 403, examine identity, role and the write header before looking at the chart. Never copy the session cookie into a bug report.

## 10. How the application is packaged and checked

[Dockerfile](Dockerfile) builds the React application in a Node stage, then copies its generated assets into a Python image. The application runs as a non-root operating system user. [Compose](compose.yaml) starts an internal PostgreSQL service and a web service, waits for database health and publishes the web port on loopback. [init.sql](scripts/init.sql) creates a login and databases on a fresh volume. [scripts/start.py](scripts/start.py) applies migrations, runs the gated seed and starts Uvicorn.

The [GitHub Actions workflow](.github/workflows/tests.yml) describes checks for a push or pull request. It installs locked dependencies, runs scanners, builds the frontend, starts the Compose stack, runs PostgreSQL and HTTP tests, then exercises the browser. It also builds the [public demo image](Dockerfile.demo) separately and runs the HTTPS [visitor tests](frontend/e2e/hosted.spec.ts) under a 512 MiB container limit. Cleanup removes the temporary container and Compose volume. Check the run for the specific commit before sharing a link.

The [hosted launcher](scripts/public_demo.py) starts its own disposable PostgreSQL server. [Visitor management](app/hosted.py) maps each cookie digest to a separate workspace. Trace the `after_begin` hook to see why the database search path must be selected again after each commit. The hosted image disables registration and external inference. The [launch checklist](docs/HOSTING.md) explains how to check the public URL.

**Exercise.** Explain why a green TypeScript build cannot establish transaction correctness, why a mocked provider cannot measure model accuracy, and why an in-memory database would be insufficient evidence for PostgreSQL locking. Use [VERIFICATION.md](VERIFICATION.md) to identify the check that addresses each question.

## Interview practice

**Why use integer cents?** Binary floating point cannot represent every decimal fraction exactly. Integer cents make the supported USD arithmetic exact within the chosen bounds. A multi-currency design would need currency-specific minor units and explicit rounding rules.

**Why keep both a balance and a ledger?** The balance makes reads simple. The ledger explains how it was reached. Updating both atomically and reconciling at commit protects consistency, at the cost of additional work when account histories grow.

**Why do you need both locks and idempotency?** Locks serialize conflicting state changes. Idempotency recognizes repeated delivery of one logical instruction. Different instructions can race, and one instruction can be retried long after a lock is released.

**What happens if the last ledger insert fails?** The transaction rolls back, so the earlier debit and credit cannot survive alone. A separate audit transaction records the failure when the database is available. A complete database outage needs another durable reporting mechanism.

**Does a UUID authorize an account read?** No. The query also requires the authenticated user's ID. The same principle applies to debit ownership, transaction participation and case-linked ledger access.

**Why an opaque cookie instead of a self-contained token?** A database-backed session can be revoked centrally. The tradeoff is a database lookup on protected requests and the need to clean up expired rows.

**What is the strongest defense against an injected log message?** Exclude arbitrary log text from the provider context. Also validate references, render output as text and give the provider no authority to act. Prompt wording alone is insufficient.

**What does the AI integration prove?** A real HTTP adapter can assemble minimized evidence, request a structured response and validate it under mocked transport. The working local demonstration uses a deterministic provider. External inference performance has not been measured.

**What would you improve before a production deployment?** Start with identity hardening, rate limits, separate runtime and migration credentials, case assignment, independent audit retention and tested recovery. Measure the funding-row contention and ledger-sum cost before changing the architecture.

**How would you explain the project in a minute?** Demonstrate the two transfers. Show the signed legs, rule score and cited event. Explain how a dropped response is retried, why the model cannot move funds, and which paths were verified locally. Finish with one tradeoff you would measure next.
