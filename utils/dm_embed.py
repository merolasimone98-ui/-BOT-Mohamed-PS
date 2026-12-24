"""Stile unico per tutti i messaggi privati (DM) del bot."""

from __future__ import annotations

import logging
from typing import Iterable
from urllib.parse import urlparse

import aiohttp
import discord

import config

log = logging.getLogger("mohamed.dm")

Riga = tuple[str, str, str]  # (emoji, etichetta, valore)


def _tronca(testo: str, limite: int) -> str:
    return testo if len(testo) <= limite else testo[: limite - 1] + "…"


def _url_valido(url: str | None) -> bool:
    """Discord rifiuta l'intero messaggio se l'indirizzo della thumbnail non è valido."""
    if not url or any(c.isspace() for c in url):
        return False
    try:
        parti = urlparse(url)
    except ValueError:
        return False
    return parti.scheme == "https" and bool(parti.hostname)


def build_dm_embed(
    titolo: str,
    descrizione: str,
    righe: Iterable[Riga] = (),
    *,
    colore: int | None = None,
    autore: str | None = None,
    thumbnail_url: str | None = None,
) -> discord.Embed:
    """Intestazione, titolo, descrizione breve e righe "emoji **Etichetta:** valore".

    Senza colore, autore e thumbnail_url usa i valori DM_* di config.py.
    """
    testo = _tronca(descrizione, 1000)
    corpo = "\n".join(f"{emoji} **{etichetta}:** {_tronca(valore, 1000)}" for emoji, etichetta, valore in righe)
    if corpo:
        testo += f"\n\n{corpo}"
    embed = discord.Embed(
        title=_tronca(titolo, 256),
        description=_tronca(testo, 4096),
        color=config.DM_EMBED_COLOR if colore is None else colore,
        timestamp=discord.utils.utcnow(),
    )
    embed.set_author(name=_tronca(autore or config.DM_AUTHOR_NAME, 256))
    url = thumbnail_url or config.DM_THUMBNAIL_URL
    if _url_valido(url):
        embed.set_thumbnail(url=url)
    return embed


async def send_styled_dm(
    user: discord.abc.Messageable,
    titolo: str,
    descrizione: str,
    righe: Iterable[Riga] = (),
    *,
    colore: int | None = None,
    autore: str | None = None,
    thumbnail_url: str | None = None,
) -> bool:
    """Invia il DM. Restituisce False se non è arrivato, senza sollevare errori di Discord o di rete."""
    embed = build_dm_embed(
        titolo, descrizione, righe, colore=colore, autore=autore, thumbnail_url=thumbnail_url
    )
    try:
        await user.send(embed=embed)
    except discord.Forbidden:
        log.info("DM non inviato: messaggi privati chiusi")
    except (discord.HTTPException, aiohttp.ClientError, TimeoutError) as exc:  # HTTPException include NotFound
        log.warning("DM non inviato: %s", exc)
    else:
        return True
    return False
