"""Sondaggio raduno: voto di 24 ore, chiusura automatica, esito e annuncio."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import time
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands, tasks

import config
from utils import JsonStore, embed_base, ha_ruolo_o_admin, nel_server_autorizzato, rispondi, ruolo_o_admin

log = logging.getLogger("mohamed.sondaggi")

# "revisione" cresce a ogni modifica: all'avvio vince la copia (locale o backup) più recente.
# "recenti" conserva gli ultimi sondaggi chiusi, per /lista-membri-sondaggi.
STATO_INIZIALE: dict[str, Any] = {"attivi": {}, "recenti": {}, "revisione": 0}
FILE_BACKUP = "sondaggi_raduno_backup.json"
TESTO_BACKUP = "🗄️ **Backup sondaggi raduno** — aggiornato dal bot, non eliminare questo messaggio."
MSG_AVVIO = "⏳ Il bot sta recuperando i sondaggi salvati: riprova tra poco."


# ---------------------------------------------------------------- dati ed embed

def conta(sondaggio: dict[str, Any]) -> tuple[int, int]:
    """Voti (ci sarò, non ci sarò)."""
    voti = list(sondaggio["voti"].values())
    return voti.count("si"), voti.count("no")


def tempo_rimanente(end_timestamp: float, adesso: float | None = None) -> str:
    """Tempo alla scadenza: ore e minuti, oppure secondi nell'ultimo minuto."""
    resto = int(end_timestamp - (time.time() if adesso is None else adesso))
    if resto <= 0:
        return "in chiusura…"
    if resto < 60:
        return f"tra {resto} {'secondo' if resto == 1 else 'secondi'}"
    ore, minuti = resto // 3600, resto % 3600 // 60
    parti = []
    if ore:
        parti.append(f"{ore} {'ora' if ore == 1 else 'ore'}")
    if minuti:
        parti.append(f"{minuti} {'minuto' if minuti == 1 else 'minuti'}")
    return "tra " + " e ".join(parti)


def _dettagli(embed: discord.Embed, s: dict[str, Any]) -> None:
    embed.add_field(name="📅 Giorno", value=s["giorno"])
    embed.add_field(name="🕘 Ora", value=s["ora"])
    embed.add_field(name="📍 Luogo", value=s["luogo"], inline=False)


def _testo_voti(s: dict[str, Any]) -> str:
    si, no = conta(s)
    return f"ci sarò 😀: **{si}**\nnon ci sarò ☹️: **{no}**"


def embed_sondaggio(s: dict[str, Any]) -> discord.Embed:
    embed = embed_base(
        "📊 Sondaggio raduno: ci sarai?",
        f"Proposto da <@{s['autore_id']}>. Vota con i pulsanti qui sotto: puoi cambiare idea fino alla chiusura.",
        config.COLORE_INFO,
    )
    _dettagli(embed, s)
    embed.add_field(name="🗳️ Voti", value=_testo_voti(s), inline=False)
    embed.add_field(name="⏳ Scadenza", value=tempo_rimanente(s["end_timestamp"]), inline=False)
    return embed


def embed_esito(s: dict[str, Any]) -> discord.Embed:
    si, no = conta(s)
    if si > no:
        testo = f"🎉 Ha vinto **ci sarò 😀**! Il raduno si fa: i dettagli sono in <#{config.CH_RADUNI_DATE}>."
        colore = config.COLORE_SUCCESSO
    elif no > si:
        testo, colore = "😢 Ha vinto **non ci sarò ☹️**. Il raduno non si fa.", config.COLORE_ERRORE
    elif si == 0:
        testo, colore = "🦗 Non ha votato nessuno. Il raduno non si fa.", config.COLORE_PRINCIPALE
    else:
        testo, colore = "🤝 **Pareggio!** Senza maggioranza il raduno non si fa.", config.COLORE_PRINCIPALE
    embed = embed_base("🏁 Esito del sondaggio raduno", testo, colore)
    _dettagli(embed, s)
    embed.add_field(name="🗳️ Voti finali", value=_testo_voti(s), inline=False)
    return embed


