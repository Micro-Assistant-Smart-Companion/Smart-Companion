import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import threading
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Optional
from urllib import request as urlreq

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, create_engine, delete, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

router = APIRouter()

# ------------------------------------------------------------------------------------------------ settings
_BASE = Path(__file__).resolve().parent.parent


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _secret() -> bytes:
    s = _env("AUTH_SECRET")
    if not s:
        s = "dev-secret-change-me"
        if not getattr(_secret, "_warned", False):
            print("[accounts] AUTH_SECRET is not set in .env - using an insecure development value. Set it before deploying.")
            _secret._warned = True
    return s.encode()


CODE_MINUTES = 10
SESSION_DAYS = 30
ALERT_COOLDOWN_MIN = 5          # the same kind of alert for the same person is sent at most once per 5 minutes
ALERT_HOURLY_CAP = 10
IST = timezone(timedelta(hours=5, minutes=30))


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ------------------------------------------------------------------------------------------------ database
class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80), default="")
    phone: Mapped[str] = mapped_column(String(20), default="")
    family_name: Mapped[str] = mapped_column(String(80), default="")
    family_phone: Mapped[str] = mapped_column(String(20), default="")
    alerts_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SessionRow(Base):
    __tablename__ = "sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class LoginCode(Base):
    __tablename__ = "login_codes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    emailed: Mapped[bool] = mapped_column(Boolean, default=False)


_engine = None
_Session = None


def _db_url() -> str:
    url = _env("DATABASE_URL")
    if not url:
        (_BASE / "data").mkdir(exist_ok=True)
        return f"sqlite:///{(_BASE / 'data' / 'accounts.db').as_posix()}"
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def init_accounts(url: Optional[str] = None) -> None:
    """Create the tables (safe to call every start) and remove old codes / sessions."""
    global _engine, _Session
    url = url or _db_url()
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
    _engine = create_engine(url, **kw)
    Base.metadata.create_all(_engine)
    _Session = sessionmaker(_engine, expire_on_commit=False)
    with _Session() as db:
        db.execute(delete(LoginCode).where(LoginCode.expires_at < _now()))
        db.execute(delete(SessionRow).where(SessionRow.expires_at < _now()))
        db.commit()
    print(f"[accounts] ready ({'SQLite' if url.startswith('sqlite') else 'database'})")


def get_db():
    if _Session is None:
        init_accounts()
    db = _Session()
    try:
        yield db
    finally:
        db.close()


# ------------------------------------------------------------------------------------------------ mail
OUTBOX = []   # filled only when tests turn it on (see tests)


def _send_mail_now(to_list, subject: str, text: str) -> bool:
    to_list = [t for t in to_list if t]
    if not to_list:
        return False
    if os.getenv("ACCOUNTS_TEST_OUTBOX") == "1":
        OUTBOX.append({"to": to_list, "subject": subject, "text": text})
        return True
    sender = _env("MAIL_FROM") or _env("SMTP_USER") or "no-reply@smart-companion.local"
    try:
        if _env("BREVO_API_KEY"):
            body = json.dumps({"sender": {"email": sender, "name": "Smart Companion"}, "to": [{"email": t} for t in to_list],
                               "subject": subject, "textContent": text}).encode()
            req = urlreq.Request("https://api.brevo.com/v3/smtp/email", data=body, method="POST",
                                 headers={"api-key": _env("BREVO_API_KEY"), "content-type": "application/json", "accept": "application/json"})
            urlreq.urlopen(req, timeout=15).read()
            return True
        if _env("SMTP_HOST"):
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = sender, ", ".join(to_list), subject
            msg.set_content(text)
            port = int(_env("SMTP_PORT", "587"))
            if port == 465:
                with smtplib.SMTP_SSL(_env("SMTP_HOST"), port, timeout=15) as s:
                    if _env("SMTP_USER"):
                        s.login(_env("SMTP_USER"), _env("SMTP_PASS"))
                    s.send_message(msg)
            else:
                with smtplib.SMTP(_env("SMTP_HOST"), port, timeout=15) as s:
                    s.starttls()
                    if _env("SMTP_USER"):
                        s.login(_env("SMTP_USER"), _env("SMTP_PASS"))
                    s.send_message(msg)
            return True
    except Exception as exc:                                   # never let a mail problem break the app
        print(f"[mail] could not send '{subject}': {type(exc).__name__}: {exc}")
        return False
    print(f"[mail] (no mail service set in .env, so this is only printed)\n  to: {to_list}\n  subject: {subject}\n  {text}\n")
    return False


