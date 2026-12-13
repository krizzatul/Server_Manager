"""Colector de metrici în fundal: CPU, RAM, disc, rețea, procese."""
import socket
import threading
import time
from collections import deque
from datetime import datetime

import psutil

from .config import CONFIG
from . import metrics


class Monitor:
    def __init__(self):
        n = CONFIG["history_points"]
        self.history = {
            "t": deque(maxlen=n),
            "cpu": deque(maxlen=n),
            "ram": deque(maxlen=n),
            "rx": deque(maxlen=n),  # bytes/s
            "tx": deque(maxlen=n),
            "disk_r": deque(maxlen=n),
            "disk_w": deque(maxlen=n),
        }
        self.nic_rates: dict[str, dict] = {}
        self.processes: list[dict] = []
        self._procs: dict[int, psutil.Process] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="monitor").start()

    def _run(self):
        interval = CONFIG["sample_seconds"]
        psutil.cpu_percent(None)
        last_net = psutil.net_io_counters(pernic=True)
        last_disk = psutil.disk_io_counters()
        last_t = time.time()
        while not self._stop.wait(interval):
            try:
                now = time.time()
                dt = max(now - last_t, 0.001)
                cpu = psutil.cpu_percent(None)
                ram = psutil.virtual_memory().percent
                net = psutil.net_io_counters(pernic=True)
                nic_rates = {}
                rx_total = tx_total = 0.0
                for nic, c in net.items():
                    p = last_net.get(nic)
                    if not p:
                        continue
                    rx = max(c.bytes_recv - p.bytes_recv, 0) / dt
                    tx = max(c.bytes_sent - p.bytes_sent, 0) / dt
                    nic_rates[nic] = {"rx": rx, "tx": tx, "rx_total": c.bytes_recv, "tx_total": c.bytes_sent}
                    if not _is_loopback(nic):
                        rx_total += rx
                        tx_total += tx
                disk = psutil.disk_io_counters()
                dr = dw = 0.0
                if disk and last_disk:
                    dr = max(disk.read_bytes - last_disk.read_bytes, 0) / dt
                    dw = max(disk.write_bytes - last_disk.write_bytes, 0) / dt
                procs = self._sample_processes()
                with self._lock:
                    h = self.history
                    h["t"].append(int(now))
                    h["cpu"].append(round(cpu, 1))
                    h["ram"].append(round(ram, 1))
                    h["rx"].append(round(rx_total))
                    h["tx"].append(round(tx_total))
                    h["disk_r"].append(round(dr))
                    h["disk_w"].append(round(dw))
                    self.nic_rates = nic_rates
                    self.processes = procs
                last_net, last_disk, last_t = net, disk, now
                try:
                    metrics.record(now, (cpu, ram, rx_total, tx_total, dr, dw))
                except Exception as e:
                    print('metrics history error:', e)
            except Exception as e:  # colectorul nu are voie să moară
                print("monitor error:", e)

    def _sample_processes(self) -> list[dict]:
        out = []
        seen = set()
        ncpu = psutil.cpu_count() or 1
        for p in psutil.process_iter(["pid", "name", "username", "memory_info", "create_time"]):
            pid = p.info["pid"]
            seen.add(pid)
            proc = self._procs.get(pid)
            if proc is None:
                proc = p
                self._procs[pid] = proc
                try:
                    proc.cpu_percent(None)
                except psutil.Error:
                    pass
                cpu = 0.0
            else:
                try:
                    cpu = proc.cpu_percent(None) / ncpu
                except psutil.Error:
                    cpu = 0.0
            mem = p.info["memory_info"]
            out.append({
                "pid": pid,
                "name": p.info["name"] or "?",
                "user": (p.info["username"] or "").split("\\")[-1],
                "cpu": round(cpu, 1),
                "mem": mem.rss if mem else 0,
                "started": p.info["create_time"] or 0,
            })
        for pid in list(self._procs):
            if pid not in seen:
                self._procs.pop(pid, None)
        out.sort(key=lambda x: (x["cpu"], x["mem"]), reverse=True)
        return out

    def snapshot(self) -> dict:
        vm = psutil.virtual_memory()
        disks = []
        for part in psutil.disk_partitions(all=False):
            if "cdrom" in part.opts or not part.fstype:
                continue
            try:
                u = psutil.disk_usage(part.mountpoint)
            except (PermissionError, OSError):
                continue
            disks.append({"mount": part.mountpoint, "fs": part.fstype, "total": u.total, "used": u.used, "percent": u.percent})
        with self._lock:
            last = {k: (v[-1] if v else 0) for k, v in self.history.items()}
        boot = psutil.boot_time()
        return {
            "hostname": socket.gethostname(),
            "time": datetime.now().isoformat(timespec="seconds"),
            "boot": datetime.fromtimestamp(boot).isoformat(timespec="seconds"),
            "uptime": int(time.time() - boot),
            "cpu": last["cpu"],
            "cpu_count": psutil.cpu_count(),
            "ram_percent": vm.percent,
            "ram_used": vm.used,
            "ram_total": vm.total,
            "rx": last["rx"],
            "tx": last["tx"],
            "disks": disks,
            "process_count": len(self.processes),
        }

    def get_history(self) -> dict:
        with self._lock:
            return {k: list(v) for k, v in self.history.items()}

    def get_processes(self) -> list[dict]:
        with self._lock:
            return list(self.processes)

    def get_nics(self) -> dict:
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
        with self._lock:
            rates = dict(self.nic_rates)
        out = []
        for nic, r in rates.items():
            ips = [a.address for a in addrs.get(nic, []) if a.family in (socket.AF_INET, socket.AF_INET6)]
            st = stats.get(nic)
            out.append({"name": nic, "ips": ips, "up": bool(st and st.isup), "speed": st.speed if st else 0, **r})
        out.sort(key=lambda x: x["rx"] + x["tx"], reverse=True)
        return out


