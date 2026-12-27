"""Explicit credentials only. Interactive consent is never exposed as an MCP tool."""

import os
import hashlib
import json
import re
import sys
import threading
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2 import service_account
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow, WSGITimeoutError
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
TOKEN_URI = "https://oauth2.googleapis.com/token"
AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
_lock = threading.Lock()


class AuthError(Exception):
    """Only fixed messages from this module are safe for clients."""


def _vault():
    # Select the OS backend directly. Never load a configured plaintext fallback.
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    elif sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
    elif sys.platform.startswith("linux"):
        from keyring.backends.SecretService import Keyring
    else:
        raise AuthError("No supported credential store.")
    store = Keyring()
    if sys.platform == "win32":
        store.persist = "local machine"
    return store


def _service(profile):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", profile):
        raise AuthError(
            "Use a profile name with 1-64 letters, digits, underscores or dashes."
        )
    # Keep the original OS vault namespace so existing grants survive upgrades.
    return f"gsc-readonly/{profile}"


def _read(path):
    file = Path(path)
    if not file.is_absolute():
        raise AuthError("Supply an absolute path to a trusted Google JSON file.")
    if file.is_dir():
        raise AuthError("This path is a folder. Supply the Google JSON file inside it.")
    if not file.is_file():
        # Windows hides known extensions, so a renamed download often gets two.
        twice = file.with_name(file.name + ".json")
        if twice.is_file():
            raise AuthError(f"File not found, but {twice.name} exists. Rename it.")
        raise AuthError(
            "File not found. Check the folder and name of the downloaded Google JSON file."
        )
    try:
        data = json.loads(file.read_text(encoding="utf-8-sig"))
    except ValueError:
        raise AuthError("This file is not valid JSON. Download it again.") from None
    except OSError:
        raise AuthError("This file cannot be read. Check its permissions.") from None
    if not isinstance(data, dict):
        raise AuthError("Invalid Google JSON file.")
    return data


def _client_id(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[a-zA-Z0-9-]+\.apps\.googleusercontent\.com", value
    ):
        raise AuthError("Invalid Google client ID.")
    return value


def login(profile, path):
    name = _service(profile)
    data = _read(path)
    if "web" in data:
        raise AuthError(
            "This is a Web application client. Create a Desktop app client instead."
        )
    if data.get("type") == "service_account":
        raise AuthError(
            "This is a service account key. It needs no login. Set GSC_CREDENTIALS_PATH."
        )
    client = data.get("installed")
    client = client if isinstance(client, dict) else {}
    if client.get("auth_uri") != AUTH_URI or client.get("token_uri") != TOKEN_URI:
        raise AuthError("Use a Google Desktop app client with Google OAuth endpoints.")
    if not client.get("client_id") or not client.get("client_secret"):
        raise AuthError("The file lacks client_id or client_secret. Download it again.")
    store = _vault()
    config = {
        "client_id": _client_id(client["client_id"]),
        "client_secret": client["client_secret"],
        "auth_uri": AUTH_URI,
        "token_uri": TOKEN_URI,
        "redirect_uris": ["http://127.0.0.1"],
    }
    flow = InstalledAppFlow.from_client_config(
        {"installed": config}, SCOPES, autogenerate_code_verifier=True
    )
    try:
        creds = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            timeout_seconds=180,
            prompt="consent select_account",
            access_type="offline",
            include_granted_scopes="false",
            authorization_prompt_message="Complete consent in your browser.",
        )
    except WSGITimeoutError:
        raise AuthError("No consent within three minutes. Run login again.") from None
    except Exception as exc:
        if getattr(exc, "error", None) != "access_denied":
            raise
        raise AuthError(
            "Access was declined in the browser. Run login again and allow read access."
        ) from None
    granted = flow.oauth2session.token.get("scope", [])
    if isinstance(granted, str):
        granted = granted.split()
    if set(granted) != set(SCOPES) or not creds.refresh_token:
        raise AuthError(
            "Expected a new read-only grant. Revoke old permissions and retry."
        )
    store.set_password(
        name,
        "oauth",
        json.dumps(
            {
                "client_id": config["client_id"],
                "client_secret": config["client_secret"],
                "refresh_token": creds.refresh_token,
            }
        ),
    )


def has_login(profile):
    """Whether the vault holds a grant. The grant itself is never returned."""
    return bool(_vault().get_password(_service(profile), "oauth"))


def logout(profile):
    _vault().delete_password(_service(profile), "oauth")


def _credentials(profile, path):
    if bool(profile) == bool(path):
        raise AuthError("Set exactly one of GSC_PROFILE or GSC_CREDENTIALS_PATH.")
    if profile:
        name = _service(profile)
        raw = _vault().get_password(name, "oauth")
        if not raw:
            raise AuthError("No saved login. Run serpweft login in a terminal.")
        saved = json.loads(raw)
        return Credentials(
            token=None,
            refresh_token=saved["refresh_token"],
            token_uri=TOKEN_URI,
            client_id=_client_id(saved["client_id"]),
            client_secret=saved["client_secret"],
            scopes=SCOPES,
        )

    data = _read(path)
    email = data.get("client_email", "")
    if (
        data.get("type") != "service_account"
        or data.get("token_uri") != TOKEN_URI
        or data.get("universe_domain", "googleapis.com") != "googleapis.com"
        or not re.fullmatch(r"[\w.-]+@[\w.-]+\.gserviceaccount\.com", email)
    ):
        raise AuthError("Expected a Google service account key.")
    return service_account.Credentials.from_service_account_info(data, scopes=SCOPES)


class Session:
    """Share a short-lived access token, never a transport, across worker threads."""

    def __init__(self, profile, path):
        self.profile = profile
        self.path = path
        self.access = None
        self.cache_identity = None

    def access_copy(self, failed=None):
        with _lock:
            if failed is not None and self.access and self.access.token == failed:
                self.access = None
            if not self.access or not self.access.valid:
                creds = _credentials(self.profile, self.path)
                creds.refresh(Request())
                if getattr(creds, "granted_scopes", None) and set(
                    creds.granted_scopes
                ) != set(SCOPES):
                    raise AuthError(
                        "Unexpected scope. Revoke old permissions and sign in again."
                    )
                if os.getenv("SERPWEFT_CACHE_DB"):
                    identity = getattr(creds, "refresh_token", None) or creds.service_account_email
                    self.cache_identity = hashlib.sha256(identity.encode()).hexdigest()
                self.access = Credentials(creds.token, expiry=creds.expiry)
            return Credentials(self.access.token, expiry=self.access.expiry)

    def service(self):
        access = self.access_copy()
        return build(
            "searchconsole",
            "v1",
            credentials=access,
            static_discovery=True,
            cache_discovery=False,
        )
