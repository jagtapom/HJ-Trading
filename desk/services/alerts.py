"""Telegram alerts. Failures are reported, never raised into the trading screen."""
import requests
from .. import config as C
from . import audit


def telegram(msg, token=None, chat=None):
    """Returns (sent, error). No token means alerts are switched off, not an error."""
    token, chat = token if token is not None else C.TG_TOKEN, chat if chat is not None else C.TG_CHAT
    if not token or not chat:
        return False, "Telegram not configured (TG_TOKEN and TG_CHAT in .env)"
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": msg}, timeout=10).raise_for_status()
        return True, ""
    except requests.RequestException as e:
        err = type(e).__name__
        audit.log("alert_failed", message=msg, error=err)
        return False, f"Telegram alert failed ({err})"
