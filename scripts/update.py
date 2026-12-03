#!/usr/bin/env python3
"""Thu tin hàng ngày cho Sổ tay dầu khí Nga.

Chỉ dùng thư viện chuẩn của Python. Nguồn: Google News RSS (tiếng Nga)
theo các truy vấn chủ đề, cộng thêm RSS trực tiếp nếu có. Mỗi tin được
phân loại bằng từ khóa, dịch tiêu đề sang tiếng Việt bằng dịch máy, rồi
ghi vào data/entries.json (không trùng lặp).
"""
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "entries.json")
META = os.path.join(ROOT, "data", "meta.json")
UA = "Mozilla/5.0 (compatible; so-tay-dau-khi-bot/1.0)"
MSK = dt.timezone(dt.timedelta(hours=3))
LOOKBACK_DAYS = int(os.environ.get("LOOKBACK_DAYS", "3"))
KEEP_DAYS = 3 * 365
TRANSLATE = os.environ.get("TRANSLATE", "1") == "1"

# Truy vấn Google News (tiếng Nga). Mỗi truy vấn gắn với một mục gợi ý.
QUERIES = [
    ("ma", "нефть доля сделка"),
    ("ma", "нефтегаз приобрела OR продала OR выкупит долю"),
    ("ma", "Лукойл OR Роснефть OR Новатэк OR \"Газпром нефть\" OR Татнефть сделка"),
    ("discovery", "открыто месторождение нефти"),
    ("discovery", "открыли месторождение газа"),
    ("discovery", "госбаланс месторождение"),
    ("project", "запуск месторождения нефть"),
    ("project", "Зарубежнефть OR Русвьетпетро"),
    ("policy", "НДПИ OR демпфер нефть"),
    ("market", "добыча нефти в России"),
    ("sanctions", "санкции российская нефть"),
    ("auction_notice", "Роснедра аукцион"),
    ("auction_notice", "аукцион участок недр нефть"),
    ("auction_result", "итоги аукциона недр"),
    ("auction_result", "выиграл аукцион участок"),
    ("license", "лицензия участок недр"),
    ("revoke", "прекращение лицензии недр"),
    ("revoke", "лишили лицензии OR отозвали лицензию месторождение"),
    ("law", "закон о недрах"),
]

# Bộ lọc liên quan: phải có ít nhất một từ dầu khí.
RELEVANT = re.compile(r"нефт|газ|конденсат|месторожд|недр(?!уж)|СПГ|НПЗ|Роснедр|углеводород|скважин|танкер|бензин|топлив|Urals|ОПЕК", re.I)
RUSSIA = re.compile(r"Росси|РФ\\b|российск|Роснедр|Минприрод|Минэнерго|Минфин|Новак|Госдум|Кремл|Путин|Urals|Арктик|Ямал|Югр|ХМАО|Сибир|Сахалин|Татарстан|Башкир|Оренбург|Самар|Коми|Ненецк|Таймыр|Якут|Иркутск|Томск|Каспи|Черного моря|Русвьетпетро|Зарубежнефт|Вьетнам", re.I)
FOREIGN = re.compile(r"Казахстан|КМГ|Турци|Кени|Намиби|Венесуэл|Гайан|Норвеги|Ангол|Индонези|Иран|Ирак|Саудов|США(?!.*санкц)|Китай(?!.*Росси)|Узбекистан|Азербайджан|Туркмен|Ливи|Нигери|Бразили|уран", re.I)
EXCLUDE = re.compile(r"золот|угол|угля|угольн|алмаз|медн|рудн|подземных вод|Казахстан.*аукцион|Узбекистан|Азербайджан(?!.*Лукойл)|Туркмен", re.I)

