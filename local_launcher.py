import httpx

from config import RAILWAY_HEALTH_URL


async def is_railway_healthy(
    health_url: str | None = None,
    client: httpx.AsyncClient | None = None,
    timeout: float = 6.0,
) -> bool:
    """
    Memeriksa apakah bot Qrem di Railway sedang aktif (HTTP 2xx).
    Jika URL kosong atau Railway tidak merespons, mengembalikan False agar mode fallback lokal dapat berjalan.
    """
    url = (health_url if health_url is not None else RAILWAY_HEALTH_URL).strip()
    if not url:
        return False

    owns_client = client is None
    http_client = (
        client
        if client is not None
        else httpx.AsyncClient(timeout=httpx.Timeout(timeout), follow_redirects=True)
    )
    try:
        resp = await http_client.get(url)
        return 200 <= resp.status_code < 300
    except Exception as e:
        print(f"[Launcher] Railway health-check gagal ({url}): {e}")
        return False
    finally:
        if owns_client:
            await http_client.aclose()
