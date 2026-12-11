import os
from bot import (
    build_app,
    load_jadwal_data,
    format_jadwal_hari,
    load_tugas_data,
    save_tugas_data,
    load_todo_data,
    save_todo_data,
    load_agenda_data,
    save_agenda_data,
    is_valid_deadline,
    is_valid_time,
    normalize_time,
    save_jadwal_data,
    normalize_rutinitas_item,
    is_rutinitas_active_on_day,
    parse_hari_rutinitas,
    get_rutinitas_active_days,
    merge_rutinitas_days,
    find_rutinitas_conflict,
    reindex_rutinitas,
    generate_daily_briefing,
    cleanup_expired_tasks,
    load_subscribers,
    register_subscriber,
)

def test_handlers():
    """Memverifikasi seluruh handler terdaftar dengan benar"""
    dummy_token = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz1234567"
    app = build_app(dummy_token)
    
    handlers = app.handlers.get(0, [])
    commands = [h.commands for h in handlers if hasattr(h, 'commands')]
    flat_commands = {cmd for sublist in commands for cmd in sublist}
    
    expected_commands = {
        "start", "help", "cekpengingat",
        "jadwal", "rutinitas", "beresrutinitas",
        "tambahrutinitas", "hapusrutinitas",
        "tambahtugas", "edittugas", "listtugas", "selesai",
        "todo", "edittodo", "listtodo", "berestodo",
        "tambahagenda", "agenda", "hapusagenda",
        "trending", "aidigest", "pantau", "listpantau", "hapuspantau",
    }
    for cmd in expected_commands:
        assert cmd in flat_commands, f"Handler /{cmd} tidak terdaftar!"
    
    print("[OK] Semua 23 handler (termasuk /trending & alias /aidigest) terdaftar dengan benar.")

def test_jadwal_data():
    """Memverifikasi data jadwal dan rutinitas dapat dimuat dengan baik"""
    data = load_jadwal_data()
    assert "jadwal" in data, "Key 'jadwal' tidak ditemukan di data!"
    assert "rutinitas" in data, "Key 'rutinitas' tidak ditemukan di data!"
    
    senin_list = data["jadwal"].get("senin", [])
    output = format_jadwal_hari("senin", senin_list)
    assert "Senin" in output, "Format jadwal senin tidak sesuai!"
    print("[OK] Logika jadwal & rutinitas terverifikasi.")

def test_tugas_crud():
    """Memverifikasi operasi simpan, baca, multi-ID selesai, dan edit tugas"""
    from utils import parse_deadline_input

    sample_tugas = [
        {
            "id": 1,
            "nama_tugas": "Tugas Dengan Jam",
            "deadline": "20-08-2026",
            "jam": "23:59",
            "matkul": "Keamanan Jaringan",
            "dibuat_pada": "2026-08-15 07:00:00"
        },
        {
            "id": 2,
            "nama_tugas": "Tugas Tanpa Jam",
            "deadline": "22-08-2026",
            "jam": "-",
            "matkul": "Sistem Operasi",
            "dibuat_pada": "2026-08-15 07:00:00"
        },
        {
            "id": 3,
            "nama_tugas": "Tugas Ketiga",
            "deadline": "25-08-2026",
            "jam": "12:00",
            "matkul": "Basis Data",
            "dibuat_pada": "2026-08-15 07:00:00"
        }
    ]
    assert save_tugas_data(sample_tugas), "Gagal menyimpan sample tugas!"
    loaded = load_tugas_data()
    assert len(loaded) == 3, "Jumlah tugas yang dimuat tidak sesuai!"
    assert loaded[0]["jam"] == "23:59", "Data jam tugas 1 tidak cocok!"
    assert loaded[1]["jam"] == "-", "Data jam tugas 2 tidak cocok!"

    # 1. Pengujian Multi-ID /selesai (misal hapus ID 1 dan 3 sekaligus)
    input_selesai = "1, 3"
    raw_tokens = input_selesai.replace(",", " ").split()
    target_ids = set([int(t.replace("#", "")) for t in raw_tokens if t.replace("#", "").isdigit()])
    berhasil = [t for t in loaded if t["id"] in target_ids]
    sisa = [t for t in loaded if t["id"] not in target_ids]
    assert len(berhasil) == 2
    assert len(sisa) == 1
    assert sisa[0]["id"] == 2

    # 2. Pengujian Logika Edit Tugas (Hanya 1 ID yang diubah)
    target_item = dict(sisa[0])
    # Edit nama dan deadline baru
    target_item["nama_tugas"] = "Tugas Tanpa Jam (Revisi)"
    new_date, new_time = parse_deadline_input("28-08-2026 21:00")
    assert new_date == "28-08-2026"
    assert new_time == "21:00"
    target_item["deadline"] = new_date
    target_item["jam"] = new_time
    assert target_item["nama_tugas"] == "Tugas Tanpa Jam (Revisi)"
    assert target_item["deadline"] == "28-08-2026"
    assert target_item["jam"] == "21:00"

    # Bersihkan file setelah pengujian
    save_tugas_data([])
    print("[OK] Logika tugas (tugas.json, multi-ID selesai, & edit tugas) terverifikasi.")

