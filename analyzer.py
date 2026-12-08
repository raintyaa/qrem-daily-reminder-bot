import html
import json
import re
from urllib.parse import urlparse

import httpx

from config import GEMINI_API_KEY, GEMINI_MODEL, get_now_wib

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_GEMINI_MODEL = "gemini-3.6-flash"
FALLBACK_GEMINI_MODELS = ("gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3-flash-preview")
GEMINI_TIMEOUT = 25.0
TELEGRAM_MAX_LEN = 4000

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def _select_candidate_items(items: list, max_items: int = 35) -> list:
    """Memilih item terbaik dengan menjaga variasi antar sumber agar prompt tetap hemat token"""
    if len(items) <= max_items:
        return list(items)

    by_source: dict[str, list] = {}
    for item in items:
        src = item.get("source", "Lainnya")
        by_source.setdefault(src, []).append(item)

    for bucket in by_source.values():
        bucket.sort(key=lambda x: int(x.get("score") or 0), reverse=True)

    selected = []
    while len(selected) < max_items and by_source:
        empty_keys = []
        for src, bucket in by_source.items():
            if not bucket:
                empty_keys.append(src)
                continue
            selected.append(bucket.pop(0))
            if len(selected) >= max_items:
                break
        for k in empty_keys:
            by_source.pop(k, None)
    return selected


def build_gemini_prompt(items: list, max_items: int = 35) -> str:
    """Menyusun prompt ringkas agar Gemini menyaring noise dan merangkum ke 3 kategori JSON"""
    candidates = _select_candidate_items(items, max_items=max_items)
    lines = []
    for idx, item in enumerate(candidates, 1):
        title = item.get("title", "")
        source = item.get("source", "")
        url = item.get("url", "")
        snippet = item.get("snippet", "")
        snippet_part = f" | Cuplikan: {snippet[:160]}" if snippet else ""
        lines.append(f"{idx}. [{source}] {title}{snippet_part} | URL: {url}")

    daftar_mentah = "\n".join(lines)
    return (
        "Kamu adalah kurator berita AI untuk mahasiswa & developer Indonesia.\n"
        "Dari daftar artikel/postingan mentah berikut, saring spam/noise/meme/topik non-AI, "
        "lalu pilih informasi paling penting dan rangkum dalam Bahasa Indonesia yang ringkas, jelas, dan natural.\n\n"
        "Kelompokkan hasil ke tepat 3 kategori JSON berikut (maksimal 4 item per kategori, boleh kosong [] jika tidak ada yang relevan):\n"
        '1. "rilis": Rilis model AI baru, update besar LLM, atau tools open-source AI baru.\n'
        '2. "deals": Info method, promo, kredit gratis, free API tier, atau plan AI gratis/murah.\n'
        '3. "tren": Sorotan tren AI, benchmark menarik, atau berita ekosistem AI terbaru.\n\n'
        "Format WAJIB JSON valid tanpa teks tambahan:\n"
        '{\n'
        '  "rilis": [{"judul": "...", "ringkasan": "1 kalimat padat", "sumber": "...", "url": "https://..."}],\n'
        '  "deals": [{"judul": "...", "ringkasan": "1 kalimat padat", "sumber": "...", "url": "https://..."}],\n'
        '  "tren": [{"judul": "...", "ringkasan": "1 kalimat padat", "sumber": "...", "url": "https://..."}]\n'
        '}\n'
        "Aturan ketat:\n"
        "- Gunakan HANYA URL asli yang ada di daftar mentah, jangan mengarang URL.\n"
        "- Jangan masukkan item yang sama ke lebih dari satu kategori.\n\n"
        f"Daftar mentah:\n{daftar_mentah}"
    )


