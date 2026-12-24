"""Pannello ruoli: candidature ai ruoli del club e ruolo libero per i raduni."""

from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from typing import Any, NamedTuple

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils import (
    JsonStore,
    embed_base,
    ha_ruolo_o_admin,
    invia_log,
    nel_server_autorizzato,
    pubblica_scheda,
    rispondi,
    ruolo_o_admin,
)
from utils.dm_embed import send_styled_dm

log = logging.getLogger("mohamed.ruoli")

LIMITE_CANDIDATURE = 500  # messaggi del canale staff controllati dopo un riavvio
ETICHETTA_RADUNI = "ottieni il ruolo membro"
COOLDOWN_RADUNI = 3.0  # secondi tra due clic dello stesso utente
ERRORE_GENERICO = "❌ Si è verificato un errore: riprova tra poco."
ERRORE_GERARCHIA = (
    "Il bot deve avere il permesso *Gestisci ruoli* e il suo ruolo deve stare sopra quello da assegnare."
)


class InfoRuolo(NamedTuple):
    chiave: str  # chiave in config.RUOLI
    emoji: str
    nome: str
    compito: str  # massimo 30 caratteri: nel pannello ogni ruolo deve stare su una riga


RUOLI_INFO = (
    InfoRuolo("presidente", "👑", "Presidente", "Guida il club."),
    InfoRuolo("vicepresidente", "🎖️", "Vicepresidente", "Sostituisce il Presidente."),
    InfoRuolo("direttore_evento", "🎬", "Direttore Evento", "Organizza i raduni."),
    InfoRuolo("sergeant_at_arms", "🛡️", "Sergeant at Arms", "Fa rispettare le regole."),
    InfoRuolo("road_captain", "🧭", "Road Captain", "Pianifica i percorsi."),
    InfoRuolo("capo_colonna", "🚩", "Capo Colonna", "Apre il gruppo."),
    InfoRuolo("scopa", "🧹", "Scopa", "Chiude il gruppo."),
    InfoRuolo("staffetta", "🚦", "Staffetta", "Blocca gli incroci."),
    InfoRuolo("primo_soccorso", "🩹", "Primo Soccorso", "Aiuta dopo le cadute."),
    InfoRuolo("meccanico", "🔧", "Meccanico", "Ripara le moto."),
    InfoRuolo("tesoriere", "💰", "Tesoriere", "Gestisce la cassa premi."),
    InfoRuolo("segreteria", "📒", "Segreteria", "Gestisce le iscrizioni."),
    InfoRuolo("parcheggio", "🅿️", "Parcheggio", "Sistema le moto al ritrovo."),
    InfoRuolo("ristoro", "🍔", "Ristoro", "Gestisce le soste."),
    InfoRuolo("fotografo", "📸", "Fotografo", "Scatta foto e clip."),
)
PER_CHIAVE = {r.chiave: r for r in RUOLI_INFO}


# Ultimo clic valido per utente. Sta qui e non nella View, che viene ricreata a ogni modifica del pannello.
_ultimi_click: dict[int, float] = {}


def _attesa_cooldown(utente_id: int) -> float:
    """Secondi da aspettare, oppure 0 se il clic è valido (e allora lo registra)."""
    adesso = time.monotonic()
    for uid in [u for u, quando in _ultimi_click.items() if adesso - quando >= COOLDOWN_RADUNI]:
        del _ultimi_click[uid]
    if utente_id in _ultimi_click:
        return COOLDOWN_RADUNI - (adesso - _ultimi_click[utente_id])
    _ultimi_click[utente_id] = adesso
    return 0.0


def _etichetta(chiave: str) -> str:
    info = PER_CHIAVE[chiave]
    return f"{info.emoji} {info.nome}"


def ruoli_presenti(guild: discord.Guild) -> list[InfoRuolo]:
    return [r for r in RUOLI_INFO if guild.get_role(config.RUOLI[r.chiave]) is not None]


async def _segnala(client: discord.Client, testo: str) -> None:
    log.warning(testo)
    await invia_log(client, embed_base("⚠️ Problema con i ruoli", testo, config.COLORE_ERRORE))


# ---------------------------------------------------------------- pannello