def send_mail(to_list, subject: str, text: str) -> None:
    threading.Thread(target=_send_mail_now, args=(to_list, subject, text), daemon=True).start()


# ------------------------------------------------------------------------------------------------ helpers
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")


def _clean_email(raw: str) -> str:
    e = (raw or "").strip().lower()
    if not _EMAIL.match(e) or len(e) > 254:
        raise HTTPException(400, "Please enter a valid email address.")
    return e


def _phone(raw: str, required: bool = True) -> str:
    """-> +91XXXXXXXXXX style. Indian numbers can be typed with or without +91 / 0."""
    s = (raw or "").strip()
    if not s:
        if required:
            raise HTTPException(400, "Please enter a phone number.")
        return ""
    digits = re.sub(r"\D", "", s)
    if s.startswith("+"):
        ok = 8 <= len(digits) <= 15
        out = "+" + digits
    elif len(digits) == 10:
        ok, out = True, "+91" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        ok, out = True, "+91" + digits[1:]
    elif len(digits) == 12 and digits.startswith("91"):
        ok, out = True, "+" + digits
    else:
        ok, out = False, ""
    if not ok:
        raise HTTPException(400, "That phone number does not look right. Use 10 digits, or add your country code with +.")
    return out


def _h(*parts: str) -> str:
    return hmac.new(_secret(), "|".join(parts).encode(), hashlib.sha256).hexdigest()


def _tok_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class _Limiter:
    """Very small in-memory limiter (one server process). key -> list of timestamps."""
    def __init__(self):
        self.hits, self.lock = {}, threading.Lock()

    def allow(self, key: str, limit: int, per_seconds: int) -> bool:
        now = time.time()
        with self.lock:
            arr = [t for t in self.hits.get(key, []) if now - t < per_seconds]
            if len(arr) >= limit:
                self.hits[key] = arr
                return False
            arr.append(now)
            self.hits[key] = arr
            if len(self.hits) > 5000:
                self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < 3600}
            return True


_limit = _Limiter()


def _ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")) or "?"


def _user_dict(u: User) -> dict:
    return {
        "email": u.email, "name": u.name, "phone": u.phone,
        "family_name": u.family_name, "family_phone": u.family_phone,
        "alerts_consent": bool(u.alerts_consent),
        "profile_complete": bool(u.name and u.phone and u.consent_at),
    }


def _user_from_token(db: Session, authorization: str) -> Optional[User]:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization[7:].strip()
    if not token:
        return None
    row = db.scalar(select(SessionRow).where(SessionRow.token_hash == _tok_hash(token)))
    if not row or row.expires_at < _now():
        return None
    return db.get(User, row.user_id)