def test_todo_crud():
    """Memverifikasi operasi simpan, baca, normalisasi hari, dan multi-ID to-do spontan"""
    from utils import parse_hari_todo
    from datetime import datetime
    
    # 1. Verifikasi parse_hari_todo
    dummy_senin = datetime(2026, 9, 7)  # 7 Sept 2026 adalah Senin (weekday 0)
    assert parse_hari_todo("senin") == "senin"
    assert parse_hari_todo("Hari Kamis") == "kamis"
    assert parse_hari_todo("setiap hari") == "setiap hari"
    assert parse_hari_todo("tiap hari") == "setiap hari"
    assert parse_hari_todo("hari ini", dummy_senin) == "senin"
    assert parse_hari_todo("besok", dummy_senin) == "selasa"
    assert parse_hari_todo("bukan_hari") is None

    # 2. Simpan dan muat data to-do dengan hari dan tanpa hari (backward compatibility)
    sample_todo = [
        {
            "id": 1,
            "kegiatan": "Ambil laundry sore ini",
            "dibuat_pada": "2026-08-17 07:00:00"
        },
        {
            "id": 2,
            "kegiatan": "Servis motor ke bengkel",
            "hari": "kamis",
            "dibuat_pada": "2026-09-06 10:00:00"
        },
        {
            "id": 3,
            "kegiatan": "Olahraga pagi",
            "hari": "setiap hari",
            "dibuat_pada": "2026-09-06 10:00:00"
        }
    ]
    assert save_todo_data(sample_todo), "Gagal menyimpan sample to-do!"
    loaded = load_todo_data()
    assert len(loaded) == 3, "Jumlah to-do yang dimuat tidak sesuai!"
    assert loaded[0].get("hari", "hari ini") == "hari ini", "Fallback backward compatibility gagal!"
    assert loaded[1]["hari"] == "kamis", "Hari to-do spesifik tidak tersimpan!"
    assert loaded[2]["hari"] == "setiap hari", "Hari to-do berulang tidak tersimpan!"

    # 3. Filter to-do untuk hari Kamis
    todo_kamis = [
        t for t in loaded
        if t.get("hari", "hari ini").lower() in ("kamis", "setiap hari", "semua")
    ]
    assert len(todo_kamis) == 2  # Servis motor (kamis) + Olahraga (setiap hari)

    # 4. Multi-ID berestodo simulasi
    target_ids = [1, 3]
    sisa = [t for t in loaded if t["id"] not in target_ids]
    assert len(sisa) == 1 and sisa[0]["id"] == 2

    # 5. Pengujian Logika Edit To-Do (Hanya 1 ID yang diubah keterangannya)
    sample_to_edit = [
        {"id": 1, "kegiatan": "Beli susu", "hari": "senin", "dibuat_pada": "2026-09-06 10:00:00"},
        {"id": 2, "kegiatan": "Kirim email", "hari": "selasa", "dibuat_pada": "2026-09-06 10:00:00"}
    ]
    save_todo_data(sample_to_edit)
    loaded_edit = load_todo_data()
    target_edit = next((t for t in loaded_edit if t["id"] == 1), None)
    assert target_edit is not None
    target_edit["kegiatan"] = "Beli susu almond dan roti gandum"
    save_todo_data(loaded_edit)

    reloaded_edit = load_todo_data()
    item_1 = next((t for t in reloaded_edit if t["id"] == 1), None)
    item_2 = next((t for t in reloaded_edit if t["id"] == 2), None)
    assert item_1["kegiatan"] == "Beli susu almond dan roti gandum"
    assert item_1["hari"] == "senin"  # Hari tidak berubah
    assert item_2["kegiatan"] == "Kirim email"  # ID lain tidak terpengaruh

    # Bersihkan file pengujian
    save_todo_data([])
    print("[OK] Logika to-do spontan (input hari, filter, multi-ID, & edit to-do) terverifikasi.")

def test_agenda_crud():
    """Memverifikasi operasi simpan, baca, konversi tanggal fleksibel, dan multi-ID agenda"""
    from utils import parse_deadline_input

    # 1. Pastikan parsing input fleksibel menghasilkan format standar dd-mm-yyyy
    tgl_teks, _ = parse_deadline_input("15 september 2026")
    assert tgl_teks == "15-09-2026"

    tgl_besok, _ = parse_deadline_input("besok")
    assert tgl_besok is not None

    sample_agenda = [
        {
            "id": 1,
            "nama_acara": "Rapat Kerja Ormawa",
            "tanggal": "22-08-2026",
            "keterangan": "16:00 di Gedung B",
            "dibuat_pada": "2026-08-18 19:00:00"
        },
        {
            "id": 2,
            "nama_acara": "Workshop IoT",
            "tanggal": tgl_teks,
            "keterangan": "Pukul 09:00 WIB",
            "dibuat_pada": "2026-09-06 10:00:00"
        },
        {
            "id": 3,
            "nama_acara": "Evaluasi",
            "tanggal": tgl_besok,
            "keterangan": "Zoom Meeting",
            "dibuat_pada": "2026-09-06 10:00:00"
        }
    ]
    assert save_agenda_data(sample_agenda), "Gagal menyimpan sample agenda!"
    loaded = load_agenda_data()
    assert len(loaded) == 3, "Jumlah agenda yang dimuat tidak sesuai!"
    assert loaded[1]["tanggal"] == "15-09-2026"

    # Multi-ID simulasi hapus agenda
    target_ids = [1, 3]
    sisa = [a for a in loaded if a["id"] not in target_ids]
    assert len(sisa) == 1 and sisa[0]["id"] == 2

    # Bersihkan file pengujian
    save_agenda_data([])
    print("[OK] Logika agenda (agenda.json, parsing fleksibel, & multi-ID) terverifikasi.")

def test_deadline_format_validation():
    """Memastikan tanggal deadline harus menggunakan format dd-mm-yyyy dan jam hh:mm"""
    assert is_valid_deadline("20-08-2026") is True
    assert is_valid_deadline("20-08-2026 23:59") is True
    assert is_valid_deadline("20-08-2026 25:00") is False
    assert is_valid_deadline("2026-08-20") is False
    assert is_valid_deadline("32-08-2026") is False
    assert is_valid_deadline("20/08/2026") is False
    assert is_valid_time("23:59") is True
    assert is_valid_time("23.59") is True
    assert is_valid_time("9:00") is True
    # Format teks nama bulan fleksibel & urutan acak
    assert is_valid_deadline("12 september 2026") is True
    assert is_valid_deadline("2026 september 12") is True
    assert is_valid_deadline("september 12 2026") is True
    assert is_valid_deadline("12 sep 2026 23:59") is True
    # Format hari relatif & spesifik
    assert is_valid_deadline("hari ini") is True
    assert is_valid_deadline("besok") is True
    assert is_valid_deadline("lusa") is True
    assert is_valid_deadline("jumat") is True
    assert is_valid_deadline("hari senin") is True
    assert is_valid_deadline("besok 15:00") is True

    from utils import parse_deadline_input
    from datetime import timedelta
    from config import get_now_wib

    d1, t1 = parse_deadline_input("12 september 2026")
    assert d1 == "12-09-2026" and t1 is None

    d2, t2 = parse_deadline_input("2026 september 12 23:59")
    assert d2 == "12-09-2026" and t2 == "23:59"

    d3, t3 = parse_deadline_input("september 12 2026")
    assert d3 == "12-09-2026" and t3 is None

    d_besok, t_besok = parse_deadline_input("besok 15:00")
    assert t_besok == "15:00"
    assert d_besok == (get_now_wib() + timedelta(days=1)).strftime("%d-%m-%Y")

    print("[OK] Validasi format deadline (angka & teks fleksibel) & jam terverifikasi.")

def test_daily_briefing():
    """Memverifikasi perangkaian pesan briefing harian otomatis"""
    from config import HARI_INDONESIA, get_now_wib
    now_dt = get_now_wib()
    hari_ini = HARI_INDONESIA[now_dt.weekday()]
    hari_lain = HARI_INDONESIA[(now_dt.weekday() + 2) % 7]

    # Uji filtering to-do di daily briefing
    test_todo = [
        {"id": 101, "kegiatan": "To-Do Khusus Hari Ini", "hari": hari_ini},
        {"id": 102, "kegiatan": "To-Do Hari Lain", "hari": hari_lain}
    ]
    save_todo_data(test_todo)
    briefing = generate_daily_briefing()
    assert "PENGINGAT HARIAN" in briefing, "Header pengingat harian tidak ditemukan!"
    assert "To-Do Khusus Hari Ini" in briefing, "To-do hari ini harus masuk briefing!"
    assert "To-Do Hari Lain" not in briefing, "To-do hari lain tidak boleh masuk briefing hari ini!"
    save_todo_data([])
    print("[OK] Logika perangkaian pesan briefing harian & filter to-do terverifikasi.")

