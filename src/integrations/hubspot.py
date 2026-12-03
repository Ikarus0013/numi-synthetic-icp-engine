"""
HubSpot OAuth 2.0 integration.

Scopes: crm.objects.contacts.read, marketing.email.read
Token stored at data/hubspot_token.json.

Env vars required:
  HUBSPOT_CLIENT_ID     — from app.hubspot.com/developer
  HUBSPOT_CLIENT_SECRET — from app.hubspot.com/developer
  HUBSPOT_REDIRECT_URI  — defaults to http://localhost:8000/auth/hubspot/callback
"""

import json
import os
import time
import requests
from pathlib import Path

_DATA_DIR = Path(__file__).parent.parent.parent / "data"
_TOKEN_FILE = "hubspot_token.json"

HUBSPOT_AUTH_URL = "https://app.hubspot.com/oauth/authorize"
HUBSPOT_TOKEN_URL = "https://api.hubapi.com/oauth/v1/token"
HUBSPOT_API_BASE = "https://api.hubapi.com"

REQUIRED_SCOPES = [
    "crm.objects.contacts.read",
    "marketing.email.read",
]


def _token_path() -> Path:
    _DATA_DIR.mkdir(exist_ok=True)
    return _DATA_DIR / _TOKEN_FILE


def _load_token() -> dict | None:
    p = _token_path()
    if not p.exists():
        return None
    try:
        with open(p) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def _save_token(token: dict) -> None:
    with open(_token_path(), "w") as f:
        json.dump(token, f, indent=2)


def get_client_credentials() -> tuple[str, str]:
    client_id = os.getenv("HUBSPOT_CLIENT_ID", "")
    client_secret = os.getenv("HUBSPOT_CLIENT_SECRET", "")
    return client_id, client_secret


def get_redirect_uri() -> str:
    return os.getenv("HUBSPOT_REDIRECT_URI", "http://localhost:8000/auth/hubspot/callback")


def get_authorization_url() -> str:
    client_id, _ = get_client_credentials()
    if not client_id:
        raise ValueError("HUBSPOT_CLIENT_ID not set.")
    scope = "%20".join(REQUIRED_SCOPES)
    redirect = get_redirect_uri()
    return (
        f"{HUBSPOT_AUTH_URL}"
        f"?client_id={client_id}"
        f"&redirect_uri={redirect}"
        f"&scope={scope}"
    )


def exchange_code(code: str) -> dict:
    """Exchange authorization code for access + refresh tokens."""
    client_id, client_secret = get_client_credentials()
    resp = requests.post(HUBSPOT_TOKEN_URL, data={
        "grant_type": "authorization_code",
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": get_redirect_uri(),
        "code": code,
    })
    resp.raise_for_status()
    token = resp.json()
    token["obtained_at"] = time.time()
    _save_token(token)
    return token


def refresh_token_if_needed() -> dict:
    """Return a valid access token, refreshing if expired."""
    token = _load_token()
    if token is None:
        raise ValueError("HubSpot not connected. Authorize via /auth/hubspot.")

    obtained_at = token.get("obtained_at", 0)
    expires_in = token.get("expires_in", 1800)
    # Refresh 5 minutes early
    if time.time() >= obtained_at + expires_in - 300:
        client_id, client_secret = get_client_credentials()
        resp = requests.post(HUBSPOT_TOKEN_URL, data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": token["refresh_token"],
        })
        resp.raise_for_status()
        new_token = resp.json()
        new_token["obtained_at"] = time.time()
        # Preserve refresh token if not returned (HubSpot sometimes omits it)
        if "refresh_token" not in new_token:
            new_token["refresh_token"] = token["refresh_token"]
        _save_token(new_token)
        return new_token

    return token


def get_access_token() -> str:
    return refresh_token_if_needed()["access_token"]


def get_connection_status() -> dict:
    token = _load_token()
    if token is None:
        return {"connected": False, "account_name": None}
    try:
        access_token = get_access_token()
        resp = requests.get(
            f"{HUBSPOT_API_BASE}/oauth/v1/access-tokens/{access_token}"
        )
        if resp.ok:
            data = resp.json()
            return {
                "connected": True,
                "hub_id": data.get("hub_id"),
                "hub_domain": data.get("hub_domain"),
                "user": data.get("user"),
                "scopes": data.get("scopes", []),
            }
    except Exception:
        pass
    return {"connected": True, "account_name": "Connected (token details unavailable)"}


