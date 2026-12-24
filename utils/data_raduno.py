"""Interpreta giorno e ora scritti a mano per un raduno. Nel dubbio restituisce None, senza indovinare."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ROMA = ZoneInfo("Europe/Rome")

GIORNI = ("lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica")
MESI = (
    "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
    "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
)  # fmt: skip
RELATIVI = {"oggi": 0, "stasera": 0, "domani": 1, "dopodomani": 2}

# Senza anno, una data più lontana di così è quasi certamente un errore (es. "20/12" scritto il 25/12).
MASSIMO_SENZA_ANNO = timedelta(days=180)
MASSIMO_CON_ANNO = timedelta(days=366)


def _normalizza(testo: str) -> str:
    testo = unicodedata.normalize("NFKD", testo.replace("°", "").replace("º", ""))
    testo = "".join(c for c in testo if not unicodedata.combining(c))
    return " ".join(testo.casefold().replace(",", " ").split())


def _ora(testo: str) -> time | None:
    m = re.fullmatch(r"(?:alle )?(?:ore )?(\d{1,2})(?:[:.h](\d{2})|h)?", _normalizza(testo))
    if not m:
        return None
    ore, minuti = int(m[1]), int(m[2] or 0)
    return time(ore, minuti) if ore < 24 and minuti < 60 else None


def interpreta_raduno(giorno: str, ora: str, riferimento: float) -> int | None:
    """Timestamp Unix del raduno (ora di Roma), contando "domani" e simili da `riferimento`.

    None se il testo non è chiaro, è contraddittorio o indica un momento già passato.
    """
    orario = _ora(ora)
    parole = [p for p in _normalizza(giorno).split() if p != "il"]
    if orario is None or not parole:
        return None
    base = datetime.fromtimestamp(riferimento, ROMA)

    def momento(d: date) -> datetime:
        return datetime.combine(d, orario, tzinfo=ROMA)

    if len(parole) == 1 and parole[0] in RELATIVI:
        quando = momento(base.date() + timedelta(days=RELATIVI[parole[0]]))
        return int(quando.timestamp()) if quando > base else None

    settimana = GIORNI.index(parole.pop(0)) if parole[0] in GIORNI else None
    if not parole:
        quando = momento(base.date() + timedelta(days=(settimana - base.weekday()) % 7))
        if quando <= base:
            quando = momento(quando.date() + timedelta(days=7))
        return int(quando.timestamp())

    m = re.fullmatch(r"(\d{1,2})(?:[/.-](\d{1,2})| ([a-z]+))(?:[/. -](\d{4}|\d{2}))?", " ".join(parole))
    if not m or (m[3] and m[3] not in MESI):
        return None
    mese = int(m[2]) if m[2] else MESI.index(m[3]) + 1
    try:
        if m[4]:
            anno = int(m[4]) + (2000 if len(m[4]) == 2 else 0)
            quando, massimo = momento(date(anno, mese, int(m[1]))), MASSIMO_CON_ANNO
        else:
            quando, massimo = momento(date(base.year, mese, int(m[1]))), MASSIMO_SENZA_ANNO
            if quando <= base:
                quando = momento(date(base.year + 1, mese, int(m[1])))
    except ValueError:  # data inesistente, es. 31/2
        return None
    if not timedelta(0) < quando - base <= massimo:
        return None
    if settimana is not None and quando.weekday() != settimana:
        return None
    return int(quando.timestamp())
