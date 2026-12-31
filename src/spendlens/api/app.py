"""The SpendLens web API.

  GET  /health          is the API up (no key needed)
  POST /receipts        send one receipt photo or PDF, get the checked receipt back
  GET  /receipts        your receipts, newest first
  GET  /usage           how many receipts you can still send today
  GET  /spend/monthly   what you spent each month
  GET  /spend/by-kind   each month split by kind of spend: grocery apps, bills, shops, ...
  GET  /                the web app: a phone-friendly page that uses the routes above

Every request but /health needs "Authorization: Bearer <access key>"; the key says whose
receipts these are. The API's own pages at /docs are off unless SPENDLENS_DOCS=true. Run it
with `spendlens serve`.
"""

import mimetypes
import secrets
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles

from spendlens import __version__
from spendlens.api.reports import monthly_spend, spend_by_kind, summary, user_orders
from spendlens.api.settings import Settings
from spendlens.api.usage import reads_today, record_read
from spendlens.extract.land import land_one, landed_path, receipt_id_for
from spendlens.extract.receipt import MAX_BYTES, MEDIA_TYPES, read_receipt

bearer = HTTPBearer(auto_error=False)

STATIC = Path(__file__).parent / "static"
# Not every system knows this type, and phones want it to read the home-screen details.
mimetypes.add_type("application/manifest+json", ".webmanifest")
# The page loads only its own files and talks only to this API. /docs loads its own
# scripts from a CDN, so it is left out.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; "
        "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    # Once a browser has seen the site over https, it never uses plain http for it again.
    "Strict-Transport-Security": "max-age=31536000",
    # The page needs none of these, so no script on it can ask for them.
    "Permissions-Policy": "microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}

# How each kind of file starts. A file whose bytes don't match its name is turned away
# before it costs an AI call.
SIGNATURES = {
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".png": b"\x89PNG\r\n\x1a\n",
    ".pdf": b"%PDF-",
}


def create_app(
    settings: Settings | None = None,
    *,
    make_client: Callable | None = None,
    read: Callable = read_receipt,
) -> FastAPI:
    """The app. Tests pass their own settings and a fake reader; production reads the env."""
    settings = settings or Settings.from_env()
    docs = {} if settings.docs else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="SpendLens", version=__version__, **docs)
    app.state.settings = settings
    app.state.client = None

    def client():
        """One AI client for the app's lifetime, made on the first upload."""
        if app.state.client is None:
            if make_client is None:
                from spendlens.extract.receipt import make_client as default

                app.state.client = default()
            else:
                app.state.client = make_client()
        return app.state.client

    def current_user(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> str:
        if credentials is not None:
            for key, user in settings.access_keys.items():
                if secrets.compare_digest(credentials.credentials.encode(), key.encode()):
                    return user
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "a valid access key is needed",
            headers={"WWW-Authenticate": "Bearer"},
        )

    User = Annotated[str, Depends(current_user)]

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.post("/receipts", status_code=status.HTTP_201_CREATED)
    def upload_receipt(user: User, response: Response, file: Annotated[UploadFile, File()]):
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in MEDIA_TYPES:
            raise HTTPException(
                status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "send a jpg, png, webp or pdf"
            )
        data = file.file.read(MAX_BYTES + 1)
        if not data:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "the file is empty")
        if len(data) > MAX_BYTES:
            raise HTTPException(413, f"the file is over {MAX_BYTES / 1e6:.1f} MB")
        if not looks_like(data, suffix):
            raise HTTPException(
                status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"this file isn't a real {suffix} file"
            )

        receipt_id = receipt_id_for(data, user)
        path = settings.uploads_dir / user / f"{receipt_id}{suffix}"
        # A receipt already saved costs nothing. Anything else is a paid read, so it counts
        # against today's limits, also when the same file was refused before.
        if not landed_path(settings.landing_dir, receipt_id).exists():
            if reads_today(settings.usage_dir, user) >= settings.daily_uploads:
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    f"{settings.daily_uploads} receipts a day is the limit; try tomorrow",
                )
            if reads_today(settings.usage_dir) >= settings.daily_uploads_total:
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "SpendLens has read all the receipts it can today; try tomorrow",
                )
            record_read(settings.usage_dir, user)
        if not path.exists():
            save(path, data)

        try:
            outcome = land_one(
                client(),
                path,
                user_id=user,
                landing_dir=settings.landing_dir,
                quarantine_dir=settings.quarantine_dir,
                model=settings.model,
                read=read,
            )
        except Exception as error:
            if is_api_error(error):
                raise HTTPException(
                    status.HTTP_502_BAD_GATEWAY,
                    "the receipt reader is not available right now; try again in a minute",
                ) from error
            raise
        if outcome.status == "quarantined":
            raise HTTPException(
                422,
                f"this receipt doesn't add up, so it wasn't saved: {outcome.reason}",
            )
        body = {"status": outcome.status, "receipt": summary(outcome.order)}
        if outcome.status == "skipped":
            response.status_code = status.HTTP_200_OK  # seen before: nothing new was saved
        return body

    @app.get("/usage")
    def usage(user: User) -> dict:
        used = reads_today(settings.usage_dir, user)
        return {
            "used": used,
            "limit": settings.daily_uploads,
            "left": max(0, settings.daily_uploads - used),
        }

    @app.get("/receipts")
    def list_receipts(user: User) -> dict:
        orders = user_orders(settings.landing_dir, user)
        return {"receipts": [summary(order) for order in orders]}

    @app.get("/spend/monthly")
    def spend_monthly(user: User) -> dict:
        return {"months": monthly_spend(user_orders(settings.landing_dir, user))}

    @app.get("/spend/by-kind")
    def spend_kinds(user: User) -> dict:
        return {"kinds": spend_by_kind(user_orders(settings.landing_dir, user))}

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers.update(SECURITY_HEADERS)
        return response

    # Last, so the routes above come first: everything else is a file of the web app.
    app.mount("/", StaticFiles(directory=STATIC, html=True), name="web")

    return app


def looks_like(data: bytes, suffix: str) -> bool:
    """Do the file's first bytes match its name? A webp starts RIFF, then 4 bytes, then WEBP."""
    if suffix == ".webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return data.startswith(SIGNATURES[suffix])


def save(path: Path, data: bytes) -> None:
    """Write the file whole or not at all, so a half-written upload is never read."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(data)
    Path(handle.name).replace(path)


def is_api_error(error: Exception) -> bool:
    try:
        import anthropic
    except ImportError:
        return False
    return isinstance(error, anthropic.APIError)
