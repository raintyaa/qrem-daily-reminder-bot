import argparse
import asyncio
import os
import signal
import subprocess
import sys

import httpx

from config import BASE_DIR, RAILWAY_CHECK_INTERVAL, RAILWAY_HEALTH_URL
from local_digest import run_local_digest
from threads_scraper import has_saved_threads_profile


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


class HybridLauncher:
    """
    Orkestrator mode hybrid di laptop lokal:
    1. Menjalankan AI News & Deals Digest (+ Home Feed Threads) harian secara catch-up.
    2. Memantau health-check Railway: jika Railway mati/kosong, menyalakan bot.py lokal
       sebagai fallback daily reminder; jika Railway aktif kembali, mematikan bot.py lokal
       agar tidak terjadi bentrok 409 Conflict di Telegram.
    """

    def __init__(
        self,
        health_url: str | None = None,
        check_interval: int | None = None,
        include_threads: bool = True,
        enable_failover: bool = True,
        health_checker=None,
        digest_runner=None,
        process_starter=None,
    ) -> None:
        self.health_url = (health_url if health_url is not None else RAILWAY_HEALTH_URL).strip()
        interval_val = check_interval if check_interval is not None else RAILWAY_CHECK_INTERVAL
        self.check_interval = max(15, int(interval_val))
        self.include_threads = bool(include_threads)
        self.enable_failover = bool(enable_failover)

        self.health_checker = health_checker if health_checker is not None else is_railway_healthy
        self.digest_runner = digest_runner if digest_runner is not None else run_local_digest
        self.process_starter = process_starter if process_starter is not None else self._default_start_process

        self.bot_process = None
        self.mode = "init"

    @staticmethod
    def _default_start_process():
        bot_script = os.path.join(BASE_DIR, "bot.py")
        env = os.environ.copy()
        env["ENABLE_CLOUD_DIGEST_SCHEDULER"] = "false"
        return subprocess.Popen([sys.executable, bot_script], cwd=BASE_DIR, env=env)

    def is_local_bot_running(self) -> bool:
        """Memeriksa apakah subprocess bot.py fallback lokal masih hidup"""
        return self.bot_process is not None and self.bot_process.poll() is None

    def start_local_bot(self) -> bool:
        """Menyalakan bot.py lokal sebagai fallback daily reminder"""
        if self.is_local_bot_running():
            return False
        self.bot_process = self.process_starter()
        print("[Launcher] Railway tidak aktif -> bot.py lokal dinyalakan (mode fallback).")
        return True

    def stop_local_bot(self) -> None:
        """Menghentikan bot.py lokal secara bersih agar tidak bentrok polling"""
        proc = self.bot_process
        self.bot_process = None
        if proc is None:
            return
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except Exception:
                proc.kill()
                try:
                    proc.wait(timeout=3)
                except Exception:
                    pass
        print("[Launcher] Bot lokal dihentikan.")

    async def tick(self) -> dict:
        """Menjalankan 1 siklus digest harian + pengecekan failover Railway"""
        digest_result = None
        try:
            digest_result = await self.digest_runner(force=False, include_threads=self.include_threads)
        except Exception as e:
            print(f"[Launcher] Error pada siklus AI Digest (terisolasi): {e}")
            digest_result = {"ran": True, "sent": False, "items_count": 0, "reason": str(e)}

        railway_ok = None
        if self.enable_failover:
            railway_ok = await self.health_checker(self.health_url)
            if railway_ok:
                self.mode = "cloud_active"
                if self.is_local_bot_running():
                    print("[Launcher] Railway kembali aktif -> mematikan bot lokal untuk cegah 409 Conflict.")
                    self.stop_local_bot()
            else:
                self.mode = "local_fallback"
                if not self.is_local_bot_running():
                    self.start_local_bot()
        else:
            self.mode = "digest_only"

        return {
            "railway_healthy": railway_ok,
            "mode": self.mode,
            "local_bot_running": self.is_local_bot_running(),
            "digest": digest_result,
        }

    async def run_forever(self, stop_event: asyncio.Event | None = None) -> None:
        """Loop utama worker hybrid dengan cleanup subprocess terjamin saat berhenti"""
        try:
            while True:
                await self.tick()
                if stop_event is not None and stop_event.is_set():
                    break
                if stop_event is not None:
                    try:
                        await asyncio.wait_for(stop_event.wait(), timeout=self.check_interval)
                        break
                    except asyncio.TimeoutError:
                        continue
                else:
                    await asyncio.sleep(self.check_interval)
        finally:
            self.stop_local_bot()


def _print_startup_banner(launcher: HybridLauncher, run_once: bool) -> None:
    """Menampilkan ringkasan status konfigurasi Mode Hybrid saat worker dimulai"""
    health_status = launcher.health_url if launcher.health_url else "(kosong -> fallback lokal otomatis)"
    threads_status = "aktif (profil tersimpan)" if (launcher.include_threads and has_saved_threads_profile()) else (
        "belum login (jalankan threads_scraper.py --login)" if launcher.include_threads else "dinonaktifkan (--no-threads)"
    )
    print("=== Qrem Hybrid Worker ===")
    print(f"Mode            : {'1x tick (--once)' if run_once else f'Daemon (interval {launcher.check_interval}s)'}")
    print(f"Failover Railway: {'Aktif' if launcher.enable_failover else 'Nonaktif (--no-failover)'}")
    print(f"Railway Health  : {health_status}")
    print(f"Threads Lokal   : {threads_status}")
    print("==========================")


async def _run_cli_async(args) -> None:
    launcher = HybridLauncher(
        check_interval=args.interval,
        include_threads=not args.no_threads,
        enable_failover=not args.no_failover,
    )
    _print_startup_banner(launcher, run_once=args.once)

    if args.once:
        try:
            result = await launcher.tick()
            print(f"[Launcher] Hasil 1x siklus: {result}")
        finally:
            launcher.stop_local_bot()
        return

    stop_event = asyncio.Event()

    def _request_shutdown(_signum, _frame):
        print("\n[Launcher] Sinyal berhenti diterima, mematikan worker & bot lokal...")
        stop_event.set()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _request_shutdown)
            except Exception:
                pass

    await launcher.run_forever(stop_event=stop_event)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Launcher Hybrid Qrem: scraping Threads lokal + AI Digest + Auto-Failover Railway."
    )
    parser.add_argument("--once", action="store_true", help="Jalankan 1 siklus digest & cek failover lalu keluar.")
    parser.add_argument("--no-threads", action="store_true", help="Lewati scraping Home Feed Threads lokal.")
    parser.add_argument("--no-failover", action="store_true", help="Jangan nyalakan bot.py fallback lokal.")
    parser.add_argument("--interval", type=int, default=RAILWAY_CHECK_INTERVAL, help="Interval cek Railway (detik, min 15).")
    args = parser.parse_args()

    try:
        asyncio.run(_run_cli_async(args))
    except KeyboardInterrupt:
        print("\n[Launcher] Dihentikan oleh pengguna.")


if __name__ == "__main__":
    main()
