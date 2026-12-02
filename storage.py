import os
import json
from config import (
    JADWAL_FILE,
    TUGAS_FILE,
    TODO_FILE,
    AGENDA_FILE,
    RUTINITAS_SELESAI_FILE,
    CONFIG_FILE,
    DIGEST_STATE_FILE,
    get_now_wib,
)

DEFAULT_DIGEST_TOPICS = [
    "AI gratis",
    "model AI baru",
    "promo AI",
    "Claude",
    "Gemini",
]
MAX_DIGEST_SEEN_IDS = 500

def load_jadwal_data() -> dict:
    """Membaca data jadwal dan rutinitas dari jadwal.json"""
    if not os.path.exists(JADWAL_FILE):
        return {"jadwal": {}, "rutinitas": []}
    try:
        with open(JADWAL_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"Error membaca jadwal.json: {e}")
        return {"jadwal": {}, "rutinitas": []}

def save_jadwal_data(data: dict) -> bool:
    """Menyimpan data jadwal dan rutinitas ke jadwal.json"""
    try:
        with open(JADWAL_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return True
    except Exception as e:
        print(f"Error menyimpan jadwal.json: {e}")
        return False

def load_tugas_data() -> list:
    """Membaca daftar tugas dari tugas.json"""
    if not os.path.exists(TUGAS_FILE):
        return []
    try:
        with open(TUGAS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"Error membaca tugas.json: {e}")
        return []

def save_tugas_data(tugas_list: list) -> bool:
    """Menyimpan daftar tugas ke tugas.json"""
    try:
        with open(TUGAS_FILE, "w", encoding="utf-8") as f:
            json.dump(tugas_list, f, indent=2, ensure_ascii=False)
        return True
    except Exception as e:
        print(f"Error menyimpan tugas.json: {e}")
        return False

def load_todo_data() -> list:
    """Membaca daftar to-do spontan dari todo.json"""
    if not os.path.exists(TODO_FILE):
        return []
    try:
        with open(TODO_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"Error membaca todo.json: {e}")
        return []

def save_todo_data(todo_list: list) -> bool:
    """Menyimpan daftar to-do spontan ke todo.json"""
    try:
        with open(TODO_FILE, "w", encoding="utf-8") as f:
            json.dump(todo_list, f, indent=2, ensure_ascii=False)
        return True
    except Exception as e:
        print(f"Error menyimpan todo.json: {e}")
        return False

def load_agenda_data() -> list:
    """Membaca daftar agenda dari agenda.json"""
    if not os.path.exists(AGENDA_FILE):
        return []
    try:
        with open(AGENDA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"Error membaca agenda.json: {e}")
        return []

def save_agenda_data(agenda_list: list) -> bool:
    """Menyimpan daftar agenda ke agenda.json"""
    try:
        with open(AGENDA_FILE, "w", encoding="utf-8") as f:
            json.dump(agenda_list, f, indent=2, ensure_ascii=False)
        return True
    except Exception as e:
        print(f"Error menyimpan agenda.json: {e}")
        return False

def load_rutinitas_selesai_data() -> list:
    """Membaca daftar ID rutinitas yang selesai hari ini (reset jika berganti hari)"""
    today_str = get_now_wib().strftime("%d-%m-%Y")
    if not os.path.exists(RUTINITAS_SELESAI_FILE):
        return []
    try:
        with open(RUTINITAS_SELESAI_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if data.get("tanggal") == today_str:
                return data.get("selesai", [])
            else:
                return []
    except Exception:
        return []

def save_rutinitas_selesai_data(selesai_list: list) -> bool:
    """Menyimpan ID rutinitas yang selesai hari ini ke rutinitas_selesai.json"""
    today_str = get_now_wib().strftime("%d-%m-%Y")
    try:
        with open(RUTINITAS_SELESAI_FILE, "w", encoding="utf-8") as f:
            json.dump({"tanggal": today_str, "selesai": selesai_list}, f, indent=2)
        return True
    except Exception as e:
        print(f"Error menyimpan rutinitas_selesai.json: {e}")
        return False

def load_subscribers() -> list:
    """Membaca daftar chat_id yang terdaftar untuk pengingat"""
    subs = []
    default_chat = os.getenv("DEFAULT_CHAT_ID")
    if default_chat:
        try:
            for cid in default_chat.split(","):
                cid_clean = cid.strip()
                if cid_clean.isdigit() or (cid_clean.startswith("-") and cid_clean[1:].isdigit()):
                    subs.append(int(cid_clean))
        except Exception:
            pass

    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                file_subs = data.get("subscribers", [])
                for s in file_subs:
                    if s not in subs:
                        subs.append(s)
        except Exception as e:
            print(f"Error membaca config.json: {e}")

    # Fallback default chat ID (Rakha) jika belum ada config tersimpan di cloud container
    if not subs:
        subs = [7692978156]

    return subs

def register_subscriber(chat_id: int) -> None:
    """Mendaftarkan chat_id agar menerima notifikasi otomatis"""
    subs = load_subscribers()
    if chat_id not in subs:
        subs.append(chat_id)
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump({"subscribers": subs}, f, indent=2)
        except Exception as e:
            print(f"Error menyimpan config.json: {e}")

def load_digest_state() -> dict:
    """Membaca state AI Digest (seen_ids, topics, last_sent_date) dari digest_state.json"""
    default_state = {
        "seen_ids": [],
        "topics": list(DEFAULT_DIGEST_TOPICS),
        "last_sent_date": None,
    }
    if not os.path.exists(DIGEST_STATE_FILE):
        return default_state
    try:
        with open(DIGEST_STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return default_state
        seen_ids = data.get("seen_ids", [])
        topics = data.get("topics")
        if not isinstance(seen_ids, list):
            seen_ids = []
        if not isinstance(topics, list) or not topics:
            topics = list(DEFAULT_DIGEST_TOPICS)
        return {
            "seen_ids": [str(x) for x in seen_ids if x],
            "topics": [str(t).strip() for t in topics if str(t).strip()],
            "last_sent_date": data.get("last_sent_date"),
        }
    except Exception as e:
        print(f"Error membaca digest_state.json: {e}")
        return default_state

def save_digest_state(state: dict) -> bool:
    """Menyimpan state AI Digest ke digest_state.json dengan batas jumlah seen_ids"""
    seen_raw = state.get("seen_ids", [])
    deduped_seen = list(dict.fromkeys(str(x) for x in seen_raw if x))
    if len(deduped_seen) > MAX_DIGEST_SEEN_IDS:
        deduped_seen = deduped_seen[-MAX_DIGEST_SEEN_IDS:]

    topics_raw = state.get("topics", DEFAULT_DIGEST_TOPICS)
    clean_topics = [str(t).strip() for t in topics_raw if str(t).strip()]
    if not clean_topics:
        clean_topics = list(DEFAULT_DIGEST_TOPICS)

    payload = {
        "seen_ids": deduped_seen,
        "topics": clean_topics,
        "last_sent_date": state.get("last_sent_date"),
    }
    try:
        with open(DIGEST_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        return True
    except Exception as e:
        print(f"Error menyimpan digest_state.json: {e}")
        return False

def filter_unseen_items(items: list, state: dict | None = None) -> list:
    """Menyaring item berita yang ID/URL-nya belum pernah dikirim sebelumnya"""
    current_state = state if state is not None else load_digest_state()
    seen = set(current_state.get("seen_ids", []))
    unseen = []
    for item in items:
        item_id = str(item.get("id", "")).strip()
        item_url = str(item.get("url", "")).strip()
        if (item_id and item_id in seen) or (item_url and item_url in seen):
            continue
        unseen.append(item)
    return unseen

def mark_digest_items_seen(item_ids: list, state: dict | None = None, last_sent_date: str | None = None) -> dict:
    """Menandai ID/URL item sudah pernah dikirim dan menyimpannya ke digest_state.json"""
    current_state = state if state is not None else load_digest_state()
    seen = list(current_state.get("seen_ids", []))
    for raw_id in item_ids:
        val = str(raw_id).strip()
        if val and val not in seen:
            seen.append(val)
    if len(seen) > MAX_DIGEST_SEEN_IDS:
        seen = seen[-MAX_DIGEST_SEEN_IDS:]
    current_state["seen_ids"] = seen
    if last_sent_date is not None:
        current_state["last_sent_date"] = last_sent_date
    save_digest_state(current_state)
    return current_state

def get_digest_topics() -> list:
    """Mengembalikan daftar topik pantauan AI Digest yang aktif"""
    return list(load_digest_state().get("topics", DEFAULT_DIGEST_TOPICS))

def add_digest_topic(topic: str) -> tuple:
    """Menambahkan topik pantauan baru ke digest_state.json"""
    cleaned = " ".join(str(topic).strip().split())
    if not cleaned:
        return False, "Topik tidak boleh kosong."
    if len(cleaned) > 60:
        return False, "Topik terlalu panjang (maksimal 60 karakter)."

    state = load_digest_state()
    topics = list(state.get("topics", DEFAULT_DIGEST_TOPICS))
    if any(t.lower() == cleaned.lower() for t in topics):
        return False, f"Topik '{cleaned}' sudah ada dalam daftar pantauan."

    topics.append(cleaned)
    state["topics"] = topics
    if not save_digest_state(state):
        return False, "Gagal menyimpan topik ke digest_state.json."
    return True, cleaned

def remove_digest_topic(target: str) -> tuple:
    """Menghapus topik pantauan berdasarkan nomor urut (1-based) atau nama topik"""
    raw = str(target).strip()
    if not raw:
        return False, "Masukkan nomor atau nama topik yang ingin dihapus."

    state = load_digest_state()
    topics = list(state.get("topics", DEFAULT_DIGEST_TOPICS))
    if len(topics) <= 1:
        return False, "Minimal harus ada 1 topik pantauan aktif."

    removed = None
    clean_num = raw.lstrip("#")
    if clean_num.isdigit():
        idx = int(clean_num) - 1
        if 0 <= idx < len(topics):
            removed = topics.pop(idx)
    else:
        for i, t in enumerate(topics):
            if t.lower() == raw.lower():
                removed = topics.pop(i)
                break

    if removed is None:
        return False, f"Topik '{raw}' tidak ditemukan."

    state["topics"] = topics
    if not save_digest_state(state):
        return False, "Gagal menyimpan perubahan topik."
    return True, removed
