"""
LinkedIn OAuth 2.0 integration.

Scopes: w_member_social, r_liteprofile
Token stored at data/linkedin_token.json.

Env vars required:
  LINKEDIN_CLIENT_ID     — from developer.linkedin.com
  LINKEDIN_CLIENT_SECRET — from developer.linkedin.com
  LINKEDIN_REDIRECT_URI  — defaults to http://localhost:8000/auth/linkedin/callback
"""

import json
import os
import time
import requests
from pathlib import Path

_DATA_DIR = Path(__file__).parent.parent.parent / "data"
_TOKEN_FILE = "linkedin_token.json"

LINKEDIN_AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
LINKEDIN_TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
LINKEDIN_API_BASE = "https://api.linkedin.com/v2"

REQUIRED_SCOPES = ["w_member_social", "r_liteprofile"]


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
    client_id = os.getenv("LINKEDIN_CLIENT_ID", "")
    client_secret = os.getenv("LINKEDIN_CLIENT_SECRET", "")
    return client_id, client_secret


def get_redirect_uri() -> str:
    return os.getenv("LINKEDIN_REDIRECT_URI", "http://localhost:8000/auth/linkedin/callback")


def get_authorization_url() -> str:
    client_id, _ = get_client_credentials()
    if not client_id:
        raise ValueError("LINKEDIN_CLIENT_ID not set.")
    scope = "%20".join(REQUIRED_SCOPES)
    redirect = get_redirect_uri()
    state = os.urandom(16).hex()
    return (
        f"{LINKEDIN_AUTH_URL}"
        f"?response_type=code"
        f"&client_id={client_id}"
        f"&redirect_uri={redirect}"
        f"&scope={scope}"
        f"&state={state}"
    )


def exchange_code(code: str) -> dict:
    """Exchange authorization code for access token."""
    client_id, client_secret = get_client_credentials()
    resp = requests.post(LINKEDIN_TOKEN_URL, data={
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": get_redirect_uri(),
        "client_id": client_id,
        "client_secret": client_secret,
    }, headers={"Content-Type": "application/x-www-form-urlencoded"})
    resp.raise_for_status()
    token = resp.json()
    token["obtained_at"] = time.time()
    _save_token(token)
    return token


def get_access_token() -> str:
    """Return a valid access token. LinkedIn tokens last 60 days; no refresh token in basic flow."""
    token = _load_token()
    if token is None:
        raise ValueError("LinkedIn not connected. Authorize via /auth/linkedin.")
    obtained_at = token.get("obtained_at", 0)
    expires_in = token.get("expires_in", 5184000)  # 60 days default
    if time.time() >= obtained_at + expires_in - 3600:
        raise ValueError("LinkedIn token expired. Please reconnect via /auth/linkedin.")
    return token["access_token"]


def _auth_headers() -> dict:
    return {
        "Authorization": f"Bearer {get_access_token()}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
    }


def get_profile() -> dict:
    """Fetch basic profile: id, localizedFirstName, localizedLastName."""
    resp = requests.get(
        f"{LINKEDIN_API_BASE}/me",
        headers=_auth_headers(),
    )
    resp.raise_for_status()
    return resp.json()


def get_connection_status() -> dict:
    token = _load_token()
    if token is None:
        return {"connected": False}
    obtained_at = token.get("obtained_at", 0)
    expires_in = token.get("expires_in", 5184000)
    if time.time() >= obtained_at + expires_in - 3600:
        return {"connected": False, "reason": "token_expired"}
    try:
        profile = get_profile()
        first = profile.get("localizedFirstName", "")
        last = profile.get("localizedLastName", "")
        return {
            "connected": True,
            "person_id": profile.get("id"),
            "name": f"{first} {last}".strip(),
        }
    except Exception:
        return {"connected": True, "name": "Connected (profile unavailable)"}


def publish_post(content: str, history_record_id: str | None = None) -> dict:
    """
    Publish a text post to LinkedIn via UGC Posts API.
    Returns post URN and public URL.
    Optionally marks the history record as published with the URN.
    """
    profile = get_profile()
    person_id = profile.get("id")
    if not person_id:
        raise ValueError("Could not retrieve LinkedIn person ID.")

    author_urn = f"urn:li:person:{person_id}"
    payload = {
        "author": author_urn,
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {"text": content},
                "shareMediaCategory": "NONE",
            }
        },
        "visibility": {
            "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
        },
    }

    resp = requests.post(
        f"{LINKEDIN_API_BASE}/ugcPosts",
        headers=_auth_headers(),
        json=payload,
    )
    resp.raise_for_status()

    post_id = resp.headers.get("x-restli-id") or resp.json().get("id", "")
    post_urn = post_id if post_id.startswith("urn:") else f"urn:li:ugcPost:{post_id}"
    encoded = post_urn.replace(":", "%3A")
    post_url = f"https://www.linkedin.com/feed/update/{encoded}/"

    if history_record_id:
        try:
            from ..storage.history import update_history_record
            update_history_record(history_record_id, {
                "published": True,
                "linkedin_post_urn": post_urn,
                "linkedin_post_url": post_url,
            })
        except Exception:
            pass

    return {"post_urn": post_urn, "post_url": post_url}


# ── Analytics import (M13) ────────────────────────────────────────────────────

def fetch_post_analytics(post_urn: str) -> dict | None:
    """
    Fetch share statistics for a single post URN.
    Returns dict with impressionCount, likeCount, commentCount, shareCount, clickCount.
    """
    encoded = requests.utils.quote(post_urn, safe="")
    resp = requests.get(
        f"{LINKEDIN_API_BASE}/socialActions/{encoded}",
        headers=_auth_headers(),
    )
    if not resp.ok:
        return None
    data = resp.json()
    return {
        "impressions": data.get("impressionCount", 0),
        "likes": data.get("likeCount", 0),
        "comments": data.get("commentCount", 0),
        "shares": data.get("shareCount", 0),
        "clicks": data.get("clickCount", 0),
    }


def sync_linkedin_analytics() -> int:
    """
    Find all history records with a linkedin_post_urn but no outcome.
    Fetch analytics and write outcome back. Returns count updated.
    """
    from ..storage.history import list_history, update_history_record

    history, _ = list_history(channel="linkedin", limit=500)
    updated = 0

    for rec in history:
        urn = rec.get("linkedin_post_urn")
        if not urn:
            continue
        if rec.get("outcome") is not None:
            continue
        stats = fetch_post_analytics(urn)
        if stats is None:
            continue
        outcome = {**stats, "source": "linkedin_api", "post_urn": urn}
        update_history_record(rec["id"], {"outcome": outcome})
        updated += 1

    return updated