def embed_annuncio(s: dict[str, Any]) -> discord.Embed:
    embed = embed_base(
        "🏍️🔥 RADUNO CONFERMATO! 🔥🏍️",
        "📣 La community ha votato e ha deciso: **il raduno si fa!** 🎉\n\n"
        f"Ci vediamo **{s['giorno']}** alle **{s['ora']}**, punto d'incontro **{s['luogo']}**.\n"
        "Scaldate i motori, lucidate le moto e portate gli amici! 🏁",
        config.COLORE_SUCCESSO,
    )
    _dettagli(embed, s)
    embed.add_field(name="🗳️ Come avete votato", value=_testo_voti(s), inline=False)
    embed.add_field(
        name="✅ Prima di partire",
        value="⏰ Arriva qualche minuto prima\n⛽ Controlla la moto\n🤝 Rispetta gli altri partecipanti",
        inline=False,
    )
    embed.add_field(name="🙋 Proposto da", value=f"<@{s['autore_id']}>", inline=False)
    return embed


def _blocchi_votanti(votanti: list[str]) -> list[str]:
    """Elenco numerato diviso in blocchi da 1024 caratteri (limite di un campo), massimo 3."""
    blocchi = [""]
    for n, uid in enumerate(votanti, 1):
        riga = f"{n}. <@{uid}>"
        # 40 caratteri di margine per la riga finale "…e altri N"
        if len(blocchi[-1]) + len(riga) + 1 > (984 if len(blocchi) < 3 else 500):
            if len(blocchi) == 3:
                blocchi[-1] += f"\n…e altri {len(votanti) - n + 1}"
                break
            blocchi.append("")
        blocchi[-1] += ("\n" if blocchi[-1] else "") + riga
    return blocchi


def embed_votanti(s: dict[str, Any]) -> discord.Embed:
    aperto = time.time() < s["end_timestamp"]
    stato = f"🟢 Aperto, si chiude {tempo_rimanente(s['end_timestamp'])}." if aperto else "🔒 Chiuso."
    embed = embed_base("🗳️ Chi ha votato", f"{stato} Proposto da <@{s['autore_id']}>.", config.COLORE_INFO)
    _dettagli(embed, s)
    for scelta, nome in (("si", "ci sarò 😀"), ("no", "non ci sarò ☹️")):
        votanti = [uid for uid, voto in s["voti"].items() if voto == scelta]
        for i, blocco in enumerate(_blocchi_votanti(votanti)):
            titolo = f"{nome} ({len(votanti)})" if i == 0 else f"{nome} (continua)"
            embed.add_field(name=titolo, value=blocco or "Nessuno", inline=False)
    return embed


# ---------------------------------------------------------------- pulsanti

