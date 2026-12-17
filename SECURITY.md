# Security model

Meridian is an educational simulation. Use synthetic data only. The local Compose stack has a shared analyst login and must stay on a trusted machine. Anyone with access to that demo can view its security activity. Never expose the development server through a tunnel or public proxy.

## Public demo

Use the [hosted profile](docs/HOSTING.md) for a disposable portfolio walkthrough. It runs one process and a loopback-only PostgreSQL cluster. The [launcher](scripts/public_demo.py) generates temporary database credentials and refuses externally supplied database URLs. Each visitor gets a new schema with synthetic accounts. Registration, password login, arbitrary account creation, API documentation and live model calls are disabled.

- [Visitor sessions](app/hosted.py) use a Secure, HttpOnly, SameSite Strict `__Host-meridian_demo` cookie. The default lifetime is 20 minutes, capped at 30. Reset and logout retire the prior workspace. A 30-second sweep and new starts clean up expired schemas after active requests finish. A restart discards all workspaces.
- Every visitor transaction sets a local schema search path. Authorization still checks the session, role and resource. The schema is selected from the server's session registry. A shared database owner and process remain trusted. This design is unsuitable for real customer isolation.
- The proxy must enforce HTTPS and preserve the public Host. The app accepts exact names only, defaults to Render's assigned hostname and rejects cross-site writes. It sends HSTS and disables browser access to the camera, microphone and location. Render health checks use `/ready`. Add any custom hostname to the explicit allowlist before routing it here.
- Per minute, the app allows 12 starts or resets and 900 requests across the process, excluding health probes. An active workspace gets 100 requests, including at most 25 writes. Capacity is 24 workspaces, with at most six per IPv4 address or IPv6 /64. The app keeps a keyed network digest in memory. On Render it uses the [last address appended by the proxy](https://render.com/articles/how-to-proxy-analytics-through-your-own-domain) solely for this limit. Elsewhere it ignores forwarding headers. Shared networks can hit the same limit. These controls cannot prevent distributed abuse or resource exhaustion.

The role table below describes the local application. A public demo visitor receives only the analyst role within their workspace.

## Who can do what

| Capability | Customer | Analyst | Administrator |
| --- | --- | --- | --- |
| Create accounts and see personal balances | Own only | Own only | Own only |
| Simulate a deposit or spend funds | Own destination for deposits, own source for transfers | Same | Same |
| Inspect transaction history and ledger | Participant only | Participant or case-linked ledger | Same as analyst |
| Review security events, update alerts, request and read reports | No | Yes | Yes |
| Run ledger reconciliation | No | No | Yes |

A valid destination may belong to another user. That gives the recipient access to the shared posting. The recipient gains no balance access to the sender's account. The case-specific ledger endpoint checks membership in the selected alert's evidence. An analyst cannot use it to open an unrelated transaction. There is no customer promotion endpoint. Registration always creates a customer. The seed creates a development analyst. Administrator access requires a trusted database operator and is covered in an isolated role test.

## Trust boundaries

### Browser to API

- [Authentication](app/auth.py) normalizes usernames and hashes 12–128 character passwords with Argon2id. Failed credential checks return the same error for unknown users and wrong passwords. Registration conflicts still reveal that a name is unavailable.
- A fresh random 32-byte token is issued on sign-in. Only its SHA-256 digest is stored. The `meridian_session` cookie is HttpOnly, SameSite Strict and Secure except in explicit development mode. Expiration is enforced in the database lookup, with a 60-minute default. Logout revokes the session. Credentials never go in the URL or browser local storage.
- All POST and PATCH handlers require `X-Requested-With: Meridian`. Ordinary cross-origin forms cannot supply it. The server has no CORS opt-in. This is a browser request guard. Authorization still comes from the session, role and resource relationship. A compromised same-origin script can make requests.
- [BodyLimitMiddleware](app/middleware.py) counts actual streamed bytes before parsing, up to 4,096. It enforces UTF-8, checks declared charsets and rejects malformed JSON, nonstandard numeric constants and deeply nested invalid documents. Invalid bytes return 400, oversize bodies 413 and invalid JSON or schema values 422. Validation omits submitted keys, values and raw exception contexts.
- [Account validation](app/models.py) rejects Unicode Cc, Cf and Cs categories before trimming. Labels must contain 1–100 characters after trimming. Some valid joiner-based names are excluded. Lookalike characters and normalization remain concerns. Labels never establish identity.
- Compose defaults to `127.0.0.1` and `localhost`. Native development also accepts the test client name `testserver` by default. Hosted mode rejects `testserver`. Automatic slash and www redirects are disabled. Account creation returns a relative Location. API responses use no-store, nosniff, a frame denial and a no-referrer policy. The dashboard index has a self-only default content policy with inline styles permitted. The separate interactive API docs use FastAPI's default external assets.
- Both launchers disable Uvicorn proxy parsing and access logs. The hosting provider can still retain request metadata. Edge traffic limits and operational monitoring remain the operator’s responsibility.

### API to PostgreSQL

[Posting](app/payments.py) checks ownership after locking accounts. UUID4 identifiers are opaque references. The key digest is unique per actor and stored only on committed postings. Positive bounded integer amounts, distinct sides and the funding-account exception are checked in the schema. The debit, credit, posting, event, rule matches and signed ledger entries commit together. [Deferred triggers](migrations/versions/0002_posting_guards.py) check exact counterparties and amounts, enforce balance agreement and reject updates and deletes to posted entries and transactions.

The audit stores event kind, outcome, time, request correlation ID and applicable actor, resource, posting and amount fields. Failed logins group by a digest of the normalized username. This is pseudonymous and potentially guessable. Passwords, raw idempotency keys, token values, owner labels and provider secrets do not belong in audit fields. Rejected operations roll back before a new audit write. Requests blocked by parsing middleware may never reach a handler. A database failure can prevent both the original write and its audit. A routine anonymous session probe is excluded.

Rules operate on individual actors or failed-login subjects. A PostgreSQL advisory lock orders matching evaluations for a subject. See [rule thresholds and severity](README.md#threat-model-and-investigation-boundary). The thresholds prioritize review and can produce false positives or miss patterns. There is no automatic account freeze or fraud disposition.

The Compose database is internal. The web process uses a non-superuser database owner, which also runs migrations. An owner can alter schema protections. These controls do not provide a tamper-proof journal against a privileged operator. Separate migration and runtime privileges, backups with restore tests, audit export, retention policies and operational monitoring remain deployment work.

### Analyst to optional model

[The investigation boundary](app/investigation.py) selects only server-defined rule and event types, outcomes, posting categories, scores, timestamps, integer amounts, USD and matching opaque evidence IDs. Account labels, usernames, free-form descriptions, credentials, account IDs and raw logs are excluded. The context has a 4,096-byte ceiling. Dates, amounts and record IDs can still be sensitive.

The default `demo` mode generates a labeled local report. The optional `compatible` adapter accepts an operator-configured HTTPS endpoint, uses a bearer credential from the backend environment, ignores inherited HTTP proxies and does not follow redirects. It requests JSON with at most 1,000 completion tokens. Connect timeout is 4 seconds, other HTTP timeouts are 12 seconds per operation. Network errors, timeouts and selected transient statuses permit one retry. These are operation timeouts, not a hard wall-clock budget. The client caps response data at 32 KiB and report text at 12,000 characters.

Instructions and serialized evidence are separate messages. The model receives no tools. Pydantic rejects unknown fields, malformed types, empty findings and invalid citations. Every citation must match a supplied event or transaction. Prose rejects record-ID prefixes, HTTP links, angle brackets and selected controls. React renders report text without inserting HTML. The session and role are checked again after the provider returns. Invalid output or a provider outage returns a generic 503 and saves no report. Model text can still misinterpret genuine evidence or suggest unsafe actions. Review the original records and never follow generated instructions automatically.

## Local secrets and publication

- Keep `.env`, database storage, virtual environments, browser profiles, logs, private files and scanner output out of Git. [The setup utility](scripts/configure_demo.py) creates random database credentials without printing or replacing them. Environment values remain visible to sufficiently privileged local and Docker users. Avoid sharing rendered Compose configuration.
- `APP_ENV=development` and `DEMO_MODE=true` are both required for shared development seed and demo access. Switching off the gate blocks existing demo sessions. Use a separate database before handling other data. Turning off the gate does not erase synthetic rows.
- Do not enable a live provider for an accessible demo. Any authorized analyst could initiate billable requests. Approve provider retention terms and outbound data first. Never place a key in a `VITE_` variable.
- [The workflow](.github/workflows/tests.yml) checks committed files for secret patterns and scans both dependency sets. A clean result cannot prove absence of secrets or vulnerabilities. Inspect the staged diff and history before publication. Revoke exposed credentials immediately if discovered.

## Remaining gaps and reporting

There is no MFA, account recovery, distributed rate limiting, independent security certification, production tenant isolation, production secrets service or external incident response integration. Persistent development session rows need a retention job. The application permits repeated manual reviews and does not attempt semantic verification of every generated sentence. Deploying it for customer data or financial operations would require a broader security and regulatory review.

Report reproducible concerns privately to the repository owner using a private reporting channel if available. Include the affected revision, redacted synthetic steps, expected behavior and observed impact. Never post real customer data, session cookies, keys or raw private logs in a public issue.