def test_subscribers():
    """Memverifikasi pencatatan subscriber chat id"""
    dummy_chat_id = 99887766
    register_subscriber(dummy_chat_id)
    subs = load_subscribers()
    assert dummy_chat_id in subs, "Chat ID tidak berhasil didaftarkan!"
    subs.remove(dummy_chat_id)
    import json
    from bot import CONFIG_FILE
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump({"subscribers": subs}, f, indent=2)
    print("[OK] Logika pendaftaran chat ID (subscriber) terverifikasi.")

def test_task_reminder_logic():
    """Memverifikasi logika perhitungan deadline & filter < 6 jam tugas"""
    from bot import get_task_deadline_dt, should_remind_task

    # 1. Tugas dibuat 1 jam sebelum deadline (Mepet < 6 jam) -> False (tidak diingatkan)
    tugas_mepet = {
        "id": 101,
        "nama_tugas": "Tugas Mepet",
        "deadline": "10-09-2026",
        "jam": "15:00",
        "dibuat_pada": "2026-09-10 14:00:00"
    }
    assert should_remind_task(tugas_mepet) is False, "Tugas mepet < 6 jam harusnya diabaikan dari pengingat!"

    # 2. Tugas dibuat 2 hari sebelum deadline (>= 6 jam) -> True (diingatkan)
    tugas_normal = {
        "id": 102,
        "nama_tugas": "Tugas Normal",
        "deadline": "10-09-2026",
        "jam": "23:59",
        "dibuat_pada": "2026-09-08 10:00:00"
    }
    assert should_remind_task(tugas_normal) is True, "Tugas normal >= 6 jam harusnya diingatkan!"

    # 3. Verifikasi perhitungan datetime deadline
    dt = get_task_deadline_dt(tugas_normal)
    assert dt is not None
    assert dt.hour == 23 and dt.minute == 59
    print("[OK] Logika filter pengingat tugas (aturan < 6 jam & datetime) terverifikasi.")

def test_rutinitas_crud():
    """Memverifikasi logika penyeragaman dan filtering hari pada rutinitas"""
    # 1. Penyeragaman data teks format lama vs objek baru
    old_str = "07:30 - Senam Pagi"
    norm1 = normalize_rutinitas_item(old_str, 5)
    assert norm1["id"] == 5
    assert norm1["hari"] == "setiap hari"
    assert norm1["jam"] == "07:30"
    assert norm1["kegiatan"] == "Senam Pagi"

    # 2. Objek baru dengan hari spesifik
    new_obj = {"id": 10, "hari": "jumat", "jam": "11:30", "kegiatan": "Salat Jumat"}
    norm2 = normalize_rutinitas_item(new_obj, 10)
    assert norm2["hari"] == "jumat"
    assert norm2["jam"] == "11:30"

    # 3. Pengujian parsing input multi-hari (parse_hari_rutinitas)
    assert parse_hari_rutinitas("senin, kamis") == "senin, kamis"
    assert parse_hari_rutinitas("kamis, senin") == "senin, kamis"  # Terurut
    assert parse_hari_rutinitas("selasa & jumat") == "selasa, jumat"
    assert parse_hari_rutinitas("senin dan rabu") == "senin, rabu"
    assert parse_hari_rutinitas("hari rabu, hari sabtu") == "rabu, sabtu"
    assert parse_hari_rutinitas("setiap hari") == "setiap hari"
    assert parse_hari_rutinitas("bukan_hari") is None

    # 4. Pengujian filter hari aktif (is_rutinitas_active_on_day)
    assert is_rutinitas_active_on_day("setiap hari", "senin") is True
    assert is_rutinitas_active_on_day("senin, kamis", "senin") is True
    assert is_rutinitas_active_on_day("senin, kamis", "kamis") is True
    assert is_rutinitas_active_on_day("senin, kamis", "selasa") is False
    assert is_rutinitas_active_on_day("jumat", "jumat") is True
    assert is_rutinitas_active_on_day("jumat", "minggu") is False

    # 5. Simulasi pencopotan hari dari rutinitas (hari tertentu)
    # Skenario A: Rutinitas 'senin, jumat', hapus 'jumat' -> sisa 'senin'
    days_item = [d.strip() for d in "senin, jumat".split(",")]
    days_item.remove("jumat")
    assert ", ".join(days_item) == "senin"

    # Skenario B: Rutinitas 'setiap hari', hapus 'minggu' -> sisa 6 hari
    from utils import ORDER_HARI
    active_all = list(ORDER_HARI)
    active_all.remove("minggu")
    assert len(active_all) == 6
    assert "minggu" not in active_all

    # Skenario C: Rutinitas 'jumat', hapus 'jumat' -> sisa 0 (dihapus permanen)
    single_day = ["jumat"]
    single_day.remove("jumat")
    assert len(single_day) == 0

    # 6. Simulasi filter hari aktif dalam list rutinitas
    semua_rutinitas = [
        {"id": 1, "hari": "setiap hari", "jam": "04:30", "kegiatan": "Subuh"},
        {"id": 2, "hari": "senin, jumat", "jam": "11:30", "kegiatan": "Salat / Senam"},
        {"id": 3, "hari": "minggu", "jam": "08:00", "kegiatan": "Olahraga"}
    ]
    hari_jumat_aktif = [
        r for r in semua_rutinitas 
        if is_rutinitas_active_on_day(r["hari"], "jumat")
    ]
    assert len(hari_jumat_aktif) == 2  # Subuh + Salat / Senam

    # 7. Simulasi input multi-ID dengan urutan acak & pemisah koma/spasi
    input_str = "4, 1, 3 2 1"
    raw_tokens = input_str.replace(",", " ").split()
    parsed_ids = list(dict.fromkeys([int(t) for t in raw_tokens if t.isdigit()]))
    assert parsed_ids == [4, 1, 3, 2]  # Duplikat '1' di akhir hilang, urutan acak diterima

    print("[OK] Logika penyeragaman, multi-hari, filter hari, & pencopotan hari rutinitas terverifikasi.")