class SondaggioRadunoView(discord.ui.View):
    """View persistente unica: il sondaggio si ricava da interaction.message.id."""

    def __init__(self) -> None:
        super().__init__(timeout=None)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        # Il check del CommandTree non copre i pulsanti.
        return await nel_server_autorizzato(interaction)

    @staticmethod
    async def _vota(interaction: discord.Interaction, scelta: str) -> None:
        cog = interaction.client.get_cog("SondaggiRaduno")
        if cog is None:
            await rispondi(interaction, MSG_AVVIO)
            return
        await cog.vota(interaction, scelta)

    @discord.ui.button(label="ci sarò", emoji="😀", style=discord.ButtonStyle.success, custom_id="mprs_voto_si")
    async def si(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self._vota(interaction, "si")

    @discord.ui.button(label="non ci sarò", emoji="☹️", style=discord.ButtonStyle.danger, custom_id="mprs_voto_no")
    async def no(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self._vota(interaction, "no")

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        log.error("Errore nel pulsante %s", item, exc_info=error)
        try:
            await rispondi(interaction, "❌ Si è verificato un errore: riprova tra poco.")
        except discord.HTTPException:
            pass


# ---------------------------------------------------------------- cog

class SondaggiRaduno(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = JsonStore("sondaggi_raduno.json", STATO_INIZIALE)
        self.pronto = False  # diventa True quando lo stato è stato recuperato
        self._msg_backup: Any = None
        self._revisione_backup = -1
        self._lock_backup = asyncio.Lock()
        self._lock_messaggi = asyncio.Lock()
        # Ultimo (voti, scadenza) mostrato per sondaggio; None se il messaggio non esiste più
        self._mostrati: dict[str, tuple[tuple[int, int], str] | None] = {}

    async def cog_load(self) -> None:
        self.store.inizializza()
        self.ciclo.start()

    async def cog_unload(self) -> None:
        self.ciclo.cancel()

    async def _canale(self, canale_id: int) -> Any:
        return self.bot.get_channel(canale_id) or await self.bot.fetch_channel(canale_id)

    def _salva(self, dati: dict[str, Any]) -> None:
        """Da chiamare con store.lock acquisito."""
        dati["revisione"] += 1
        self.store.write(dati)

    # ------------------------------------------------------------ comando

    @app_commands.command(name="sondaggio-raduno", description="Crea un sondaggio di 24h per un raduno")
    @app_commands.describe(
        giorno="Giorno del raduno (es. Sabato 27/12)",
        ora="Ora del raduno (es. 21:00)",
        luogo="Dove ci si deve incontrare",
    )
    @app_commands.guild_only()
    @ruolo_o_admin([config.RUOLO_SONDAGGIO_RADUNO], "❌ Non hai il permesso di creare un sondaggio raduno.")
    async def sondaggio_raduno(
        self,
        interaction: discord.Interaction,
        giorno: app_commands.Range[str, 1, 100],
        ora: app_commands.Range[str, 1, 50],
        luogo: app_commands.Range[str, 1, 200],
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        if not self.pronto:
            await rispondi(interaction, MSG_AVVIO)
            return
        giorno, ora, luogo = giorno.strip(), ora.strip(), luogo.strip()
        if not (giorno and ora and luogo):
            await rispondi(interaction, "❌ Giorno, ora e luogo non possono essere vuoti.")
            return

        try:
            canale = await self._canale(config.CH_SONDAGGI)
        except discord.HTTPException:
            canale = None
        if not isinstance(canale, discord.abc.Messageable):
            await rispondi(interaction, "❌ Canale sondaggi non trovato o non accessibile al bot.")
            return
        permessi = canale.permissions_for(canale.guild.me)
        if not (permessi.view_channel and permessi.send_messages and permessi.embed_links):
            await rispondi(
                interaction,
                f"❌ In {canale.mention} mi servono i permessi: Vedere il canale, Inviare messaggi, Incorporare link.",
            )
            return

        chiave = (giorno.casefold(), ora.casefold(), luogo.casefold())
        # Il lock resta acquisito fino al salvataggio: niente duplicati da comandi simultanei
        # e un voto immediato trova già il sondaggio registrato.
        async with self.store.lock:
            dati = self.store.read()
            if any(
                (s["giorno"].casefold(), s["ora"].casefold(), s["luogo"].casefold()) == chiave
                for s in dati["attivi"].values()
            ):
                await rispondi(interaction, "⚠️ C'è già un sondaggio attivo con stesso giorno, ora e luogo.")
                return
            sondaggio = {
                "giorno": giorno,
                "ora": ora,
                "luogo": luogo,
                "autore_id": interaction.user.id,
                "channel_id": canale.id,
                "end_timestamp": int(time.time()) + config.DURATA_SONDAGGIO,
                "voti": {},
            }
            try:
                messaggio = await canale.send(embed=embed_sondaggio(sondaggio), view=SondaggioRadunoView())
            except discord.HTTPException as exc:
                log.warning("Pubblicazione del sondaggio fallita: %s", exc)
                await rispondi(interaction, f"❌ Non riesco a pubblicare il sondaggio in {canale.mention}.")
                return
            sondaggio["message_id"] = messaggio.id
            dati["attivi"][str(messaggio.id)] = sondaggio
            self._salva(dati)
            self._mostrati[str(messaggio.id)] = (conta(sondaggio), tempo_rimanente(sondaggio["end_timestamp"]))

        await rispondi(
            interaction,
            f"✅ Sondaggio pubblicato in {canale.mention}. Si chiude {tempo_rimanente(sondaggio['end_timestamp'])}.",
        )
        await self.backup()

    def _consultabili(self) -> dict[str, dict[str, Any]]:
        """Sondaggi attivi e recenti, dal più nuovo (gli ID di Discord crescono nel tempo)."""
        dati = self.store.read()
        tutti = {**dati["recenti"], **dati["attivi"]}
        return dict(sorted(tutti.items(), key=lambda voce: int(voce[0]), reverse=True))

    @app_commands.command(
        name="lista-membri-sondaggi", description="Mostra chi ha votato ci sarò o non ci sarò in un sondaggio"
    )
    @app_commands.describe(sondaggio_id="Sondaggio da consultare (se vuoto, l'ultimo)")
    @app_commands.guild_only()
    @ruolo_o_admin([config.RUOLO_LISTA_MEMBRI_SONDAGGI], "❌ Non hai il permesso di vedere chi ha votato.")
    async def lista_membri_sondaggi(self, interaction: discord.Interaction, sondaggio_id: str | None = None) -> None:
        if not self.pronto:
            await rispondi(interaction, MSG_AVVIO)
            return
        async with self.store.lock:
            sondaggi = self._consultabili()
        if not sondaggi:
            await rispondi(interaction, "ℹ️ Non ci sono sondaggi da consultare.")
            return
        sondaggio = sondaggi.get(sondaggio_id.strip()) if sondaggio_id else next(iter(sondaggi.values()))
        if sondaggio is None:
            await rispondi(interaction, "❌ Sondaggio non trovato: scegline uno dai suggerimenti del comando.")
            return
        if not sondaggio["voti"]:
            await rispondi(
                interaction, f"ℹ️ Il sondaggio per **{sondaggio['giorno']}** alle **{sondaggio['ora']}** non ha nessun voto."
            )
            return
        await interaction.response.send_message(embed=embed_votanti(sondaggio), ephemeral=True)

    @lista_membri_sondaggi.autocomplete("sondaggio_id")
    async def autocomplete_sondaggi(
        self, interaction: discord.Interaction, testo: str
    ) -> list[app_commands.Choice[str]]:
        # Discord chiede i suggerimenti senza passare dal controllo del ruolo del comando.
        if not self.pronto or not ha_ruolo_o_admin(interaction.user, [config.RUOLO_LISTA_MEMBRI_SONDAGGI]):
            return []
        scelte = []
        for poll_id, s in self._consultabili().items():
            icona = "🟢" if time.time() < s["end_timestamp"] else "🔒"
            nome = f"{icona} {s['giorno']}, {s['ora']} · {s['luogo']}"
            if testo.casefold() in nome.casefold() or testo == poll_id:
                scelte.append(app_commands.Choice(name=nome if len(nome) <= 100 else nome[:99] + "…", value=poll_id))
        return scelte[:25]

    # ------------------------------------------------------------ voto

    async def vota(self, interaction: discord.Interaction, scelta: str) -> None:
        if not self.pronto:
            await rispondi(interaction, MSG_AVVIO)
            return
        poll_id, utente = str(interaction.message.id), str(interaction.user.id)
        etichetta = "ci sarò 😀" if scelta == "si" else "non ci sarò ☹️"

        async with self.store.lock:
            dati = self.store.read()
            sondaggio = dati["attivi"].get(poll_id)
            if sondaggio is None or time.time() >= sondaggio["end_timestamp"]:
                esito, precedente = "chiuso", None
            else:
                precedente = sondaggio["voti"].get(utente)
                esito = "uguale" if precedente == scelta else "ok"
                if esito == "ok":
                    sondaggio["voti"][utente] = scelta
                    self._salva(dati)

        if esito == "chiuso":
            await rispondi(interaction, "⌛ Questo sondaggio è chiuso: non si può più votare.")
            return
        if esito == "uguale":
            await rispondi(interaction, f"⚠️ Hai già votato **{etichetta}**.")
            return
        try:
            verbo = "Voto spostato su" if precedente else "Voto registrato:"
            await rispondi(interaction, f"✅ {verbo} **{etichetta}**.")
        finally:
            await self._aggiorna_messaggio(poll_id)
            await self.backup()

    async def _aggiorna_messaggio(self, poll_id: str) -> None:
        """Aggiorna voti e scadenza, solo se il testo mostrato cambia.

        I voti ravvicinati si fondono in un'unica modifica, per rispettare i limiti di Discord.
        """
        async with self._lock_messaggi:
            sondaggio = self.store.read()["attivi"].get(poll_id)
            if sondaggio is None or "eliminato" in sondaggio.get("passi_fatti", []):
                return
            nuovo = (conta(sondaggio), tempo_rimanente(sondaggio["end_timestamp"]))
            if poll_id in self._mostrati and self._mostrati[poll_id] in (None, nuovo):
                return
            try:
                canale = await self._canale(sondaggio["channel_id"])
                await canale.get_partial_message(int(poll_id)).edit(embed=embed_sondaggio(sondaggio))
                self._mostrati[poll_id] = nuovo
            except discord.NotFound:
                self._mostrati[poll_id] = None
                log.warning("Messaggio del sondaggio %s eliminato a mano: l'esito uscirà comunque", poll_id)
            except discord.HTTPException as exc:
                log.warning("Messaggio del sondaggio %s non aggiornato: %s", poll_id, exc)

    # ------------------------------------------------------------ chiusura

    @tasks.loop(seconds=config.INTERVALLO_CONTROLLO)
    async def ciclo(self) -> None:
        try:
            await self.controlla()
        except Exception:  # il ciclo non deve mai fermarsi
            log.exception("Errore nel controllo dei sondaggi")
        intervallo = self.prossimo_intervallo(time.time())
        if intervallo != self.ciclo.seconds:
            self.ciclo.change_interval(seconds=intervallo)

    @ciclo.before_loop
    async def _attendi_connessione(self) -> None:
        await self.bot.wait_until_ready()

    def prossimo_intervallo(self, adesso: float) -> int:
        """Rapido se un sondaggio entra nell'ultimo minuto prima del prossimo giro normale."""
        soglia = 60 + config.INTERVALLO_CONTROLLO
        if any(0 < s["end_timestamp"] - adesso < soglia for s in self.store.read()["attivi"].values()):
            return config.INTERVALLO_ULTIMO_MINUTO
        return config.INTERVALLO_CONTROLLO

    async def controlla(self) -> None:
        """Un giro: recupera lo stato se serve, aggiorna le scadenze, chiude, riallinea il backup."""
        if not self.pronto:
            await self._ripristina()
            if not self.pronto:
                return
        for poll_id, sondaggio in self.store.read()["attivi"].items():
            if time.time() < sondaggio["end_timestamp"]:
                await self._aggiorna_messaggio(poll_id)
                continue
            try:
                await self._chiudi(poll_id, sondaggio)
            except discord.HTTPException as exc:
                log.warning("Chiusura del sondaggio %s incompleta, riprovo al prossimo giro: %s", poll_id, exc)
            except Exception:
                log.exception("Errore nella chiusura del sondaggio %s", poll_id)
        await self.backup()

    async def _chiudi(self, poll_id: str, sondaggio: dict[str, Any]) -> None:
        # I voti sono congelati: vota() rifiuta tutto dopo la scadenza.
        fatti = sondaggio.get("passi_fatti", [])
        canale = await self._canale(sondaggio["channel_id"])

        if "eliminato" not in fatti:
            try:
                await canale.get_partial_message(int(poll_id)).delete()
            except (discord.NotFound, discord.Forbidden) as exc:
                log.warning("Messaggio del sondaggio %s non eliminabile: %s", poll_id, exc)
            await self._segna(poll_id, "eliminato")
        if "esito" not in fatti:
            await canale.send(embed=embed_esito(sondaggio))
            await self._segna(poll_id, "esito")
        si, no = conta(sondaggio)
        if si > no:
            raduni = await self._canale(config.CH_RADUNI_DATE)
            await raduni.send(embed=embed_annuncio(sondaggio))

        async with self.store.lock:
            dati = self.store.read()
            chiuso = dati["attivi"].pop(poll_id)
            chiuso.pop("passi_fatti", None)
            dati["recenti"][poll_id] = chiuso
            for vecchio in sorted(dati["recenti"], key=int)[: -config.SONDAGGI_RECENTI]:
                del dati["recenti"][vecchio]
            self._salva(dati)
        self._mostrati.pop(poll_id, None)
        log.info("Sondaggio %s chiuso: %d a %d", poll_id, si, no)

    async def _segna(self, poll_id: str, passo: str) -> None:
        async with self.store.lock:
            dati = self.store.read()
            dati["attivi"][poll_id].setdefault("passi_fatti", []).append(passo)
            self._salva(dati)

    # ------------------------------------------------------------ backup su Discord

    async def _cerca_backup(self, canale: Any) -> Any:
        def valido(m: discord.Message) -> bool:
            return m.author.id == self.bot.user.id and any(a.filename == FILE_BACKUP for a in m.attachments)

        async for messaggio in canale.pins():
            if valido(messaggio):
                return messaggio
        async for messaggio in canale.history(limit=2000):
            if valido(messaggio):
                return messaggio
        return None

    async def _ripristina(self) -> None:
        try:
            canale = await self._canale(config.CH_LOG)
            messaggio = await self._cerca_backup(canale)
            grezzo = await messaggio.attachments[0].read() if messaggio else None
        except (discord.Forbidden, discord.NotFound) as exc:
            log.error("Canale log non accessibile: i sondaggi NON sopravvivranno ai riavvii di Render (%s)", exc)
            self.pronto = True
            return
        except discord.HTTPException as exc:
            log.warning("Recupero del backup fallito, riprovo al prossimo giro: %s", exc)
            return

        if messaggio is not None:
            self._msg_backup = messaggio
            try:
                copia = json.loads(grezzo)
                revisione = int(copia["revisione"])
                attivi = dict(copia["attivi"])
                recenti = dict(copia.get("recenti", {}))  # assente nei backup più vecchi
            except (ValueError, KeyError, TypeError) as exc:
                log.error("Backup illeggibile, uso il file locale: %s", exc)
            else:
                self._revisione_backup = revisione
                async with self.store.lock:
                    if revisione > self.store.read()["revisione"]:
                        self.store.write({"attivi": attivi, "recenti": recenti, "revisione": revisione})
                        log.info("Recuperati %d sondaggi dal backup", len(attivi))
        self.pronto = True

    async def backup(self) -> None:
        """Copia lo stato nel canale log. Se è già aggiornato non fa nulla; se fallisce riprova il ciclo."""
        async with self._lock_backup:
            dati = self.store.read()
            if dati["revisione"] == 0 or dati["revisione"] == self._revisione_backup:
                return
            contenuto = json.dumps(dati, ensure_ascii=False).encode()

            def allegato() -> discord.File:
                return discord.File(io.BytesIO(contenuto), filename=FILE_BACKUP)

            try:
                if self._msg_backup is not None:
                    try:
                        await self._msg_backup.edit(attachments=[allegato()])
                    except discord.NotFound:
                        self._msg_backup = None
                if self._msg_backup is None:
                    canale = await self._canale(config.CH_LOG)
                    self._msg_backup = await canale.send(content=TESTO_BACKUP, file=allegato())
                    try:
                        await self._msg_backup.pin()
                    except discord.HTTPException as exc:
                        log.warning("Backup non fissato (manca il permesso di fissare messaggi?): %s", exc)
                self._revisione_backup = dati["revisione"]
            except discord.HTTPException as exc:
                log.warning("Backup non aggiornato, riprovo al prossimo giro: %s", exc)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SondaggiRaduno(bot))
