"""Telegram'da en üstte sabit duran kontrol paneli: canlı durum + komut yazmadan kullanılan butonlar.

Panel tek mesajdır; her turda yerinde güncellenir (yeni mesaj atılmaz). Silinirse yenisi gönderilip sabitlenir.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy import func, select

from .db import Job, LlmUsage, Notification, Source
from .formatting import E
from .queries import latest_evals
from .textnorm import fold

ACTIONS_URL = "https://github.com/devrimdaskiran/is-radar/actions/workflows/radar.yml"

# buton verisi "cmd:<ad>" → çalışacak komut. Burada olmayan hiçbir şey butonla çalıştırılamaz.
BUTTON_COMMANDS = {n: "/" + n for n in (
    "jobs", "kamu", "best", "today", "favorites", "applications", "stats", "sources", "elle", "scan", "check",
    "mute", "unmute", "stop", "resume", "settings")}


NAMES = {"site_listeleri": "Kariyer.net + Eleman.net", "kamu_duyurulari": "Kamu ilanları", "jooble": "Jooble"}


def nice(name: str) -> str:
    return NAMES.get(name, name)


def mode(paused: bool, notify: bool) -> str:
    if paused and not notify:
        return "🛑 <b>ACİL DURDURULDU</b> (tarama ve bildirim kapalı)"
    if paused:
        return "⏸ <b>Tarama duraklatıldı</b>"
    if not notify:
        return "🔕 <b>Çalışıyor, bildirimler sessizde</b> (ilanlar birikiyor)"
    return "🟢 <b>Çalışıyor</b>"


def breakdown(s, now: datetime, days: int) -> dict:
    """Son N günde bulunan ilanların sonucu: neden bildirim geldi ya da gelmedi."""
    cut = now - timedelta(days=days)
    out = {"yeni": 0, "uygun": 0, "sart": 0, "ilgisiz": 0, "okunamadi": 0}
    for j, e in latest_evals(s):
        if j.first_seen < cut:
            continue
        out["yeni"] += 1
        if unread(j):
            out["okunamadi"] += 1
        elif not e.explanation.get("on_eleme"):
            out["ilgisiz"] += 1
        elif e.gate == "Başvurulamaz":
            out["sart"] += 1
        else:
            out["uygun"] += 1
    return out


def unread(j: Job) -> bool:
    return j.sector == "kamu" and (j.fields or {}).get("_detay") == "özet"


def unread_jobs(s, now: datetime, days: int = 10) -> list[Job]:
    rows = s.scalars(select(Job).where(Job.sector == "kamu", Job.status == "aktif",
                                       Job.first_seen >= now - timedelta(days=days)).order_by(Job.id.desc())).all()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return [j for j in rows if unread(j) and not (j.deadline and j.deadline < today)]


def last_sent(s) -> datetime | None:
    return s.scalar(select(func.max(Notification.sent_at)).where(Notification.telegram_message_id.is_not(None)))


def _sources(s):
    srcs = s.scalars(select(Source).where(Source.active.is_(True))).all()
    used = [x for x in srcs if x.status != "yapılandırılmadı"]
    return used, [x for x in used if x.status == "hata"]


def panel_text(s, now: datetime, paused: bool, settings: dict) -> str:
    b = settings["bildirim"]
    d = breakdown(s, now, 7)
    used, bad = _sources(s)
    ls = last_sent(s)
    waiting = s.scalar(select(func.count()).select_from(Notification).where(Notification.sent_at.is_(None))) or 0
    src = f"{len(used) - len(bad)}/{len(used)} çalışıyor" + (f" · ⚠️ {E(', '.join(nice(x.name) for x in bad))}" if bad else "")
    lines = [
        "📌 <b>İŞ RADARI | KONTROL PANELİ</b>", "",
        mode(paused, b["aktif"]),
        f"Son tur: <b>{now:%d.%m %H:%M}</b>",
        f"Kaynaklar: {src}",
        f"Son bildirim: {f'{ls:%d.%m %H:%M}' if ls else 'henüz yok'}" + (f" · Bekleyen: {waiting}" if waiting else ""), "",
        f"<b>Son 7 gün: {d['yeni']} yeni ilan</b>",
        f"✅ Sana açık: {d['uygun']} · ⛔ Şartı tutmayan: {d['sart']}",
        f"➖ Alanın dışı: {d['ilgisiz']} · 👀 Şartı okunamayan: {d['okunamadi']}", "",
        "<b>Nasıl çalışıyor?</b>",
        "1. Yarım saatte bir uyanır; özel ilanlara saatte bir, kamuya 2 saatte bir bakar.",
        "2. Eğitim, deneyim, askerlik, ehliyet, KPSS ve yaş şartlarını kontrol eder.",
        f"3. Özelde {b['min_puan']}+, kamuda {b.get('kamu_min_puan', 55)}+ puan alanları sana yollar.",
        f"4. {b['sessiz_baslangic']}–{b['sessiz_bitis']} arası susar, {b['gunluk_ozet_saati']}'da günlük özet gelir.", "",
        "<i>Butona bir kez bas; cevap en geç yarım saat içinde, sıradaki turda gelir. “Son tur” 2 saatten eskiyse "
        "sistem durmuş demektir: 🚨 GitHub'da başlat → Run workflow.</i>",
    ]
    return "\n".join(lines)


def panel_buttons(paused: bool, notify: bool) -> list[list[dict]]:
    def b(text, name):
        return {"text": text, "callback_data": f"cmd:{name}"}
    stopped = paused and not notify
    return [
        [b("💼 Özel ilanlar", "jobs"), b("🏛 Kamu ilanları", "kamu")],
        [b("🏆 En uygunlar", "best"), b("🆕 Bugün gelenler", "today")],
        [b("⭐ Favorilerim", "favorites"), b("📝 Başvurularım", "applications")],
        [b("👀 Elle bakılacaklar", "elle"), b("📊 İstatistik", "stats")],
        [b("🔄 Hemen tara", "scan"), b("🩺 Sistemi kontrol et", "check")],
        [b("🔕 Sessize al", "mute") if notify else b("🔔 Sesi aç", "unmute"), b("⚙️ Ayarlar", "settings")],
        [b("▶️ Devam ettir", "resume") if paused or stopped else b("🛑 ACİL DURDUR", "stop"),
         {"text": "🚨 GitHub'da başlat", "url": ACTIONS_URL}],
    ]


def check_text(s, now: datetime, paused: bool, settings: dict) -> str:
    """🩺 Sistemi kontrol et: parça parça sağlık raporu."""
    used, bad = _sources(s)
    d = breakdown(s, now, 3)
    ai = s.scalars(select(LlmUsage.ok).where(LlmUsage.at >= now - timedelta(days=3))).all()
    ls = last_sent(s)
    out = ["🩺 <b>SİSTEM KONTROLÜ</b>", "", mode(paused, settings["bildirim"]["aktif"]),
           "✅ Telegram bağlantısı (bu mesaj geldiğine göre)", "✅ Kayıtlar açılıyor"]
    for x in used:
        ok = x not in bad
        out.append(f"{'✅' if ok else '🔴'} {E(nice(x.name))}: " + (f"son başarılı {x.last_success:%d.%m %H:%M}" if x.last_success else "henüz çalışmadı"))
        if x.last_error:
            out.append(f"    ⚠️ {E(x.last_error[:160])}")
    out.append(f"{'✅' if ai and sum(ai) >= len(ai) / 2 else '➖'} Yapay zekâ: son 3 günde {len(ai)} analiz, {sum(ai)} başarılı")
    out += ["", f"<b>Son 3 gün:</b> {d['yeni']} yeni ilan → {d['uygun']} sana açık, {d['sart']} şartı tutmuyor, "
            f"{d['ilgisiz']} alanın dışı, {d['okunamadi']} okunamadı.",
            f"Son bildirim: {f'{ls:%d.%m %H:%M}' if ls else 'henüz yok'}"]
    return "\n".join(out)


def unread_text(s, now: datetime) -> str:
    rows = unread_jobs(s, now)
    if not rows:
        return "👀 <b>Elle bakılacaklar</b>\n\nŞu an yok."
    out = ["👀 <b>Elle bakılacak kamu ilanları</b>",
           "<i>Şartları sitede resim olarak durduğu ya da sayfa açılmadığı için okuyamadım. Uygun olup olmadığını bilmiyorum.</i>", ""]
    # kendi alanına ya da bölgesine değinenler üstte; gerisi en yeniden eskiye
    near = r"gaziantep|kilis|sanliurfa|kahramanmaras|adiyaman|osmaniye|adana|hatay|teknisyen|tekniker|elektrik|daimi|surekli|tcdd"
    rows.sort(key=lambda j: not re.search(near, fold(j.title)))
    for j in rows[:25]:
        url = next((l.url for l in j.links if l.url.startswith("http")), "")
        t = f'<a href="{E(url)}">{E(j.title[:110])}</a>' if url else E(j.title[:110])
        out.append(f"• {t}" + (f" (son: {j.deadline:%d.%m})" if j.deadline else ""))
    if len(rows) > 25:
        out.append(f"\n…ve {len(rows) - 25} ilan daha: https://ilan.memurlar.net/")
    return "\n".join(out)
