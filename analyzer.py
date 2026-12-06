import html
import json
import re
from urllib.parse import urlparse

import httpx

from config import GEMINI_API_KEY, GEMINI_MODEL, get_now_wib

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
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


async def call_gemini_api(
    prompt: str,
    api_key: str | None = None,
    model: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict:
    """Memanggil Gemini REST API (generateContent) tanpa dependency SDK tambahan"""
    key = (api_key if api_key is not None else GEMINI_API_KEY).strip()
    if not key or key == "your_gemini_api_key_here":
        raise RuntimeError("GEMINI_API_KEY belum dikonfigurasi.")

    model_name = (model or GEMINI_MODEL or "gemini-2.5-flash").strip()
    endpoint = f"{GEMINI_API_BASE}/{model_name}:generateContent"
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
        resp = await http_client.post(endpoint, headers=headers, json=payload)
        resp.raise_for_status()
        body = resp.json()
    finally:
        if owns_client:
            await http_client.aclose()

    candidates = body.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini tidak mengembalikan kandidat jawaban.")
    parts = candidates[0].get("content", {}).get("parts") or []
    raw_text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()
    if not raw_text:
        raise RuntimeError("Respons teks dari Gemini kosong.")
    return parse_gemini_json(raw_text)
