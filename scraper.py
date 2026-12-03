import asyncio
import html
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote_plus, urlparse, urlunparse

import httpx

from config import APIFY_API_TOKEN

HTTP_TIMEOUT = 12.0
USER_AGENT = "QremAIDigestBot/1.0 (+https://github.com/raintyaa/qrem-daily-reminder-bot)"
DEFAULT_REDDIT_SUBS = ("LocalLLaMA", "ClaudeAI", "ChatGPTCoding", "artificial")

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")


def clean_html_text(raw: str, max_len: int = 280) -> str:
    """Menghapus tag HTML, merapikan spasi, dan memotong teks panjang"""
    if not raw:
        return ""
    unescaped = html.unescape(str(raw))
    no_tags = _HTML_TAG_RE.sub(" ", unescaped)
    cleaned = _WHITESPACE_RE.sub(" ", no_tags).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def canonicalize_url(url: str) -> str:
    """Menormalkan URL agar deduplikasi konsisten (buang fragment & trailing slash)"""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
        path = parsed.path.rstrip("/") if parsed.path != "/" else "/"
        return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path, "", parsed.query, ""))
    except Exception:
        return raw


def normalize_item(
    *,
    source: str,
    title: str,
    url: str,
    snippet: str = "",
    published: str = "",
    score: int = 0,
    item_id: str | None = None,
) -> dict | None:
    """Membentuk struktur standar item berita untuk deduplikasi dan perangkuman"""
    clean_title = clean_html_text(title, max_len=200)
    clean_url = canonicalize_url(url)
    if not clean_title or not clean_url:
        return None
    return {
        "id": str(item_id).strip() if item_id else clean_url,
        "source": source,
        "title": clean_title,
        "url": clean_url,
        "snippet": clean_html_text(snippet, max_len=280),
        "published": str(published or "").strip(),
        "score": int(score or 0),
    }


def build_http_client() -> httpx.AsyncClient:
    """Membuat HTTP client ringan dengan timeout ketat untuk lingkungan Railway 24/7"""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(HTTP_TIMEOUT),
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    )
