"""Dynamic hardware readings; absence is not a zero measurement."""
import math
import threading
import time

import psutil
from .config import IS_WINDOWS

_lock = threading.Lock()
_cache = None
TTL = 30

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$rows = @()
foreach ($ns in @('root\LibreHardwareMonitor','root\OpenHardwareMonitor')) {
  try {
    $rows = @(Get-CimInstance -Namespace $ns -ClassName Sensor | Where-Object {
      $_.SensorType -in @('Temperature','Fan')
    } | ForEach-Object {
      @{name=$_.Name; id=$_.Identifier; kind=$_.SensorType; value=$_.Value; source=$ns}
    })
    if ($rows.Count) { break }
  } catch {}
}
try {
  $rows += @(Get-PhysicalDisk | ForEach-Object {
    $disk = $_
    try {
      $r = $disk | Get-StorageReliabilityCounter -ErrorAction Stop
      if ($null -ne $r.Temperature -and $r.Temperature -gt 0) {
        @{name=$disk.FriendlyName; id="$($disk.DeviceId)"; kind='Temperature'; value=$r.Temperature; source='Storage'}
      }
    } catch {}
  })
} catch {}
ConvertTo-Json -InputObject @($rows) -Depth 4 -Compress
"""


def normalize(rows):
    if isinstance(rows, dict):
        rows = [rows]
    result = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        kind = row.get("kind")
        value = row.get("value")
        if kind not in ("Temperature", "Fan") or isinstance(value, bool):
            continue
        try:
            value = float(value)
        except (ValueError, TypeError):
            continue
        if not math.isfinite(value) or (kind == "Fan" and value < 0):
            continue
        result.append(dict(name=str(row.get("name") or row.get("id") or kind),
                           id=str(row.get("id") or ""), kind=kind, value=value,
                           unit="°C" if kind == "Temperature" else "RPM",
                           source=str(row.get("source") or "unknown")))
    return result


def collect():
    if IS_WINDOWS:
        from .winops import ps
        import json
        rows = ps(SCRIPT, timeout=15)
        return normalize(json.loads(rows) if isinstance(rows, str) else rows)
    rows = []
    for method, kind in (("sensors_temperatures", "Temperature"), ("sensors_fans", "Fan")):
        try:
            groups = getattr(psutil, method, lambda: {})()
            for group, entries in groups.items():
                for index, entry in enumerate(entries):
                    rows.append(dict(name=entry.label or group, id=f"{group}:{index}",
                                     kind=kind, value=entry.current, source="psutil"))
        except (OSError, NotImplementedError):
            continue
    return normalize(rows)


def info():
    global _cache
    with _lock:
        if _cache is not None and time.monotonic() - _cache[0] < TTL:
            return _cache[1]
        try:
            readings = collect()
            status = "available" if readings else "unavailable"
        except Exception:
            readings, status = [], "unavailable"
        data = {"status": status, "readings": readings, "collected": time.time()}
        _cache = (time.monotonic(), data)
        return data
