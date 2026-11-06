from datetime import datetime

import httpx

from config import AI_DIGEST_HOUR, AI_DIGEST_MINUTE, get_now_wib
from storage import load_digest_state

TELEGRAM_API_BASE = "https://api.telegram.org"
TELEGRAM_HTTP_TIMEOUT = 15.0


def should_run_daily_digest(now: datetime | None = None, state: dict | None = None) -> bool:
    """
    Memeriksa apakah AI Digest harian (catch-up setelah jam 07:00 WIB) perlu dikirim hari ini.
    Mengembalikan True jika waktu saat ini >= jadwal harian dan belum pernah dikirim hari ini.
    """
    current_now = now if now is not None else get_now_wib()
    current_state = state if state is not None else load_digest_state()

    today_str = current_now.strftime("%Y-%m-%d")
    if current_state.get("last_sent_date") == today_str:
        return False

    return (current_now.hour, current_now.minute) >= (AI_DIGEST_HOUR, AI_DIGEST_MINUTE)


async def send_telegram_html(
    token: str,
    chat_id: int,
    text: str,
    client: httpx.AsyncClient | None = None,
) -> bool:
    """
    Mengirim pesan HTML langsung ke Bot API Telegram (sendMessage) via HTTP.
    Aman dijalankan berdampingan dengan polling Railway tanpa risiko 409 Conflict.
    """
    clean_token = str(token or "").strip()
    if not clean_token or clean_token == "your_telegram_bot_token_here":
        raise RuntimeError("TELEGRAM_BOT_TOKEN belum dikonfigurasi.")

    url = f"{TELEGRAM_API_BASE}/bot{clean_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }

    owns_client = client is None
    http_client = client if client is not None else httpx.AsyncClient(timeout=httpx.Timeout(TELEGRAM_HTTP_TIMEOUT))
    try:
        resp = await http_client.post(url, json=payload)
        resp.raise_for_status()
        body = resp.json()
        if not isinstance(body, dict) or body.get("ok") is not True:
            raise RuntimeError(f"Telegram sendMessage gagal: {body}")
        return True
    finally:
        if owns_client:
            await http_client.aclose()
