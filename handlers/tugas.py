from telegram import Update
from telegram.ext import ContextTypes
from config import get_now_wib
from storage import load_tugas_data, save_tugas_data
from utils import (
    is_valid_deadline,
    is_valid_time,
    normalize_time,
    parse_deadline_input,
    cleanup_expired_tasks,
)

async def tambahtugas_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk perintah /tambahtugas [Nama Tugas] | [DD-MM-YYYY] | [Matkul] | [Jam (opsional)]"""
    input_teks = " ".join(context.args) if context.args else ""

    if not input_teks or "|" not in input_teks:
        pesan = (
            "⚠️ **Format Salah!** Gunakan pemisah tanda '|' (garis tegak).\n\n"
            "📌 **Format:**\n"
            "`/tambahtugas [Nama Tugas] | [Deadline DD-MM-YYYY] | [Mata Kuliah (opsional)] | [Jam HH:MM (opsional)]`\n\n"
            "💡 **Contoh:**\n"
            "• *Dengan Jam:* `/tambahtugas Laporan Modul 2 | 20-08-2026 | Keamanan Jaringan | 23:59`\n"
            "• *Atau Jam Digabung:* `/tambahtugas Laporan Modul 2 | 20-08-2026 23:59 | Keamanan Jaringan`\n"
            "• *Tanpa Jam:* `/tambahtugas Tugas Resume | 20-08-2026 | Sistem Operasi`"
        )
        await update.message.reply_text(pesan, parse_mode="Markdown")
        return 

    bagian = [b.strip() for b in input_teks.split("|")]
    nama_tugas = bagian[0]
    deadline_raw = bagian[1] if len(bagian) > 1 else "-"
    matkul = bagian[2] if len(bagian) > 2 and bagian[2] else "Umum"
    jam_raw = bagian[3] if len(bagian) > 3 else "-"

    parsed_date, parsed_time = parse_deadline_input(deadline_raw)

    if not parsed_date:
        pesan = (
            "⚠️ **Format deadline tidak valid.**\n\n"
            "Kamu bisa gunakan format angka atau nama bulan:\n"
            "• `12-09-2026`\n"
            "• `12 september 2026`\n"
            "• `2026 september 12`\n"
            "• `september 12 2026`\n"
            "(Bisa ditambahkan jam opsional di bagian akhir, contoh: `23:59`)"            
        )
        await update.message.reply_text(pesan, parse_mode="Markdown")
        return

    deadline_str = parsed_date

    if jam_raw == "-" and parsed_time:
        jam_raw = parsed_time
    
    if is_valid_time(jam_raw):
        jam_str = normalize_time(jam_raw)
    else:
        jam_str = "-"

    tugas_list = cleanup_expired_tasks()
    next_id = max([t.get("id", 0) for t in tugas_list], default=0) + 1

    tugas_baru = {
        "id": next_id,
        "nama_tugas": nama_tugas,
        "deadline": deadline_str,
        "jam": jam_str,
        "matkul": matkul,
        "dibuat_pada": get_now_wib().strftime("%Y-%m-%d %H:%M:%S")
    }

    tugas_list.append(tugas_baru)
    if save_tugas_data(tugas_list):
        jam_display = f"{jam_str} WIB" if jam_str != "-" else "Tidak ditentukan"
        pesan = (
            f"✅ **Tugas Berhasil Ditambahkan!**\n\n"
            f"🆔 **ID:** `#{next_id}`\n"
            f"📝 **Tugas:** {nama_tugas}\n"
            f"📕 **Matkul:** {matkul}\n"
            f"📅 **Deadline:** {deadline_str}\n"
            f"⏰ **Waktu / Jam:** {jam_display}\n\n"
            "Ketik `/listtugas` untuk melihat semua tugas yang belum selesai."
        )
    else:
        pesan = "❌ Gagal menyimpan tugas ke database."

    await update.message.reply_text(pesan, parse_mode="Markdown")

async def listtugas_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk perintah /listtugas"""
    tugas_list = cleanup_expired_tasks()
    if not tugas_list:
        await update.message.reply_text("🎉 **Tidak ada tugas aktif!** Kamu bebas tugas untuk saat ini.", parse_mode="Markdown")
        return

    pesan = "📋 **DAFTAR TUGAS KULIAH AKTIF**:\n"
    for t in tugas_list:
        jam_str = t.get("jam", "-")
        jam_info = f" (Pukul {jam_str} WIB)" if jam_str and jam_str != "-" else " (Jam tidak ditentukan)"
        pesan += f"\n🆔 **ID:** `#{t.get('id')}`\n"
        pesan += f"📝 **Tugas:** {t.get('nama_tugas', '-')}\n"
        pesan += f"📕 **Matkul:** {t.get('matkul', '-')}\n"
        pesan += f"⏰ **Deadline:** {t.get('deadline', '-')}{jam_info}\n"
        pesan += f"----------------------------"

    pesan += "\n\n💡 *Gunakan `/selesai [ID]` jika tugas sudah dikerjakan.*"
    await update.message.reply_text(pesan, parse_mode="Markdown")

