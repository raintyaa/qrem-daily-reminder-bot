import os
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv

load_dotenv()

# Zona Waktu Indonesia Barat (WIB = UTC+7)
WIB = timezone(timedelta(hours=7))

def get_now_wib() -> datetime:
    """Mengembalikan waktu saat ini terkunci di zona waktu WIB (UTC+7)"""
    return datetime.now(WIB)

def _env_bool(name: str, default: bool) -> bool:
    """Membaca variabel environment boolean dengan fallback aman"""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    val = raw.strip().lower()
    if val in ("1", "true", "yes", "ya", "on"):
        return True
    if val in ("0", "false", "no", "tidak", "off"):
        return False
    return default

# Konfigurasi Token & Port
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
PORT = int(os.getenv("PORT", 8080))

# Konfigurasi AI News & Deals Digest (Gemini API & Jadwal 07:00 WIB)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash").strip() or "gemini-3.6-flash"
try:
    AI_DIGEST_HOUR = int(os.getenv("AI_DIGEST_HOUR", "7"))
except ValueError:
    AI_DIGEST_HOUR = 7
try:
    AI_DIGEST_MINUTE = int(os.getenv("AI_DIGEST_MINUTE", "0"))
except ValueError:
    AI_DIGEST_MINUTE = 0
APIFY_API_TOKEN = os.getenv("APIFY_API_TOKEN", "").strip()

# Pemetaan Index Hari Python ke Bahasa Indonesia
HARI_INDONESIA = {
    0: "senin",
    1: "selasa",
    2: "rabu",
    3: "kamis",
    4: "jumat",
    5: "sabtu",
    6: "minggu"
}

# Lokasi File JSON Penyimpanan Data
BASE_DIR = os.path.dirname(__file__)
JADWAL_FILE = os.path.join(BASE_DIR, "jadwal.json")
TUGAS_FILE = os.path.join(BASE_DIR, "tugas.json")
TODO_FILE = os.path.join(BASE_DIR, "todo.json")
AGENDA_FILE = os.path.join(BASE_DIR, "agenda.json")
RUTINITAS_SELESAI_FILE = os.path.join(BASE_DIR, "rutinitas_selesai.json")
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
DIGEST_STATE_FILE = os.path.join(BASE_DIR, "digest_state.json")

# Konfigurasi Mode Hybrid (Auto-Failover Railway & Playwright Threads Lokal)
RAILWAY_HEALTH_URL = os.getenv("RAILWAY_HEALTH_URL", "").strip()
try:
    RAILWAY_CHECK_INTERVAL = max(15, int(os.getenv("RAILWAY_CHECK_INTERVAL", "120")))
except ValueError:
    RAILWAY_CHECK_INTERVAL = 120

ENABLE_CLOUD_DIGEST_SCHEDULER = _env_bool("ENABLE_CLOUD_DIGEST_SCHEDULER", True)
ENABLE_REDDIT_SCRAPER = _env_bool("ENABLE_REDDIT_SCRAPER", False)

_raw_threads_profile = os.getenv("THREADS_PROFILE_DIR", ".threads_profile").strip() or ".threads_profile"
THREADS_PROFILE_DIR = (
    _raw_threads_profile
    if os.path.isabs(_raw_threads_profile)
    else os.path.join(BASE_DIR, _raw_threads_profile)
)
THREADS_HEADLESS = _env_bool("THREADS_HEADLESS", True)
THREADS_BROWSER_CHANNEL = os.getenv("THREADS_BROWSER_CHANNEL", "").strip() or None
try:
    THREADS_MAX_POSTS = max(1, min(60, int(os.getenv("THREADS_MAX_POSTS", "25"))))
except ValueError:
    THREADS_MAX_POSTS = 25