def _is_loopback(nic: str) -> bool:
    n = nic.lower()
    return n == "lo" or "loopback" in n


def connections() -> dict:
    """Conexiuni active + porturi deschise (ce e expus spre exterior)."""
    names = {}
    for p in psutil.process_iter(["pid", "name"]):
        names[p.info["pid"]] = p.info["name"]
    listening, established = [], []
    try:
        conns = psutil.net_connections(kind="inet")
    except psutil.AccessDenied:
        conns = []
    for c in conns:
        proto = "TCP" if c.type == socket.SOCK_STREAM else "UDP"
        laddr = f"{c.laddr.ip}:{c.laddr.port}" if c.laddr else ""
        item = {
            "proto": proto,
            "local": laddr,
            "port": c.laddr.port if c.laddr else 0,
            "remote": f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else "",
            "remote_ip": c.raddr.ip if c.raddr else "",
            "status": c.status,
            "pid": c.pid,
            "process": names.get(c.pid, "?") if c.pid else "Sistem",
        }
        if c.status == psutil.CONN_LISTEN or (proto == "UDP" and not c.raddr):
            item["public"] = c.laddr.ip not in ("127.0.0.1", "::1") if c.laddr else False
            listening.append(item)
        elif c.raddr and c.status == psutil.CONN_ESTABLISHED:
            item["external"] = _is_external(c.raddr.ip)
            established.append(item)
    listening.sort(key=lambda x: (x["proto"], x["port"]))
    established.sort(key=lambda x: (not x["external"], x["process"].lower()))
    return {"listening": listening, "established": established}


def _is_external(ip: str) -> bool:
    import ipaddress
    try:
        a = ipaddress.ip_address(ip)
        return not (a.is_private or a.is_loopback or a.is_link_local)
    except ValueError:
        return False


def kill_process(pid: int) -> str:
    p = psutil.Process(pid)
    name = p.name()
    p.terminate()
    try:
        p.wait(timeout=5)
    except psutil.TimeoutExpired:
        p.kill()
    return name


monitor = Monitor()