class MenuRuoli(discord.ui.Select):
    def __init__(self, ruoli: list[InfoRuolo] | tuple[InfoRuolo, ...]) -> None:
        super().__init__(
            custom_id="mprs_pannello_ruoli_select",
            placeholder="📝 Scegli il ruolo per cui candidarti",
            options=[
                discord.SelectOption(label=r.nome, value=r.chiave, emoji=r.emoji, description=r.compito)
                for r in ruoli
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        chiave = self.values[0]
        if any(r.id == config.RUOLI[chiave] for r in interaction.user.roles):
            await rispondi(interaction, f"ℹ️ Hai già il ruolo **{_etichetta(chiave)}**.")
        else:
            await interaction.response.send_modal(CandidaturaModal(chiave))
        # Azzera la scelta: altrimenti chi annulla il modulo non può riselezionare lo stesso ruolo.
        try:
            await interaction.message.edit(view=PannelloRuoliView(ruoli_presenti(interaction.guild) or RUOLI_INFO))
        except discord.HTTPException:
            pass


class PannelloRuoliView(discord.ui.View):
    def __init__(self, ruoli: list[InfoRuolo] | tuple[InfoRuolo, ...] = RUOLI_INFO) -> None:
        super().__init__(timeout=None)
        self.clear_items()
        self.menu = MenuRuoli(ruoli)
        self.add_item(self.menu)
        self.add_item(self.raduni)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await nel_server_autorizzato(interaction)

    @discord.ui.button(
        label=ETICHETTA_RADUNI, emoji="🏍️", style=discord.ButtonStyle.success, custom_id="mprs_ruolo_raduni_toggle"
    )
    async def raduni(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        attesa = _attesa_cooldown(interaction.user.id)
        if attesa > 0:
            # Arrotonda per eccesso al decimo: mai "0.0s"
            secondi = math.ceil(round(attesa * 10, 6)) / 10
            await rispondi(interaction, f"⏳ Aspetta ancora {secondi:.1f}s prima di ripremere.")
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        membro, client = interaction.user, interaction.client
        ruolo = interaction.guild.get_role(config.RUOLO_PARTECIPANTI_RADUNI)
        if ruolo is None:
            await rispondi(interaction, "❌ Il ruolo raduni non esiste più. Ho avvisato lo staff.")
            await _segnala(client, f"Il ruolo raduni `{config.RUOLO_PARTECIPANTI_RADUNI}` non esiste nel server.")
            return
        togli = any(r.id == ruolo.id for r in membro.roles)
        try:
            if togli:
                await membro.remove_roles(ruolo, reason="Pannello ruoli: raduni")
            else:
                await membro.add_roles(ruolo, reason="Pannello ruoli: raduni")
        except discord.Forbidden:
            await rispondi(interaction, "❌ Non posso modificare il ruolo raduni. Ho avvisato lo staff.")
            await _segnala(client, f"Non posso gestire {ruolo.mention} per {membro.mention}. {ERRORE_GERARCHIA}")
            return
        if togli:
            await rispondi(interaction, f"👋 Ti ho tolto il ruolo {ruolo.mention}. Premi di nuovo per riaverlo.")
        else:
            await rispondi(interaction, f"✅ Ora hai il ruolo {ruolo.mention}: ci vediamo al prossimo raduno! 🏁")

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        log.error("Errore nel pannello ruoli (%s)", item, exc_info=error)
        try:
            await rispondi(interaction, ERRORE_GENERICO)
        except discord.HTTPException:
            pass


class CandidaturaModal(discord.ui.Modal):
    nickname = discord.ui.TextInput(label="Nickname Roblox", min_length=3, max_length=50)
    motivazione = discord.ui.TextInput(
        label="Perché dovremmo sceglierti?",
        style=discord.TextStyle.paragraph,
        min_length=20,
        max_length=1000,
    )

    def __init__(self, chiave: str) -> None:
        super().__init__(title=f"Candidatura: {PER_CHIAVE[chiave].nome}")
        self.chiave = chiave

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        cog = interaction.client.get_cog("Ruoli")
        await cog.candida(interaction, self.chiave, self.nickname.value, self.motivazione.value)

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        log.error("Errore nella candidatura", exc_info=error)
        try:
            await rispondi(interaction, ERRORE_GENERICO)
        except discord.HTTPException:
            pass


# ---------------------------------------------------------------- valutazione

class CandidaturaButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"mprs_cand_(?P<azione>approva|rifiuta):(?P<utente>[0-9]+):(?P<chiave>[a-z_]+)",
):
    """Approva/Rifiuta. Utente e ruolo sono nel custom_id: funziona anche se Render perde il file."""

    def __init__(self, azione: str, utente: int, chiave: str) -> None:
        approva = azione == "approva"
        super().__init__(
            discord.ui.Button(
                label="Approva" if approva else "Rifiuta",
                emoji="✅" if approva else "✖️",
                style=discord.ButtonStyle.success if approva else discord.ButtonStyle.danger,
                custom_id=f"mprs_cand_{azione}:{utente}:{chiave}",
            )
        )
        self.azione, self.utente, self.chiave = azione, utente, chiave

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str]
    ) -> CandidaturaButton:
        return cls(match["azione"], int(match["utente"]), match["chiave"])

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await nel_server_autorizzato(interaction):
            return False
        if not ha_ruolo_o_admin(interaction.user, config.RUOLI_ALTO_STAFF):
            await rispondi(interaction, "⛔ Solo l'alto staff può valutare le candidature.")
            return False
        if interaction.user.id == self.utente and not interaction.user.guild_permissions.administrator:
            await rispondi(interaction, "⛔ Non puoi valutare la tua candidatura.")
            return False
        return True

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            await interaction.response.defer(ephemeral=True, thinking=True)
            cog = interaction.client.get_cog("Ruoli")
            await cog.valuta(interaction, self.azione == "approva", self.utente, self.chiave)
        except Exception:  # discord.py non passa gli errori dei DynamicItem a View.on_error
            log.exception("Errore nella valutazione di una candidatura")
            try:
                await rispondi(interaction, ERRORE_GENERICO)
            except discord.HTTPException:
                pass