# Phân loại bằng từ khóa (thứ tự ưu tiên).
RULES = [
    ("revoke", r"прекращ\w* (прав|лиценз)|отозва\w* лиценз|лиши\w* лиценз|аннулир|приостанов\w* лиценз|изъят"),
    ("auction_result", r"итог\w* аукцион|выиграл\w* аукцион|победител|аукцион .*(достал|ушел|выигра)|приобрел\w* .*на аукцион"),
    ("auction_notice", r"объяв\w* аукцион|проведет аукцион|выстав\w* на аукцион|прием заявок|аукцион\w* по участк|аукцион на право"),
    ("license", r"лиценз|переоформ"),
    ("law", r"закон|приказ Минприроды|постановлени|Госдум\w* .*недр|поправк\w* .*недр"),
    ("discovery", r"открыт\w* .*месторожд|открыл\w* .*месторожд|новое месторожд|госбаланс|прирост запас|запас\w* .*увелич"),
    ("ma", r"сделк|доля|долю|долей|акци\w* .*(купи|прода|выкуп)|приобрет|покупк|продаж\w* актив|слиян|поглощ|выкуп"),
    ("sanctions", r"санкци|OFAC|SDN|теневой флот|потолок цен"),
    ("policy", r"НДПИ|демпфер|пошлин|налог|Минфин|Минэнерго|правительств|Новак"),
    ("market", r"цен\w* на нефть|Urals|Brent|экспорт|добыч\w* нефти|бензин|биржев|ОПЕК"),
    ("project", r"запуск|ввод|месторожд|скважин|бурени|СПГ|НПЗ|проект"),
]
RULES = [(c, re.compile(p, re.I)) for c, p in RULES]

COMPANIES = {
    "Rosneft": r"Роснефт", "Gazprom Neft": r"Газпром нефт", "Gazprom": r"Газпром(?! нефт)",
    "Lukoil": r"Лукойл|ЛУКОЙЛ", "Novatek": r"Новатэк|НОВАТЭК", "Surgutneftegas": r"Сургутнефтегаз",
    "Tatneft": r"Татнефт", "Bashneft": r"Башнефт", "Zarubezhneft": r"Зарубежнефт", "Rusvietpetro": r"Русвьетпетро",
    "Petrovietnam": r"Петровьетнам|Petrovietnam|PetroVietnam", "RussNeft": r"РуссНефт|Русснефт", "Slavneft": r"Славнефт",
    "Neftisa": r"Нефтиса", "Transneft": r"Транснефт", "Rosnedra": r"Роснедр", "Minprirody": r"Минприрод",
    "Minenergo": r"Минэнерго", "Independent Oil & Gas (NNK)": r"ННК|Независимая нефтегазовая", "RITEK": r"РИТЭК",
    "Arctic LNG 2": r"Арктик СПГ", "Sakhalin": r"Сахалин-[12]", "KTK (CPC)": r"КТК|Каспийский трубопроводный",
}
COMPANIES = {k: re.compile(v) for k, v in COMPANIES.items()}
REGIONS = {
    "KhMAO": r"ХМАО|Югр|Ханты", "YaNAO": r"ЯНАО|Ямал", "NAO": r"НАО|Ненецк", "Komi": r"Коми",
    "Tatarstan": r"Татарстан", "Bashkortostan": r"Башкир", "Samara": r"Самар", "Orenburg": r"Оренбург",
    "Tomsk": r"Томск", "Irkutsk": r"Иркутск", "Krasnoyarsk": r"Красноярск|Таймыр", "Yakutia": r"Якут|Саха",
    "Sakhalin": r"Сахалин", "Volgograd": r"Волгоград", "Astrakhan": r"Астрахан", "Perm": r"Пермск|Прикамь",
    "Udmurtia": r"Удмурт", "Arctic shelf": r"шельф|Карском|Печорском|Баренцев", "Black Sea": r"Черного моря|Черном море",
    "Caspian": r"Каспи", "Orenburg": r"Оренбург", "Tyumen": r"Тюмен",
}
REGIONS = {k: re.compile(v) for k, v in REGIONS.items()}
MONTHS = {"января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6, "июля": 7,
          "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12}


def is_relevant(title, text):
    if not RELEVANT.search(title) or EXCLUDE.search(text):
        return False
    rus_co = any(rx.search(title) for rx in COMPANIES.values())
    if not (rus_co or RUSSIA.search(title)):
        return False
    if FOREIGN.search(title) and not rus_co:
        return False
    return True


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ru,en"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def gnews_url(q, days):
    q = f"{q} when:{days}d"
    return "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": q, "hl": "ru", "gl": "RU", "ceid": "RU:ru"})


