"""The SpendLens web API.

  GET  /health          is the API up (no key needed)
  GET  /auth/options    which ways to sign in this server offers (no key needed)
  POST /auth/google     sign in with a Google sign-in credential, get a session token
  POST /auth/email/start   email a 6-digit sign-in code to an allowed address
  POST /auth/email/verify  trade that code for a session token
  POST /auth/join      ask the owner to be added to the list (no key needed)
  GET  /me              who the key or session token belongs to
  DELETE /me            delete your account: all your receipts, photos and budget
  POST /receipts        send one receipt photo or PDF, get the checked receipt back
  GET  /receipts        your receipts, newest first
  PATCH  /receipts/{id} change a receipt's kind of spend, like {"kind": "restaurant"}
  DELETE /receipts/{id} delete a receipt, its photo and any change to it
  GET  /usage           how many receipts you can still send today
  GET  /receipts.csv    your receipts as a CSV file, for Excel or Google Sheets
  GET  /spend/monthly   what you spent each month
  GET  /spend/by-kind   each month split by kind of spend: grocery apps, bills, shops, ...
  GET  /budget          your monthly budget and how much of it this month has used
  PUT  /budget          set your monthly budget, like {"monthly": "5000"}
  DELETE /budget        remove your monthly budget
  GET  /privacy         the privacy policy (no key needed)
  GET  /                the web app: a phone-friendly page that uses the routes above

Every other request needs "Authorization: Bearer <access key or session token>"; it says
whose receipts these are. The API's own pages at /docs are off unless SPENDLENS_DOCS=true. Run it
with `spendlens serve`.
"""

import html
import logging
import mimetypes
import re
import secrets
import tempfile
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from spendlens import __version__
from spendlens.api.account import delete_user_data, send_deleted_notice
from spendlens.api.auth import (
    EMAIL,
    Codes,
    normal_email,
    send_code_email,
    session_user,
    sign_session,
    verify_google,
)
from spendlens.api.budget import (
    MAX_LIMIT,
    budget_status,
    load_limit,
    remove_limit,
    save_limit,
    this_month,
)
from spendlens.api.edits import forget, load_kinds, set_kind
from spendlens.api.join import JoinRequests, clean_name, send_join_request
from spendlens.api.reports import (
    monthly_spend,
    receipts_csv,
    spend_by_kind,
    summary,
    user_orders,
)
from spendlens.api.settings import Settings
from spendlens.api.usage import reads_today, record_read
from spendlens.contracts import Channel, EventEnvelope
from spendlens.extract.land import SOURCE, land_one, landed_path, receipt_id_for
from spendlens.extract.receipt import MAX_BYTES, MEDIA_TYPES, read_receipt

bearer = HTTPBearer(auto_error=False)
logger = logging.getLogger(__name__)

STATIC = Path(__file__).parent / "static"
PRIVACY = Path(__file__).parent / "privacy.html"
# Not every system knows this type, and phones want it to read the home-screen details.
mimetypes.add_type("application/manifest+json", ".webmanifest")
# The page loads only its own files and Google's sign-in button, and talks only to this
# API and Google's sign-in. /docs loads its own scripts from a CDN, so it is left out.
GOOGLE = "https://accounts.google.com/gsi/"
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; "
        "base-uri 'none'; frame-ancestors 'none'; form-action 'self'; "
        f"script-src 'self' {GOOGLE}client; frame-src {GOOGLE}; "
        f"connect-src 'self' {GOOGLE}; style-src 'self' {GOOGLE}style"
    ),
    "X-Content-Type-Options": "nosniff",
    # Other sites see only which site a request comes from, never the page or its details.
    # Google's sign-in needs that much to check the site is one of its allowed addresses.
    "Referrer-Policy": "strict-origin-when-cross-origin",
    # Once a browser has seen the site over https, it never uses plain http for it again.
    "Strict-Transport-Security": "max-age=31536000",
    # The page needs none of these, so no script on it can ask for them.
    "Permissions-Policy": "microphone=(), geolocation=(), payment=(), usb=()",
    # Google's sign-in opens a pop-up that has to report back to this page.
    "Cross-Origin-Opener-Policy": "same-origin-allow-popups",
}

# How each kind of file starts. A file whose bytes don't match its name is turned away
# before it costs an AI call.
SIGNATURES = {
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".png": b"\x89PNG\r\n\x1a\n",
    ".pdf": b"%PDF-",
}


