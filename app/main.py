from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse

from app import auth, hosted, payments, repository, security
from app.audit import record
from app.auth import DB, Actor
from app.config import Settings
from app.db import connect
from app.middleware import BodyLimitMiddleware
from app.models import Account, AccountBalance, AccountCreate, ErrorResponse


class LedgerAPI(FastAPI):
    """Describe the cookie and browser-header checks performed by dependencies."""

    def openapi(self):
        if self.openapi_schema:
            return self.openapi_schema
        schema = super().openapi()
        schema["components"]["securitySchemes"] = {
            "Session": {"type": "apiKey", "in": "cookie", "name": auth.COOKIE}
        }
        public = {"/auth/register", "/auth/login", "/auth/demo", "/health", "/config"}
        for path, methods in schema["paths"].items():
            for method, operation in methods.items():
                responses = operation["responses"]
                errors = {}
                if path not in public:
                    operation["security"] = [{"Session": []}]
                    errors["401"] = "Missing or expired session."
                if method in {"post", "patch"}:
                    operation.setdefault("parameters", []).append(
                        {
                            "name": "X-Requested-With",
                            "in": "header",
                            "required": True,
                            "schema": {
                                "type": "string",
                                "enum": ["Meridian"],
                                "default": "Meridian",
                            },
                        }
                    )
                    errors["403"] = "Missing or incorrect browser write header."
                if path.startswith("/security/"):
                    errors["403"] = (
                        "Insufficient privileges or missing browser write header."
                    )
                if "{" in path or path in {"/deposits", "/transfers", "/auth/demo"}:
                    errors["404"] = "Resource unavailable."
                if path == "/auth/login":
                    errors["401"] = "Invalid credentials."
                if path in {"/deposits", "/transfers", "/auth/register"}:
                    errors["409"] = "Request conflicts with existing state."
                if path not in {"/health", "/config"}:
                    errors["503"] = "Database or investigation provider unavailable."
                for code, description in errors.items():
                    responses.setdefault(
                        code,
                        {
                            "description": description,
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "$ref": "#/components/schemas/ErrorResponse"
                                    }
                                }
                            },
                        },
                    )
        return schema


