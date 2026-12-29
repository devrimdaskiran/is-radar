"""Türkçe metin normalleştirme yardımcıları.

Eşleştirme her zaman `fold()` edilmiş metin üzerinde yapılır:
küçük harf (Türkçe kurallarıyla), aksan katlama (ç->c, ş->s ...), tek boşluk.
"""
from __future__ import annotations

import html
import re
import unicodedata

_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})
_FOLD = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"})
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def tr_lower(s: str) -> str:
    return (s or "").translate(_TR_LOWER).lower()


def fold(s: str) -> str:
    s = tr_lower(s).translate(_FOLD)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return _WS.sub(" ", s).strip()


def strip_html(s: str) -> str:
    if not s:
        return ""
    s = re.sub(r"(?i)<\s*(br|/p|/li|/div|/h\d)\s*/?>", "\n", s)
    s = re.sub(r"(?i)<\s*li[^>]*>", "\n• ", s)
    s = _TAG.sub(" ", s)
    s = html.unescape(s)
    lines = [_WS.sub(" ", ln).strip() for ln in s.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def sentences(text: str) -> list[str]:
    """Metni madde/cümle parçalarına böler (kanıt alıntısı için)."""
    parts = re.split(r"(?:\n+|(?<=[.!?])\s+|•|\s-\s|\*)", text or "")
    return [p.strip(" -•*\t") for p in parts if p and len(p.strip()) > 2]


def contains_any(folded_text: str, needles: list[str]) -> str | None:
    """İlk bulunan iğneyi döndürür (iğneler de fold edilir, kelime sınırına dikkat edilir)."""
    for n in needles:
        fn = fold(n)
        if not fn:
            continue
        pat = r"(?<![a-z0-9])" + re.escape(fn.strip()) + (r"(?![a-z0-9])" if not fn.endswith(" ") else "")
        if re.search(pat, folded_text):
            return n
    return None


ROLE_NOUNS = r"(personeli|elemani|teknisyeni|teknikeri|iscisi|operatoru|uzmani|muhendisi|sorumlusu|ustasi|gorevlisi|" \
             r"temsilcisi|sefi|muduru|asistani|sekreteri|teknisyen|tekniker|isci|operator|yardimcisi|kalfasi|" \
             r"elektrikcisi|elektrikci|montajcisi|stajyeri|danismani|koordinatoru|amiri|calisani|egitmeni|egitmen|tasarimci|" \
             r"tasarimcisi|sorumlu|muhasebeci|surucu|sofor|soforu|asci|garson|kasiyer|depocu|tekniker|programci|" \
             r"gelistirici|analisti|uzman|muhendis|yoneticisi|yonetici|mudur|analist|ustasi|usta|elemanlari|personel|" \
             r"teknisyenleri|teknikerleri|operatorleri|stajyer|specialist|engineer|technician)"
COMPANY_HINT = r"(a\.? ?s\.?|ltd|sti|san\.?|tic\.?|sanayi|ticaret|holding|grup|limited|anonim|as)(?![a-z])"

# Kariyer.net liste bağlantısının sonuna eklenen künye: "<il> [+N il daha] İş Yerinde Tam zamanlı [update] 19 gün"
_LISTING_META = re.compile(
    r"\s+(?:İş Yerinde|Uzaktan / Remote|Uzaktan|Hibrit|Remote)\s+(?:[^\n]{0,40}?\s)?"
    r"(?:Tam zamanlı|Yarı zamanlı|Part time|Dönemsel|Proje bazlı|Stajyer|Serbest zamanlı|Geçici)\b.*$",
    re.IGNORECASE)
_MORE_CITIES = re.compile(r"\s+\+\d+\s+il daha\s*$", re.IGNORECASE)
_CITIES = {fold(c) for c in (
    "Adana Adıyaman Afyonkarahisar Ağrı Aksaray Amasya Ankara Antalya Ardahan Artvin Aydın Balıkesir Bartın Batman "
    "Bayburt Bilecik Bingöl Bitlis Bolu Burdur Bursa Çanakkale Çankırı Çorum Denizli Diyarbakır Düzce Edirne Elazığ "
    "Erzincan Erzurum Eskişehir Gaziantep Giresun Gümüşhane Hakkari Hatay Iğdır Isparta İstanbul İzmir Kahramanmaraş "
    "Karabük Karaman Kars Kastamonu Kayseri Kilis Kırıkkale Kırklareli Kırşehir Kocaeli Konya Kütahya Malatya Manisa "
    "Mardin Mersin Muğla Muş Nevşehir Niğde Ordu Osmaniye Rize Sakarya Samsun Şanlıurfa Siirt Sinop Sivas Şırnak "
    "Tekirdağ Tokat Trabzon Tunceli Uşak Van Yalova Yozgat Zonguldak Afyon Maraş Urfa Antep").split()}


def strip_listing_meta(text: str) -> tuple[str, bool]:
    """İlan sitesi liste metnindeki il/çalışma şekli/tarih künyesini atar. (temiz_metin, künye_vardı_mı)"""
    t = (text or "").strip()
    m = _LISTING_META.search(t)
    if not m:
        return t, False
    t = _MORE_CITIES.sub("", t[:m.start()]).rstrip()
    words = t.split()
    if len(words) > 1 and fold(words[-1]) in _CITIES:
        t = " ".join(words[:-1])
    return t.strip(), True


def _is_role_word(w: str) -> bool:
    parts = re.split(r"[/\-]", fold(w).strip(".,;:()-/"))
    return any(p and re.fullmatch(ROLE_NOUNS, p) for p in parts)


def split_title_company(title: str) -> tuple[str, str | None]:
    """'Bakım Onarım Elemanı TANDOĞAN PLASTİK ... LTD ŞTİ' → ('Bakım Onarım Elemanı', 'TANDOĞAN PLASTİK ... LTD ŞTİ').
    Liste künyesi ('Adana İş Yerinde Tam zamanlı 3 gün') varsa önce atılır; künye, arkada bir şirket adı olduğunu
    gösterdiği için şirket eki olmasa da bölünür. Şirket eki ve künye yoksa unvana dokunmaz."""
    title, had_meta = strip_listing_meta(title)
    words = title.split()
    if len(words) < 2 or not (had_meta or re.search(COMPANY_HINT, fold(title))):
        return title, None
    cut = None
    for i, w in enumerate(words[:-1]):
        if _is_role_word(w):
            cut = i + 1
    if cut and cut < len(words):
        comp = " ".join(words[cut:]).lstrip("-–/ ").strip()
        return " ".join(words[:cut]).rstrip("-–/ ").strip(), comp or None
    return title, None
    cut = None
    for i, w in enumerate(words[:-1]):
        if re.fullmatch(ROLE_NOUNS, fold(w).strip(".,;:()")):
            cut = i + 1
    if cut and cut < len(words):
        return " ".join(words[:cut]), " ".join(words[cut:])
    return title, None