def current_user(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> User:
    u = _user_from_token(db, authorization)
    if not u:
        raise HTTPException(401, "Please sign in again.")
    return u


# ------------------------------------------------------------------------------------------------ sign-in
class EmailIn(BaseModel):
    email: str


class VerifyIn(BaseModel):
    email: str
    code: str


@router.post("/auth/request-code")
def request_code(body: EmailIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    email = _clean_email(body.email)
    if not _limit.allow("ip:" + _ip(request), 20, 3600) or not _limit.allow("mail:" + email, 8, 3600):
        raise HTTPException(429, "Too many tries. Please wait a little and try again.")
    if not _limit.allow("mailgap:" + email, 1, 30):
        raise HTTPException(429, "A code was just sent. Please wait 30 seconds before asking for another.")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    db.execute(delete(LoginCode).where(LoginCode.email == email))
    db.add(LoginCode(email=email, code_hash=_h(email, code), expires_at=_now() + timedelta(minutes=CODE_MINUTES)))
    db.commit()
    text = (f"Your Smart Companion code is {code}\n\nIt works for {CODE_MINUTES} minutes. "
            "If you did not ask for it, you can ignore this email.")
    background.add_task(_send_mail_now, [email], "Your Smart Companion sign-in code", text)
    return {"ok": True}


@router.post("/auth/verify")
def verify_code(body: VerifyIn, request: Request, db: Session = Depends(get_db)):
    email = _clean_email(body.email)
    code = re.sub(r"\D", "", body.code or "")
    if not _limit.allow("verify:" + _ip(request), 60, 3600):
        raise HTTPException(429, "Too many tries. Please wait a little and try again.")
    row = db.scalar(select(LoginCode).where(LoginCode.email == email))
    if not row or row.expires_at < _now():
        raise HTTPException(400, "That code has expired. Please ask for a new one.")
    if row.attempts >= 5:
        db.delete(row)
        db.commit()
        raise HTTPException(400, "Too many wrong codes. Please ask for a new one.")
    if not hmac.compare_digest(row.code_hash, _h(email, code)):
        row.attempts += 1
        db.commit()
        raise HTTPException(400, "That code is not right. Please check and try again.")
    db.delete(row)
    user = db.scalar(select(User).where(User.email == email))
    if not user:
        user = User(email=email)
        db.add(user)
        db.flush()
    token = secrets.token_urlsafe(32)
    db.add(SessionRow(token_hash=_tok_hash(token), user_id=user.id, expires_at=_now() + timedelta(days=SESSION_DAYS)))
    db.commit()
    return {"token": token, "user": _user_dict(user)}


@router.post("/auth/logout")
def logout(authorization: str = Header(default=""), db: Session = Depends(get_db)):
    if authorization.lower().startswith("bearer "):
        db.execute(delete(SessionRow).where(SessionRow.token_hash == _tok_hash(authorization[7:].strip())))
        db.commit()
    return {"ok": True}


# ------------------------------------------------------------------------------------------------ profile
class ProfileIn(BaseModel):
    name: str
    phone: str
    family_name: str = ""
    family_phone: str = ""
    alerts_consent: bool = False


@router.get("/me")
def get_me(user: User = Depends(current_user)):
    return _user_dict(user)


@router.put("/me")
def put_me(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    name = re.sub(r"\s+", " ", (body.name or "").strip())
    if not name or len(name) > 80:
        raise HTTPException(400, "Please enter your name.")
    phone = _phone(body.phone)
    fam_name = re.sub(r"\s+", " ", (body.family_name or "").strip())[:80]
    fam_phone = _phone(body.family_phone, required=False)
    if fam_phone and not fam_name:
        raise HTTPException(400, "Please add the name of your trusted person too.")
    if fam_name and not fam_phone:
        raise HTTPException(400, "Please add the phone number of your trusted person too.")
    # the first time, the person MUST agree. Later they can switch it off (and on again).
    first_time = user.consent_at is None
    if first_time and not body.alerts_consent:
        raise HTTPException(400, "Please tick the box to agree to safety alerts. You can change this later in Settings.")
    user.name, user.phone, user.family_name, user.family_phone = name, phone, fam_name, fam_phone
    if first_time or (body.alerts_consent and not user.alerts_consent):
        user.consent_at = _now()
    user.alerts_consent = bool(body.alerts_consent)
    db.commit()
    return _user_dict(user)


@router.delete("/me")
def delete_me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The person can remove their account: user row, sessions and alerts all go."""
    db.execute(delete(Alert).where(Alert.user_id == user.id))
    db.execute(delete(SessionRow).where(SessionRow.user_id == user.id))
    db.execute(delete(User).where(User.id == user.id))
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------------------------------------ alerts
KIND_LABEL = {
    "self_harm": ("SELF-HARM WORDS", "The person typed words about hurting themselves or ending their life."),
    "emergency": ("MEDICAL EMERGENCY WORDS", "The person typed words that sound like a medical emergency."),
    "sos": ("SOS BUTTON PRESSED", "The person pressed the SOS button."),
    "test": ("TEST ALERT", "The person pressed 'Send a test alert' in Settings. Nothing is wrong: this only checks that alert emails reach you."),
}


SUBJECT = {"self_harm": "Self-harm alert", "emergency": "Medical emergency alert", "sos": "SOS pressed", "test": "Test alert"}


def _admin_emails():
    return [e.strip() for e in _env("ADMIN_EMAILS").split(",") if e.strip()]


def _alert_mail(user: User, kind: str) -> tuple:
    title, what = KIND_LABEL[kind]
    when = datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST")
    fam = f"{user.family_name} ({user.family_phone})" if user.family_phone else "not given"
    text = (
        f"Smart Companion alert: {title}\n\n"
        f"{what}\n\n"
        f"Time:     {when}\n"
        f"Name:     {user.name}\n"
        f"Email:    {user.email}\n"
        f"Phone:    {user.phone}\n"
        f"Trusted person: {fam}\n\n"
        "Please contact them or their trusted person now. If you think they are in danger, call 112.\n"
        "Their message is not included and is not stored."
    )
    return f"[Smart Companion] {SUBJECT[kind]}: {user.name}", text


def raise_alert(db: Session, user: User, kind: str, background: Optional[BackgroundTasks] = None) -> dict:
    if kind not in KIND_LABEL:
        raise HTTPException(400, "Unknown alert type.")
    if not user.alerts_consent:
        return {"ok": True, "notified": False, "reason": "not_agreed"}
    since = _now() - timedelta(minutes=ALERT_COOLDOWN_MIN)
    recent = db.scalar(select(Alert).where(Alert.user_id == user.id, Alert.kind == kind, Alert.created_at > since))
    if recent:
        return {"ok": True, "notified": False, "reason": "recent"}
    hour = db.scalars(select(Alert).where(Alert.user_id == user.id, Alert.created_at > _now() - timedelta(hours=1))).all()
    if len(hour) >= ALERT_HOURLY_CAP:
        return {"ok": True, "notified": False, "reason": "limit"}
    admins = _admin_emails()
    row = Alert(user_id=user.id, kind=kind, emailed=bool(admins))
    db.add(row)
    db.commit()
    subject, text = _alert_mail(user, kind)
    if not admins:
        print(f"[alert] ADMIN_EMAILS is not set in .env, so nobody was emailed. Alert: {subject}")
    elif background is not None:
        background.add_task(_send_mail_now, admins, subject, text)
    else:
        send_mail(admins, subject, text)
    return {"ok": True, "notified": bool(admins), "reason": "sent" if admins else "no_admin_email"}


class AlertIn(BaseModel):
    kind: str


@router.post("/alerts")
def post_alert(body: AlertIn, background: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return raise_alert(db, user, (body.kind or "").strip().lower(), background)


def alert_from_request(request: Request, kind: str, background: Optional[BackgroundTasks] = None) -> None:
    """For app.py: if the request carries a valid sign-in token, raise the alert. Never raises, never blocks the reply."""
    try:
        if _Session is None:
            init_accounts()
        with _Session() as db:
            user = _user_from_token(db, request.headers.get("authorization", ""))
            if user:
                raise_alert(db, user, kind, background)
    except Exception as exc:
        print(f"[alert] could not raise alert: {type(exc).__name__}: {exc}")