# ---------------------------------------------------------------- cog

class Ruoli(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = JsonStore("candidature.json", {})
        self._recuperate = False
        self._lock_pannello = asyncio.Lock()

    async def cog_load(self) -> None:
        self.store.inizializza()

    @app_commands.command(name="pannello_ruoli", description="Pubblica o aggiorna il pannello dei ruoli")
    @app_commands.guild_only()
    @ruolo_o_admin(config.RUOLI_ALTO_STAFF, "❌ Non hai il permesso di pubblicare il pannello ruoli.")
    async def pannello_ruoli(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        presenti = ruoli_presenti(guild)
        if not presenti:
            await rispondi(interaction, "❌ Nessuno dei ruoli in `config.py` esiste in questo server.")
            return
        righe = [f"{r.emoji} <@&{config.RUOLI[r.chiave]}> — {r.compito}" for r in presenti]
        embed = embed_base(
            "🏍️ Gerarchia e ruoli del club",
            f"Ecco i ruoli di **{guild.name}**, dal più alto al più basso.\n\n"
            + "\n".join(righe),
        )
        embed.add_field(
            name="📝 Vuoi entrare nello staff?",
            value="Scegli un ruolo dal menu e compila il modulo: riceverai l'esito in privato.",
            inline=False,
        )
        embed.add_field(
            name="🏁 Vuoi partecipare ai raduni?",
            value=(
                f"Premi **🏍️ {ETICHETTA_RADUNI}** per avere subito <@&{config.RUOLO_PARTECIPANTI_RADUNI}>, "
                "senza candidatura. Premi di nuovo per toglierlo."
            ),
            inline=False,
        )
        embed.set_footer(text=f"{config.FOOTER} • Pannello ruoli")
        async with self._lock_pannello:
            esito = await pubblica_scheda(
                self.bot, config.CH_PANNELLO_RUOLI, "pannello ruoli", embed, PannelloRuoliView(presenti)
            )
        mancanti = [r.nome for r in RUOLI_INFO if r not in presenti]
        if guild.get_role(config.RUOLO_PARTECIPANTI_RADUNI) is None:
            mancanti.append("ruolo raduni")
        if mancanti:
            esito += f"\n⚠️ Non esistono nel server: {', '.join(mancanti)}. Controlla gli ID in `config.py`."
        await rispondi(interaction, esito)

    # ------------------------------------------------------------ candidature

    async def _recupera(self, canale: Any) -> None:
        """Dopo un riavvio ricostruisce le candidature in attesa dai pulsanti nel canale staff.

        Da chiamare con store.lock acquisito.
        """
        if self._recuperate:
            return
        dati = self.store.read()
        async for messaggio in canale.history(limit=LIMITE_CANDIDATURE):
            if messaggio.author.id != self.bot.user.id or str(messaggio.id) in dati:
                continue
            for riga in messaggio.components:
                for elemento in getattr(riga, "children", []):
                    trovato = re.fullmatch(r"mprs_cand_approva:(\d+):([a-z_]+)", getattr(elemento, "custom_id", "") or "")
                    if trovato:
                        dati[str(messaggio.id)] = {"user_id": int(trovato[1]), "ruolo": trovato[2]}
        self.store.write(dati)
        self._recuperate = True

    async def candida(self, interaction: discord.Interaction, chiave: str, nickname: str, motivazione: str) -> None:
        utente = interaction.user
        try:
            canale = self.bot.get_channel(config.CH_COORD_STAFF) or await self.bot.fetch_channel(config.CH_COORD_STAFF)
            async with self.store.lock:
                await self._recupera(canale)
                dati = self.store.read()
                for mid in [m for m, c in dati.items() if c["user_id"] == utente.id]:
                    try:
                        await canale.fetch_message(int(mid))
                    except discord.NotFound:
                        del dati[mid]  # messaggio eliminato a mano: non deve bloccare l'utente
                        continue
                    await rispondi(interaction, "⏳ Hai già una candidatura in attesa: aspetta la risposta dello staff.")
                    return

                embed = embed_base("📝 Nuova candidatura", color=config.COLORE_INFO)
                embed.add_field(name="Candidato", value=f"{utente.mention} (`{utente.id}`)", inline=False)
                embed.add_field(name="Ruolo richiesto", value=_etichetta(chiave))
                embed.add_field(name="Nickname Roblox", value=nickname)
                embed.add_field(name="Motivazione", value=motivazione, inline=False)
                embed.set_thumbnail(url=utente.display_avatar.url)
                view = discord.ui.View(timeout=None)
                view.add_item(CandidaturaButton("approva", utente.id, chiave))
                view.add_item(CandidaturaButton("rifiuta", utente.id, chiave))
                messaggio = await canale.send(embed=embed, view=view)
                dati[str(messaggio.id)] = {
                    "user_id": utente.id,
                    "ruolo": chiave,
                    "nickname": nickname,
                    "motivazione": motivazione,
                    "data": discord.utils.utcnow().isoformat(),
                }
                self.store.write(dati)
        except (discord.Forbidden, discord.NotFound):
            await rispondi(interaction, "❌ Non riesco a inviare la candidatura. Ho avvisato lo staff.")
            await _segnala(
                self.bot,
                f"Candidature bloccate: in <#{config.CH_COORD_STAFF}> servono Vedere il canale, Inviare messaggi, "
                "Incorporare link e Leggere la cronologia.",
            )
            return
        await rispondi(interaction, f"✅ Candidatura per **{_etichetta(chiave)}** inviata! Riceverai l'esito in privato.")

    async def valuta(self, interaction: discord.Interaction, approvata: bool, utente_id: int, chiave: str) -> None:
        guild = interaction.guild
        async with self.store.lock:
            # Rilegge il messaggio: se i pulsanti non ci sono più, un altro membro dello staff ha già deciso.
            messaggio = await interaction.message.fetch()
            if not messaggio.components:
                await rispondi(interaction, "ℹ️ Questa candidatura è già stata gestita.")
                return
            nome = _etichetta(chiave)
            membro = guild.get_member(utente_id)
            if membro is None:
                try:
                    membro = await guild.fetch_member(utente_id)
                except discord.NotFound:
                    pass

            dm = None
            if membro is None:
                esito, colore = "⚠️ Annullata: l'utente non è più nel server", config.COLORE_PRINCIPALE
                risposta = "⚠️ Candidatura annullata: l'utente non è più nel server."
            elif approvata:
                ruolo = guild.get_role(config.RUOLI[chiave])
                if ruolo is None:
                    await rispondi(interaction, f"❌ Il ruolo {nome} non esiste più nel server.")
                    await _segnala(self.bot, f"Il ruolo {nome} (`{config.RUOLI[chiave]}`) non esiste nel server.")
                    return
                try:
                    await membro.add_roles(ruolo, reason=f"Candidatura approvata da {interaction.user}")
                except discord.Forbidden:
                    await rispondi(interaction, f"❌ Non posso assegnare {nome}. {ERRORE_GERARCHIA}")
                    await _segnala(self.bot, f"Non posso assegnare {nome} a {membro.mention}. {ERRORE_GERARCHIA}")
                    return
                esito, colore = f"✅ Approvata da {interaction.user.mention}", config.COLORE_SUCCESSO
                risposta = f"✅ Candidatura approvata: {membro.mention} ora ha il ruolo {nome}."
                dm = (
                    "Candidatura approvata",
                    "La tua candidatura è stata accettata e il ruolo ti è stato assegnato. "
                    "Ti diamo il benvenuto nello staff.",
                    "✅ Approvata",
                )
            else:
                esito, colore = f"❌ Rifiutata da {interaction.user.mention}", config.COLORE_ERRORE
                risposta = f"✅ Candidatura di {membro.mention} rifiutata."
                dm = (
                    "Candidatura non accettata",
                    "La tua candidatura non è stata accettata. Puoi continuare a partecipare ai raduni "
                    "e ripresentarla più avanti.",
                    "❌ Non accettata",
                )

            embed = messaggio.embeds[0]
            embed.color = colore
            embed.add_field(name="Esito", value=esito, inline=False)
            await messaggio.edit(embed=embed, view=None)
            dati = self.store.read()
            dati.pop(str(messaggio.id), None)
            self.store.write(dati)

        if dm:
            titolo, descrizione, stato = dm
            righe = [
                ("🛡️", "Ruolo", nome),
                ("📌", "Esito", stato),
                ("🏍️", "Server", guild.name),
                ("🆔", "ID Riferimento", f"`{messaggio.id}`"),
            ]
            if not await send_styled_dm(membro, titolo, descrizione, righe):
                risposta += "\n⚠️ Il messaggio privato non è arrivato: forse l'utente ha i DM chiusi."
        await rispondi(interaction, risposta)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Ruoli(bot))
