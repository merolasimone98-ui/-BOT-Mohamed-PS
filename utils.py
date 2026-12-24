"""Funzioni condivise: archivio JSON, controlli permessi ed embed di base."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
from pathlib import Path
from typing import Any

import discord
from discord import app_commands

import config

log = logging.getLogger("mohamed.utils")

DATA_DIR = Path(__file__).resolve().parent / "data"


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


def ruolo_o_admin(role_id: int, messaggio: str):
    """Check per slash command riservati a un ruolo (gli amministratori passano sempre)."""

    async def predicate(interaction: discord.Interaction) -> bool:
        user = interaction.user
        if isinstance(user, discord.Member) and (
            user.guild_permissions.administrator or any(r.id == role_id for r in user.roles)
        ):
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
