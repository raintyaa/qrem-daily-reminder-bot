import html
from telegram import Update
from telegram.ext import ContextTypes

from analyzer import summarize_digest
from config import AI_DIGEST_HOUR, AI_DIGEST_MINUTE, GEMINI_MODEL
from scraper import collect_all_sources
from storage import (
    add_digest_topic,
    filter_unseen_items,
    get_digest_topics,
    load_digest_state,
    mark_digest_items_seen,
    remove_digest_topic,
)


async def aidigest_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk perintah /aidigest (atau /aidigest fresh untuk mengabaikan cache deduplikasi)"""
    arg = " ".join(context.args).strip().lower() if context.args else ""
    force_fresh = arg in ("fresh", "semua", "all", "ulang")

    status_msg = await update.message.reply_text(
        "⏳ <i>Sedang mengumpulkan berita AI &amp; merangkum via Gemini...</i>",
        parse_mode="HTML",
    )

    try:
        state = load_digest_state()
        topics = state.get("topics") or get_digest_topics()
        items, errors = await collect_all_sources(topics=topics)
        if errors:
            print(f"[AI Digest] Sebagian sumber gagal ({len(errors)}): {errors}")

        target_items = items if force_fresh else filter_unseen_items(items, state)
        if not target_items and items and not force_fresh:
            await status_msg.edit_text(
                "📭 <b>Semua berita AI terbaru sudah pernah dikirim.</b>\n\n"
                "Ketik <code>/aidigest fresh</code> jika ingin merangkum ulang daftar berita aktif saat ini.",
                parse_mode="HTML",
            )
            return

        pesan_html, _ = await summarize_digest(target_items)

        if target_items:
            seen_keys = []
            for item in target_items:
                if item.get("id"):
                    seen_keys.append(item["id"])
                if item.get("url"):
                    seen_keys.append(item["url"])
            mark_digest_items_seen(seen_keys, state)

        await status_msg.edit_text(
            pesan_html,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
    except Exception as e:
        print(f"[AI Digest] Error di /aidigest: {e}")
        await status_msg.edit_text(
            f"❌ Gagal mengambil AI Digest saat ini.\n<i>Detail: {html.escape(str(e))}</i>",
            parse_mode="HTML",
        )