def parse_gemini_json(raw_text: str) -> dict:
    """Mem-parsing keluaran teks JSON dari Gemini menjadi struktur 3 kategori yang bersih"""
    cleaned = _CODE_FENCE_RE.sub("", (raw_text or "").strip()).strip()
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("Respons Gemini bukan objek JSON.")

    result = {"rilis": [], "deals": [], "tren": []}
    for key in result:
        entries = data.get(key, [])
        if not isinstance(entries, list):
            continue
        valid_entries = []
        for entry in entries[:4]:
            if not isinstance(entry, dict):
                continue
            judul = str(entry.get("judul") or "").strip()
            ringkasan = str(entry.get("ringkasan") or "").strip()
            sumber = str(entry.get("sumber") or "").strip()
            url = str(entry.get("url") or "").strip()
            if not judul:
                continue
            valid_entries.append({
                "judul": judul,
                "ringkasan": ringkasan,
                "sumber": sumber,
                "url": url,
            })
        result[key] = valid_entries
    return result


def _short_error_reason(exc: Exception) -> str:
    """Meringkas pesan error HTTP/runtime agar aman & ringkas ditampilkan di Telegram"""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        detail = ""
        try:
            err_json = exc.response.json()
            if isinstance(err_json, dict):
                err_obj = err_json.get("error")
                if isinstance(err_obj, dict):
                    detail = str(err_obj.get("message") or "").strip()
        except Exception:
            detail = ""
        if detail:
            first_line = " ".join(detail.split())
            text = f"HTTP {status}: {first_line}"
        else:
            text = f"HTTP {status}"
        return text[:137].rstrip() + "..." if len(text) > 140 else text

    first_line = (str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__).strip()
    return first_line[:137].rstrip() + "..." if len(first_line) > 140 else first_line


async def call_gemini_api(
    prompt: str,
    api_key: str | None = None,
    model: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict:
    """Memanggil Gemini REST API (generateContent) dengan auto-fallback jika model 404/503"""
    key = (api_key if api_key is not None else GEMINI_API_KEY).strip()
    if not key or key == "your_gemini_api_key_here":
        raise RuntimeError("GEMINI_API_KEY belum dikonfigurasi.")

    primary = (model or GEMINI_MODEL or DEFAULT_GEMINI_MODEL).strip()
    candidate_models = list(dict.fromkeys([primary, *FALLBACK_GEMINI_MODELS]))

    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": key,
    }

    owns_client = client is None
    http_client = client if client is not None else httpx.AsyncClient(timeout=httpx.Timeout(GEMINI_TIMEOUT))
    try:
        body = None
        for idx, model_name in enumerate(candidate_models):
            endpoint = f"{GEMINI_API_BASE}/{model_name}:generateContent"
            resp = await http_client.post(endpoint, headers=headers, json=payload)
            if resp.status_code in (404, 503) and idx < len(candidate_models) - 1:
                print(f"[AI Digest] Model '{model_name}' HTTP {resp.status_code}, mencoba model cadangan...")
                continue
            resp.raise_for_status()
            body = resp.json()
            break
    finally:
        if owns_client:
            await http_client.aclose()

    candidates = (body or {}).get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini tidak mengembalikan kandidat jawaban.")
    parts = candidates[0].get("content", {}).get("parts") or []
    raw_text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()
    if not raw_text:
        raise RuntimeError("Respons teks dari Gemini kosong.")
    return parse_gemini_json(raw_text)


