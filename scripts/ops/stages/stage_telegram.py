"""Extracted from run_prime_today.py by VELORIUM."""

from runtime_truth_support import append_telegram_event

TOKEN: str = ""
CHAT_ID: str = ""
_TG_DATE: str = ""
_TG_SERVICE: str = "velo-prime-scoring"
_TG_NOTIFY_ENABLED: bool = True


def _legacy_tg(text: str) -> bool:
    """Disable Telegram for containment."""
    print(f"[CONTAINMENT NO-OP] TG: {text[:60]}")
    return False


def tg(text: str, label: str = "generic") -> bool:
    preview = text.splitlines()[0] if text else ""
    sent = _legacy_tg(text)
    if _TG_DATE:
        append_telegram_event(
            date_str=_TG_DATE,
            service=_TG_SERVICE,
            event_type=label,
            sent=sent,
            notify_enabled=bool(TOKEN and CHAT_ID) and _TG_NOTIFY_ENABLED,
            message_preview=preview,
            error=None if sent else ("NO_TOKEN_OR_CHAT" if not TOKEN or not CHAT_ID else "SEND_FAILED"),
        )
    return sent
