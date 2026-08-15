import os
import platform
import signal
import socket
import time
from dataclasses import dataclass

import psutil


@dataclass
class ProcessUsage:
    name: str
    pid: int
    value: float


@dataclass
class ProcessInfo:
    pid: int
    name: str
    cpu_percent: float
    ram_mb: float
    username: str = "?"
    status: str = "?"
    cmdline: str = ""
    create_time: float = 0.0


@dataclass
class ResourceSnapshot:
    cpu_percent_per_core: list[float]
    cpu_percent_avg: float
    ram_total_gb: float
    ram_used_gb: float
    ram_percent: float
    swap_used_gb: float
    swap_total_gb: float
    swap_percent: float
    disk_total_gb: float
    disk_used_gb: float
    disk_percent: float
    disk_path: str
    hostname: str
    load_avg: tuple[float, float, float] | None
    uptime_seconds: float
    top_ram_processes: list[ProcessUsage]
    top_cpu_processes: list[ProcessUsage]


def _prime_process_cpu() -> list[psutil.Process]:
    tracked: list[psutil.Process] = []
    for proc in psutil.process_iter():
        try:
            proc.cpu_percent(None)
            tracked.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    return tracked


_SKIP_CPU_NAMES = frozenset({"system idle process", "idle"})


def _top_processes(
    tracked: list[psutil.Process], limit: int = 2
) -> tuple[list[ProcessUsage], list[ProcessUsage]]:
    ram_candidates: list[ProcessUsage] = []
    cpu_candidates: list[ProcessUsage] = []

    for proc in tracked:
        try:
            name = proc.name() or f"pid-{proc.pid}"
            memory_info = proc.memory_info()
            ram_gb = memory_info.rss / (1024**3)
            cpu_percent = proc.cpu_percent(None)

            ram_candidates.append(ProcessUsage(name=name, pid=proc.pid, value=ram_gb))
            if proc.pid != 0 and name.lower() not in _SKIP_CPU_NAMES:
                cpu_candidates.append(
                    ProcessUsage(name=name, pid=proc.pid, value=cpu_percent)
                )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    top_ram = sorted(ram_candidates, key=lambda p: p.value, reverse=True)[:limit]
    top_cpu = sorted(cpu_candidates, key=lambda p: p.value, reverse=True)[:limit]
    return top_ram, top_cpu


def sample_resources(disk_path: str, cpu_interval: float = 1.0) -> ResourceSnapshot:
    tracked = _prime_process_cpu()
    per_core = psutil.cpu_percent(interval=cpu_interval, percpu=True)
    avg_cpu = sum(per_core) / len(per_core) if per_core else 0.0
    top_ram, top_cpu = _top_processes(tracked)

    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disk = psutil.disk_usage(disk_path)
    load_avg = os.getloadavg() if hasattr(os, "getloadavg") else None

    return ResourceSnapshot(
        cpu_percent_per_core=per_core,
        cpu_percent_avg=avg_cpu,
        ram_total_gb=memory.total / (1024**3),
        ram_used_gb=memory.used / (1024**3),
        ram_percent=memory.percent,
        swap_used_gb=swap.used / (1024**3),
        swap_total_gb=swap.total / (1024**3),
        swap_percent=swap.percent,
        disk_total_gb=disk.total / (1024**3),
        disk_used_gb=disk.used / (1024**3),
        disk_percent=disk.percent,
        disk_path=disk_path,
        hostname=socket.gethostname(),
        load_avg=load_avg,
        uptime_seconds=time.time() - psutil.boot_time(),
        top_ram_processes=top_ram,
        top_cpu_processes=top_cpu,
    )


