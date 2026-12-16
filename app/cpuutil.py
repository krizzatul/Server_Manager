"""Gradul de folosire a procesorului, calculat la fel ca Task Manager.

De la Windows 8 / Server 2012, Task Manager afișează contorul „% Processor Utility”, care ține cont de frecvența
reală a procesorului (când nucleele merg la 1,3 GHz în loc de 2,4 GHz, aceeași muncă înseamnă un procent mai mic).
psutil folosește „% Processor Time” (doar timpul ocupat), care pe BLADE iese sistematic mai mare.
Aici citim exact contorul lui Task Manager prin PDH (biblioteca de contoare de performanță a Windows), cu nume în
engleză ca să meargă pe orice limbă a sistemului. Dacă nu e disponibil, revenim la psutil.
"""
import sys

import psutil

UTILITY = r"\Processor Information(_Total)\% Processor Utility"
TIME = r"\Processor Information(_Total)\% Processor Time"


class CpuMeter:
    def __init__(self):
        self.source = "psutil"
        self._q = self._c = None
        if sys.platform == "win32":
            try:
                self._open()
            except Exception as e:  # noqa: BLE001
                print("cpuutil: PDH indisponibil, folosesc psutil:", e)
        if self.source == "psutil":
            psutil.cpu_percent(None)

    def _open(self):
        import ctypes
        from ctypes import wintypes
        pdh = ctypes.WinDLL("pdh")
        self._pdh = pdh
        q = wintypes.HANDLE()
        if pdh.PdhOpenQueryW(None, None, ctypes.byref(q)) != 0:
            raise OSError("PdhOpenQuery")
        for path, src in ((UTILITY, "utility"), (TIME, "time")):
            c = wintypes.HANDLE()
            if pdh.PdhAddEnglishCounterW(q, ctypes.c_wchar_p(path), None, ctypes.byref(c)) == 0:
                self._q, self._c, self.source = q, c, src
                break
        if self._c is None:
            pdh.PdhCloseQuery(q)
            raise OSError("niciun contor de procesor")
        pdh.PdhCollectQueryData(self._q)    # prima citire doar pornește măsurătoarea (contor de tip rată)

        class FMT(ctypes.Structure):
            _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]
        self._FMT = FMT

    def read(self) -> float:
        """Procentul de la citirea anterioară până acum (0–100)."""
        if self.source == "psutil":
            return psutil.cpu_percent(None)
        import ctypes
        if self._pdh.PdhCollectQueryData(self._q) != 0:
            return psutil.cpu_percent(None)
        v = self._FMT()
        # PDH_FMT_DOUBLE | PDH_FMT_NOCAP100: „Utility” poate trece de 100% în turbo; îl limităm noi la 100
        if self._pdh.PdhGetFormattedCounterValue(self._c, 0x00000200 | 0x00008000, None, ctypes.byref(v)) != 0:
            return psutil.cpu_percent(None)
        return max(0.0, min(100.0, v.doubleValue))