def create_app(*, sessions=None, settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.load()
    application = LedgerAPI(
        lifespan=hosted.lifespan,
        openapi_url=None if settings.hosted else "/openapi.json",
        title="Financial Product Security API",
        version="0.2.0",
        description="Simulated USD ledger. Sign in for a session cookie. Send X-Requested-With: Meridian on writes.",
        redirect_slashes=False,
        responses={
            400: {
                "model": ErrorResponse,
                "description": "Invalid request encoding (JSON), or untrusted Host (plain text).",
                "content": {
                    "text/plain": {
                        "schema": {"type": "string"},
                        "example": "Invalid host header",
                    }
                },
            },
            413: {
                "model": ErrorResponse,
                "description": "Request body exceeds 4096 bytes.",
                "content": {
                    "application/json": {
                        "example": {"detail": "Request body too large"}
                    }
                },
            },
            422: {
                "model": ErrorResponse,
                "description": "Malformed JSON or invalid input; submitted input is never included.",
                "content": {
                    "application/json": {"example": {"detail": "Invalid request body"}}
                },
            },
        },
    )
    application.state.sessions = (
        sessions
        if sessions is not None
        else sessionmaker(connect(), expire_on_commit=False)
    )
    application.state.settings = settings
    application.include_router(auth.router)
    if settings.hosted:
        application.state.visitors = hosted.Visitors(
            application.state.sessions, settings
        )

        @application.post("/auth/demo")
        def visitor(request: Request, response: Response):
            return application.state.visitors.start(request, response)

        @application.get("/ready")
        def ready():
            with application.state.sessions() as db:
                db.execute(text("SELECT 1"))
            return {"status": "ready"}
    else:
        application.include_router(auth.credentials_router)
    application.include_router(payments.router)
    application.include_router(security.router)
    static = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if (static / "assets").is_dir():
        application.mount(
            "/assets", StaticFiles(directory=static / "assets"), name="assets"
        )

        @application.get("/", include_in_schema=False)
        def index():
            return FileResponse(static / "index.html")

    @application.get("/config", tags=["Environment"])
    def config(request: Request):
        settings = application.state.settings
        return {
            "demo": settings.demo or settings.hosted,
            "hosted": settings.hosted,
            "returning": settings.hosted
            and application.state.visitors.returning(request),
            "session_minutes": settings.session_minutes,
            "provider": settings.provider,
            "large_cents": settings.large_cents,
        }

    @application.middleware("http")
    async def browser_headers(request: Request, call_next):
        response = None
        if settings.hosted:
            if request.method not in {"GET", "HEAD"} and (
                request.headers.get("X-Requested-With") != "Meridian"
                or request.headers.get("Sec-Fetch-Site") not in (None, "same-origin")
                or (
                    request.headers.get("origin") is not None
                    and request.headers["origin"]
                    != "https://" + request.headers["host"]
                )
            ):
                response = JSONResponse({"detail": "Request denied"}, status_code=403)
            elif request.url.path not in {
                "/health",
                "/ready",
            } and not application.state.visitors.allow(request):
                response = JSONResponse(
                    {"detail": hosted.RETRY},
                    status_code=429,
                    headers={"Retry-After": "60"},
                )
        if response is None:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if settings.hosted:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
            response.headers["Permissions-Policy"] = (
                "camera=(), microphone=(), geolocation=()"
            )
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        if request.url.path == "/":
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
            )
        return response

    @application.exception_handler(SQLAlchemyError)
    async def unavailable(request, error):
        return JSONResponse(status_code=503, content={"detail": "Database unavailable"})

    application.add_middleware(BodyLimitMiddleware)
    application.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=list(settings.allowed_hosts),
        www_redirect=False,
    )

    @application.exception_handler(RequestValidationError)
    def validation_error(_request: Request, _error):
        if _request.url.path in {"/deposits", "/transfers"} and (
            not settings.hosted or getattr(_request.state, "actor", None)
        ):
            with (
                application.state.visitors.scoped(_request)
                if settings.hosted
                else application.state.sessions()
            ) as audit:
                audit.info["settings"] = application.state.settings
                record(
                    audit,
                    "payment_invalid",
                    getattr(_request.state, "actor", None),
                    "rejected",
                )
                audit.commit()
        # Never serialize error input, user-controlled field names, or contexts.
        return JSONResponse(status_code=422, content={"detail": "Invalid request body"})

    @application.get("/accounts", response_model=list[Account])
    def list_accounts(user: Actor, db: DB):
        return repository.owned(db, user.id)

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.post(
        "/accounts",
        response_model=Account,
        status_code=status.HTTP_201_CREATED,
        responses={
            201: {
                "description": "Account created with zero balance.",
                "headers": {
                    "Location": {
                        "description": "Relative URL of the created account.",
                        "schema": {
                            "type": "string",
                            "example": "/accounts/acc_0123456789ab4def8123456789abcdef",
                        },
                    }
                },
            }
        },
    )
    def create_account(
        request: AccountCreate, response: Response, user: Actor, db: DB
    ) -> Account:
        if settings.hosted:
            raise HTTPException(403, "The public demo uses preset accounts.")
        account = repository.create(db, user.id, request)
        response.headers["Location"] = f"/accounts/{account.account_id}"
        return account

    @application.get(
        "/accounts/{account_id}",
        response_model=Account,
        responses={
            404: {
                "model": ErrorResponse,
                "description": "Account not found.",
                "content": {
                    "application/json": {"example": {"detail": "Account not found"}}
                },
            }
        },
    )
    def get_account(account_id: str, user: Actor, db: DB) -> Account:
        return repository.get(db, user.id, account_id)

    @application.get(
        "/accounts/{account_id}/balance",
        response_model=AccountBalance,
        responses={
            404: {
                "model": ErrorResponse,
                "description": "Account not found.",
                "content": {
                    "application/json": {"example": {"detail": "Account not found"}}
                },
            }
        },
    )
    def get_balance(account_id: str, user: Actor, db: DB) -> AccountBalance:
        account = repository.get(db, user.id, account_id)
        return AccountBalance(**account.model_dump(exclude={"owner"}))

    return application


app = create_app()
