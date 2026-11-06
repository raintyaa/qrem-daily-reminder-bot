import argparse
import asyncio
import inspect
from datetime import datetime

import httpx

from analyzer import summarize_digest
from config import AI_DIGEST_HOUR, AI_DIGEST_MINUTE, TOKEN, get_now_wib
from scraper import collect_all_sources
from storage import (
    filter_unseen_items,
    load_digest_state,
    load_subscribers,
    mark_digest_items_seen,
    save_digest_state,
)
from threads_scraper import has_saved_threads_profile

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


async def run_local_digest(
    force: bool = False,
    include_threads: bool = True,
    now: datetime | None = None,
    token: str | None = None,
    collector=None,
    summarizer=None,
    sender=None,
) -> dict:
    """
    Menjalankan pengumpulan berita AI (termasuk Home Feed Threads lokal bila profil tersedia),
    merangkum via Gemini API, dan mengirim langsung ke Telegram subscriber.
    """
    current_now = now if now is not None else get_now_wib()
    today_str = current_now.strftime("%Y-%m-%d")
    state = load_digest_state()

    if not force and not should_run_daily_digest(current_now, state):
        return {
            "ran": False,
            "sent": False,
            "items_count": 0,
            "reason": "belum_waktunya_atau_sudah_terkirim",
        }

    active_token = str(token if token is not None else (TOKEN or "")).strip()
    if not active_token or active_token == "your_telegram_bot_token_here":
        print("[Local Digest] TELEGRAM_BOT_TOKEN belum dikonfigurasi, skip pengiriman.")
        return {
            "ran": True,
            "sent": False,
            "items_count": 0,
            "reason": "token_telegram_kosong",
        }

    subscribers = load_subscribers()
    if not subscribers:
        return {
            "ran": True,
            "sent": False,
            "items_count": 0,
            "reason": "tidak_ada_subscriber",
        }

    topics = state.get("topics") or []
    use_local_threads = False
    if include_threads:
        if collector is not None:
            use_local_threads = True
        elif has_saved_threads_profile():
            use_local_threads = True
        else:
            print("[Local Digest] Tips: profil Threads lokal belum ada. Jalankan `python threads_scraper.py --login` untuk aktifkan Home Feed Threads.")

    if collector is None:
        items, errors = await collect_all_sources(
            topics=topics,
            include_local_threads=use_local_threads,
        )
    else:
        sig = inspect.signature(collector)
        if "include_local_threads" in sig.parameters:
            items, errors = await collector(topics=topics, include_local_threads=use_local_threads)
        else:
            items, errors = await collector(topics=topics)

    if errors:
        print(f"[Local Digest] Sebagian sumber gagal ({len(errors)}): {errors}")

    target_items = filter_unseen_items(items, state)
    if not target_items:
        if force and items:
            target_items = items
        else:
            if not force:
                state["last_sent_date"] = today_str
                save_digest_state(state)
            return {
                "ran": True,
                "sent": False,
                "items_count": 0,
                "reason": "tidak_ada_item_baru",
            }

    date_label = current_now.strftime("%d-%m-%Y")
    summarize_fn = summarizer if summarizer is not None else summarize_digest
    pesan_html, _ = await summarize_fn(target_items, date_label=date_label)

    send_fn = sender if sender is not None else send_telegram_html
    sent_any = False
    for chat_id in subscribers:
        try:
            ok = await send_fn(active_token, chat_id, pesan_html)
            if ok:
                sent_any = True
                print(f"[Local Digest] ✅ AI Digest {date_label} terkirim ke {chat_id}")
        except Exception as e:
            print(f"[Local Digest] ❌ Gagal kirim ke {chat_id}: {e}")

    if sent_any:
        seen_keys = []
        for item in target_items:
            if item.get("id"):
                seen_keys.append(item["id"])
            if item.get("url"):
                seen_keys.append(item["url"])
        mark_digest_items_seen(seen_keys, state, last_sent_date=today_str)
        return {
            "ran": True,
            "sent": True,
            "items_count": len(target_items),
            "reason": "terkirim",
        }

    return {
        "ran": True,
        "sent": False,
        "items_count": len(target_items),
        "reason": "gagal_kirim_telegram",
    }


def _main() -> None:
    parser = argparse.ArgumentParser(
        description="Runner lokal AI News & Deals Digest (+ Home Feed Threads)."
    )
    parser.add_argument("--force", action="store_true", help="Kirim ulang meskipun di luar jam/sudah terkirim hari ini.")
    parser.add_argument("--no-threads", action="store_true", help="Lewati scraping Home Feed Threads lokal.")
    args = parser.parse_args()

    result = asyncio.run(
        run_local_digest(force=args.force, include_threads=not args.no_threads)
    )
    print(f"[Local Digest] Selesai: {result}")


if __name__ == "__main__":
    _main()
