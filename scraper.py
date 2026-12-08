import asyncio
import html
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote_plus, urlparse, urlunparse

import httpx

from config import APIFY_API_TOKEN, ENABLE_REDDIT_SCRAPER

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


def parse_rss_xml(xml_text: str, source_name: str, limit: int = 12) -> list:
    """Mem-parsing RSS 2.0 maupun Atom XML menggunakan stdlib ElementTree"""
    items = []
    if not xml_text:
        return items
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    # RSS 2.0 (<channel><item>...)
    rss_items = root.findall(".//item")
    if rss_items:
        for node in rss_items[:limit]:
            title = node.findtext("title") or ""
            link = node.findtext("link") or ""
            desc = node.findtext("description") or ""
            pub = node.findtext("pubDate") or ""
            guid = node.findtext("guid") or ""
            item = normalize_item(
                source=source_name,
                title=title,
                url=link,
                snippet=desc,
                published=pub,
                item_id=guid or None,
            )
            if item:
                items.append(item)
        return items

    # Atom (<feed><entry>...) - berguna untuk fallback Reddit .rss
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    entries = root.findall("atom:entry", ns) or root.findall("entry")
    for entry in entries[:limit]:
        title = entry.findtext("atom:title", default="", namespaces=ns) or entry.findtext("title") or ""
        link_el = entry.find("atom:link", ns)
        if link_el is None:
            link_el = entry.find("link")
        link = link_el.attrib.get("href", "") if link_el is not None else ""
        content = (
            entry.findtext("atom:content", default="", namespaces=ns)
            or entry.findtext("atom:summary", default="", namespaces=ns)
            or entry.findtext("content")
            or ""
        )
        updated = (
            entry.findtext("atom:updated", default="", namespaces=ns)
            or entry.findtext("updated")
            or ""
        )
        entry_id = entry.findtext("atom:id", default="", namespaces=ns) or entry.findtext("id") or ""
        item = normalize_item(
            source=source_name,
            title=title,
            url=link,
            snippet=content,
            published=updated,
            item_id=entry_id or None,
        )
        if item:
            items.append(item)
    return items


async def fetch_google_news_id(client: httpx.AsyncClient, topics: list, limit: int = 12) -> list:
    """Mengambil berita AI berbahasa Indonesia via Google News Search RSS"""
    keywords = [t for t in topics if t and not t.startswith("@")][:8]
    if not keywords:
        keywords = ["AI gratis", "model AI baru", "promo AI", "Claude", "Gemini"]

    query_expr = " OR ".join(f'"{k}"' if " " in k else k for k in keywords)
    full_query = f"({query_expr}) when:2d"
    url = (
        "https://news.google.com/rss/search"
        f"?q={quote_plus(full_query)}&hl=id&gl=ID&ceid=ID:id"
    )
    resp = await client.get(url)
    resp.raise_for_status()
    return parse_rss_xml(resp.text, source_name="Google News ID", limit=limit)


async def fetch_threads_rss(client: httpx.AsyncClient, topics: list, limit: int = 8) -> list:
    """Mengambil postingan publik Threads yang terindeks melalui Google News RSS"""
    keywords = [t for t in topics if t and not t.startswith("@")][:6]
    if not keywords:
        keywords = ["AI", "Claude", "Gemini", "LLM", "promo AI", "AI gratis"]

    kw_expr = " OR ".join(f'"{k}"' if " " in k else k for k in keywords)
    full_query = f"(site:threads.net OR site:threads.com) ({kw_expr}) when:3d"
    url = (
        "https://news.google.com/rss/search"
        f"?q={quote_plus(full_query)}&hl=id&gl=ID&ceid=ID:id"
    )
    resp = await client.get(url)
    resp.raise_for_status()
    return parse_rss_xml(resp.text, source_name="Threads", limit=limit)