def _format_uptime(seconds: float) -> str:
    days, rem = divmod(int(seconds), 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    return " ".join(parts)


def snapshot_to_dict(snapshot: ResourceSnapshot) -> dict:
    return {
        "cpu_percent_per_core": snapshot.cpu_percent_per_core,
        "cpu_percent_avg": snapshot.cpu_percent_avg,
        "ram_total_gb": snapshot.ram_total_gb,
        "ram_used_gb": snapshot.ram_used_gb,
        "ram_percent": snapshot.ram_percent,
        "swap_used_gb": snapshot.swap_used_gb,
        "swap_total_gb": snapshot.swap_total_gb,
        "swap_percent": snapshot.swap_percent,
        "disk_total_gb": snapshot.disk_total_gb,
        "disk_used_gb": snapshot.disk_used_gb,
        "disk_percent": snapshot.disk_percent,
        "disk_path": snapshot.disk_path,
        "hostname": snapshot.hostname,
        "load_avg": list(snapshot.load_avg) if snapshot.load_avg else None,
        "uptime_seconds": snapshot.uptime_seconds,
        "top_ram_processes": [
            {"name": p.name, "pid": p.pid, "value": p.value}
            for p in snapshot.top_ram_processes
        ],
        "top_cpu_processes": [
            {"name": p.name, "pid": p.pid, "value": p.value}
            for p in snapshot.top_cpu_processes
        ],
    }


def snapshot_from_dict(data: dict) -> ResourceSnapshot:
    load_avg = data.get("load_avg")
    return ResourceSnapshot(
        cpu_percent_per_core=[float(v) for v in data["cpu_percent_per_core"]],
        cpu_percent_avg=float(data["cpu_percent_avg"]),
        ram_total_gb=float(data["ram_total_gb"]),
        ram_used_gb=float(data["ram_used_gb"]),
        ram_percent=float(data["ram_percent"]),
        swap_used_gb=float(data["swap_used_gb"]),
        swap_total_gb=float(data["swap_total_gb"]),
        swap_percent=float(data["swap_percent"]),
        disk_total_gb=float(data["disk_total_gb"]),
        disk_used_gb=float(data["disk_used_gb"]),
        disk_percent=float(data["disk_percent"]),
        disk_path=str(data["disk_path"]),
        hostname=str(data["hostname"]),
        load_avg=tuple(load_avg) if load_avg else None,
        uptime_seconds=float(data["uptime_seconds"]),
        top_ram_processes=[
            ProcessUsage(name=p["name"], pid=int(p["pid"]), value=float(p["value"]))
            for p in data.get("top_ram_processes", [])
        ],
        top_cpu_processes=[
            ProcessUsage(name=p["name"], pid=int(p["pid"]), value=float(p["value"]))
            for p in data.get("top_cpu_processes", [])
        ],
    )


def format_status(snapshot: ResourceSnapshot, *, display_name: str | None = None) -> str:
    title = display_name or snapshot.hostname
    core_lines = ", ".join(f"{value:.0f}%" for value in snapshot.cpu_percent_per_core)
    lines = [
        f"🖥 {title} ({snapshot.hostname}, {platform.system()})"
        if display_name
        else f"🖥 Server: {snapshot.hostname} ({platform.system()})",
        f"Uptime: {_format_uptime(snapshot.uptime_seconds)}",
        "",
        f"CPU average: {snapshot.cpu_percent_avg:.1f}%",
        f"CPU per core: {core_lines}",
    ]
    if snapshot.load_avg is not None:
        load_1, load_5, load_15 = snapshot.load_avg
        lines.append(f"Load avg: {load_1:.2f} {load_5:.2f} {load_15:.2f}")
    lines.extend(
        [
            "",
            f"RAM: {snapshot.ram_used_gb:.2f} / {snapshot.ram_total_gb:.2f} GB "
            f"({snapshot.ram_percent:.1f}%)",
        ]
    )
    if snapshot.swap_total_gb > 0:
        lines.append(
            f"Swap: {snapshot.swap_used_gb:.2f} / {snapshot.swap_total_gb:.2f} GB "
            f"({snapshot.swap_percent:.1f}%)"
        )
    lines.append(
        f"Disk ({snapshot.disk_path}): {snapshot.disk_used_gb:.2f} / "
        f"{snapshot.disk_total_gb:.2f} GB ({snapshot.disk_percent:.1f}%)"
    )

    lines.extend(["", "Top RAM:"])
    if snapshot.top_ram_processes:
        for proc in snapshot.top_ram_processes:
            lines.append(
                f"  {proc.name} ({proc.pid}): {proc.value:.2f} GB"
            )
    else:
        lines.append("  (none)")

    lines.append("")
    lines.append("Top CPU:")
    if snapshot.top_cpu_processes:
        for proc in snapshot.top_cpu_processes:
            lines.append(f"  {proc.name} ({proc.pid}): {proc.value:.1f}%")
    else:
        lines.append("  (none)")

    return "\n".join(lines)


def format_top_processes_block(
    snapshot: ResourceSnapshot, *, kind: str, limit: int = 2
) -> str:
    if kind == "cpu":
        procs = snapshot.top_cpu_processes[:limit]
        if not procs:
            return ""
        lines = ["", "Top CPU apps:"]
        for proc in procs:
            lines.append(f"  • {proc.name} ({proc.pid}): {proc.value:.1f}%")
        return "\n".join(lines)

    if kind == "ram":
        procs = snapshot.top_ram_processes[:limit]
        if not procs:
            return ""
        lines = ["", "Top RAM apps:"]
        for proc in procs:
            lines.append(f"  • {proc.name} ({proc.pid}): {proc.value:.2f} GB")
        return "\n".join(lines)

    return ""


def list_processes(
    *,
    limit: int = 12,
    sort_by: str = "cpu",
    cpu_interval: float = 0.2,
) -> list[ProcessInfo]:
    """Return top processes by CPU or RAM. Fast sample via short cpu_interval."""
    attrs = ["pid", "name", "memory_info"]
    tracked: list[psutil.Process] = []
    for proc in psutil.process_iter(attrs):
        try:
            if proc.info["pid"] == 0:
                continue
            name = (proc.info.get("name") or "").lower()
            if name in _SKIP_CPU_NAMES:
                continue
            proc.cpu_percent(None)
            tracked.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    if cpu_interval > 0:
        time.sleep(cpu_interval)

    rows: list[ProcessInfo] = []
    for proc in tracked:
        try:
            with proc.oneshot():
                name = proc.name() or f"pid-{proc.pid}"
                mem = proc.memory_info()
                cmdline_list = proc.cmdline() or []
                cmdline = " ".join(cmdline_list)
                if len(cmdline) > 240:
                    cmdline = cmdline[:237] + "..."
                try:
                    username = proc.username()
                except (psutil.AccessDenied, KeyError):
                    username = "?"
                rows.append(
                    ProcessInfo(
                        pid=proc.pid,
                        name=name,
                        cpu_percent=float(proc.cpu_percent(None) or 0.0),
                        ram_mb=mem.rss / (1024 * 1024),
                        username=username,
                        status=proc.status(),
                        cmdline=cmdline,
                        create_time=float(proc.create_time() or 0.0),
                    )
                )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    key = (lambda p: p.cpu_percent) if sort_by == "cpu" else (lambda p: p.ram_mb)
    rows.sort(key=key, reverse=True)
    return rows[: max(1, limit)]


def get_process(pid: int) -> ProcessInfo:
    proc = psutil.Process(pid)
    proc.cpu_percent(None)
    time.sleep(0.15)
    with proc.oneshot():
        mem = proc.memory_info()
        cmdline_list = proc.cmdline() or []
        cmdline = " ".join(cmdline_list)
        if len(cmdline) > 500:
            cmdline = cmdline[:497] + "..."
        try:
            username = proc.username()
        except (psutil.AccessDenied, KeyError):
            username = "?"
        return ProcessInfo(
            pid=proc.pid,
            name=proc.name() or f"pid-{proc.pid}",
            cpu_percent=float(proc.cpu_percent(None) or 0.0),
            ram_mb=mem.rss / (1024 * 1024),
            username=username,
            status=proc.status(),
            cmdline=cmdline,
            create_time=float(proc.create_time() or 0.0),
        )


def terminate_process(pid: int, *, force: bool = False) -> None:
    """Stop a process. Soft = SIGTERM then SIGKILL; force = SIGKILL (+ children)."""
    if pid <= 1:
        raise ValueError("Refusing to kill system process")
    if pid == os.getpid():
        raise ValueError("Refusing to kill this service process")
    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess as exc:
        raise ValueError(f"PID {pid} is not running") from exc

    try:
        children = proc.children(recursive=True)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        children = []

    def _sig(target: psutil.Process, hard: bool) -> None:
        try:
            if hard:
                target.kill()
            else:
                target.terminate()
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied as exc:
            raise ValueError(
                f"Permission denied for PID {target.pid} "
                f"({target.name() if target.is_running() else '?'})"
            ) from exc

    # Children first, then parent.
    for child in reversed(children):
        _sig(child, force)
    _sig(proc, force)

    if force:
        try:
            proc.wait(timeout=1.0)
        except (psutil.NoSuchProcess, psutil.TimeoutExpired):
            pass
        if proc.is_running():
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except PermissionError as exc:
                raise ValueError(f"Permission denied killing PID {pid}") from exc
        if proc.is_running():
            raise ValueError(f"PID {pid} refused to die (protected process?)")
        return

    try:
        proc.wait(timeout=1.5)
    except psutil.TimeoutExpired:
        for child in reversed(children):
            try:
                if child.is_running():
                    child.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        try:
            proc.kill()
            proc.wait(timeout=1.0)
        except psutil.NoSuchProcess:
            return
        except psutil.AccessDenied as exc:
            raise ValueError(f"Permission denied force-killing PID {pid}") from exc
        except psutil.TimeoutExpired:
            pass
    if proc.is_running():
        raise ValueError(
            f"PID {pid} still running — try Force kill"
        )


def process_info_to_dict(info: ProcessInfo) -> dict:
    return {
        "pid": info.pid,
        "name": info.name,
        "cpu_percent": info.cpu_percent,
        "ram_mb": info.ram_mb,
        "username": info.username,
        "status": info.status,
        "cmdline": info.cmdline,
        "create_time": info.create_time,
    }


def process_info_from_dict(data: dict) -> ProcessInfo:
    return ProcessInfo(
        pid=int(data["pid"]),
        name=str(data.get("name", "?")),
        cpu_percent=float(data.get("cpu_percent", 0)),
        ram_mb=float(data.get("ram_mb", 0)),
        username=str(data.get("username", "?")),
        status=str(data.get("status", "?")),
        cmdline=str(data.get("cmdline", "")),
        create_time=float(data.get("create_time", 0)),
    )


def format_process_details(info: ProcessInfo, *, label: str) -> str:
    age = ""
    if info.create_time:
        age = _format_uptime(time.time() - info.create_time)
    lines = [
        f"🖥 {label}",
        f"Process: {info.name}",
        f"PID: {info.pid}",
        f"User: {info.username}",
        f"Status: {info.status}",
        f"CPU: {info.cpu_percent:.1f}%",
        f"RAM: {info.ram_mb:.0f} MB",
    ]
    if age:
        lines.append(f"Age: {age}")
    if info.cmdline:
        lines.extend(["", "Command:", info.cmdline])
    text = "\n".join(lines)
    if len(text) > 4096:
        return text[:4050] + "\n..."
    return text
