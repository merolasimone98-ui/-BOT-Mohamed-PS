"""Funzioni condivise: archivio JSON, controlli permessi ed embed di base."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
from pathlib import Path
from typing import Any, Iterable

import discord
from discord import app_commands

import config

log = logging.getLogger("mohamed.utils")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
LIMITE_RICERCA = 1000  # messaggi controllati se una scheda fissa non è tra quelli fissati


class JsonStore:
    """Piccolo archivio JSON con scrittura atomica e lock asincrono.

    Uso:
        async with store.lock:
            data = store.read()
            ...
            store.write(data)
    """

    def __init__(self, filename: str, default: dict[str, Any]) -> None:
        self.path = DATA_DIR / filename
        self.default = default
        self.lock = asyncio.Lock()

    def inizializza(self) -> None:
        """Crea il file con i valori di default se manca."""
        if not self.path.exists():
            self.write(copy.deepcopy(self.default))

    def read(self) -> dict[str, Any]:
        if not self.path.exists():
            return copy.deepcopy(self.default)
        try:
            with self.path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except (ValueError, OSError) as exc:
            log.error("Impossibile leggere %s (%s): uso i valori di default", self.path, exc)
            return copy.deepcopy(self.default)
        if not isinstance(data, dict):
            return copy.deepcopy(self.default)
        for key, value in self.default.items():
            data.setdefault(key, copy.deepcopy(value))
        return data

    def write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)


def ha_ruolo_o_admin(user: discord.abc.User, role_ids: Iterable[int]) -> bool:
    if not isinstance(user, discord.Member):
        return False
    ids = set(role_ids)
    return user.guild_permissions.administrator or any(r.id in ids for r in user.roles)


def ruolo_o_admin(role_ids: Iterable[int], messaggio: str):
    """Check per slash command riservati a certi ruoli (gli amministratori passano sempre)."""
    ids = set(role_ids)

    async def predicate(interaction: discord.Interaction) -> bool:
        if ha_ruolo_o_admin(interaction.user, ids):
            return True
        raise app_commands.CheckFailure(messaggio)

    return app_commands.check(predicate)


def embed_base(
    title: str | None = None,
    description: str | None = None,
    color: int = config.COLORE_PRINCIPALE,
) -> discord.Embed:
    embed = discord.Embed(title=title, description=description, color=color)
    embed.set_footer(text=config.FOOTER)
    embed.timestamp = discord.utils.utcnow()
    return embed


async def rispondi(interaction: discord.Interaction, content: str) -> None:
    """Risposta privata, usando il followup se è già stata data una risposta."""
    if interaction.response.is_done():
        await interaction.followup.send(content, ephemeral=True)
    else:
        await interaction.response.send_message(content, ephemeral=True)


async def nel_server_autorizzato(interaction: discord.Interaction) -> bool:
    """Check globale per comandi e pulsanti: blocca gli altri server e i messaggi privati."""
    if interaction.guild_id == config.GUILD_CONSENTITO_ID:
        return True
    try:
        await rispondi(interaction, "⛔ Questo bot funziona solo nel suo server.")
    except discord.HTTPException:
        pass
    return False


async def invia_log(client: discord.Client, embed: discord.Embed) -> None:
    """Scrive nel canale log, se disponibile. Non solleva mai errori di Discord."""
    canale = client.get_channel(config.CH_LOG)
    if not isinstance(canale, discord.abc.Messageable):
        return
    try:
        await canale.send(embed=embed)
    except discord.HTTPException as exc:
        log.warning("Avviso non inviato nel canale log: %s", exc)


# ---------------------------------------------------------------- schede fisse

async def _cerca_scheda(client: discord.Client, canale: Any, footer: str) -> discord.Message | None:
    def valido(m: discord.Message) -> bool:
        return m.author.id == client.user.id and any(e.footer.text == footer for e in m.embeds)

    async for messaggio in canale.pins():
        if valido(messaggio):
            return messaggio
    async for messaggio in canale.history(limit=LIMITE_RICERCA):
        if valido(messaggio):
            return messaggio
    return None


async def pubblica_scheda(
    client: discord.Client,
    canale_id: int,
    nome: str,
    embed: discord.Embed,
    view: discord.ui.View | None = None,
) -> str:
    """Aggiorna la scheda fissa se esiste (riconosciuta dal footer), altrimenti la crea e la fissa.

    Restituisce la riga di esito da mostrare a chi ha usato il comando.
    """
    extra = {} if view is None else {"view": view}
    try:
        canale = client.get_channel(canale_id) or await client.fetch_channel(canale_id)
        if not isinstance(canale, discord.abc.Messageable):
            return f"❌ **{nome}**: non è un canale di testo."
        p = canale.permissions_for(canale.guild.me)
        # Senza cronologia non si può sapere se la scheda esiste già.
        if not (p.view_channel and p.send_messages and p.embed_links and p.read_message_history):
            return (
                f"❌ **{nome}**: mi servono i permessi Vedere il canale, Inviare messaggi, "
                "Incorporare link e Leggere la cronologia."
            )
        esistente = await _cerca_scheda(client, canale, embed.footer.text)
        if esistente is not None:
            await esistente.edit(embed=embed, **extra)
            return f"♻️ {canale.mention}: Embed aggiornato."
        messaggio = await canale.send(embed=embed, **extra)
    except discord.NotFound:
        return f"❌ **{nome}**: canale o messaggio non trovato."
    except discord.Forbidden:
        return f"❌ **{nome}**: Discord mi nega l'accesso, controlla i permessi del canale."
    except discord.HTTPException as exc:
        log.warning("Embed di %s non inviato: %s", nome, exc)
        return f"❌ **{nome}**: errore di Discord, riprova tra poco."
    try:
        await messaggio.pin()
    except discord.HTTPException as exc:
        log.warning("Embed di %s non fissato: %s", nome, exc)
        return f"✅ {canale.mention}: Embed inviato. ⚠️ Non riesco a fissarlo: fissalo a mano."
    return f"✅ {canale.mention}: Embed inviato e fissato."