def parse_rss(raw):
    root = ET.fromstring(raw)
    for it in root.iter("item"):
        title = html.unescape((it.findtext("title") or "").strip())
        link = (it.findtext("link") or "").strip()
        pub = it.findtext("pubDate") or ""
        src_el = it.find("source")
        src = (src_el.text or "").strip() if src_el is not None else ""
        desc = re.sub(r"<[^>]+>", " ", html.unescape(it.findtext("description") or ""))
        desc = re.sub(r"\s+", " ", desc).strip()
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3].strip()
        try:
            when = email.utils.parsedate_to_datetime(pub).astimezone(MSK)
        except Exception:
            when = dt.datetime.now(MSK)
        yield {"title": title, "link": link, "when": when, "src": src, "desc": desc}


def toks(s):
    return {w[:6] for w in norm(s).split() if len(w) > 3}


def similar(a, b):
    return bool(a and b) and len(a & b) / len(a | b) >= 0.5


def norm(s):
    return re.sub(r"[^0-9a-zа-яё]+", " ", s.lower()).strip()


NGANH = {"market", "policy", "sanctions", "project", "ma", "discovery"}


def classify(text, hint):
    """Từ khóa trong tiêu đề quyết định. Không khớp gì: dùng gợi ý nếu là mục tin ngành, còn lại xếp 'market'."""
    for cat, rx in RULES:
        if rx.search(text):
            if cat == "project" and hint in NGANH:
                return hint if hint != "discovery" else "project"
            return cat
    return hint if hint in NGANH - {"discovery", "ma"} else "market"


def find_event_date(text, year):
    m = re.search(r"(\d{1,2})\s+(" + "|".join(MONTHS) + r")(?:\s+(\d{4}))?", text, re.I)
    if not m:
        m2 = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", text)
        if not m2:
            return ""
        return f"{m2.group(3)}-{m2.group(2)}-{m2.group(1)}"
    d, mon, y = int(m.group(1)), MONTHS[m.group(2).lower()], int(m.group(3) or year)
    try:
        return dt.date(y, mon, d).isoformat()
    except ValueError:
        return ""


_blocked = False


def _gtx(text):
    url = "https://translate.googleapis.com/translate_a/single?" + urllib.parse.urlencode(
        {"client": "gtx", "sl": "ru", "tl": "vi", "dt": "t", "q": text})
    data = json.loads(fetch(url, timeout=20))
    return "".join(seg[0] for seg in data[0] if seg and seg[0])


def _mymemory(text):
    url = "https://api.mymemory.translated.net/get?" + urllib.parse.urlencode({"q": text[:480], "langpair": "ru|vi"})
    data = json.loads(fetch(url, timeout=20))
    if data.get("responseStatus") not in (200, "200"):
        raise RuntimeError(str(data.get("responseDetails"))[:120])
    return html.unescape(data["responseData"]["translatedText"])


def translate_fallback(texts, out, limit=60):
    """Dịch dự phòng qua MyMemory (miễn phí, giới hạn ký tự/ngày) cho các tiêu đề còn trống."""
    n = 0
    for k, t in enumerate(texts):
        if out[k] or n >= limit:
            continue
        try:
            out[k] = _mymemory(t).strip()
            n += 1
            time.sleep(1)
        except Exception as e:
            print("  dịch dự phòng lỗi:", e, flush=True)
            break
    print(f"  dịch dự phòng: {n} tiêu đề", flush=True)