def _auth_headers() -> dict:
    return {"Authorization": f"Bearer {get_access_token()}", "Content-Type": "application/json"}


# ── Email performance import ───────────────────────────────────────────────────

def fetch_email_performance(days: int = 90) -> list[dict]:
    """
    Pull marketing email performance from HubSpot for the past N days.
    Returns a list of email records with open/click/reply stats.
    """
    headers = _auth_headers()
    # List all marketing emails
    resp = requests.get(
        f"{HUBSPOT_API_BASE}/marketing/v3/emails",
        headers=headers,
        params={"limit": 50},
    )
    resp.raise_for_status()
    emails = resp.json().get("results", [])

    results = []
    for email in emails:
        email_id = email.get("id")
        subject = email.get("name") or email.get("subject", "")
        stats = email.get("stats", {})

        results.append({
            "hubspot_email_id": email_id,
            "subject": subject,
            "sent": stats.get("sent", 0),
            "open_rate": _safe_rate(stats.get("open"), stats.get("sent")),
            "click_rate": _safe_rate(stats.get("click"), stats.get("sent")),
            "reply_rate": _safe_rate(stats.get("reply"), stats.get("sent")),
            "unsubscribe_rate": _safe_rate(stats.get("unsubscribed"), stats.get("sent")),
            "published_at": email.get("publishDate"),
        })

    return results


def _safe_rate(count, total) -> float | None:
    if count is None or total is None or total == 0:
        return None
    return round(count / total * 100, 2)


def match_and_update_history(email_records: list[dict]) -> int:
    """
    Match HubSpot email records to Numi history records by subject line similarity.
    Updates matched history records with outcome data. Returns count of matches.
    """
    from ..storage.history import list_history, update_history_record

    history, _ = list_history(channel="cold_email", limit=500)
    matched = 0

    for email in email_records:
        subject = (email.get("subject") or "").lower().strip()
        if not subject or email.get("sent", 0) == 0:
            continue

        # Find history records whose content contains this subject
        for rec in history:
            if rec.get("outcome") is not None:
                continue  # already has outcome, don't overwrite
            content = (rec.get("full_content") or rec.get("content_snippet") or "").lower()
            # Fuzzy match: check if significant words from the subject appear in the content
            subject_words = [w for w in subject.split() if len(w) > 4]
            if subject_words and sum(1 for w in subject_words if w in content) >= len(subject_words) * 0.6:
                outcome = {
                    "opens": email.get("open_rate"),
                    "clicks": email.get("click_rate"),
                    "replies": email.get("reply_rate"),
                    "source": "hubspot_api",
                    "hubspot_email_id": email.get("hubspot_email_id"),
                }
                update_history_record(rec["id"], {"outcome": outcome, "published": True})
                matched += 1
                break

    return matched


# ── Sequence enrollment ───────────────────────────────────────────────────────

def enroll_contacts(contact_list_id: str, sequence_id: str) -> dict:
    """
    Enroll contacts from a list into a HubSpot sequence.
    Returns enrollment summary.
    """
    headers = _auth_headers()

    # Get contacts from list
    resp = requests.get(
        f"{HUBSPOT_API_BASE}/contacts/v1/lists/{contact_list_id}/contacts/all",
        headers=headers,
        params={"count": 100},
    )
    resp.raise_for_status()
    contacts = resp.json().get("contacts", [])

    enrolled = 0
    failed = 0
    for contact in contacts:
        contact_id = contact.get("vid")
        if not contact_id:
            continue
        try:
            enroll_resp = requests.post(
                f"{HUBSPOT_API_BASE}/automation/v4/sequences/enrollments",
                headers=headers,
                json={
                    "sequenceId": sequence_id,
                    "contactId": str(contact_id),
                },
            )
            if enroll_resp.ok:
                enrolled += 1
            else:
                failed += 1
        except Exception:
            failed += 1

    return {
        "sequence_id": sequence_id,
        "contact_list_id": contact_list_id,
        "total_contacts": len(contacts),
        "enrolled": enrolled,
        "failed": failed,
    }