async def fetch_apify_threads(client: httpx.AsyncClient, topics: list, limit: int = 6) -> list:
    """Opsional: mengambil postingan akun @threads via 1 HTTP request Apify bila APIFY_API_TOKEN diisi"""
    handles = [t.lstrip("@").strip() for t in topics if isinstance(t, str) and t.startswith("@") and len(t) > 1]
    if not APIFY_API_TOKEN or not handles:
        return []

    # ponytail: integrasi Apify opsional lewat 1 sync endpoint; upgrade ke actor spesifik jika diperlukan
    endpoint = (
        "https://api.apify.com/v2/acts/apify~threads-scraper/run-sync-get-dataset-items"
        f"?token={quote_plus(APIFY_API_TOKEN)}&limit={limit}"
    )
    resp = await client.post(endpoint, json={"usernames": handles[:5], "maxPosts": limit})
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list):
        return []

    items = []
    for post in data[:limit]:
        if not isinstance(post, dict):
            continue
        text = post.get("text") or post.get("caption") or ""
        post_url = post.get("url") or post.get("permalink") or ""
        username = post.get("username") or "threads"
        post_id = post.get("id") or post.get("code")
        item = normalize_item(
            source=f"Threads @{username}",
            title=text[:140] if text else f"Postingan @{username}",
            url=post_url,
            snippet=text,
            published=str(post.get("takenAt") or post.get("timestamp") or ""),
            score=int(post.get("likeCount") or 0),
            item_id=f"threads:{post_id}" if post_id else None,
        )
        if item:
            items.append(item)
    return items


async def fetch_reddit_subreddit(client: httpx.AsyncClient, subreddit: str, limit: int = 8) -> list:
    """Mengambil postingan populer dari 1 subreddit (JSON publik, fallback ke Atom RSS jika diblokir)"""
    source_name = f"Reddit r/{subreddit}"
    json_url = f"https://www.reddit.com/r/{subreddit}/hot.json?limit={limit}"
    try:
        resp = await client.get(json_url, headers={"Accept": "application/json"})
        if resp.status_code == 200:
            payload = resp.json()
            children = payload.get("data", {}).get("children", [])
            items = []
            for child in children:
                post = child.get("data", {})
                if post.get("stickied"):
                    continue
                permalink = post.get("permalink", "")
                post_url = f"https://www.reddit.com{permalink}" if permalink else (post.get("url") or "")
                post_id = post.get("id")
                item = normalize_item(
                    source=source_name,
                    title=post.get("title", ""),
                    url=post_url,
                    snippet=post.get("selftext", ""),
                    published=str(post.get("created_utc", "")),
                    score=int(post.get("ups") or post.get("score") or 0),
                    item_id=f"reddit:{post_id}" if post_id else None,
                )
                if item:
                    items.append(item)
            return items
    except Exception:
        pass

    # Fallback ke Atom RSS publik Reddit
    rss_url = f"https://www.reddit.com/r/{subreddit}/.rss"
    resp_rss = await client.get(rss_url)
    resp_rss.raise_for_status()
    return parse_rss_xml(resp_rss.text, source_name=source_name, limit=limit)


async def fetch_reddit_feeds(
    client: httpx.AsyncClient,
    subreddits: tuple = DEFAULT_REDDIT_SUBS,
    limit_per_sub: int = 6,
) -> tuple:
    """Mengambil feed dari subreddit AI secara berurutan dengan jeda singkat & isolasi error"""
    if not subreddits:
        return [], []

    items = []
    errors = []
    for idx, sub in enumerate(subreddits):
        if idx > 0:
            await asyncio.sleep(0.4)
        try:
            sub_items = await fetch_reddit_subreddit(client, sub, limit=limit_per_sub)
            items.extend(sub_items)
        except Exception as res:
            errors.append(f"Reddit r/{sub}: {res}")
    return items, errors


async def fetch_google_news_global_ai(client: httpx.AsyncClient, limit: int = 10) -> list:
    """Mengambil berita rilis AI, open-source, dan promo API global via Google News Search RSS"""
    query = '(LLM OR Gemini OR Claude OR OpenAI OR DeepSeek OR "free AI API") when:2d'
    url = (
        "https://news.google.com/rss/search"
        f"?q={quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"
    )
    resp = await client.get(url)
    resp.raise_for_status()
    return parse_rss_xml(resp.text, source_name="Google News Global AI", limit=limit)


async def fetch_huggingface_blog(client: httpx.AsyncClient, limit: int = 8) -> list:
    """Mengambil artikel rilis model & tools open-source terbaru dari Hugging Face Blog RSS"""
    url = "https://huggingface.co/blog/feed.xml"
    resp = await client.get(url)
    resp.raise_for_status()
    return parse_rss_xml(resp.text, source_name="Hugging Face Blog", limit=limit)


async def fetch_techcrunch_ai(client: httpx.AsyncClient, limit: int = 8) -> list:
    """Mengambil berita tren & produk AI terbaru dari TechCrunch AI RSS"""
    url = "https://techcrunch.com/category/artificial-intelligence/feed/"
    resp = await client.get(url)
    resp.raise_for_status()
    return parse_rss_xml(resp.text, source_name="TechCrunch AI", limit=limit)


