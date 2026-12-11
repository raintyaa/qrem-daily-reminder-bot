import asyncio
import html
import re
import xml.etree.ElementTree as ET
from urllib.parse import quote_plus, urlparse, urlunparse

import httpx

from config import APIFY_API_TOKEN, ENABLE_REDDIT_SCRAPER

HTTP_TIMEOUT = 12.0
USER_AGENT = "QremTrendingRadarBot/1.0 (+https://github.com/raintyaa/qrem-daily-reminder-bot)"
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


def _parse_traffic_score(raw: str) -> int:
    """Mengubah teks volume pencarian Google Trends (mis. '50K+', '2M+', '1,000+') menjadi angka"""
    text = str(raw or "").strip().upper().replace(",", "").replace("+", "").strip()
    if not text:
        return 0
    multiplier = 1
    if text.endswith("K"):
        multiplier = 1_000
        text = text[:-1].strip()
    elif text.endswith("M"):
        multiplier = 1_000_000
        text = text[:-1].strip()
    try:
        return int(float(text) * multiplier)
    except ValueError:
        return 0


def _child_by_local_name(parent: ET.Element, local_name: str) -> ET.Element | None:
    """Mencari anak XML pertama berdasarkan local name (mengabaikan prefix namespace)"""
    suffix = f"}}{local_name}"
    for child in parent:
        if child.tag == local_name or child.tag.endswith(suffix):
            return child
    return None


def _children_by_local_name(parent: ET.Element, local_name: str) -> list:
    """Mengembalikan semua anak XML yang cocok dengan local name"""
    suffix = f"}}{local_name}"
    return [c for c in parent if c.tag == local_name or c.tag.endswith(suffix)]


def parse_google_trends_rss(
    xml_text: str,
    geo: str = "ID",
    source_name: str = "Google Trends ID",
    limit: int = 12,
) -> list:
    """
    Mem-parsing RSS Google Trends harian beserta berita pemicunya (`ht:news_item`).
    Item tanpa konteks `news_item` valid otomatis dilewati untuk menyaring noise acak.
    """
    items = []
    if not xml_text:
        return items
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    for node in root.findall(".//item"):
        if len(items) >= limit:
            break
        query = clean_html_text(node.findtext("title") or "", max_len=100)
        if not query:
            continue

        traffic_el = _child_by_local_name(node, "approx_traffic")
        traffic_raw = (traffic_el.text or "").strip() if traffic_el is not None else ""
        pub = (node.findtext("pubDate") or "").strip()

        valid_news = []
        for ni in _children_by_local_name(node, "news_item"):
            t_el = _child_by_local_name(ni, "news_item_title")
            u_el = _child_by_local_name(ni, "news_item_url")
            s_el = _child_by_local_name(ni, "news_item_source")
            snip_el = _child_by_local_name(ni, "news_item_snippet")

            n_title = clean_html_text(t_el.text if t_el is not None else "", max_len=160)
            n_url = (u_el.text or "").strip() if u_el is not None else ""
            n_src = clean_html_text(s_el.text if s_el is not None else "", max_len=60)
            n_snip = clean_html_text(snip_el.text if snip_el is not None else "", max_len=140)
            if n_title and n_url:
                valid_news.append({
                    "title": n_title,
                    "url": n_url,
                    "source": n_src,
                    "snippet": n_snip,
                })

        if not valid_news:
            continue

        first_news = valid_news[0]
        title = (
            f"{query} ({traffic_raw}) — {first_news['title']}"
            if traffic_raw
            else f"{query} — {first_news['title']}"
        )

        snippet_parts = []
        for entry in valid_news[:2]:
            label = f"{entry['title']} ({entry['source']})" if entry["source"] else entry["title"]
            if entry["snippet"]:
                label = f"{label}: {entry['snippet']}"
            snippet_parts.append(label)

        slug = re.sub(r"\s+", "-", re.sub(r"[^a-z0-9\s]", " ", query.lower()).strip())
        item_id = f"gtrends:{geo.lower()}:{slug}" if slug else None

        item = normalize_item(
            source=source_name,
            title=title,
            url=first_news["url"],
            snippet=" | ".join(snippet_parts),
            published=pub,
            score=_parse_traffic_score(traffic_raw),
            item_id=item_id,
        )
        if item:
            items.append(item)

    return items


