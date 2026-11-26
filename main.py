"""Ford GTL Label Manager – Python masaüstü sürümü.

Çalıştırma:  python main.py   (veya Ford_GTL_Label_Manager.bat / dist\\Ford_GTL_Label_Manager.exe)
Kendi kendini test:  Ford_GTL_Label_Manager.exe --selftest   (sonuç: selftest.txt)
"""
import os
import sys


def selftest():
    """Etiket üretir, PDF'e yazar ve denetleyiciyle geri okur (exe paketinin bütünlük testi)."""
    import tempfile
    import traceback
    base = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    out = os.path.join(base, "selftest.txt")
    try:
        from gtl import checker
        from gtl.core import label_pdf, qr_payload, validate_row
        from gtl.store import DEFAULT_SETTINGS
        raw = dict(supplier="AB12C", supplier_name="TEST", cust_code="XY99Z", customer="FORD TEST", part="AB12-34567-CD",
                   description="TEST", quantity="10", container="C1", gross_weight="5", delivery_doc="ASN1", label_type="MASTER")
        n, err, _ = validate_row(raw, "EU")
        n["serial"] = "000000001"
        n["_payload"] = qr_payload(n)
        p = os.path.join(tempfile.gettempdir(), "AB12C_Master.pdf")
        with open(p, "wb") as fh:
            fh.write(label_pdf(n, DEFAULT_SETTINGS))
        res = checker.run_check([p], {"std": "auto", "region": "EU", "dpi": 300, "imageDpi": 0})
        checker.build_report(res, {"std": "auto", "region": "EU"}, [p])
        r = res[0]
        msg = "OK" if (not err and r["ok"] and r["fields"].get("serial") == "M000000001") else "FAIL"
        msg += " err=%s nErr=%s nWarn=%s serial=%s" % (err, r["nErr"], r["nWarn"], r["fields"].get("serial"))
    except Exception:
        msg = "FAIL\n" + traceback.format_exc()
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(msg)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        from gtl.app import main
        main()