async def fetch_hackernews_stories(client: httpx.AsyncClient, limit: int = 12) -> list:
    """Mengambil cerita AI/LLM populer 48 jam terakhir melalui Algolia HN API publik"""
    since_ts = int(time.time()) - 48 * 3600
    url = (
        "https://hn.algolia.com/api/v1/search_by_date"
        f"?query=AI+OR+LLM+OR+Gemini+OR+Claude+OR+OpenAI+OR+DeepSeek"
        f"&tags=story&numericFilters=points>20,created_at_i>{since_ts}"
        f"&hitsPerPage={limit}"
    )
    resp = await client.get(url)
    resp.raise_for_status()
    payload = resp.json()
    hits = payload.get("hits", [])

    items = []
    for hit in hits[:limit]:
        obj_id = str(hit.get("objectID") or "").strip()
        story_url = hit.get("url") or (f"https://news.ycombinator.com/item?id={obj_id}" if obj_id else "")
        item = normalize_item(
            source="Hacker News",
            title=hit.get("title") or hit.get("story_title") or "",
            url=story_url,
            snippet=hit.get("story_text") or "",
            published=str(hit.get("created_at") or ""),
            score=int(hit.get("points") or 0),
            item_id=f"hn:{obj_id}" if obj_id else None,
        )
        if item:
            items.append(item)
    return items


async def collect_all_sources(
    topics: list | None = None,
    client: httpx.AsyncClient | None = None,
    subreddits: tuple | None = None,
    include_local_threads: bool = False,
    local_threads_fetcher=None,
) -> tuple:
    """
    Menarik data dari seluruh sumber secara paralel dengan isolasi error per sumber.
    Jika satu sumber gagal/timeout, sumber lainnya tetap berjalan normal.
    """
    active_topics = list(topics) if topics else ["AI gratis", "model AI baru", "promo AI", "Claude", "Gemini"]
    active_subs = subreddits if subreddits is not None else (DEFAULT_REDDIT_SUBS if ENABLE_REDDIT_SCRAPER else ())
    owns_client = client is None
    http_client = client if client is not None else build_http_client()

    async def _fetch_local_threads() -> list:
        if not include_local_threads:
            return []
        if local_threads_fetcher is not None:
            return await local_threads_fetcher()
        from threads_scraper import scrape_threads_home_feed
        return await scrape_threads_home_feed()

    try:
        (
            gnews_id_res,
            gnews_global_res,
            threads_res,
            apify_res,
            hf_res,
            tc_res,
            reddit_res,
            hn_res,
            local_threads_res,
        ) = await asyncio.gather(
            fetch_google_news_id(http_client, active_topics),
            fetch_google_news_global_ai(http_client),
            fetch_threads_rss(http_client, active_topics),
            fetch_apify_threads(http_client, active_topics),
            fetch_huggingface_blog(http_client),
            fetch_techcrunch_ai(http_client),
            fetch_reddit_feeds(http_client, subreddits=active_subs),
            fetch_hackernews_stories(http_client),
            _fetch_local_threads(),
            return_exceptions=True,
        )
    finally:
        if owns_client:
            await http_client.aclose()

    raw_items = []
    errors = []

    for label, result in (
        ("Google News ID", gnews_id_res),
        ("Google News Global AI", gnews_global_res),
        ("Threads RSS", threads_res),
        ("Threads Apify", apify_res),
        ("Hugging Face Blog", hf_res),
        ("TechCrunch AI", tc_res),
        ("Hacker News", hn_res),
        ("Threads Home (Lokal)", local_threads_res),
    ):
        if isinstance(result, Exception):
            errors.append(f"{label}: {result}")
        else:
            raw_items.extend(result)

    if isinstance(reddit_res, Exception):
        errors.append(f"Reddit: {reddit_res}")
    else:
        r_items, r_errors = reddit_res
        raw_items.extend(r_items)
        errors.extend(r_errors)

    # Deduplikasi intra-run berdasarkan ID dan URL kanonis
    deduped = []
    seen_keys = set()
    for item in raw_items:
        key_id = item.get("id", "")
        key_url = item.get("url", "")
        if (key_id and key_id in seen_keys) or (key_url and key_url in seen_keys):
            continue
        if key_id:
            seen_keys.add(key_id)
        if key_url:
            seen_keys.add(key_url)
        deduped.append(item)

    return deduped, errors