def _is_safe_http_url(url: str) -> bool:
    """Memastikan tautan hanya memakai skema http/https yang valid"""
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def format_digest_message(
    summary: dict,
    date_label: str | None = None,
    note: str | None = None,
) -> str:
    """Merangkai hasil 3 kategori menjadi pesan HTML Telegram yang rapi dan aman"""
    tanggal = date_label or get_now_wib().strftime("%d-%m-%Y")
    sections = [
        ("rilis", "🚀 <b>Rilis Model &amp; Tools Baru</b>"),
        ("deals", "💸 <b>Info Plan / AI Gratis &amp; Murah</b>"),
        ("tren", "🔥 <b>Sorotan Tren AI</b>"),
    ]

    blocks = [f"🤖 <b>AI NEWS &amp; DEALS DIGEST — {html.escape(tanggal)}</b>"]
    total_items = 0

    for key, heading in sections:
        entries = summary.get(key) or []
        if not entries:
            continue
        lines = [heading]
        for entry in entries:
            judul = html.escape(entry.get("judul", "").strip())
            if not judul:
                continue
            ringkasan = html.escape(entry.get("ringkasan", "").strip())
            sumber = html.escape(entry.get("sumber", "").strip())
            url = entry.get("url", "").strip()

            if _is_safe_http_url(url):
                title_part = f'<a href="{html.escape(url, quote=True)}">{judul}</a>'
            else:
                title_part = f"<b>{judul}</b>"

            src_part = f" <i>({sumber})</i>" if sumber else ""
            if ringkasan:
                lines.append(f"• {title_part}{src_part}\n  {ringkasan}")
            else:
                lines.append(f"• {title_part}{src_part}")
            total_items += 1

        if len(lines) > 1:
            blocks.append("\n".join(lines))

    if total_items == 0:
        return (
            f"🤖 <b>AI NEWS &amp; DEALS DIGEST — {html.escape(tanggal)}</b>\n\n"
            "Belum ada sorotan AI baru yang menonjol hari ini. "
            "Coba lagi nanti atau gunakan <code>/aidigest fresh</code>."
        )

    if note:
        blocks.append(f"<i>ℹ️ {html.escape(note)}</i>")

    blocks.append("<i>Ketik /listpantau untuk melihat atau mengubah topik pantauan.</i>")
    message = "\n\n".join(blocks)
    if len(message) > TELEGRAM_MAX_LEN:
        message = message[: TELEGRAM_MAX_LEN - 25].rstrip() + "\n\n<i>…(ringkasan dipotong)</i>"
    return message


def format_fallback_digest(items: list, reason: str, date_label: str | None = None) -> str:
    """Fallback daftar tautan mentah (terbaik) jika Gemini API sedang gagal atau belum dikonfigurasi"""
    top_items = _select_candidate_items(items, max_items=9)
    deals_kw = ("gratis", "free", "promo", "murah", "credit", "kredit", "tier", "deal", "diskon")
    rilis_kw = ("release", "rilis", "launch", "open source", "open-source", "open-weight", "model", "v2", "v3", "sdk")

    summary = {"rilis": [], "deals": [], "tren": []}
    for item in top_items:
        title_low = f"{item.get('title', '')} {item.get('snippet', '')}".lower()
        entry = {
            "judul": item.get("title", ""),
            "ringkasan": "",
            "sumber": item.get("source", ""),
            "url": item.get("url", ""),
        }
        if any(k in title_low for k in deals_kw) and len(summary["deals"]) < 3:
            summary["deals"].append(entry)
        elif any(k in title_low for k in rilis_kw) and len(summary["rilis"]) < 3:
            summary["rilis"].append(entry)
        elif len(summary["tren"]) < 3:
            summary["tren"].append(entry)

    return format_digest_message(
        summary,
        date_label=date_label,
        note=f"Mode ringkasan cepat tanpa Gemini ({reason}).",
    )


async def summarize_digest(
    items: list,
    api_key: str | None = None,
    model: str | None = None,
    client: httpx.AsyncClient | None = None,
    date_label: str | None = None,
) -> tuple:
    """
    Merangkum daftar item mentah via Gemini API dan mengembalikan (pesan_html, used_gemini).
    Jika Gemini gagal/key kosong, otomatis fallback ke mode tautan terkurasi agar bot tetap responsif.
    """
    if not items:
        tanggal = date_label or get_now_wib().strftime("%d-%m-%Y")
        return (
            f"🤖 <b>AI NEWS &amp; DEALS DIGEST — {html.escape(tanggal)}</b>\n\n"
            "Belum ada berita atau info AI baru sejak pengiriman terakhir.",
            False,
        )

    prompt = build_gemini_prompt(items)
    try:
        summary = await call_gemini_api(prompt, api_key=api_key, model=model, client=client)
        return format_digest_message(summary, date_label=date_label), True
    except Exception as e:
        print(f"[AI Digest] Gemini API gagal, memakai fallback: {e}")
        return format_fallback_digest(items, reason=_short_error_reason(e), date_label=date_label), False
