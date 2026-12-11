import html
from telegram import Update
from telegram.ext import ContextTypes

from analyzer import summarize_digest
from config import AI_DIGEST_HOUR, AI_DIGEST_MINUTE, ENABLE_REDDIT_SCRAPER, GEMINI_MODEL
from scraper import collect_all_sources
from storage import (
    add_digest_topic,
    filter_unseen_items,
    get_digest_topics,
    load_digest_state,
    mark_digest_items_seen,
    remove_digest_topic,
)


async def trending_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk perintah /trending (alias: /aidigest) atau /trending fresh"""
    arg = " ".join(context.args).strip().lower() if context.args else ""
    force_fresh = arg in ("fresh", "semua", "all", "ulang")

    status_msg = await update.message.reply_text(
        "⏳ <i>Sedang mengumpulkan topik viral &amp; tren hari ini via Gemini...</i>",
        parse_mode="HTML",
    )

    try:
        state = load_digest_state()
        topics = state.get("topics") or get_digest_topics()
        items, errors = await collect_all_sources(topics=topics)
        if errors:
            print(f"[Trending Radar] Sebagian sumber gagal ({len(errors)}): {errors}")

        target_items = items if force_fresh else filter_unseen_items(items, state)
        if not target_items and items and not force_fresh:
            await status_msg.edit_text(
                "📭 <b>Semua topik viral terbaru sudah pernah dikirim.</b>\n\n"
                "Ketik <code>/trending fresh</code> jika ingin merangkum ulang daftar tren aktif saat ini.",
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
        print(f"[Trending Radar] Error di /trending: {e}")
        await status_msg.edit_text(
            f"❌ Gagal mengambil Daily Viral &amp; Trending Radar saat ini.\n<i>Detail: {html.escape(str(e))}</i>",
            parse_mode="HTML",
        )


aidigest_command = trending_command


async def pantau_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk perintah /pantau [Topik Baru atau @akun_threads]"""
    raw_topic = " ".join(context.args).strip() if context.args else ""
    if not raw_topic:
        await update.message.reply_text(
            "⚠️ <b>Format Perintah Tambah Pantauan Tren:</b>\n\n"
            "• <code>/pantau [Topik atau Keyword]</code>\n\n"
            "💡 <b>Contoh:</b>\n"
            "• <code>/pantau teknologi</code>\n"
            "• <code>/pantau ekonomi digital</code>\n"
            "• <code>/pantau @username_threads</code> <i>(opsional via APIFY_API_TOKEN)</i>",
            parse_mode="HTML",
        )
        return

    ok, result = add_digest_topic(raw_topic)
    if ok:
        await update.message.reply_text(
            f"✅ Topik pantauan baru ditambahkan: <b>{html.escape(result)}</b>\n\n"
            "Ketik <code>/listpantau</code> untuk melihat daftar topik aktif atau <code>/trending</code> untuk uji langsung.",
            parse_mode="HTML",
        )
    else:
        await update.message.reply_text(f"⚠️ {html.escape(result)}", parse_mode="HTML")


async def listpantau_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk perintah /listpantau (melihat topik, sumber, dan jadwal Trending Radar)"""
    topics = get_digest_topics()
    baris_topik = "\n".join(
        f"{idx}. <code>{html.escape(t)}</code>" for idx, t in enumerate(topics, 1)
    )
    jam_str = f"{AI_DIGEST_HOUR:02d}:{AI_DIGEST_MINUTE:02d} WIB"
    sumber_aktif = (
        "Google Trends (ID &amp; Global), Google News (Top &amp; Viral ID), "
        "Hacker News, Topik Pantauan RSS"
    )
    if ENABLE_REDDIT_SCRAPER:
        sumber_aktif += ", Reddit"

    pesan = (
        "📡 <b>PENGATURAN DAILY VIRAL &amp; TRENDING RADAR</b>\n\n"
        f"⏰ <b>Jadwal Harian:</b> Setiap hari pukul <b>{jam_str}</b>\n"
        f"🧠 <b>Perangkum:</b> Gemini API (<code>{html.escape(GEMINI_MODEL)}</code>)\n"
        f"🌐 <b>Sumber Aktif:</b> {sumber_aktif}\n\n"
        f"🏷️ <b>Topik Pantauan Aktif ({len(topics)}):</b>\n"
        f"{baris_topik}\n\n"
        "💡 <i>Gunakan <code>/pantau [Topik]</code> untuk menambah atau "
        "<code>/hapuspantau [Nomor/Nama]</code> untuk menghapus.</i>"
    )
    await update.message.reply_text(pesan, parse_mode="HTML")


async def hapuspantau_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk perintah /hapuspantau [Nomor atau Nama Topik]"""
    target = " ".join(context.args).strip() if context.args else ""
    if not target:
        await update.message.reply_text(
            "⚠️ Masukkan nomor atau nama topik yang ingin dihapus.\n\n"
            "💡 <b>Contoh:</b>\n"
            "• <code>/hapuspantau 2</code>\n"
            "• <code>/hapuspantau viral</code>\n\n"
            "Ketik <code>/listpantau</code> untuk melihat nomor topik aktif.",
            parse_mode="HTML",
        )
        return

    ok, result = remove_digest_topic(target)
    if ok:
        await update.message.reply_text(
            f"🗑️ Topik pantauan <b>{html.escape(result)}</b> berhasil dihapus.\n\n"
            "Ketik <code>/listpantau</code> untuk melihat daftar terbaru.",
            parse_mode="HTML",
        )
    else:
        await update.message.reply_text(f"❌ {html.escape(result)}", parse_mode="HTML")