# A receipt id is "rcpt_" and 24 hex digits. Checking it first keeps a request from
# naming any other file on the server.
RECEIPT_ID = re.compile(r"^rcpt_[0-9a-f]{24}$")


class KindChange(BaseModel):
    kind: Channel


class BudgetChange(BaseModel):
    monthly: Decimal = Field(gt=0, le=MAX_LIMIT, decimal_places=2)


class GoogleSignIn(BaseModel):
    credential: str


class EmailStart(BaseModel):
    email: str


class JoinRequest(BaseModel):
    email: str
    name: str = Field(default="", max_length=200)


class EmailVerify(BaseModel):
    email: str
    code: str


def create_app(
    settings: Settings | None = None,
    *,
    make_client: Callable | None = None,
    read: Callable = read_receipt,
    google: Callable = verify_google,
    send_email: Callable = send_code_email,
    send_join: Callable = send_join_request,
    send_deleted: Callable = send_deleted_notice,
) -> FastAPI:
    """The app. Tests pass their own settings and fakes; production reads the env."""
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

    # Everyone who may use the API: by access key or by an allowed email.
    known_users = set(settings.access_keys.values()) | set(settings.allowed_emails.values())
    codes = Codes(settings.signin_dir, settings.session_secret)
    joins = JoinRequests(settings.signin_dir, settings.session_secret)

    def current_user(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> str:
        if credentials is not None:
            # A session token only counts while its user is still allowed in.
            user = session_user(credentials.credentials, settings.session_secret)
            if user in known_users:
                return user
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

    def needs_sign_in() -> None:
        if not settings.sign_in:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "signing in is not set up here")

    def session_for(email: str) -> dict:
        user = settings.allowed_emails[email]
        return {"token": sign_session(user, settings.session_secret), "user": user}

    @app.get("/auth/options")
    def sign_in_options() -> dict:
        on = settings.sign_in
        return {
            "google_client_id": settings.google_client_id if on else "",
            "email": bool(on and settings.email_connection),
            "join": bool(on and settings.email_connection and settings.access_contact),
        }

    @app.post("/auth/google")
    def sign_in_with_google(body: GoogleSignIn) -> dict:
        needs_sign_in()
        if not settings.google_client_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Google sign-in is not set up here")
        email = google(body.credential, settings.google_client_id)
        if email is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Google couldn't confirm that")
        if email not in settings.allowed_emails:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "this Google account isn't on the list for this SpendLens; ask its owner",
            )
        return session_for(email)

    @app.post("/auth/email/start", status_code=status.HTTP_202_ACCEPTED)
    def email_a_code(body: EmailStart) -> dict:
        needs_sign_in()
        if not settings.email_connection:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "email codes are not set up here")
        email = normal_email(body.email)
        if not EMAIL.fullmatch(email):
            raise HTTPException(422, "that doesn't look like an email address")
        # The answer is the same for every address, so nobody can use this to find out who
        # is on the list. Only allowed addresses get a code.
        if email in settings.allowed_emails:
            code = codes.new_code(email)
            if code is not None:
                send_email(settings.email_connection, settings.email_sender, email, code)
        return {"sent": True}

    @app.post("/auth/join", status_code=status.HTTP_202_ACCEPTED)
    def ask_to_join(body: JoinRequest) -> dict:
        needs_sign_in()
        if not (settings.email_connection and settings.access_contact):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "asking to join is not set up here")
        email = normal_email(body.email)
        if not EMAIL.fullmatch(email):
            raise HTTPException(422, "that doesn't look like an email address")
        # The same answer whether or not the email is already on the list.
        if email not in settings.allowed_emails and joins.allow(email):
            send_join(
                settings.email_connection,
                settings.email_sender,
                settings.access_contact,
                email,
                clean_name(body.name),
            )
        return {"sent": True}

    @app.post("/auth/email/verify")
    def sign_in_with_code(body: EmailVerify) -> dict:
        needs_sign_in()
        email = normal_email(body.email)
        if email not in settings.allowed_emails or not codes.check(email, body.code):
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, "that code is wrong or has run out; ask for a new one"
            )
        return session_for(email)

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

    @app.get("/me")
    def me(user: User) -> dict:
        emails = [email for email, owner in settings.allowed_emails.items() if owner == user]
        return {"user": user, "email": emails[0] if emails else None}

    @app.delete("/me")
    def delete_account(user: User) -> dict:
        emails = [email for email, owner in settings.allowed_emails.items() if owner == user]
        deleted = delete_user_data(
            user=user,
            uploads_dir=settings.uploads_dir,
            landing_dir=settings.landing_dir,
            quarantine_dir=settings.quarantine_dir,
            edits_dir=settings.edits_dir,
            budgets_dir=settings.budgets_dir,
        )
        # The owner takes the email off the allow-list, so it can't sign in again. The data
        # is gone either way, so a failed email doesn't undo the answer.
        if settings.email_connection and settings.access_contact:
            try:
                send_deleted(
                    settings.email_connection,
                    settings.email_sender,
                    settings.access_contact,
                    user,
                    emails[0] if emails else "",
                )
            except Exception:
                logger.exception("could not email the owner about a deleted account")
        return {"deleted": deleted}

    @app.get("/usage")
    def usage(user: User) -> dict:
        used = reads_today(settings.usage_dir, user)
        return {
            "used": used,
            "limit": settings.daily_uploads,
            "left": max(0, settings.daily_uploads - used),
        }

    def orders_of(user: str):
        return user_orders(settings.landing_dir, user, load_kinds(settings.edits_dir, user))

    def own_receipt(user: str, receipt_id: str) -> Path:
        """The landed file of one of this user's receipts, or 404 for anything else."""
        if RECEIPT_ID.fullmatch(receipt_id):
            path = landed_path(settings.landing_dir, receipt_id)
            if (
                path.exists()
                and EventEnvelope.model_validate_json(path.read_text()).user_id == user
            ):
                return path
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such receipt")

    @app.get("/receipts")
    def list_receipts(user: User) -> dict:
        return {"receipts": [summary(order) for order in orders_of(user)]}

    @app.get("/receipts.csv")
    def download_receipts(user: User) -> Response:
        return Response(
            receipts_csv(orders_of(user)),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="spendlens-receipts.csv"'},
        )

    @app.patch("/receipts/{receipt_id}")
    def change_kind(user: User, receipt_id: str, change: KindChange) -> dict:
        own_receipt(user, receipt_id)
        set_kind(settings.edits_dir, user, receipt_id, change.kind.value)
        order = next(order for order in orders_of(user) if order.order_id == receipt_id)
        return {"receipt": summary(order)}

    @app.delete("/receipts/{receipt_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_receipt(user: User, receipt_id: str) -> Response:
        own_receipt(user, receipt_id).unlink()
        for photo in (settings.uploads_dir / user).glob(f"{receipt_id}.*"):
            photo.unlink()
        (settings.quarantine_dir / SOURCE / f"events-{receipt_id}.jsonl").unlink(missing_ok=True)
        forget(settings.edits_dir, user, receipt_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/spend/monthly")
    def spend_monthly(user: User) -> dict:
        return {"months": monthly_spend(orders_of(user))}

    @app.get("/spend/by-kind")
    def spend_kinds(user: User) -> dict:
        return {"kinds": spend_by_kind(orders_of(user))}

    def budget_of(user: str) -> dict:
        limit = load_limit(settings.budgets_dir, user)
        return budget_status(orders_of(user), limit, this_month())

    @app.get("/budget")
    def get_budget(user: User) -> dict:
        return budget_of(user)

    @app.put("/budget")
    def set_budget(user: User, change: BudgetChange) -> dict:
        save_limit(settings.budgets_dir, user, change.monthly.quantize(Decimal("0.01")))
        return budget_of(user)

    @app.delete("/budget")
    def delete_budget(user: User) -> dict:
        remove_limit(settings.budgets_dir, user)
        return budget_of(user)

    @app.get("/privacy", include_in_schema=False)
    def privacy() -> HTMLResponse:
        """The privacy policy, with the owner's address for questions."""
        contact = html.escape(settings.access_contact) or "the person who invited you"
        return HTMLResponse(PRIVACY.read_text().replace("{{contact}}", contact))

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers.update(SECURITY_HEADERS)
        # Browsers check with the server before reusing a saved copy, so after an update
        # everyone gets the new page at once. An unchanged file costs only a short reply.
        response.headers.setdefault("Cache-Control", "no-cache")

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