def translate_many(texts):
    """Dịch gộp nhiều tiêu đề mỗi lần gọi (ngăn bởi dòng mới). Bị chặn thì dừng, để lần sau dịch tiếp."""
    global _blocked
    out = [""] * len(texts)
    if not TRANSLATE:
        return out
    i = 0
    while i < len(texts) and not _blocked:
        chunk, size = [], 0
        while i + len(chunk) < len(texts) and len(chunk) < 25 and size + len(texts[i + len(chunk)]) < 1800:
            size += len(texts[i + len(chunk)]) + 1
            chunk.append(texts[i + len(chunk)])
        if not chunk:
            chunk = [texts[i][:1800]]
        for attempt in range(2):
            try:
                res = _gtx("\n".join(chunk)).split("\n")
                if len(res) == len(chunk):
                    out[i:i + len(chunk)] = [r.strip() for r in res]
                else:  # tách dòng không khớp: dịch riêng từng tiêu đề trong nhóm này
                    for k, t in enumerate(chunk):
                        out[i + k] = _gtx(t).strip()
                        time.sleep(1)
                break
            except Exception as e:
                print("  dịch lỗi:", e, flush=True)
                if "429" in str(e) and attempt == 1:
                    _blocked = True
                time.sleep(10)
        i += len(chunk)
        time.sleep(1.5)
    if TRANSLATE and not all(out):
        translate_fallback(texts, out)
    return out


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def main():
    entries = load(DATA, [])
    seen = {norm(e.get("ru") or e.get("t", ""))[:90] for e in entries}
    seen_urls = {e.get("url") for e in entries}
    now = dt.datetime.now(MSK)
    added, errors = [], 0
    since = (now - dt.timedelta(days=LOOKBACK_DAYS + 3)).date().isoformat()
    recent_toks = [toks(e.get("ru") or e.get("t", "")) for e in entries if e.get("d", "") >= since]
    for hint, q in QUERIES:
        url = gnews_url(q, LOOKBACK_DAYS)
        try:
            try:
                raw = fetch(url)
            except Exception:
                time.sleep(15)
                raw = fetch(url)
            items = list(parse_rss(raw))[:40]
        except Exception as e:
            errors += 1
            print(f"Lỗi nguồn [{q}]: {e}", file=sys.stderr)
            continue
        time.sleep(3)
        print(f"{len(items):3d} tin  <- {q}", flush=True)
        for it in items:
            title = it["title"]
            text = f"{title} {it['desc']}"
            if not is_relevant(title, text):
                continue
            if (now - it["when"]).days > LOOKBACK_DAYS + 1:
                continue
            key = norm(title)[:90]
            if not key or key in seen or it["link"] in seen_urls:
                continue
            tk = toks(title)
            if any(similar(tk, t) for t in recent_toks):
                continue
            recent_toks.append(tk)
            seen.add(key)
            seen_urls.add(it["link"])
            cat = classify(title, hint)
            ev = find_event_date(text, now.year) if cat == "auction_notice" else ""
            if ev and ev < now.date().isoformat():
                ev = ""
            e = {
                "id": it["when"].strftime("%Y-%m-%d") + "-" + hashlib.md5(key.encode()).hexdigest()[:8],
                "d": it["when"].strftime("%Y-%m-%d"),
                "cat": cat,
                "t": "",
                "s": "",
                "ru": title,
                "co": [k for k, rx in COMPANIES.items() if rx.search(text)],
                "reg": ", ".join(k for k, rx in REGIONS.items() if rx.search(text)),
                "src": it["src"] or "Google News",
                "url": it["link"] if it["link"].startswith("https://") else "",
                "auto": True,
                "added": now.isoformat(timespec="seconds"),
            }
            if ev:
                e["ev"] = ev
            added.append(e)
    # Dịch tiêu đề mới, kèm các tiêu đề cũ chưa dịch được ở lần trước.
    todo = added + [e for e in entries if e.get("auto") and not e.get("tv")][:150]
    vi = translate_many([e["ru"] for e in todo])
    for e, v in zip(todo, vi):
        e["t"] = v or e.get("t") or e["ru"]
        if v:
            e["tv"] = True
    cutoff = (now - dt.timedelta(days=KEEP_DAYS)).date().isoformat()
    entries = [e for e in entries + added if e.get("d", "") >= cutoff]
    entries.sort(key=lambda e: (e.get("d", ""), e.get("added", "")), reverse=True)
    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=0)
    meta = {"last": now.isoformat(timespec="seconds"), "added": len(added), "total": len(entries),
            "source_errors": errors}
    with open(META, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print(f"Thêm {len(added)} tin mới, tổng {len(entries)}; nguồn lỗi: {errors}/{len(QUERIES)}")
    if errors == len(QUERIES):
        sys.exit("Không nguồn nào truy cập được.")


if __name__ == "__main__":
    main()