def test_cleanup_expired_tasks():
    """Memverifikasi penghapusan otomatis tugas yang telah melewati deadline."""
    from datetime import datetime
    from config import WIB

    # Mock waktu acuan: 11 September 2026, 10:00 WIB
    mock_now = datetime(2026, 9, 11, 10, 0, tzinfo=WIB)

    sample_tugas = [
        {
            "id": 1,
            "nama_tugas": "Tugas Sudah Lewat Kemarin",
            "deadline": "10-09-2026",
            "jam": "23:59",
            "matkul": "Kalkulus"
        },
        {
            "id": 2,
            "nama_tugas": "Tugas Hari Ini Jam Sudah Lewat",
            "deadline": "11-09-2026",
            "jam": "08:00",
            "matkul": "Fisika"
        },
        {
            "id": 3,
            "nama_tugas": "Tugas Hari Ini Jam Belum Lewat",
            "deadline": "11-09-2026",
            "jam": "14:00",
            "matkul": "Pemrograman"
        },
        {
            "id": 4,
            "nama_tugas": "Tugas Masa Depan",
            "deadline": "15-09-2026",
            "jam": "23:59",
            "matkul": "Basis Data"
        }
    ]

    save_tugas_data(sample_tugas)
    aktif = cleanup_expired_tasks(mock_now)

    assert len(aktif) == 2, f"Harusnya tersisa 2 tugas aktif, tetapi ada {len(aktif)}!"
    aktif_ids = {t["id"] for t in aktif}
    assert 3 in aktif_ids, "Tugas ID 3 (belum lewat) harusnya tetap ada!"
    assert 4 in aktif_ids, "Tugas ID 4 (masa depan) harusnya tetap ada!"
    assert 1 not in aktif_ids, "Tugas ID 1 (kemarin) harusnya terhapus!"
    assert 2 not in aktif_ids, "Tugas ID 2 (tadi pagi) harusnya terhapus!"

    # Pastikan data di file tugas.json juga terupdate
    loaded = load_tugas_data()
    assert len(loaded) == 2, "Data di storage tugas.json tidak terupdate setelah cleanup!"

    # Bersihkan file setelah pengujian
    save_tugas_data([])
    print("[OK] Logika penghapusan otomatis tugas kedaluwarsa (cleanup_expired_tasks) terverifikasi.")

def test_rutinitas_smart_features():
    """
    Memverifikasi 4 fitur pintar rutinitas:
    1. ID berurutan kronologis berdasarkan jam.
    2. Auto-merge kegiatan yang sama di jam yang sama.
    3. Auto-reindex saat ada rutinitas yang dihapus.
    4. Deteksi tabrakan jadwal (conflict detection).
    """
    # 1. Uji ID berurutan kronologis berdasarkan jam
    acak = [
        {"id": 99, "hari": "senin", "jam": "19:00", "kegiatan": "Malam"},
        {"id": 50, "hari": "setiap hari", "jam": "04:30", "kegiatan": "Pagi Buta"},
        {"id": 12, "hari": "rabu", "jam": "07:00", "kegiatan": "Sarapan"},
    ]
    terurut = reindex_rutinitas(acak)
    assert [r["id"] for r in terurut] == [1, 2, 3]
    assert [r["jam"] for r in terurut] == ["04:30", "07:00", "19:00"]
    assert terurut[0]["kegiatan"] == "Pagi Buta"

    # 2. Uji Auto-Merge kegiatan & jam yang sama
    hari_awal = "senin, selasa, rabu, kamis, jumat"
    hari_tambah = "sabtu, minggu"
    merged = merge_rutinitas_days(hari_awal, hari_tambah)
    assert merged == "setiap hari"

    hari_parsial = merge_rutinitas_days("senin", "kamis")
    assert hari_parsial == "senin, kamis"

    # 3. Uji Deteksi Tabrakan Jadwal (Conflict Detection)
    jadwal_ada = [
        {"id": 1, "hari": "senin, kamis", "jam": "06:00", "kegiatan": "Kemas rumah"},
        {"id": 2, "hari": "jumat", "jam": "11:30", "kegiatan": "Jumatan"},
    ]
    # Skenario A: Bentrok di hari Senin pada jam 06:00
    conflict_1 = find_rutinitas_conflict(jadwal_ada, "06:00", "senin")
    assert conflict_1 is not None
    item_bentrok, hari_bentrok = conflict_1
    assert item_bentrok["id"] == 1
    assert "senin" in hari_bentrok

    # Skenario B: Tidak bentrok (jam 06:00 tapi hari Selasa, padahal ID 1 cuma Senin & Kamis)
    conflict_2 = find_rutinitas_conflict(jadwal_ada, "06:00", "selasa")
    assert conflict_2 is None

    # Skenario C: Tidak bentrok (jam beda)
    conflict_3 = find_rutinitas_conflict(jadwal_ada, "07:00", "senin")
    assert conflict_3 is None

    # 4. Uji Auto-Reindex saat ada rutinitas yang dihapus
    sebelum_hapus = [
        {"id": 1, "jam": "04:30", "kegiatan": "A"},
        {"id": 2, "jam": "06:00", "kegiatan": "B"},
        {"id": 3, "jam": "08:00", "kegiatan": "C"},
        {"id": 4, "jam": "12:00", "kegiatan": "D"},
    ]
    sisa = [r for r in sebelum_hapus if r["id"] != 2]
    sisa_reindexed = reindex_rutinitas(sisa)
    assert len(sisa_reindexed) == 3
    assert [r["id"] for r in sisa_reindexed] == [1, 2, 3]
    assert sisa_reindexed[1]["kegiatan"] == "C"

    print("[OK] 4 Fitur pintar rutinitas (reindex kronologis, auto-merge, conflict detection, auto-reindex hapus) terverifikasi.")

def test_digest_state_and_topics():
    """Memverifikasi penyimpanan state digest_state.json, deduplikasi ID, dan CRUD topik pantauan"""
    from config import DIGEST_STATE_FILE
    from storage import (
        DEFAULT_DIGEST_TOPICS,
        MAX_DIGEST_SEEN_IDS,
        load_digest_state,
        save_digest_state,
        filter_unseen_items,
        mark_digest_items_seen,
        get_digest_topics,
        add_digest_topic,
        remove_digest_topic,
    )

    # Backup state lama jika ada
    backup = None
    if os.path.exists(DIGEST_STATE_FILE):
        with open(DIGEST_STATE_FILE, "r", encoding="utf-8") as f:
            backup = f.read()
        os.remove(DIGEST_STATE_FILE)

    try:
        # 1. Default state saat file belum ada
        state = load_digest_state()
        assert state["seen_ids"] == []
        assert state["topics"] == DEFAULT_DIGEST_TOPICS
        assert state["last_sent_date"] is None

        # 2. Deduplikasi item
        sample_items = [
            {"id": "hn:1", "url": "https://example.com/1", "title": "Model Baru"},
            {"id": "hn:2", "url": "https://example.com/2", "title": "Promo AI Gratis"},
        ]
        assert len(filter_unseen_items(sample_items, state)) == 2
        updated = mark_digest_items_seen(["hn:1"], state, last_sent_date="2026-12-02")
        assert updated["last_sent_date"] == "2026-12-02"
        remaining = filter_unseen_items(sample_items)
        assert len(remaining) == 1 and remaining[0]["id"] == "hn:2"

        # 3. Batas MAX_DIGEST_SEEN_IDS terjaga
        many_ids = [f"id:{i}" for i in range(MAX_DIGEST_SEEN_IDS + 25)]
        mark_digest_items_seen(many_ids)
        reloaded = load_digest_state()
        assert len(reloaded["seen_ids"]) == MAX_DIGEST_SEEN_IDS
        assert reloaded["seen_ids"][-1] == f"id:{MAX_DIGEST_SEEN_IDS + 24}"

        # 4. CRUD topik pantauan
        ok, msg = add_digest_topic("DeepSeek")
        assert ok and msg == "DeepSeek"
        assert "DeepSeek" in get_digest_topics()

        ok_dup, _ = add_digest_topic("deepseek")
        assert not ok_dup, "Topik duplikat (case-insensitive) seharusnya ditolak!"

        ok_del, removed = remove_digest_topic("DeepSeek")
        assert ok_del and removed == "DeepSeek"
        assert "DeepSeek" not in get_digest_topics()

        ok_idx, removed_first = remove_digest_topic("1")
        assert ok_idx and removed_first == DEFAULT_DIGEST_TOPICS[0]
    finally:
        if backup is not None:
            with open(DIGEST_STATE_FILE, "w", encoding="utf-8") as f:
                f.write(backup)
        elif os.path.exists(DIGEST_STATE_FILE):
            os.remove(DIGEST_STATE_FILE)

    print("[OK] Logika state AI Digest, deduplikasi ID, & CRUD topik terverifikasi.")