async def selesai_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk perintah /selesai [ID 1] [ID 2] ... (bisa multi-ID)"""
    if not context.args:
        await update.message.reply_text(
            "⚠️ Masukkan ID tugas yang ingin diselesaikan.\n\n"
            "💡 **Contoh:**\n"
            "• Satu tugas: `/selesai 1`\n"
            "• Banyak tugas: `/selesai 1 2 3`",
            parse_mode="Markdown"
        )
        return

    raw_tokens = " ".join(context.args).replace(",", " ").split()
    target_ids = []
    for token in raw_tokens:
        clean = token.replace("#", "")
        if clean.isdigit():
            target_ids.append(int(clean))

    if not target_ids:
        await update.message.reply_text("⚠️ ID tugas harus berupa angka. Contoh: `/selesai 1` atau `/selesai 1 2`", parse_mode="Markdown")
        return

    unique_target_ids = list(dict.fromkeys(target_ids))
    tugas_list = cleanup_expired_tasks()

    berhasil_selesai = []
    sisa_tugas = []
    target_ids_set = set(unique_target_ids)

    for t in tugas_list:
        if t.get("id") in target_ids_set:
            berhasil_selesai.append(t)
        else:
            sisa_tugas.append(t)

    tidak_ditemukan = [tid for tid in unique_target_ids if tid not in {t.get("id") for t in berhasil_selesai}]

    if not berhasil_selesai:
        daftar_id = ", ".join([f"`#{tid}`" for tid in unique_target_ids])
        await update.message.reply_text(
            f"❌ Tugas dengan ID {daftar_id} tidak ditemukan.\nKetik `/listtugas` untuk melihat daftar tugas aktif.",
            parse_mode="Markdown"
        )
        return

    save_tugas_data(sisa_tugas)

    pesan_bagian = []
    if len(berhasil_selesai) == 1:
        item = berhasil_selesai[0]
        pesan_bagian.append(
            f"🎉 **Selamat! Tugas Berhasil Diselesaikan:**\n\n"
            f"📝 *{item.get('nama_tugas')}* ({item.get('matkul')})\n\n"
            "Tugas telah dihapus dari daftar tugas aktif."
        )
    else:
        daftar_teks = "\n".join([f"• 📝 *{item.get('nama_tugas')}* ({item.get('matkul')})" for item in berhasil_selesai])
        pesan_bagian.append(
            f"🎉 **Selamat! {len(berhasil_selesai)} Tugas Berhasil Diselesaikan:**\n\n"
            f"{daftar_teks}\n\n"
            "Tugas-tugas tersebut telah dihapus dari daftar tugas aktif."
        )

    if tidak_ditemukan:
        daftar_hilang = ", ".join([f"`#{tid}`" for tid in tidak_ditemukan])
        pesan_bagian.append(f"⚠️ *ID tidak ditemukan:* {daftar_hilang}")

    await update.message.reply_text("\n\n".join(pesan_bagian), parse_mode="Markdown")

async def edittugas_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handler untuk perintah /edittugas [ID] | [Nama Tugas] | [Deadline] | [Matkul (opsional)] | [Jam (opsional)]"""
    input_teks = " ".join(context.args) if context.args else ""

    if not input_teks:
        pesan = (
            "⚠️ **Format Perintah Edit Tugas:**\n\n"
            "📌 **Format:**\n"
            "`/edittugas [ID] | [Nama Tugas] | [Deadline] | [Matkul (opsional)] | [Jam (opsional)]`\n\n"
            "💡 **Aturan:**\n"
            "• Hanya diperbolehkan **1 ID tugas** per perintah.\n"
            "• Gunakan tanda `-` jika tidak ingin mengubah bagian tertentu.\n\n"
            "💡 **Contoh:**\n"
            "• Cek data tugas: `/edittugas 1`\n"
            "• Ganti nama saja: `/edittugas 1 | Laporan Akhir Revisi`\n"
            "• Ganti deadline & jam: `/edittugas 1 | - | 25-09-2026 23:59`\n"
            "• Ganti semua: `/edittugas 1 | Tugas Besar | 30 september 2026 | Basis Data | 21:00`"
        )
        await update.message.reply_text(pesan, parse_mode="Markdown")
        return

    # Jika hanya memasukkan ID tanpa tanda '|' (misal: /edittugas 1)
    if "|" not in input_teks:
        clean_tokens = input_teks.replace(",", " ").split()
        if len(clean_tokens) > 1:
            await update.message.reply_text(
                "⚠️ Edit tugas hanya bisa untuk **1 ID tugas** dalam satu waktu.\nContoh: `/edittugas 1` atau `/edittugas 1 | [Data Baru]`",
                parse_mode="Markdown"
            )
            return

        target_id_str = clean_tokens[0].replace("#", "")
        if not target_id_str.isdigit():
            await update.message.reply_text("⚠️ ID tugas harus berupa angka. Contoh: `/edittugas 1`", parse_mode="Markdown")
            return

        target_id = int(target_id_str)
        tugas_list = cleanup_expired_tasks()
        item = next((t for t in tugas_list if t.get("id") == target_id), None)
        if not item:
            await update.message.reply_text(f"❌ Tugas dengan ID `#{target_id}` tidak ditemukan.", parse_mode="Markdown")
            return

        jam_str = item.get("jam", "-")
        jam_info = f" (Pukul {jam_str} WIB)" if jam_str and jam_str != "-" else " (Jam tidak ditentukan)"
        pesan = (
            f"📋 **DATA TUGAS #{target_id} SAAT INI:**\n\n"
            f"📝 **Tugas:** {item.get('nama_tugas')}\n"
            f"📕 **Matkul:** {item.get('matkul')}\n"
            f"⏰ **Deadline:** {item.get('deadline')}{jam_info}\n\n"
            "✏️ **Cara Mengedit:**\n"
            f"`/edittugas {target_id} | [Nama Baru] | [Deadline Baru] | [Matkul Baru] | [Jam Baru]`\n\n"
            "💡 *Gunakan tanda `-` pada bagian yang tidak ingin diubah.*"
        )
        await update.message.reply_text(pesan, parse_mode="Markdown")
        return

    bagian = [b.strip() for b in input_teks.split("|")]
    id_part = bagian[0]

    # Validasi bahwa bagian ID hanya berisi tepat 1 ID
    id_tokens = id_part.replace(",", " ").split()
    if len(id_tokens) != 1 or not id_tokens[0].replace("#", "").isdigit():
        await update.message.reply_text(
            "⚠️ Bagian ID harus berupa tepat **1 nomor ID tugas**.\nContoh: `/edittugas 1 | Tugas Baru | 25-09-2026`",
            parse_mode="Markdown"
        )
        return

    target_id = int(id_tokens[0].replace("#", ""))
    tugas_list = cleanup_expired_tasks()
    target_tugas = next((t for t in tugas_list if t.get("id") == target_id), None)

    if not target_tugas:
        await update.message.reply_text(f"❌ Tugas dengan ID `#{target_id}` tidak ditemukan.", parse_mode="Markdown")
        return

    nama_raw = bagian[1] if len(bagian) > 1 else "-"
    deadline_raw = bagian[2] if len(bagian) > 2 else "-"
    matkul_raw = bagian[3] if len(bagian) > 3 else "-"
    jam_raw = bagian[4] if len(bagian) > 4 else "-"

    perubahan = False

    # 1. Update Nama Tugas
    if nama_raw and nama_raw != "-":
        target_tugas["nama_tugas"] = nama_raw
        perubahan = True

    # 2. Update Deadline & Jam (jika tercantum di bagian deadline)
    if deadline_raw and deadline_raw != "-":
        parsed_date, parsed_time = parse_deadline_input(deadline_raw)
        if not parsed_date:
            await update.message.reply_text(
                "⚠️ Format deadline baru tidak valid.\nContoh yang benar: `25-09-2026` atau `25 september 2026 23:59`",
                parse_mode="Markdown"
            )
            return
        target_tugas["deadline"] = parsed_date
        perubahan = True
        if parsed_time:
            target_tugas["jam"] = parsed_time

    # 3. Update Mata Kuliah
    if matkul_raw and matkul_raw != "-":
        target_tugas["matkul"] = matkul_raw
        perubahan = True

    # 4. Update Jam Spesifik
    if jam_raw and jam_raw != "-":
        if is_valid_time(jam_raw):
            target_tugas["jam"] = normalize_time(jam_raw)
            perubahan = True
        elif jam_raw.lower() in ("hapus", "none", "kosong", "reset"):
            target_tugas["jam"] = "-"
            perubahan = True
        else:
            await update.message.reply_text("⚠️ Format jam tidak valid! Gunakan format **HH:MM** (contoh: `23:59`).", parse_mode="Markdown")
            return

    if not perubahan:
        await update.message.reply_text("ℹ️ Tidak ada perubahan data yang dimasukkan.", parse_mode="Markdown")
        return

    if save_tugas_data(tugas_list):
        jam_str = target_tugas.get("jam", "-")
        jam_display = f"{jam_str} WIB" if jam_str and jam_str != "-" else "Tidak ditentukan"
        pesan = (
            f"✅ **Tugas `#{target_id}` Berhasil Diperbarui!**\n\n"
            f"🆔 **ID:** `#{target_id}`\n"
            f"📝 **Tugas:** {target_tugas.get('nama_tugas')}\n"
            f"📕 **Matkul:** {target_tugas.get('matkul')}\n"
            f"📅 **Deadline:** {target_tugas.get('deadline')}\n"
            f"⏰ **Waktu / Jam:** {jam_display}\n\n"
            "Ketik `/listtugas` untuk melihat daftar tugas terbaru."
        )
    else:
        pesan = "❌ Gagal menyimpan pembaruan tugas ke database."

    await update.message.reply_text(pesan, parse_mode="Markdown")
