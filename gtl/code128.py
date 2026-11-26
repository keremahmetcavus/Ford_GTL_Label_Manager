"""Code 128 kodlayıcı – modül dizisi ("1" = siyah çubuk, "0" = boşluk) üretir.

Kod seti B (ASCII 32-126) ve C (rakam çiftleri) kullanılır; uzun rakam dizileri
için C'ye geçilir (JsBarcode CODE128 otomatik moduna eşdeğer çıktı uzunluğu).
"""

PATTERNS = [
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213",
    "221312", "231212", "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132",
    "221231", "213212", "223112", "312131", "311222", "321122", "321221", "312212", "322112", "322211",
    "212123", "212321", "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121", "313121", "211331",
    "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
    "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214",
    "112412", "122114", "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112", "421211", "212141",
    "214121", "412121", "111143", "111341", "131141", "114113", "114311", "411113", "411311", "113141",
    "114131", "311141", "411131", "211412", "211214", "211232", "2331112",
]
START_B, START_C, CODE_B, CODE_C, STOP = 104, 105, 100, 99, 106


def _digits_at(s, i):
    n = 0
    while i + n < len(s) and s[i + n].isdigit():
        n += 1
    return n


def encode_values(data: str):
    """Code 128 sembol değerleri (start, veri, checksum, stop)."""
    if not data:
        raise ValueError("Boş veri")
    for ch in data:
        if not (32 <= ord(ch) <= 126):
            raise ValueError("Code 128 B/C dışı karakter: %r" % ch)
    vals = []
    i, n = 0, len(data)
    lead = _digits_at(data, 0)
    cur = "C" if (lead >= 4 and lead % 2 == 0) or (lead == n and n >= 2 and n % 2 == 0) or lead >= 5 else "B"
    vals.append(START_C if cur == "C" else START_B)
    while i < n:
        d = _digits_at(data, i)
        if cur == "C":
            if d >= 2:
                vals.append(int(data[i:i + 2]))
                i += 2
                continue
            vals.append(CODE_B)
            cur = "B"
            continue
        # set B
        if d >= 4 and (i + d == n or d >= 6):
            if d % 2 == 1:  # tek rakamı B'de bas, kalan çiftleri C'de
                vals.append(ord(data[i]) - 32)
                i += 1
            vals.append(CODE_C)
            cur = "C"
            continue
        vals.append(ord(data[i]) - 32)
        i += 1
    chk = vals[0] + sum(v * k for k, v in enumerate(vals[1:], start=1))
    vals.append(chk % 103)
    vals.append(STOP)
    return vals


def encode_bits(data: str) -> str:
    out = []
    for v in encode_values(data):
        black = True
        for w in PATTERNS[v]:
            out.append(("1" if black else "0") * int(w))
            black = not black
    return "".join(out)
