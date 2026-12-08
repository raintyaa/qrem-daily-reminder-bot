import argparse
import asyncio
import os
import random
import re

from config import (
    THREADS_BROWSER_CHANNEL,
    THREADS_HEADLESS,
    THREADS_MAX_POSTS,
    THREADS_PROFILE_DIR,
)
from scraper import clean_html_text, normalize_item

THREADS_BASE_URL = "https://www.threads.com"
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
        return f"{THREADS_BASE_URL}{url}"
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


def _import_playwright():
    """Mengimpor Playwright secara lazy agar server Railway tanpa browser tidak terpengaruh"""
    try:
        from playwright.async_api import async_playwright
        return async_playwright
    except ImportError as exc:
        raise ThreadsScraperError(
            "Playwright belum terpasang di environment lokal. "
            "Jalankan: pip install -r requirements-local.txt && playwright install chromium "
            "(atau isi THREADS_BROWSER_CHANNEL=msedge di .env)."
        ) from exc


def _build_context_kwargs(use_headless: bool, use_channel: str | None) -> dict:
    kwargs = {
        "headless": use_headless,
        "viewport": {"width": 1280, "height": 900},
        "locale": "id-ID",
    }
    if use_channel:
        kwargs["channel"] = use_channel
    return kwargs


_EXTRACT_POSTS_JS = """
() => {
    const results = [];
    const seen = new Set();
    const links = document.querySelectorAll('a[href*="/post/"]');
    for (const anchor of links) {
        const href = anchor.getAttribute('href') || '';
        if (!href || seen.has(href)) continue;
        seen.add(href);

        const container =
            anchor.closest('[data-pressable-container="true"]') ||
            anchor.closest('article') ||
            anchor.parentElement?.parentElement?.parentElement ||
            anchor.parentElement;
        if (!container) continue;

        const text = (container.innerText || '').trim();
        const timeEl = container.querySelector('time');
        const timestamp = timeEl ? (timeEl.getAttribute('datetime') || timeEl.innerText || '') : '';
        const matchUser = href.match(/\\/@([^/]+)\\//);
        const username = matchUser ? matchUser[1] : '';

        results.push({
            username,
            text,
            url: href,
            timestamp
        });
    }
    return results;
}
"""


async def login_threads_session(
    profile_dir: str | None = None,
    channel: str | None = None,
) -> None:
    """Membuka jendela browser nyata agar pengguna login manual ke Threads dan menyimpan sesi"""
    async_playwright = _import_playwright()
    target_dir = (profile_dir or THREADS_PROFILE_DIR).strip()
    os.makedirs(target_dir, exist_ok=True)
    use_channel = channel if channel is not None else THREADS_BROWSER_CHANNEL

    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=target_dir,
            **_build_context_kwargs(use_headless=False, use_channel=use_channel),
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(f"{THREADS_BASE_URL}/login", wait_until="domcontentloaded", timeout=30000)
            print("\n[Threads Login] Silakan login akun Threads kamu di jendela browser yang terbuka.")
            print(f"[Threads Login] Sesi akan tersimpan otomatis di: {target_dir}")
            await asyncio.to_thread(
                input,
                "[Threads Login] Jika Home Feed Threads sudah muncul, tekan ENTER di terminal ini untuk menyimpan & menutup browser...",
            )
        finally:
            await context.close()
    print("[Threads Login] Profil sesi berhasil disimpan.")


async def scrape_threads_home_feed(
    max_posts: int | None = None,
    headless: bool | None = None,
    profile_dir: str | None = None,
    channel: str | None = None,
    scroll_rounds: int = 4,
) -> list:
    """Mengambil postingan terbaru dari Home Feed Threads menggunakan profil sesi browser lokal"""
    target_dir = (profile_dir or THREADS_PROFILE_DIR).strip()
    if not has_saved_threads_profile(target_dir):
        raise ThreadsAuthError(
            "Profil login Threads belum ada. Jalankan: python threads_scraper.py --login"
        )

    async_playwright = _import_playwright()
    use_headless = THREADS_HEADLESS if headless is None else headless
    use_channel = channel if channel is not None else THREADS_BROWSER_CHANNEL
    limit = max_posts if max_posts is not None else THREADS_MAX_POSTS

    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=target_dir,
            **_build_context_kwargs(use_headless=use_headless, use_channel=use_channel),
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(f"{THREADS_BASE_URL}/", wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(2.0)

            current_url = (page.url or "").lower()
            has_login_form = await page.locator('input[name="username"], form[action*="login"]').count() > 0
            if "/login" in current_url or has_login_form:
                raise ThreadsAuthError(
                    "Sesi login Threads kedaluwarsa. Jalankan ulang: python threads_scraper.py --login"
                )

            raw_posts = []
            for idx in range(max(1, int(scroll_rounds))):
                batch = await page.evaluate(_EXTRACT_POSTS_JS)
                if isinstance(batch, list):
                    raw_posts.extend(batch)
                if len(parse_threads_posts(raw_posts, max_posts=limit)) >= limit:
                    break
                if idx < scroll_rounds - 1:
                    await page.mouse.wheel(0, 1400)
                    await asyncio.sleep(random.uniform(1.2, 2.2))

            return parse_threads_posts(raw_posts, max_posts=limit)
        finally:
            await context.close()


def _main() -> None:
    parser = argparse.ArgumentParser(
        description="Utilitas lokal scraping Home Feed Threads berbasis Playwright."
    )
    parser.add_argument("--login", action="store_true", help="Buka browser untuk login manual & simpan profil sesi.")
    parser.add_argument("--test", action="store_true", help="Uji tarik postingan Home Feed Threads.")
    parser.add_argument("--headed", action="store_true", help="Jalankan browser dengan UI terlihat (non-headless).")
    parser.add_argument("--channel", default=None, help="Channel browser sistem (misal: msedge atau chrome).")
    args = parser.parse_args()

    if args.login:
        asyncio.run(login_threads_session(channel=args.channel))
        return

    if args.test:
        posts = asyncio.run(
            scrape_threads_home_feed(
                headless=False if args.headed else None,
                channel=args.channel,
            )
        )
        print(f"[Threads Test] Berhasil menarik {len(posts)} postingan unik:")
        for i, item in enumerate(posts[:10], 1):
            print(f"{i}. [{item['source']}] {item['title']} -> {item['url']}")
        return

    parser.print_help()


if __name__ == "__main__":
    _main()
