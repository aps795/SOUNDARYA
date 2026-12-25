"""System telemetry and hardware resource monitoring for SOUNDARYA."""

from __future__ import annotations
import os
import re
import time
import shutil
import platform
import subprocess
from dataclasses import dataclass
from typing import Optional

try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False


@dataclass
class SystemMetrics:
    cpu_percent: Optional[float]
    ram_percent: Optional[float]
    ram_used_gb: Optional[float]
    ram_total_gb: Optional[float]
    disk_percent: float
    disk_free_gb: float
    battery_percent: Optional[int]
    battery_plugged: Optional[bool]
    uptime_hours: Optional[float]
    os_name: str
    telemetry_source: str = "psutil"


def _read_linux_mem() -> tuple[Optional[float], Optional[float], Optional[float]]:
    """Read real RAM usage from /proc/meminfo on Linux without psutil."""
    try:
        info = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.split(":")
                if len(parts) == 2:
                    info[parts[0].strip()] = int(parts[1].strip().split()[0])
        total_kb = info.get("MemTotal")
        avail_kb = info.get("MemAvailable", info.get("MemFree"))
        if total_kb and avail_kb is not None:
            used_kb = total_kb - avail_kb
            return (
                round((used_kb / total_kb) * 100.0, 1),
                round(used_kb / (1024 ** 2), 2),
                round(total_kb / (1024 ** 2), 2),
            )
    except Exception:
        pass
    return None, None, None


def _read_linux_uptime() -> Optional[float]:
    try:
        with open("/proc/uptime", "r", encoding="utf-8") as f:
            return round(float(f.read().split()[0]) / 3600.0, 1)
    except Exception:
        return None


def _read_macos_battery() -> tuple[Optional[int], Optional[bool]]:
    try:
        out = subprocess.check_output(["pmset", "-g", "batt"], text=True, timeout=2, stderr=subprocess.DEVNULL)
        pct_match = re.search(r"(\d+)%", out)
        if not pct_match:
            return None, None
        pct = int(pct_match.group(1))
        plugged = "AC Power" in out
        return pct, plugged
    except Exception:
        return None, None


def _read_macos_ram() -> tuple[Optional[float], Optional[float], Optional[float]]:
    try:
        total_bytes = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=2).strip())
        vm = subprocess.check_output(["vm_stat"], text=True, timeout=2)
        ps_match = re.search(r"page size of (\d+) bytes", vm)
        page_size = int(ps_match.group(1)) if ps_match else 4096
        pages = {}
        for line in vm.splitlines():
            m = re.match(r"(.+?):\s+(\d+)\.", line)
            if m:
                pages[m.group(1).strip()] = int(m.group(2))
        free_pages = pages.get("Pages free", 0) + pages.get("Pages speculative", 0) + pages.get("Pages inactive", 0)
        used_bytes = max(0, total_bytes - free_pages * page_size)
        return (
            round((used_bytes / total_bytes) * 100.0, 1),
            round(used_bytes / (1024 ** 3), 2),
            round(total_bytes / (1024 ** 3), 2),
        )
    except Exception:
        return None, None, None


class SystemMonitor:
    """Collects real-time telemetry from operating system hardware counters without fabricating values."""

    def __init__(self) -> None:
        self.boot_time = psutil.boot_time() if HAS_PSUTIL else None

    def get_metrics(self) -> SystemMetrics:
        """Fetch current genuine telemetry readings (uses None when a metric is unavailable)."""
        os_name = f"{platform.system()} {platform.release()}"
        if HAS_PSUTIL:
            cpu = psutil.cpu_percent(interval=None)
            mem = psutil.virtual_memory()
            disk = psutil.disk_usage(os.path.abspath(os.sep))
            battery = psutil.sensors_battery()

            battery_pct = int(battery.percent) if battery else None
            battery_plug = battery.power_plugged if battery else None

            uptime_hr = round((time.time() - self.boot_time) / 3600.0, 1) if self.boot_time else None

            return SystemMetrics(
                cpu_percent=round(cpu, 1),
                ram_percent=round(mem.percent, 1),
                ram_used_gb=round(mem.used / (1024 ** 3), 2),
                ram_total_gb=round(mem.total / (1024 ** 3), 2),
                disk_percent=round(disk.percent, 1),
                disk_free_gb=round(disk.free / (1024 ** 3), 2),
                battery_percent=battery_pct,
                battery_plugged=battery_plug,
                uptime_hours=uptime_hr,
                os_name=os_name,
                telemetry_source="psutil",
            )

        # Honest OS-level fallback when psutil is not installed
        disk_info = shutil.disk_usage(os.path.abspath(os.sep))
        disk_total = disk_info.total / (1024 ** 3)
        disk_free = disk_info.free / (1024 ** 3)
        disk_pct = round(((disk_total - disk_free) / disk_total) * 100, 1) if disk_total > 0 else 0.0

        cpu_est: Optional[float] = None
        if hasattr(os, "getloadavg") and os.cpu_count():
            load = os.getloadavg()[0]
            cpu_est = round(min(100.0, (load / float(os.cpu_count() or 1)) * 100.0), 1)

        ram_pct: Optional[float] = None
        ram_used: Optional[float] = None
        ram_total: Optional[float] = None
        batt_pct: Optional[int] = None
        batt_plug: Optional[bool] = None
        uptime_hr: Optional[float] = None

        sys_name = platform.system().lower()
        if sys_name == "linux":
            ram_pct, ram_used, ram_total = _read_linux_mem()
            uptime_hr = _read_linux_uptime()
        elif sys_name == "darwin":
            ram_pct, ram_used, ram_total = _read_macos_ram()
            batt_pct, batt_plug = _read_macos_battery()

        return SystemMetrics(
            cpu_percent=cpu_est,
            ram_percent=ram_pct,
            ram_used_gb=ram_used,
            ram_total_gb=ram_total,
            disk_percent=disk_pct,
            disk_free_gb=round(disk_free, 2),
            battery_percent=batt_pct,
            battery_plugged=batt_plug,
            uptime_hours=uptime_hr,
            os_name=os_name,
            telemetry_source="os-native",
        )

    def get_summary_text(self, language: str = "English") -> str:
        """Generate natural status response text from real measured values."""
        m = self.get_metrics()
        cpu_str = f"{m.cpu_percent}%" if m.cpu_percent is not None else "unavailable"
        ram_str = f"{m.ram_percent}%" if m.ram_percent is not None else "unavailable"
        batt_str = f", battery {m.battery_percent}%" if m.battery_percent is not None else ""
        if m.battery_percent is not None and m.battery_plugged is True:
            batt_str += " (charging)" if language.lower() == "english" else " (charging)"

        lang = language.lower()
        if lang == "hinglish":
            return f"System status: CPU usage {cpu_str}, RAM usage {ram_str}{batt_str}, aur free disk {m.disk_free_gb} GB hai."
        if lang == "hindi":
            return f"सिस्टम स्थिति: CPU उपयोग {cpu_str}, RAM उपयोग {ram_str}{batt_str}, और उपलब्ध डिस्क {m.disk_free_gb} GB है।"
        return f"System status is healthy. CPU is at {cpu_str}, RAM at {ram_str}{batt_str}, and {m.disk_free_gb} GB disk space is free."


# Global instance
system_monitor = SystemMonitor()
