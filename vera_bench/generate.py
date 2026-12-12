"""Generate the benchmark cases with their correct answers.

Every case is built from parameters first (date, addresses, reference ...),
then written out through a message template. The correct answer comes from
the same parameters, so it is right by construction: a field is filled in the
answer exactly when its placeholder is in the template.

    python -m vera_bench.generate --out cases/cases.jsonl

The output is deterministic for a given --seed.
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

from .schema import FIELDS, INTENTS

# --- vocabulary -----------------------------------------------------------

FI_MONTHS_GEN = [
    "tammikuuta", "helmikuuta", "maaliskuuta", "huhtikuuta", "toukokuuta", "kesäkuuta",
    "heinäkuuta", "elokuuta", "syyskuuta", "lokakuuta", "marraskuuta", "joulukuuta",
]
SV_MONTHS = [
    "januari", "februari", "mars", "april", "maj", "juni",
    "juli", "augusti", "september", "oktober", "november", "december",
]
EN_MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
FI_WD_ESSIVE = ["maanantaina", "tiistaina", "keskiviikkona", "torstaina", "perjantaina", "lauantaina", "sunnuntaina"]
SV_WD = ["måndag", "tisdag", "onsdag", "torsdag", "fredag", "lördag", "söndag"]
EN_WD = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

FI_FIRST = ["Matti", "Liisa", "Juha", "Anna", "Mikko", "Sanna", "Pekka", "Elina", "Timo", "Kaisa", "Laura", "Ville", "Heidi", "Antti", "Minna", "Tuomas"]
FI_LAST = ["Virtanen", "Korhonen", "Nieminen", "Mäkinen", "Hämäläinen", "Laine", "Heikkinen", "Koskinen", "Järvinen", "Lehtonen", "Saarinen", "Salminen", "Turunen", "Kinnunen"]
SV_FIRST = ["Erik", "Anna", "Johan", "Maria", "Karin", "Peter", "Sofia", "Henrik", "Linnea", "Mats"]
SV_LAST = ["Lindqvist", "Sjöberg", "Holm", "Ekström", "Nyberg", "Lindroos", "Westerlund", "Granholm", "Björklund", "Forsman"]
EN_FIRST = ["Daniel", "Priya", "Tom", "Sarah", "Lucas", "Emily", "Omar", "Julia"]
EN_LAST = ["Fischer", "Nair", "Walsh", "Novak", "Moreau", "Brennan", "Haddad", "Kowalski"]

FI_STREETS = ["Kauppakatu", "Koskikatu", "Rantatie", "Mäntytie", "Koivukuja", "Asemakatu", "Torikatu", "Satamakatu", "Puistokatu", "Kirkkokatu", "Vuoksenniskantie", "Tainionkoskentie", "Linnankatu", "Pihlajatie"]
FI_CITIES = [("Imatra", "55100"), ("Lappeenranta", "53100"), ("Helsinki", "00100"), ("Espoo", "02100"), ("Tampere", "33100"), ("Turku", "20100"), ("Joensuu", "80100"), ("Kouvola", "45100"), ("Mikkeli", "50100"), ("Savonlinna", "57100")]
SV_STREETS = ["Kyrkogatan", "Handelsesplanaden", "Storgatan", "Strandgatan", "Skolhusgatan", "Sjögatan", "Rådhusgatan", "Hamngatan"]
SV_CITIES = [("Vasa", "65100"), ("Jakobstad", "68600"), ("Ekenäs", "10600"), ("Borgå", "06100"), ("Karleby", "67100")]

WINDOWS = [(8, 12), (9, 13), (12, 16), (13, 17), (8, 10), (14, 18), (7, 11), (10, 14)]
STARTS = [8, 9, 10, 13]
DELAYS = [15, 20, 25, 30, 40, 45, 50, 60, 75, 90, 100, 120, 150, 180]

NOISE = {
    "fi": ["Kiitos jo etukäteen!", "Mukavaa viikkoa!", "Kiitos nopeasta palvelusta viimeksi."],
    "sv": ["Tack på förhand!", "Ha en bra dag!", "Tack för snabb service sist."],
    "en": ["Thanks in advance!", "Have a nice day.", "Thanks for the quick service last time."],
}

# --- templates ------------------------------------------------------------
# Placeholders: {ref} {name} {first} {date} {date_bare} {old_date} {time}
# {from} {to} {volume} {delay} {phone}. "kinds" limits the date expressions a
# template can take ("abs" = a written date, "tomorrow", "weekday" = a
# weekday name alone, meaning the first such day after the received date).

ALL_KINDS = ("abs", "tomorrow", "weekday")
ABS = ("abs",)


def T(intent, lang, channel, text, kinds=ALL_KINDS, callback=False, avoid_delay=()):
    return {"intent": intent, "lang": lang, "channel": channel, "text": text, "kinds": kinds, "callback": callback, "avoid_delay": avoid_delay}


TEMPLATES = [
    # new booking
    T("new_booking", "fi", "email", "Hei,\n\nHaluaisin varata muuton {date} {time}. Muutamme osoitteesta {from} osoitteeseen {to}. Tavaraa on noin {volume}.\n\nTerveisin\n{name}\n{phone}"),
    T("new_booking", "fi", "call_note", "Soitto: {name}, puh. {phone}. Muutto {date}, {from} -> {to}. Arvio {volume}. Toivoo aikaa {time}."),
    T("new_booking", "fi", "sms", "Moi! Tarvittais muuttoapua {date}. Lähtö {from}, kohde {to}. {first}"),
    T("new_booking", "en", "email", "Hello,\n\nI would like to book a move {date}, {time}. We are moving from {from} to {to}, roughly {volume} of furniture and boxes.\n\nBest regards,\n{name}\n{phone}"),
    T("new_booking", "en", "call_note", "Call from {name} ({phone}). Wants a move {date} from {from} to {to}. Est. {volume}."),
    T("new_booking", "en", "sms", "hi, need help moving {date}. from {from} to {to}. thanks, {first}"),
    T("new_booking", "sv", "email", "Hej,\n\nJag vill boka en flytt {date} {time}. Vi flyttar från {from} till {to}, ungefär {volume}.\n\nMed vänliga hälsningar\n{name}\n{phone}"),
    T("new_booking", "sv", "call_note", "Samtal från {name}, tel. {phone}. Flytt {date} från {from} till {to}. Uppskattat {volume}."),
    T("new_booking", "sv", "sms", "Hej! Behöver flytthjälp {date}, från {from} till {to}. Mvh {first}"),
    # reschedule
    T("reschedule", "fi", "email", "Hei,\n\nVoisimmeko siirtää muuton {ref} päivältä {old_date} päivälle {date_bare}? Aika {time} sopisi parhaiten.\n\nYstävällisin terveisin\n{name}", kinds=ABS),
    T("reschedule", "fi", "sms", "Hei, joudutaan siirtämään muuttoa ({ref}). Kävisikö {date}? t. {first}"),
    T("reschedule", "fi", "call_note", "Asiakas {name} soitti: varaus {ref} siirretään, uusi päivä {date_bare}, {time}.", kinds=ABS),
    T("reschedule", "en", "email", "Hi,\n\nCould we move booking {ref} from {old_date} to {date_bare}, {time}?\n\nThanks,\n{name}", kinds=ABS),
    T("reschedule", "en", "sms", "need to reschedule {ref}. can you do {date} instead? {first}", kinds=("tomorrow", "weekday")),
    T("reschedule", "en", "call_note", "{name} called about {ref}: new date {date_bare}, {time}.", kinds=ABS),
    T("reschedule", "sv", "email", "Hej,\n\nKan vi flytta bokning {ref} från {old_date} till {date_bare}? Tiden {time} passar bäst.\n\nHälsningar\n{name}", kinds=ABS),
    T("reschedule", "sv", "sms", "Hej, vi måste flytta {ref}. Går det {date}? /{first}"),
    # cancellation
    T("cancellation", "fi", "email", "Hei,\n\nPerumme muuton {ref}. Asunto ei sittenkään vapautunut.\n\nTerveisin\n{name}"),
    T("cancellation", "fi", "sms", "moi, peruttais tää {ref} keikka, sori. {first}"),
    T("cancellation", "fi", "call_note", "{name} soitti ja perui varauksen {ref}."),
    T("cancellation", "en", "email", "Hello,\n\nPlease cancel booking {ref}. Our plans have changed.\n\nKind regards,\n{name}\n{phone}"),
    T("cancellation", "en", "sms", "pls cancel {ref}, sorry! {first}"),
    T("cancellation", "sv", "email", "Hej,\n\nVi vill avboka flytten {ref}.\n\nMvh\n{name}"),
    T("cancellation", "sv", "call_note", "{name} ringde och avbokade {ref}."),
    # delay (from drivers and dispatch)
    T("delay", "fi", "driver_message", "Keikka {ref}: olen noin {delay} myöhässä, ruuhkaa kehätiellä."),
    T("delay", "fi", "driver_message", "{ref} myöhästyy {delay}, auton kanssa ongelmia."),
    T("delay", "en", "driver_message", "Job {ref}: running about {delay} late, traffic on the ring road."),
    T("delay", "en", "dispatch_note", "Heads up: the crew for {ref} will be {delay} late."),
    T("delay", "en", "driver_message", "Job {ref}: about 20 min late. Update: make that {delay}.", avoid_delay=(20,)),
    T("delay", "sv", "driver_message", "Uppdrag {ref}: vi är ca {delay} sena, kö på vägen."),
    # address change
    T("address_change", "fi", "email", "Hei,\n\nMuutos varaukseen {ref}: uusi kohdeosoite on {to}.\n\nT. {name}"),
    T("address_change", "fi", "sms", "Hei! {ref}: tavarat haetaankin osoitteesta {from}. {first}"),
    T("address_change", "en", "email", "Hi,\n\nFor booking {ref}, please note the delivery address has changed to {to}.\n\nThanks,\n{name}"),
    T("address_change", "en", "sms", "{ref} - pickup is now at {from}, not the old address. {first}"),
    T("address_change", "sv", "email", "Hej,\n\nFör bokning {ref} är den nya leveransadressen {to}.\n\nHälsningar\n{name}"),
    T("address_change", "sv", "sms", "{ref}: hämtningen sker nu från {from}. /{first}"),
    # quote request
    T("quote_request", "fi", "email", "Hei,\n\nPaljonko maksaisi muutto osoitteesta {from} osoitteeseen {to}? Tavaraa on noin {volume}. Muutto olisi {date}.\n\nTerveisin\n{name}\n{phone}"),
    T("quote_request", "fi", "sms", "Moi, hintaa muutolle {from} -> {to}? Kaksio, ei hissiä. {first}"),
    T("quote_request", "en", "email", "Hello,\n\nCould you give me a price for a move from {from} to {to}? About {volume}. Preferred date {date_bare}.\n\nThanks,\n{name}\n{phone}", kinds=ABS),
    T("quote_request", "en", "web_form", "Quote request\nName: {name}\nPhone: {phone}\nFrom: {from}\nTo: {to}\nVolume: {volume}\nDate: {date_bare}", kinds=ABS),
    T("quote_request", "sv", "email", "Hej,\n\nVad kostar en flytt från {from} till {to}? Ungefär {volume}. Önskat datum {date_bare}.\n\nMvh\n{name}\n{phone}", kinds=ABS),
    # complaint
    T("complaint", "fi", "email", "Hei,\n\nMuutossa {ref} rikkoutui lasivitriini ja seinään tuli naarmu. Haluan tietää, miten asia korvataan.\n\n{name}\n{phone}"),
    T("complaint", "fi", "sms", "Kuljettajat eivät tulleet sovittuna päivänä ({ref}). Todella huonoa palvelua. {first}"),
    T("complaint", "en", "email", "Hello,\n\nDuring move {ref} your crew damaged our dining table. I expect compensation.\n\nRegards,\n{name}"),
    T("complaint", "en", "sms", "very unhappy with {ref}, the crew left a mess and broke a lamp. {first}"),
    T("complaint", "sv", "email", "Hej,\n\nVid flytten {ref} skadades vår soffa. Hur ersätter ni detta?\n\n{name}"),
    # status question
    T("status_question", "fi", "sms", "Moi, onko {ref} vielä aikataulussa? {first}"),
    T("status_question", "fi", "email", "Hei,\n\nMihin aikaan muuttomiehet tulevat? Varaus {ref}. Soittakaa minulle, kiitos: {phone}\n\n{name}", callback=True),
    T("status_question", "en", "sms", "Hi, is {ref} still on schedule? {first}"),
    T("status_question", "en", "email", "Hello, what time will the crew arrive for {ref}? Please call me back on {phone}. {name}", callback=True),
    T("status_question", "sv", "sms", "Hej! Är {ref} fortfarande enligt plan? /{first}"),
    T("status_question", "sv", "email", "Hej, när kommer flyttgubbarna för {ref}? Ring mig gärna på {phone}. {name}", callback=True),
]

LANG_WEIGHTS = {"fi": 0.5, "en": 0.3, "sv": 0.2}

# --- renderers --------------------------------------------------------------


def _pick_date(rng: random.Random, received: date, kinds) -> tuple[str, date, int | None]:
    kind = rng.choice(kinds)
    if kind == "tomorrow":
        return kind, received + timedelta(days=1), None
    if kind == "weekday":
        delta = rng.randint(2, 6)
        d = received + timedelta(days=delta)
        return kind, d, d.weekday()
    return kind, received + timedelta(days=rng.randint(2, 45)), None


def _abs_forms(rng: random.Random, lang: str, d: date) -> tuple[str, str]:
    """(phrase, bare) for a written date."""
    m = d.month - 1
    if lang == "fi":
        bare = rng.choice([f"{d.day}.{d.month}.{d.year}", f"{d.day}.{d.month}.", f"{d.day}. {FI_MONTHS_GEN[m]}"])
        return bare, bare
    if lang == "sv":
        bare = rng.choice([f"{d.day} {SV_MONTHS[m]}", f"{d.day}/{d.month}"])
        return f"den {bare}", bare
    bare = rng.choice([f"{d.day} {EN_MONTHS[m]}", f"{EN_MONTHS[m]} {d.day}", f"{d.day} {EN_MONTHS[m][:3]}"])
    return f"on {bare}", bare


def _date_forms(rng, lang, kind, d, wd) -> tuple[str, str | None]:
    if kind == "tomorrow":
        return {"fi": "huomenna", "sv": "i morgon", "en": "tomorrow"}[lang], None
    if kind == "weekday":
        return {"fi": FI_WD_ESSIVE[wd], "sv": f"på {SV_WD[wd]}", "en": f"this {EN_WD[wd]}"}[lang], None
    return _abs_forms(rng, lang, d)


def _h12(h: int) -> str:
    if h == 12:
        return "12 pm"
    return f"{h} am" if h < 12 else f"{h - 12} pm"


def _time(rng: random.Random, lang: str) -> tuple[str, dict]:
    if rng.random() < 0.8:
        s, e = rng.choice(WINDOWS)
        gold = {"start": f"{s:02d}:00", "end": f"{e:02d}:00"}
        if lang == "fi":
            txt = rng.choice([f"klo {s}–{e}", f"kello {s} ja {e} välillä", f"klo {s}-{e}"])
        elif lang == "sv":
            txt = rng.choice([f"kl. {s}–{e}", f"mellan kl. {s} och {e}"])
        else:
            opts = [f"{s:02d}:00–{e:02d}:00", f"{_h12(s)} to {_h12(e)}"]
            if e <= 12:
                opts.append(f"between {s} and {e}")
            txt = rng.choice(opts)
        return txt, gold
    s = rng.choice(STARTS)
    gold = {"start": f"{s:02d}:00", "end": None}
    txt = {"fi": f"klo {s} alkaen", "sv": f"från kl. {s}", "en": f"from {_h12(s)}"}[lang]
    return txt, gold


def _volume(rng: random.Random, lang: str) -> tuple[str, float]:
    v: float = rng.randint(6, 60)
    if rng.random() < 0.2:
        v += 0.5
    num = (f"{v:g}" if lang == "en" else f"{v:g}".replace(".", ","))
    unit = rng.choice({"fi": ["m³", "m3", "kuutiota"], "sv": ["m³", "kubik", "kubikmeter"], "en": ["m³", "m3", "cubic metres"]}[lang])
    return f"{num} {unit}", v


def _delay(rng: random.Random, lang: str, avoid) -> tuple[str, int]:
    m = rng.choice([x for x in DELAYS if x not in avoid])
    words = {
        "fi": {30: "puoli tuntia", 60: "tunnin", 90: "puolitoista tuntia", 120: "kaksi tuntia", 180: "kolme tuntia"},
        "sv": {30: "en halvtimme", 60: "en timme", 90: "en och en halv timme", 120: "två timmar", 180: "tre timmar"},
        "en": {30: "half an hour", 60: "an hour", 90: "an hour and a half", 120: "two hours", 180: "three hours"},
    }[lang]
    if m in words and rng.random() < 0.6:
        return words[m], m
    if m < 60:
        unit = rng.choice({"fi": ["minuuttia", "min"], "sv": ["minuter", "min"], "en": ["minutes", "min"]}[lang])
        return f"{m} {unit}", m
    h, mm = divmod(m, 60)
    return (f"{h} h {mm} min" if mm else f"{h} h"), m


def _ref(rng: random.Random) -> tuple[str, str]:
    n = rng.randrange(10000, 100000)
    gold = f"BK-{n}"
    return rng.choice([gold, gold, f"bk-{n}", f"BK{n}", f"BK {n}"]), gold


def _phone(rng: random.Random) -> tuple[str, str]:
    p = rng.choice(["40", "41", "44", "45", "50"])
    d = "".join(str(rng.randrange(10)) for _ in range(7))
    txt = rng.choice([f"0{p} {d[:3]} {d[3:]}", f"0{p}{d}", f"+358 {p} {d[:3]} {d[3:]}", f"0{p}-{d[:3]} {d[3:]}"])
    return txt, f"+358{p}{d}"


def _name(rng: random.Random, lang: str) -> tuple[str, str]:
    if lang == "sv":
        first, last = rng.choice(SV_FIRST), rng.choice(SV_LAST)
    elif lang == "en" and rng.random() < 0.5:
        first, last = rng.choice(EN_FIRST), rng.choice(EN_LAST)
    else:
        first, last = rng.choice(FI_FIRST), rng.choice(FI_LAST)
    return f"{first} {last}", first


def _address(rng: random.Random, lang: str) -> str:
    if lang == "sv":
        street, (city, pc) = rng.choice(SV_STREETS), rng.choice(SV_CITIES)
    else:
        street, (city, pc) = rng.choice(FI_STREETS), rng.choice(FI_CITIES)
    num = str(rng.randint(1, 48))
    if rng.random() < 0.5:
        num += f" {rng.choice('ABCD')} {rng.randint(1, 30)}"
    if rng.random() < 0.4:
        return f"{street} {num}, {pc} {city}"
    return f"{street} {num}, {city}"


# --- case builder -----------------------------------------------------------


def _received(rng: random.Random) -> datetime:
    start = date(2027, 1, 4)
    d = start + timedelta(days=rng.randrange(82))  # to 26 Mar 2027, before summer time
    t = time(rng.randint(7, 17), rng.randrange(60))
    return datetime.combine(d, t)


def build_case(rng: random.Random, tpl: dict, idx: int) -> dict:
    text = tpl["text"]
    lang = tpl["lang"]
    received = _received(rng)
    vals: dict[str, str] = {}
    gold: dict = {f: None for f in FIELDS}
    gold["intent"] = tpl["intent"]
    gold["needs_human"] = tpl["intent"] == "complaint" or tpl["callback"]

    if "{ref}" in text:
        vals["ref"], gold["booking_ref"] = _ref(rng)
    if "{name}" in text or "{first}" in text:
        full, first = _name(rng, lang)
        vals["name"], vals["first"] = full, first
        gold["customer_name"] = full if "{name}" in text else first
    if "{date}" in text or "{date_bare}" in text:
        kind, d, wd = _pick_date(rng, received.date(), tpl["kinds"])
        phrase, bare = _date_forms(rng, lang, kind, d, wd)
        vals["date"], vals["date_bare"] = phrase, bare or phrase
        gold["service_date"] = d.isoformat()
        if "{old_date}" in text:
            while True:
                od = received.date() + timedelta(days=rng.randint(2, 45))
                if od != d:
                    break
            vals["old_date"] = _abs_forms(rng, lang, od)[1]
    if "{time}" in text:
        vals["time"], gold["time_window"] = _time(rng, lang)
    if "{from}" in text:
        gold["from_address"] = vals["from"] = _address(rng, lang)
    if "{to}" in text:
        while True:
            to = _address(rng, lang)
            if to != vals.get("from"):
                break
        gold["to_address"] = vals["to"] = to
    if "{volume}" in text:
        vals["volume"], gold["volume_m3"] = _volume(rng, lang)
    if "{delay}" in text:
        vals["delay"], gold["delay_minutes"] = _delay(rng, lang, tpl["avoid_delay"])
        if gold["delay_minutes"] >= 120:
            gold["needs_human"] = True
    if "{phone}" in text:
        vals["phone"], gold["phone"] = _phone(rng)

    msg = text.format(**vals)
    if tpl["channel"] == "email" and rng.random() < 0.3:
        noise = rng.choice(NOISE[lang])
        if "\n\n" in msg:
            msg = msg.replace("\n\n", f"\n\n{noise} ", 1)
    return {
        "id": f"c{idx:04d}",
        "lang": lang,
        "channel": tpl["channel"],
        "received_at": received.strftime("%Y-%m-%dT%H:%M:00+02:00"),
        "text": msg,
        "gold": gold,
    }


def generate(seed: int = 20261208, per_intent: int = 40) -> list[dict]:
    rng = random.Random(seed)
    by_intent: dict[str, dict[str, list]] = {}
    for t in TEMPLATES:
        by_intent.setdefault(t["intent"], {}).setdefault(t["lang"], []).append(t)
    cases: list[dict] = []
    langs = list(LANG_WEIGHTS)
    weights = [LANG_WEIGHTS[x] for x in langs]
    for intent in INTENTS:
        for _ in range(per_intent):
            available = [lg for lg in langs if lg in by_intent[intent]]
            lang = rng.choices(available, weights=[weights[langs.index(lg)] for lg in available])[0]
            tpl = rng.choice(by_intent[intent][lang])
            cases.append(build_case(rng, tpl, 0))
    rng.shuffle(cases)
    for i, c in enumerate(cases, 1):
        c["id"] = f"c{i:04d}"
    return cases


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="cases/cases.jsonl")
    ap.add_argument("--seed", type=int, default=20261208)
    ap.add_argument("--per-intent", type=int, default=40)
    a = ap.parse_args(argv)
    cases = generate(a.seed, a.per_intent)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for c in cases:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"wrote {len(cases)} cases to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
