"""Adds sign-in, consent and safety alerts to your backend/app/app.py. Run it ONCE from the backend folder:
    python apply_accounts_patch.py
It saves a copy first (app/app.py.before_accounts). If your app.py is different from what it expects,
it changes nothing and tells you which part did not match."""
import shutil
import sys
from pathlib import Path

target = Path("app") / "app.py"
if not target.exists():
    sys.exit("Run this from your backend folder (the one that contains the 'app' folder).")
raw = target.read_bytes().decode("utf-8")
crlf = "\r\n" in raw
text = raw.replace("\r\n", "\n")
if "accounts_router" in text:
    sys.exit("Already applied. Nothing to do.")

edits = [
    ("from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks\n",
     "from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks, Request\n"),
    ("from app.sync import router as sync_router\n",
     "from app.sync import router as sync_router\nfrom app.accounts import router as accounts_router, init_accounts, alert_from_request\n"),
    ("app.include_router(sync_router)\n",
     "app.include_router(sync_router)\ninit_accounts()\napp.include_router(accounts_router)\n"),
    ("def decompose(req: TaskRequest):\n",
     "def decompose(req: TaskRequest, request: Request, background_tasks: BackgroundTasks):\n"),
    ("    if check_crisis(req.goal):\n        return {\n",
     "    if check_crisis(req.goal):\n        alert_from_request(request, \"self_harm\", background_tasks)\n        return {\n"),
    ("    if check_emergency(req.goal):\n        return {\n",
     "    if check_emergency(req.goal):\n        alert_from_request(request, \"emergency\", background_tasks)\n        return {\n"),
]
for old, new in edits:
    if text.count(old) != 1:
        sys.exit("Your app.py is different here, so I changed nothing. Please send me app/app.py.\n  Could not find:\n  " + old.strip().splitlines()[0])
    text = text.replace(old, new)

shutil.copy(target, target.with_name("app.py.before_accounts"))
target.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
print("Done. app.py now has sign-in, consent and safety alerts. A backup is in app/app.py.before_accounts")
print("Next: pip install sqlalchemy, then add the settings to your .env (see SETUP.md).")