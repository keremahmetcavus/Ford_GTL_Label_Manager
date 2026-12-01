"""Tembel modül yükleme: ağır kütüphaneler (numpy, Pillow, openpyxl, reportlab) ilk kullanıldıkları anda yüklenir.

Programın açılışını hızlandırır; davranış değişmez (aynı modül, aynı nesneler).
PyInstaller bu modülleri statik olarak göremediği için spec dosyasında hiddenimports'a eklenmiştir.
"""
from __future__ import annotations

import importlib


class LazyModule:
    __slots__ = ("_name", "_mod")

    def __init__(self, name: str):
        self._name = name
        self._mod = None

    def _load(self):
        if self._mod is None:
            self._mod = importlib.import_module(self._name)
        return self._mod

    def __getattr__(self, attr):
        return getattr(self._load(), attr)

    def __repr__(self):
        return "<lazy module %s%s>" % (self._name, "" if self._mod is None else " (loaded)")