def test_scraper_multi_source():
    """Memverifikasi multi-source scraper (Google Trends ID/US, Google News Top/Viral, HN, Reddit fallback) & isolasi error"""
    import asyncio
    import json
    import httpx
    from scraper import collect_all_sources

    trends_id_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss xmlns:ht="https://trends.google.com/trending/rss" version="2.0"><channel>
      <item>
        <title>fenomena hujan es</title>
        <ht:approx_traffic>50K+</ht:approx_traffic>
        <link>https://trends.google.com/trending/rss?geo=ID</link>
        <pubDate>Fri, 11 Dec 2026 07:00:00 GMT</pubDate>
        <ht:news_item>
          <ht:news_item_title>Hujan Es Landa Beberapa Wilayah Sore Ini</ht:news_item_title>
          <ht:news_item_url>https://news.example.com/hujan-es</ht:news_item_url>
          <ht:news_item_source>Kompas</ht:news_item_source>
        </ht:news_item>
      </item>
    </channel></rss>"""

    gnews_top_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Berita Utama Nasional Hari Ini</title>
        <link>https://news.example.com/top-id</link>
        <description>Sorotan isu nasional Indonesia.</description>
      </item>
    </channel></rss>"""

    gnews_viral_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Video Warung Unik Viral di Medsos</title>
        <link>https://news.example.com/viral-id</link>
        <description>Ramai dibicarakan warganet.</description>
      </item>
    </channel></rss>"""

    custom_topic_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Inovasi Teknologi Baterai Baru</title>
        <link>https://news.example.com/topik-tekno</link>
        <description>Update teknologi terbaru.</description>
      </item>
    </channel></rss>"""

    reddit_json = {
        "data": {
            "children": [
                {
                    "data": {
                        "id": "abc123",
                        "title": "New Open Source 7B Model Released",
                        "permalink": "/r/LocalLLaMA/comments/abc123/new_model/",
                        "selftext": "Benchmarks look strong.",
                        "ups": 420,
                        "stickied": False,
                    }
                },
                {
                    "data": {
                        "id": "sticky1",
                        "title": "Weekly Megathread",
                        "permalink": "/r/LocalLLaMA/comments/sticky1/",
                        "stickied": True,
                    }
                },
            ]
        }
    }

    reddit_atom = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>t3_fallback1</id>
        <title>Claude Pro Tips for Coding</title>
        <link href="https://www.reddit.com/r/ClaudeAI/comments/fallback1/"/>
        <content>Fallback RSS works cleanly.</content>
      </entry>
    </feed>"""

    hn_json = {
        "hits": [
            {
                "objectID": "999001",
                "title": "Open-weight Reasoning Model Benchmark",
                "url": "https://hn.example.com/reasoning",
                "points": 310,
                "created_at": "2026-12-03T06:00:00Z",
            },
            # Duplikat URL dengan Top Stories untuk uji deduplikasi
            {
                "objectID": "999002",
                "title": "Duplicate Top Story",
                "url": "https://news.example.com/top-id",
                "points": 50,
            },
        ]
    }

    def mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "trends.google.com/trending/rss?geo=ID" in url:
            return httpx.Response(200, text=trends_id_xml)
        if "trends.google.com/trending/rss?geo=US" in url:
            return httpx.Response(503, text="Service Unavailable")
        if "news.google.com/rss/search" in url and "ramai" in url:
            return httpx.Response(200, text=gnews_viral_xml)
        if "news.google.com/rss/search" in url:
            return httpx.Response(200, text=custom_topic_xml)
        if "news.google.com/rss" in url:
            return httpx.Response(200, text=gnews_top_xml)
        if "reddit.com/r/LocalLLaMA/hot.json" in url:
            return httpx.Response(200, text=json.dumps(reddit_json))
        if "reddit.com/r/ClaudeAI/hot.json" in url:
            return httpx.Response(403, text="Blocked")
        if "reddit.com/r/ClaudeAI/.rss" in url:
            return httpx.Response(200, text=reddit_atom)
        if "hn.algolia.com" in url:
            return httpx.Response(200, text=json.dumps(hn_json))
        return httpx.Response(404, text="Not Found")

    async def _run():
        transport = httpx.MockTransport(mock_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            return await collect_all_sources(
                topics=["teknologi"],
                client=client,
                subreddits=("LocalLLaMA", "ClaudeAI"),
            )

    items, errors = asyncio.run(_run())
    # Google Trends US gagal (503) harus terisolasi di errors tanpa menggagalkan sumber lain
    assert any("Google Trends US" in e for e in errors), f"Error Google Trends US tidak tercatat: {errors}"
    sources = {i["source"] for i in items}
    assert "Google Trends ID" in sources
    assert "Google News Top ID" in sources
    assert "Google News Viral ID" in sources
    assert "Topik Pantauan" in sources
    assert "Reddit r/LocalLLaMA" in sources
    assert "Reddit r/ClaudeAI" in sources  # sukses lewat fallback Atom RSS!
    assert "Hacker News" in sources
    # Stickied post & URL duplikat harus tersaring
    titles = [i["title"] for i in items]
    assert "Weekly Megathread" not in titles
    assert len(items) == 7, f"Harusnya 7 item unik setelah deduplikasi, dapat {len(items)}: {titles}"

    print("[OK] Multi-source scraper (Google Trends ID/US, Google News Top/Viral, HN, Reddit fallback, & isolasi error) terverifikasi.")

def test_analyzer_gemini_and_format():
    """Memverifikasi perangkum Gemini REST API (mocked), format HTML 3 kategori viral/tren, escape aman, & mode fallback"""
    import asyncio
    import json
    import httpx
    from analyzer import summarize_digest, format_digest_message, TELEGRAM_MAX_LEN

    sample_items = [
        {
            "id": "gtrends:id:hujan-es",
            "source": "Google Trends ID",
            "title": "fenomena hujan es (50K+) — Hujan Es Landa Kota",
            "url": "https://example.com/hujan-es",
            "snippet": "Ramai dibahas warga sore ini.",
            "score": 50000,
        },
        {
            "id": "gtrends:us:global-event",
            "source": "Google Trends US",
            "title": "Global Internet Event (200K+) — Viral Worldwide",
            "url": "https://example.com/global-trend",
            "snippet": "Topik dunia yang sedang naik daun.",
            "score": 200000,
        },
        {
            "id": "hn:10",
            "source": "Hacker News",
            "title": "Llama <Next> & Tools Baru",
            "url": "https://example.com/llama-next",
            "snippet": "Rilis model open-weight terbaru.",
            "score": 250,
        },
    ]

    gemini_json_text = json.dumps({
        "viral_id": [
            {
                "judul": "Fenomena Hujan Es Viral",
                "ringkasan": "Pencarian melonjak 50K+ karena warga membagikan video hujan es.",
                "sumber": "Google Trends ID",
                "url": "https://example.com/hujan-es",
            }
        ],
        "tren_global": [
            {
                "judul": "Tren Internet Global",
                "ringkasan": "Diskusi topik dunia ramai dibahas di berbagai platform internasional.",
                "sumber": "Google Trends US",
                "url": "https://example.com/global-trend",
            }
        ],
        "isu_tekno": [
            {
                "judul": "Llama <Next> & Tools Baru",
                "ringkasan": "Model open-weight baru dirilis dengan performa tinggi.",
                "sumber": "Hacker News",
                "url": "https://example.com/llama-next",
            }
        ],
    })

    def mock_gemini_ok(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "dummy-gemini-key"
        assert "generateContent" in str(request.url)
        return httpx.Response(
            200,
            text=json.dumps({
                "candidates": [{"content": {"parts": [{"text": gemini_json_text}]}}]
            }),
        )

    async def _run_ok():
        transport = httpx.MockTransport(mock_gemini_ok)
        async with httpx.AsyncClient(transport=transport) as client:
            return await summarize_digest(
                sample_items,
                api_key="dummy-gemini-key",
                model="gemini-3.6-flash",
                client=client,
                date_label="11-12-2026",
            )

    pesan_ok, used_gemini = asyncio.run(_run_ok())
    assert used_gemini is True
    assert "DAILY VIRAL &amp; TRENDING RADAR" in pesan_ok
    assert "Viral &amp; Ramai di Indonesia" in pesan_ok
    assert "Tren Global &amp; Internet" in pesan_ok
    assert "Isu Menarik / Teknologi &amp; Fenomena" in pesan_ok
    assert "Llama &lt;Next&gt; &amp; Tools Baru" in pesan_ok  # HTML escape aman!
    assert 'href="https://example.com/hujan-es"' in pesan_ok
    assert len(pesan_ok) <= TELEGRAM_MAX_LEN

    # Uji auto-fallback model jika model utama mengembalikan 404
    called_urls = []

    def mock_model_fallback(request: httpx.Request) -> httpx.Response:
        called_urls.append(str(request.url))
        if "gemini-2.5-flash:generateContent" in str(request.url):
            return httpx.Response(404, json={"error": {"code": 404, "message": "Model closed"}})
        return httpx.Response(
            200,
            text=json.dumps({
                "candidates": [{"content": {"parts": [{"text": gemini_json_text}]}}]
            }),
        )

    async def _run_model_fallback():
        transport = httpx.MockTransport(mock_model_fallback)
        async with httpx.AsyncClient(transport=transport) as client:
            return await summarize_digest(
                sample_items,
                api_key="dummy-gemini-key",
                model="gemini-2.5-flash",
                client=client,
                date_label="11-12-2026",
            )

    _, used_fb_model = asyncio.run(_run_model_fallback())
    assert used_fb_model is True
    assert any("gemini-2.5-flash:generateContent" in u for u in called_urls)
    assert any("gemini-3.6-flash:generateContent" in u for u in called_urls)

    # Uji format alasan error HTTP 404 yang ringkas (tanpa link developer.mozilla.org)
    def mock_all_404(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": {"code": 404, "message": "Model not found"}})

    async def _run_all_404():
        transport = httpx.MockTransport(mock_all_404)
        async with httpx.AsyncClient(transport=transport) as client:
            return await summarize_digest(
                sample_items,
                api_key="dummy-gemini-key",
                model="gemini-2.5-flash",
                client=client,
                date_label="11-12-2026",
            )

    pesan_404, used_404 = asyncio.run(_run_all_404())
    assert used_404 is False
    assert "HTTP 404: Model not found" in pesan_404
    assert "developer.mozilla.org" not in pesan_404

    # Uji fallback saat API key kosong
    pesan_fb, used_fb = asyncio.run(
        summarize_digest(sample_items, api_key="", date_label="11-12-2026")
    )
    assert used_fb is False
    assert "Mode ringkasan cepat tanpa Gemini" in pesan_fb
    assert "https://example.com/hujan-es" in pesan_fb

    # Uji URL berbahaya (javascript:) tidak dijadikan anchor href
    unsafe_msg = format_digest_message(
        {"viral_id": [{"judul": "Test", "ringkasan": "XSS", "sumber": "X", "url": "javascript:alert(1)"}], "tren_global": [], "isu_tekno": []},
        date_label="11-12-2026",
    )
    assert "javascript:alert" not in unsafe_msg

    print("[OK] Perangkum Gemini REST API, format HTML 3 kategori viral/tren, escape aman, & fallback terverifikasi.")

def test_digest_scheduler_isolation():
    """Memverifikasi jadwal AI Digest jam 07:00 WIB, anti kirim ganda, & isolasi error scheduler"""
    import asyncio
    from datetime import datetime
    from config import DIGEST_STATE_FILE, AI_DIGEST_HOUR, AI_DIGEST_MINUTE, WIB
    from scheduler import run_scheduled_digest_once
    from storage import load_digest_state

    backup = None
    if os.path.exists(DIGEST_STATE_FILE):
        with open(DIGEST_STATE_FILE, "r", encoding="utf-8") as f:
            backup = f.read()
        os.remove(DIGEST_STATE_FILE)

    class _DummyBot:
        def __init__(self):
            self.sent = []

        async def send_message(self, chat_id, text, parse_mode=None, disable_web_page_preview=None):
            self.sent.append({
                "chat_id": chat_id,
                "text": text,
                "parse_mode": parse_mode,
                "disable_web_page_preview": disable_web_page_preview,
            })

    class _DummyApp:
        def __init__(self):
            self.bot = _DummyBot()

    async def _fake_collector(topics=None):
        return (
            [{"id": "hn:777", "source": "Hacker News", "title": "AI Update", "url": "https://example.com/777"}],
            [],
        )

    async def _fake_summarizer(items, date_label=None):
        return (f"<b>Digest {date_label}</b>", True)

    async def _failing_collector(topics=None):
        raise RuntimeError("Simulated total network failure")

    try:
        app = _DummyApp()

        # 1. Di luar jam jadwal (misal 06:59) -> tidak mengirim
        wrong_time = datetime(2026, 12, 7, (AI_DIGEST_HOUR - 1) % 24, 59, tzinfo=WIB)
        sent_wrong = asyncio.run(
            run_scheduled_digest_once(app, now=wrong_time, collector=_fake_collector, summarizer=_fake_summarizer)
        )
        assert sent_wrong is False
        assert len(app.bot.sent) == 0

        # 2. Tepat jam 07:00 WIB -> mengirim sekali & mencatat state
        target_time = datetime(2026, 12, 7, AI_DIGEST_HOUR, AI_DIGEST_MINUTE, tzinfo=WIB)
        sent_ok = asyncio.run(
            run_scheduled_digest_once(app, now=target_time, collector=_fake_collector, summarizer=_fake_summarizer)
        )
        assert sent_ok is True
        assert len(app.bot.sent) >= 1
        assert app.bot.sent[0]["parse_mode"] == "HTML"
        assert app.bot.sent[0]["disable_web_page_preview"] is True

        state = load_digest_state()
        assert state["last_sent_date"] == "2026-12-07"
        assert "hn:777" in state["seen_ids"]

        # 3. Panggilan ulang di hari yang sama -> tidak mengirim dua kali
        prev_count = len(app.bot.sent)
        sent_again = asyncio.run(
            run_scheduled_digest_once(app, now=target_time, collector=_fake_collector, summarizer=_fake_summarizer)
        )
        assert sent_again is False
        assert len(app.bot.sent) == prev_count

        # 4. Isolasi error: collector gagal total di hari berikutnya -> tidak boleh raise exception
        next_day = datetime(2026, 12, 8, AI_DIGEST_HOUR, AI_DIGEST_MINUTE, tzinfo=WIB)
        sent_err = asyncio.run(
            run_scheduled_digest_once(app, now=next_day, collector=_failing_collector, summarizer=_fake_summarizer)
        )
        assert sent_err is False
    finally:
        if backup is not None:
            with open(DIGEST_STATE_FILE, "w", encoding="utf-8") as f:
                f.write(backup)
        elif os.path.exists(DIGEST_STATE_FILE):
            os.remove(DIGEST_STATE_FILE)

    print("[OK] Scheduler AI Digest (07:00 WIB, anti-duplikat, & isolasi error) terverifikasi.")

def test_google_trends_rss_parser():
    """Memverifikasi parser Google Trends RSS (`ht:approx_traffic` & `ht:news_item`) serta filter noise"""
    from scraper import _parse_traffic_score, parse_google_trends_rss

    assert _parse_traffic_score("1000+") == 1000
    assert _parse_traffic_score("50K+") == 50000
    assert _parse_traffic_score("2M+") == 2000000
    assert _parse_traffic_score("200,000+") == 200000
    assert _parse_traffic_score("") == 0

    trends_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
    <rss xmlns:atom="http://www.w3.org/2005/Atom" xmlns:ht="https://trends.google.com/trending/rss" version="2.0">
      <channel>
        <item>
          <title>alwi farhan</title>
          <ht:approx_traffic>1000+</ht:approx_traffic>
          <link>https://trends.google.com/trending/rss?geo=ID</link>
          <pubDate>Fri, 11 Dec 2026 05:20:00 -0800</pubDate>
          <ht:news_item>
            <ht:news_item_title>Tiga wakil Indonesia berburu tiket semifinal</ht:news_item_title>
            <ht:news_item_url>https://bali.antaranews.com/berita/421431/semifinal</ht:news_item_url>
            <ht:news_item_source>ANTARA News Bali</ht:news_item_source>
          </ht:news_item>
        </item>
        <item>
          <title>noise tanpa berita</title>
          <ht:approx_traffic>500+</ht:approx_traffic>
          <link>https://trends.google.com/trending/rss?geo=ID</link>
        </item>
        <item>
          <title>gerhana matahari</title>
          <ht:approx_traffic>200K+</ht:approx_traffic>
          <link>https://trends.google.com/trending/rss?geo=ID</link>
          <ht:news_item>
            <ht:news_item_title>Fenomena Gerhana Disaksikan Warga</ht:news_item_title>
            <ht:news_item_url>https://sains.example.com/gerhana</ht:news_item_url>
            <ht:news_item_source>Kompas</ht:news_item_source>
          </ht:news_item>
        </item>
      </channel>
    </rss>"""

    parsed = parse_google_trends_rss(trends_xml, geo="ID", source_name="Google Trends ID", limit=10)
    assert len(parsed) == 2, f"Item tanpa news_item harus dilewati (expected 2, got {len(parsed)})"
    assert parsed[0]["id"] == "gtrends:id:alwi-farhan"
    assert parsed[0]["score"] == 1000
    assert parsed[0]["url"] == "https://bali.antaranews.com/berita/421431/semifinal"
    assert "alwi farhan (1000+)" in parsed[0]["title"]
    assert "ANTARA News Bali" in parsed[0]["snippet"]
    assert parsed[1]["id"] == "gtrends:id:gerhana-matahari"
    assert parsed[1]["score"] == 200000

    print("[OK] Parser Google Trends RSS (`approx_traffic`, `news_item`, & filter noise) terverifikasi.")

