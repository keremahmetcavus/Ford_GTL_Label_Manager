"""Veri katmanı – anaveri, ayarlar, seri no sayacı, basım geçmişi ve taslak.

Web sürümündeki tarayıcı localStorage yerine uygulama klasöründeki
data/gtl_data.json dosyası kullanılır (yedek dosyası biçimi web sürümüyle aynıdır).
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import tempfile

from .core import KEY_GROUP, LINK_KEYS, MASTER

DEFAULT_SETTINGS = {"region": "EU", "label_size": "auto", "page_mode": "a4", "serial_bc_di": False,
                    "label_w_mm": 203.2, "label_h_mm": 148.08, "box_h_mm": 74.04, "offset_x_mm": 0, "offset_y_mm": 0,
                    "xdim": 0.015, "border": True, "slashed_zero": True, "half_mode": "cut", "serial_digits": 9}

import sys

# exe (PyInstaller) olarak çalışırken veriler exe'nin yanındaki data klasöründe tutulur
APP_DIR = (os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False)
           else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_FILE = os.path.join(APP_DIR, "data", "gtl_data.json")


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class Store:
    def __init__(self, path: str = DATA_FILE):
        self.path = path
        self.master: dict[str, dict[str, dict]] = {g: {} for g in MASTER}
        self.links: list[tuple] = []  # (tedarikçi, müşteri, parça) eşleştirmeleri
        self.settings = dict(DEFAULT_SETTINGS)
        self.next_serial = 1
        self.job_list: list[dict] = []
        self.draft: list[dict] = []
        self.listeners = []
        self.load()

    # ------------------------------------------------------------ dosya
    def load(self):
        try:
            with open(self.path, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            d = {}
        for g in MASTER:
            self.master[g] = dict(d.get("master", {}).get(g, {}))
        self.links = self._clean_links(d.get("links"))
        self.settings = dict(DEFAULT_SETTINGS, **(d.get("settings") or {}))
        self.next_serial = int(d.get("next_serial") or 1)
        self.job_list = list(d.get("jobs") or [])
        self.draft = list(d.get("draft") or [])
        self.check_list = list(d.get("checks") or [])

    def _write(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        body = {"app": "Ford_GTL_Label_Manager", "master": self.master, "links": self.links, "settings": self.settings,
                "next_serial": self.next_serial, "jobs": self.job_list, "draft": self.draft, "checks": self.check_list}
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(body, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise

    def on(self, cb):
        self.listeners.append(cb)

    def emit(self):
        for cb in self.listeners:
            try:
                cb()
            except Exception as e:  # pragma: no cover
                print("listener hatası:", e)

    # ------------------------------------------------------------ anaveri
    def save_master(self, g, data, emit=True):
        self.master[g][data[MASTER[g]["keys"][0]]] = dict(data)
        self._write()
        if emit:
            self.emit()

    def save_master_many(self, items):
        for g, data in items:
            self.master[g][data[MASTER[g]["keys"][0]]] = dict(data)
        self._write()
        self.emit()

    def delete_master(self, g, key, emit=True):
        self.master[g].pop(key, None)
        self._write()
        if emit:
            self.emit()

    def replace_master_group(self, g, items: list[dict]):
        k0 = MASTER[g]["keys"][0]
        gone = set(self.master[g]) - {d[k0] for d in items}
        self.master[g] = {d[k0]: dict(d) for d in items}
        c = LINK_KEYS.index(k0)
        self.links = [x for x in self.links if x[c] not in gone]  # silinen kaydın eşleştirmeleri de kalkar
        self._write()
        self.emit()

    # ------------------------------------------------------------ eşleştirmeler
    @staticmethod
    def _clean_links(items) -> list[tuple]:
        out = {}
        for x in items or []:
            t = tuple(str(v or "").strip().upper() for v in x)
            if len(t) == 3 and all(t):
                out[t] = 1
        return list(out)

    def add_links(self, items) -> int:
        """Yeni (tedarikçi, müşteri, parça) üçlülerini ekler; eklenen sayısını döner."""
        new = self._clean_links(self.links + list(items))
        n = len(new) - len(self.links)
        if n:
            self.links = new
            self._write()
        return n

    def replace_links(self, items):
        self.links = self._clean_links(items)
        self._write()
        self.emit()

    def linked(self, key: str, **sel) -> list[str]:
        """key alanı için, seçili alanlarla (supplier=…, cust_code=…) eşleşen ve anaveride duran kodlar."""
        i = LINK_KEYS.index(key)
        want = [(LINK_KEYS.index(k), v) for k, v in sel.items() if v]
        m = self.master[KEY_GROUP[key]]
        return sorted({x[i] for x in self.links if x[i] in m and all(x[c] == v for c, v in want)})

    # ------------------------------------------------------------ ayarlar & seri no
    def save_settings(self, s):
        self.settings = dict(DEFAULT_SETTINGS, **s)
        self._write()
        self.emit()

    def peek_serial(self) -> int:
        return int(self.next_serial or 1)

    def set_next_serial(self, n: int):
        self.next_serial = int(n)
        self._write()

    def alloc_serials(self, n: int) -> list[str]:
        if not n:
            return []
        digits = int(self.settings.get("serial_digits") or 9)
        base = self.peek_serial()
        self.next_serial = base + n
        self._write()
        return [str(base + i).rjust(digits, "0") for i in range(n)]

    # ------------------------------------------------------------ geçmiş
    def add_job(self, labels: list[dict], fname: str):
        items = [{"s": (n.get("serial_di") or "") + n["serial"], "p": n.get("part"), "q": n.get("quantity"),
                  "t": n.get("label_type"), "h": bool(n.get("half_size"))} for n in labels]
        for i in range(0, len(items), 1200):
            chunk = items[i:i + 1200]
            job = {"at": _now_iso(), "by": "", "file": fname, "count": len(chunk), "labels": chunk, "serials": [x["s"] for x in chunk]}
            self.job_list.insert(0, job)
        self.job_list = self.job_list[:1000]
        self._write()

    def jobs(self) -> list[dict]:
        return list(self.job_list)

    def serial_used(self, serials: list[str]) -> list[str]:
        since = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%S")
        hits = []
        for j in self.job_list:
            if j.get("at", "") >= since:
                for s in serials:
                    if s in j.get("serials", []):
                        hits.append("%s (%s)" % (s, j["at"][:10]))
        return hits

    # ------------------------------------------------------------ denetim özetleri
    def add_check(self, summary: dict):
        self.check_list.insert(0, dict(summary, at=_now_iso()))
        self.check_list = self.check_list[:200]
        self._write()

    def checks(self) -> list[dict]:
        return list(self.check_list)

    # ------------------------------------------------------------ taslak
    def save_draft(self, rows: list[dict]):
        self.draft = [dict(r) for r in rows[:400]]
        self._write()

    def load_draft(self) -> list[dict]:
        return [dict(r) for r in self.draft]

    # ------------------------------------------------------------ yedek
    def backup_data(self) -> dict:
        return {"app": "Ford_GTL_Label_Manager", "version": 1, "at": _now_iso(), "settings": self.settings,
                "next_serial": self.peek_serial(), "master": {g: list(m.values()) for g, m in self.master.items()},
                "links": [list(x) for x in self.links], "jobs": self.jobs()}

    def restore(self, data: dict) -> int:
        n = 0
        for g, lst in (data.get("master") or {}).items():
            if g in MASTER:
                k0 = MASTER[g]["keys"][0]
                for r in lst:
                    if r.get(k0):
                        self.master[g][r[k0]] = dict(r)
                        n += 1
        self.links = self._clean_links(self.links + list(data.get("links") or []))
        if data.get("settings"):
            self.settings = dict(DEFAULT_SETTINGS, **data["settings"])
        if data.get("next_serial") and int(data["next_serial"]) > self.peek_serial():
            self.next_serial = int(data["next_serial"])
        if isinstance(data.get("jobs"), list):
            seen = {j.get("at", "") + j.get("file", "") for j in self.job_list}
            add = [j for j in data["jobs"] if j.get("at", "") + j.get("file", "") not in seen]
            self.job_list = sorted(self.job_list + add, key=lambda j: j.get("at", ""), reverse=True)[:1000]
        self._write()
        self.emit()
        return n
