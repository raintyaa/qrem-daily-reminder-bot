import os
import re

from config import THREADS_MAX_POSTS, THREADS_PROFILE_DIR
from scraper import clean_html_text, normalize_item

THREADS_URL_PATTERNS = ("https://www.threads.com/", "https://www.threads.net/")
_POST_ID_RE = re.compile(r"/@[^/]+/post/([A-Za-z0-9_-]+)")
_USERNAME_RE = re.compile(r"/@([^/]+)/")


class ThreadsScraperError(RuntimeError):
    """Error umum saat menjalankan scraper lokal Threads."""


class ThreadsAuthError(ThreadsScraperError):
    """Error khusus bila profil login Threads belum ada atau sesi kedaluwarsa."""


def has_saved_threads_profile(profile_dir: str | None = None) -> bool:
    """Memeriksa apakah direktori profil sesi browser Threads sudah tersedia dan berisi file"""
    target = (profile_dir or THREADS_PROFILE_DIR).strip()
    if not target or not os.path.isdir(target):
        return False
    try:
        return any(os.scandir(target))
    except OSError:
        return False


def extract_threads_post_id(url: str) -> str | None:
    """Mengambil ID unik postingan dari URL Threads `/@username/post/<id>`"""
    match = _POST_ID_RE.search(str(url or ""))
    return match.group(1) if match else None


def _normalize_threads_url(raw_url: str) -> str:
    url = str(raw_url or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        return f"https:{url}"
    if url.startswith("/"):
        return f"https://www.threads.net{url}"
    return url


def parse_threads_posts(raw_posts: list, max_posts: int | None = None) -> list:
    """
    Membersihkan, menormalkan, dan menduplikasi postingan mentah hasil ekstrak Threads Home Feed.
    Fungsi murni tanpa dependensi Playwright agar mudah diuji.
    """
    limit = max_posts if max_posts is not None else THREADS_MAX_POSTS
    limit = max(1, int(limit))

    items = []
    seen_keys = set()

    for post in raw_posts or []:
        if not isinstance(post, dict):
            continue

        clean_text = clean_html_text(post.get("text", ""), max_len=280)
        if len(clean_text) < 15:
            continue

        full_url = _normalize_threads_url(post.get("url", ""))
        if not full_url:
            continue

        username = str(post.get("username") or "").strip().lstrip("@")
        if not username:
            match_user = _USERNAME_RE.search(full_url)
            username = match_user.group(1) if match_user else "threads"

        post_id = extract_threads_post_id(full_url)
        item = normalize_item(
            source=f"Threads Home (@{username})",
            title=clean_text[:150],
            url=full_url,
            snippet=clean_text,
            published=str(post.get("timestamp") or ""),
            item_id=f"threads_home:{post_id}" if post_id else None,
        )
        if not item:
            continue

        key_id = item.get("id", "")
        key_url = item.get("url", "")
        if (key_id and key_id in seen_keys) or (key_url and key_url in seen_keys):
            continue

        if key_id:
            seen_keys.add(key_id)
        if key_url:
            seen_keys.add(key_url)

        items.append(item)
        if len(items) >= limit:
            break

    return items