def test_local_digest_schedule_and_send():
    """Memverifikasi jadwal catch-up lokal, kirim HTTP Telegram tanpa 409 Conflict, & isolasi error"""
    import asyncio
    import json
    from datetime import datetime
    import httpx
    from config import AI_DIGEST_HOUR, AI_DIGEST_MINUTE, DIGEST_STATE_FILE, WIB
    from local_digest import run_local_digest, send_telegram_html, should_run_daily_digest
    from scraper import collect_all_sources
    from storage import load_digest_state

    backup = None
    if os.path.exists(DIGEST_STATE_FILE):
        with open(DIGEST_STATE_FILE, "r", encoding="utf-8") as f:
            backup = f.read()
        os.remove(DIGEST_STATE_FILE)

    try:
        # 1. Uji logika catch-up jadwal harian
        empty_state = {"seen_ids": [], "topics": ["viral"], "last_sent_date": None}
        before_target = datetime(2026, 11, 6, (AI_DIGEST_HOUR - 1) % 24, 59, tzinfo=WIB)
        exact_target = datetime(2026, 11, 6, AI_DIGEST_HOUR, AI_DIGEST_MINUTE, tzinfo=WIB)
        catchup_time = datetime(2026, 11, 6, 10, 30, tzinfo=WIB)
        next_day = datetime(2026, 11, 7, 8, 0, tzinfo=WIB)

        assert should_run_daily_digest(before_target, empty_state) is False
        assert should_run_daily_digest(exact_target, empty_state) is True
        assert should_run_daily_digest(catchup_time, empty_state) is True

        already_sent_state = {"seen_ids": [], "topics": ["viral"], "last_sent_date": "2026-11-06"}
        assert should_run_daily_digest(catchup_time, already_sent_state) is False
        assert should_run_daily_digest(next_day, already_sent_state) is True

        # 2. Uji alur end-to-end run_local_digest dengan mock send_telegram_html
        captured_requests = []

        def mock_tg_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            captured_requests.append({"url": str(request.url), "body": body})
            return httpx.Response(200, text=json.dumps({"ok": True, "result": {"message_id": 1}}))

        async def _fake_collector(topics=None):
            return (
                [
                    {
                        "id": "gtrends:id:topik-viral",
                        "source": "Google Trends ID",
                        "title": "Topik Viral Hari Ini",
                        "url": "https://news.example.com/topik-viral",
                    }
                ],
                [],
            )

        async def _fake_summarizer(items, date_label=None):
            return (f"<b>Trending Radar {date_label}</b>", True)

        async def _mock_sender(token, chat_id, text):
            transport = httpx.MockTransport(mock_tg_handler)
            async with httpx.AsyncClient(transport=transport) as client:
                return await send_telegram_html(token, chat_id, text, client=client)

        res = asyncio.run(
            run_local_digest(
                force=False,
                now=catchup_time,
                token="123456:DUMMY_TOKEN",
                collector=_fake_collector,
                summarizer=_fake_summarizer,
                sender=_mock_sender,
            )
        )
        assert res["ran"] is True and res["sent"] is True and res["items_count"] == 1
        assert len(captured_requests) >= 1
        assert "api.telegram.org/bot123456:DUMMY_TOKEN/sendMessage" in captured_requests[0]["url"]
        assert captured_requests[0]["body"]["parse_mode"] == "HTML"
        assert captured_requests[0]["body"]["disable_web_page_preview"] is True

        state = load_digest_state()
        assert state["last_sent_date"] == "2026-11-06"
        assert "gtrends:id:topik-viral" in state["seen_ids"]

        # Panggilan ulang di hari sama (tanpa force) harus skip
        res_skip = asyncio.run(
            run_local_digest(
                force=False,
                now=catchup_time,
                token="123456:DUMMY_TOKEN",
                collector=_fake_collector,
                summarizer=_fake_summarizer,
                sender=_mock_sender,
            )
        )
        assert res_skip["ran"] is False and res_skip["sent"] is False

        # 3. Uji isolasi error di collect_all_sources saat sebagian sumber gagal
        def mock_net_partial(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "trends.google.com" in url:
                return httpx.Response(503, text="Trends Down")
            if "hn.algolia.com" in url:
                return httpx.Response(200, text=json.dumps({
                    "hits": [{"objectID": "555", "title": "Front Page Story", "url": "https://hn.example.com/555", "points": 99}]
                }))
            if "news.google.com" in url:
                return httpx.Response(200, text='<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>')
            return httpx.Response(404, text="Not Found")

        async def _run_isolated():
            transport = httpx.MockTransport(mock_net_partial)
            async with httpx.AsyncClient(transport=transport) as client:
                return await collect_all_sources(
                    topics=["viral"],
                    client=client,
                    subreddits=(),
                )

        items_iso, errs_iso = asyncio.run(_run_isolated())
        assert any("Google Trends ID" in e for e in errs_iso)
        assert any(i["id"] == "hn:555" for i in items_iso)
    finally:
        if backup is not None:
            with open(DIGEST_STATE_FILE, "w", encoding="utf-8") as f:
                f.write(backup)
        elif os.path.exists(DIGEST_STATE_FILE):
            os.remove(DIGEST_STATE_FILE)

    print("[OK] Jadwal catch-up harian & pengirim Telegram local_digest terverifikasi.")

def test_hybrid_launcher_failover():
    """Memverifikasi health-check Railway & transisi failover HybridLauncher tanpa bentrok 409 Conflict"""
    import asyncio
    import httpx
    from local_launcher import HybridLauncher, is_railway_healthy

    # 1. Uji is_railway_healthy pada berbagai respons
    assert asyncio.run(is_railway_healthy("")) is False

    async def _check_status(status_code: int | None):
        def _handler(request: httpx.Request) -> httpx.Response:
            if status_code is None:
                raise httpx.ConnectError("Connection refused", request=request)
            return httpx.Response(status_code, text="ok")

        transport = httpx.MockTransport(_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            return await is_railway_healthy("https://qrem.example/health", client=client)

    assert asyncio.run(_check_status(200)) is True
    assert asyncio.run(_check_status(503)) is False
    assert asyncio.run(_check_status(None)) is False

    # 2. Uji transisi state HybridLauncher.tick()
    class _FakeProcess:
        def __init__(self):
            self._alive = True
            self.terminated = False

        def poll(self):
            return None if self._alive else 0

        def terminate(self):
            self.terminated = True
            self._alive = False

        def kill(self):
            self._alive = False

        def wait(self, timeout=None):
            self._alive = False
            return 0

    spawned = []

    def _fake_starter():
        proc = _FakeProcess()
        spawned.append(proc)
        return proc

    railway_state = {"up": False}
    digest_fail = {"flag": False}

    async def _fake_health(_url):
        return railway_state["up"]

    async def _fake_digest(force=False):
        if digest_fail["flag"]:
            raise RuntimeError("Simulasi error digest")
        return {"ran": False, "sent": False, "items_count": 0, "reason": "ok"}

    launcher = HybridLauncher(
        health_url="https://qrem.example/health",
        check_interval=30,
        health_checker=_fake_health,
        digest_runner=_fake_digest,
        process_starter=_fake_starter,
    )

    # Siklus A: Railway mati -> bot lokal menyala (1 proses)
    res_a = asyncio.run(launcher.tick())
    assert res_a["mode"] == "local_fallback"
    assert res_a["local_bot_running"] is True
    assert len(spawned) == 1

    # Siklus B: Railway masih mati -> tidak menyalakan proses ganda
    res_b = asyncio.run(launcher.tick())
    assert res_b["mode"] == "local_fallback"
    assert res_b["local_bot_running"] is True
    assert len(spawned) == 1

    # Siklus C: Railway aktif kembali -> bot lokal dimatikan bersih (anti 409 Conflict)
    railway_state["up"] = True
    res_c = asyncio.run(launcher.tick())
    assert res_c["mode"] == "cloud_active"
    assert res_c["local_bot_running"] is False
    assert spawned[0].terminated is True

    # Siklus D: Digest error tetap terisolasi, failover check tetap berjalan normal
    railway_state["up"] = False
    digest_fail["flag"] = True
    res_d = asyncio.run(launcher.tick())
    assert res_d["mode"] == "local_fallback"
    assert res_d["local_bot_running"] is True
    assert len(spawned) == 2

    launcher.stop_local_bot()
    assert launcher.is_local_bot_running() is False

    print("[OK] Health-check Railway & transisi failover HybridLauncher terverifikasi.")

if __name__ == "__main__":
    test_handlers()
    test_jadwal_data()
    test_rutinitas_crud()
    test_rutinitas_smart_features()
    test_tugas_crud()
    test_cleanup_expired_tasks()
    test_todo_crud()
    test_agenda_crud()
    test_deadline_format_validation()
    test_task_reminder_logic()
    test_daily_briefing()
    test_subscribers()
    test_digest_state_and_topics()
    test_scraper_multi_source()
    test_analyzer_gemini_and_format()
    test_digest_scheduler_isolation()
    test_google_trends_rss_parser()
    test_local_digest_schedule_and_send()
    test_hybrid_launcher_failover()
    print("[OK] Seluruh self-check pengujian berhasil!")
