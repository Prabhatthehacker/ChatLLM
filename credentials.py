"""Secure API-key persistence through the OS credential store; never writes secrets to app settings."""
from __future__ import annotations
import os, sys

SERVICE = "Chat LLM"
USERNAME = "provider-api-key"

def load_api_key() -> str:
    """Prefer an explicitly supplied environment key, then the OS credential vault."""
    from_env = os.environ.get("OPENAI_API_KEY", "").strip()
    if from_env:
        return from_env
    try:
        import keyring
        if sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring
            keyring.set_keyring(WinVaultKeyring())
        return keyring.get_password(SERVICE, USERNAME) or ""
    except Exception:
        return ""

def save_api_key(value: str) -> None:
    """Store the key in the current user's OS credential vault, not in settings.json."""
    if not value or not value.strip():
        raise ValueError("API key cannot be blank")
    try:
        import keyring
        if sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring
            keyring.set_keyring(WinVaultKeyring())
        keyring.set_password(SERVICE, USERNAME, value.strip())
    except Exception as exc:
        raise RuntimeError(f"Could not save the API key in the operating-system credential store: {exc}") from exc