async def fetch_google_trends_rss(
    client: httpx.AsyncClient,
    geo: str = "ID",
    limit: int = 12,
) -> list:
    """Mengambil lonjakan pencarian Google Trends harian untuk wilayah tertentu (ID / US)"""
    geo_clean = (geo or "ID").strip().upper()
    source_name = "Google Trends ID" if geo_clean == "ID" else f"Google Trends {geo_clean}"
    url = f"https://trends.google.com/trending/rss?geo={quote_plus(geo_clean)}"
    resp = await client.get(url)
    resp.raise_for_status()
    return parse_google_trends_rss(resp.text, geo=geo_clean, source_name=source_name, limit=limit)


async def fetch_google_news_top_id(client: httpx.AsyncClient, limit: int = 12) -> list:
    """Mengambil berita utama (Top Stories) Indonesia via Google News RSS"""
    url = "https://news.google.com/rss?hl=id&gl=ID&ceid=ID:id"
    resp = await client.get(url)
    resp.raise_for_status()
    return parse_rss_xml(resp.text, source_name="Google News Top ID", limit=limit)


async def fetch_google_news_viral_id(client: httpx.AsyncClient, limit: int = 10) -> list:
    """Mengambil berita yang sedang viral, trending, dan ramai dibicarakan di Indonesia"""
    query = '(viral OR trending OR "ramai dibicarakan" OR heboh) when:2d'
    url = (
        "https://news.google.com/rss/search"
        f"?q={quote_plus(query)}&hl=id&gl=ID&ceid=ID:id"
    )
    resp = await client.get(url)
    resp.raise_for_status()
    return parse_rss_xml(resp.text, source_name="Google News Viral ID", limit=limit)


async def fetch_custom_topics_rss(
    client: httpx.AsyncClient,
    topics: list,
    limit: int = 8,
) -> list:
    """Mengambil berita terbaru untuk kata kunci topik pantauan pengguna via Google News RSS"""
    keywords = [t for t in (topics or []) if isinstance(t, str) and t.strip() and not t.strip().startswith("@")][:8]
    if not keywords:
        return []

    query_expr = " OR ".join(f'"{k}"' if " " in k else k for k in keywords)
    full_query = f"({query_expr}) when:2d"
    url = (
        "https://news.google.com/rss/search"
        f"?q={quote_plus(full_query)}&hl=id&gl=ID&ceid=ID:id"
    )
    resp = await client.get(url)
    resp.raise_for_status()
    return parse_rss_xml(resp.text, source_name="Topik Pantauan", limit=limit)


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


async def fetch_hackernews_stories(client: httpx.AsyncClient, limit: int = 10) -> list:
    """Mengambil cerita populer front page Hacker News melalui Algolia HN API publik"""
    url = f"https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage={limit}"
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
) -> tuple:
    """
    Menarik data topik viral & trending dari seluruh sumber publik secara paralel
    dengan isolasi error per sumber.
    """
    active_topics = list(topics) if topics is not None else ["viral", "trending", "fenomena", "teknologi", "AI"]
    active_subs = subreddits if subreddits is not None else (DEFAULT_REDDIT_SUBS if ENABLE_REDDIT_SCRAPER else ())
    owns_client = client is None
    http_client = client if client is not None else build_http_client()

    try:
        (
            trends_id_res,
            trends_us_res,
            gnews_top_res,
            gnews_viral_res,
            custom_topics_res,
            apify_res,
            reddit_res,
            hn_res,
        ) = await asyncio.gather(
            fetch_google_trends_rss(http_client, geo="ID", limit=12),
            fetch_google_trends_rss(http_client, geo="US", limit=8),
            fetch_google_news_top_id(http_client, limit=12),
            fetch_google_news_viral_id(http_client, limit=10),
            fetch_custom_topics_rss(http_client, active_topics, limit=8),
            fetch_apify_threads(http_client, active_topics),
            fetch_reddit_feeds(http_client, subreddits=active_subs),
            fetch_hackernews_stories(http_client, limit=10),
            return_exceptions=True,
        )
    finally:
        if owns_client:
            await http_client.aclose()

    raw_items = []
    errors = []

    for label, result in (
        ("Google Trends ID", trends_id_res),
        ("Google Trends US", trends_us_res),
        ("Google News Top ID", gnews_top_res),
        ("Google News Viral ID", gnews_viral_res),
        ("Topik Pantauan", custom_topics_res),
        ("Threads Apify", apify_res),
        ("Hacker News", hn_res),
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
