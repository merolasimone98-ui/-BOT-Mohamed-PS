"""Avvio del bot Discord "Mohamed Peto Scorreggia"."""

from __future__ import annotations

import asyncio
import logging
import os

import discord
from aiohttp import web
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

import config
from utils import embed_base, nel_server_autorizzato, rispondi

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
log = logging.getLogger("mohamed")

COGS = ("cogs.sondaggi_raduno", "cogs.canali_moto")


class AlberoComandi(app_commands.CommandTree):
    """I comandi funzionano solo nel server autorizzato."""

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await nel_server_autorizzato(interaction)

    async def on_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        if isinstance(error, app_commands.CheckFailure):
            msg = str(error) or "⛔ Non hai i permessi per usare questo comando."
        else:
            log.error("Errore nel comando %s", interaction.command, exc_info=error)
            msg = "❌ Si è verificato un errore imprevisto: riprova tra poco."
        try:
            await rispondi(interaction, msg)
        except discord.HTTPException:
            pass


class MohamedBot(commands.Bot):
    def __init__(self) -> None:
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=discord.Intents.default(),  # nessun intent privilegiato necessario
            help_command=None,
            tree_cls=AlberoComandi,
            activity=discord.Activity(type=discord.ActivityType.watching, name="i sondaggi raduno"),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def setup_hook(self) -> None:
        for ext in COGS:
            await self.load_extension(ext)
            log.info("Cog caricato: %s", ext)

        # View persistente: i pulsanti di voto funzionano anche dopo un riavvio.
        from cogs.sondaggi_raduno import SondaggioRadunoView

        self.add_view(SondaggioRadunoView())

        guild = discord.Object(id=config.GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        try:
            synced = await self.tree.sync(guild=guild)
            log.info("Sincronizzati %d slash command", len(synced))
        except discord.Forbidden:
            log.error("Comandi non sincronizzati: invita il bot nel server %s e riavvialo", config.GUILD_ID)

    async def on_ready(self) -> None:
        log.info("Connesso come %s", self.user)
        for guild in list(self.guilds):
            if guild.id != config.GUILD_CONSENTITO_ID:
                await self.esci_da_server(guild, "presente all'avvio")

    async def on_guild_join(self, guild: discord.Guild) -> None:
        if guild.id != config.GUILD_CONSENTITO_ID:
            await self.esci_da_server(guild, "aggiunto a un server non autorizzato")

    async def esci_da_server(self, guild: discord.Guild, motivo: str) -> None:
        """Abbandona un server non autorizzato e lo segnala nei log."""
        try:
            await guild.leave()
            esito = "✅ Uscita completata"
        except discord.HTTPException as exc:  # include discord.Forbidden
            esito = f"❌ Uscita fallita: {exc}"
        log.warning("Server non autorizzato %s (%s), %s: %s", guild.name, guild.id, motivo, esito)

        canale = self.get_channel(config.CH_LOG)
        if not isinstance(canale, discord.abc.Messageable):
            return
        embed = embed_base("🚫 Server non autorizzato", f"Motivo: {motivo}.", config.COLORE_ERRORE)
        embed.add_field(name="Server", value=f"{guild.name} (`{guild.id}`)", inline=False)
        embed.add_field(name="Proprietario", value=f"`{guild.owner_id}`")
        embed.add_field(name="Membri", value=str(guild.member_count or "?"))
        embed.add_field(name="Esito", value=esito[:1024], inline=False)
        try:
            await canale.send(embed=embed)
        except discord.HTTPException as exc:
            log.warning("Avviso non inviato nel canale log: %s", exc)


# ---------------------------------------------------------------- web server (Render)

async def avvia_web_server() -> web.AppRunner:
    async def home(_: web.Request) -> web.Response:
        return web.Response(text=f"{config.NOME_BOT} attivo 🏍️")

    async def health(_: web.Request) -> web.Response:
        return web.json_response({"status": "ok"})

    app = web.Application()
    app.router.add_get("/", home)
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", "10000"))
    await web.TCPSite(runner, host="0.0.0.0", port=port).start()
    log.info("Web server attivo su 0.0.0.0:%d", port)
    return runner


async def main() -> None:
    token = os.getenv("DISCORD_TOKEN")
    if not token or token == "INSERISCI_QUI_IL_TOKEN":
        raise SystemExit("❌ Imposta DISCORD_TOKEN nel file .env (o nelle variabili d'ambiente).")

    runner = await avvia_web_server()
    try:
        async with MohamedBot() as bot:
            await bot.start(token)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Bot arrestato.")
