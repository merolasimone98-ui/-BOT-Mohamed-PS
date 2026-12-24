"""Test del sondaggio raduno con canali Discord finti: nessuna connessione reale."""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import discord

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import main  # noqa: E402
from cogs import canali_moto as cm  # noqa: E402
from cogs import sondaggi_raduno as sr  # noqa: E402
from utils import JsonStore  # noqa: E402

BOT_ID = 999


def errore(classe, status):
    return classe(MagicMock(status=status, reason="x"), "x")


class CanaleFinto(discord.abc.Messageable):
    def __init__(self, cid):
        self.id = cid
        self.mention = f"<#{cid}>"
        self.guild = MagicMock()
        self.inviati = []
        self.messaggi = {}
        self.send = AsyncMock(side_effect=self._send)
        self.errore_lettura = None
        self.permessi = discord.Permissions.all()

    async def _get_channel(self):
        return self

    def permissions_for(self, _):
        return self.permessi

    async def _send(self, content=None, *, embed=None, view=None, file=None, **_):
        mid = self.id * 10 + len(self.inviati) + 1
        msg = MagicMock(id=mid, content=content, embed=embed, view=view)
        msg.author.id = BOT_ID
        msg.embeds = [embed] if embed else []
        msg.edit, msg.delete, msg.pin = AsyncMock(), AsyncMock(), AsyncMock()
        self._allega(msg, file)
        msg.components = self._componenti(view)
        msg.fetch = AsyncMock(return_value=msg)

        async def edit(**kw):
            if "view" in kw:
                msg.components = self._componenti(kw["view"])
            if kw.get("attachments"):
                self._allega(msg, kw["attachments"][0])

        msg.edit.side_effect = edit
        self.inviati.append(msg)
        self.messaggi[mid] = msg
        return msg

    @staticmethod
    def _allega(msg, file):
        msg.attachments = []
        if file is not None:
            dati = file.fp.read()
            msg.attachments = [SimpleNamespace(filename=file.filename, read=AsyncMock(return_value=dati))]

    @staticmethod
    def _componenti(view):
        if view is None:
            return []
        return [SimpleNamespace(children=[SimpleNamespace(custom_id=c.custom_id) for c in view.children])]

    async def fetch_message(self, mid):
        if mid not in self.messaggi:
            raise errore(discord.NotFound, 404)
        return self.messaggi[mid]

    def get_partial_message(self, mid):
        return self.messaggi[mid]

    async def pins(self, **_):
        if self.errore_lettura:
            raise self.errore_lettura
        return
        yield

    async def history(self, **_):
        for msg in reversed(self.inviati):
            yield msg


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.canali = {c: CanaleFinto(c) for c in (config.CH_SONDAGGI, config.CH_RADUNI_DATE, config.CH_LOG)}
        self.sondaggi = self.canali[config.CH_SONDAGGI]
        self.raduni = self.canali[config.CH_RADUNI_DATE]
        self.log = self.canali[config.CH_LOG]
        self.cog = self.nuovo_cog("a.json")
        await self.cog.controlla()

    def nuovo_cog(self, nome):
        bot = MagicMock()
        bot.user.id = BOT_ID
        bot.get_channel.side_effect = self.canali.get
        cog = sr.SondaggiRaduno(bot)
        cog.store = JsonStore(str(self.tmp / nome), sr.STATO_INIZIALE)
        bot.get_cog.return_value = cog
        return cog

    def interazione(self, uid=1, mid=None):
        i = MagicMock()
        i.user = MagicMock(spec=discord.Member, id=uid)
        i.user.roles = [SimpleNamespace(id=config.RUOLO_PARTECIPANTI_RADUNI)]
        i.user.mention = f"<@{uid}>"
        i.message.id = mid
        i.client = self.cog.bot
        i.response.send_message, i.response.defer = AsyncMock(), AsyncMock()
        i.followup.send = AsyncMock()
        i.response.is_done.side_effect = lambda: bool(i.response.defer.await_count or i.response.send_message.await_count)
        return i

    async def crea(self, giorno="Sabato", ora="21:00", luogo="Porto"):
        i = self.interazione()
        await self.cog.sondaggio_raduno.callback(self.cog, i, giorno, ora, luogo)
        return i

    async def crea_id(self):
        await self.crea()
        return self.sondaggi.inviati[-1].id

    async def vota(self, uid, scelta, mid):
        i = self.interazione(uid, mid)
        await self.cog.vota(i, scelta)
        i.response.send_message.assert_awaited_once()
        self.assertTrue(i.response.send_message.await_args.kwargs["ephemeral"])
        return i.response.send_message.await_args.args[0]

    def stato(self, mid):
        return self.cog.store.read()["attivi"].get(str(mid))

    def scadi(self, mid):
        dati = self.cog.store.read()
        dati["attivi"][str(mid)]["end_timestamp"] = int(time.time()) - 1
        self.cog.store.write(dati)


class TestCreazione(Base):
    async def test_pubblica_e_salva(self):
        prima = int(time.time())
        i = await self.crea()
        msg = self.sondaggi.inviati[0]
        s = self.stato(msg.id)
        self.assertEqual((s["giorno"], s["ora"], s["luogo"], s["autore_id"]), ("Sabato", "21:00", "Porto", 1))
        self.assertEqual((s["message_id"], s["channel_id"]), (msg.id, config.CH_SONDAGGI))
        self.assertAlmostEqual(s["end_timestamp"], prima + 86400, delta=3)
        self.assertIn("tra 23 ore e 59 minuti", str(msg.embed.to_dict()))
        self.assertNotIn("<t:", str(msg.embed.to_dict()))
        self.assertEqual([b.custom_id for b in msg.view.children], ["mprs_voto_si", "mprs_voto_no"])
        self.assertTrue(msg.view.is_persistent())
        self.assertTrue(i.followup.send.await_args.kwargs["ephemeral"])

    async def test_duplicato_rifiutato(self):
        await self.crea()
        i = await self.crea(giorno=" sabato ")
        self.assertEqual(len(self.sondaggi.inviati), 1)
        self.assertIn("già", i.followup.send.await_args.args[0])

    async def test_canale_mancante_o_senza_permessi(self):
        self.sondaggi.permessi = discord.Permissions.none()
        i = await self.crea()
        self.assertEqual(self.sondaggi.inviati, [])
        self.assertTrue(i.followup.send.await_args.kwargs["ephemeral"])
        self.canali.pop(config.CH_SONDAGGI)
        self.cog.bot.fetch_channel = AsyncMock(side_effect=errore(discord.NotFound, 404))
        i = await self.crea()
        self.assertIn("❌", i.followup.send.await_args.args[0])


class TestVoto(Base):
    async def test_voto_unico_modificabile(self):
        mid = await self.crea_id()
        await self.vota(1, "si", mid)
        await self.vota(2, "si", mid)
        self.assertEqual(sr.conta(self.stato(mid)), (2, 0))
        await self.vota(1, "no", mid)
        self.assertEqual(sr.conta(self.stato(mid)), (1, 1))
        self.assertIn("già", await self.vota(1, "no", mid))
        self.assertEqual(sr.conta(self.stato(mid)), (1, 1))
        embed = self.sondaggi.inviati[0].edit.await_args.kwargs["embed"]
        self.assertIn("ci sarò 😀: **1**", str(embed.to_dict()))

    async def test_senza_ruolo_non_si_vota(self):
        mid = await self.crea_id()
        await self.vota(1, "si", mid)
        edit = self.sondaggi.inviati[0].edit
        prima, modifiche = self.stato(mid), edit.await_count
        for uid, scelta in ((1, "no"), (2, "si"), (2, "no")):
            i = self.interazione(uid, mid)
            i.user.roles = [SimpleNamespace(id=config.RUOLO_SONDAGGIO_RADUNO)]
            i.user.guild_permissions = discord.Permissions.all()  # nemmeno gli amministratori
            await self.cog.vota(i, scelta)
            chiamata = i.response.send_message.await_args
            self.assertTrue(chiamata.kwargs["ephemeral"])
            for atteso in ("<@&1585677023601365002>", "<#1581811735181009017>", config.ETICHETTA_RUOLO_RADUNI):
                self.assertIn(atteso, chiamata.args[0])
        self.assertEqual(self.stato(mid), prima)
        self.assertEqual(edit.await_count, modifiche)

    async def test_voto_dopo_scadenza_rifiutato(self):
        mid = await self.crea_id()
        self.scadi(mid)
        self.assertIn("chiuso", await self.vota(1, "si", mid))
        self.assertEqual(sr.conta(self.stato(mid)), (0, 0))

    async def test_sondaggio_sconosciuto(self):
        self.assertIn("chiuso", await self.vota(1, "si", 12345))


class TestChiusura(Base):
    async def chiudi(self, *voti):
        mid = await self.crea_id()
        for uid, v in enumerate(voti, 1):
            await self.vota(uid, v, mid)
        self.scadi(mid)
        await self.cog.controlla()
        return mid

    async def test_non_chiude_prima(self):
        mid = await self.crea_id()
        await self.cog.controlla()
        self.assertIsNotNone(self.stato(mid))
        self.sondaggi.inviati[0].delete.assert_not_awaited()

    async def test_vince_si(self):
        mid = await self.chiudi("si", "si", "no")
        self.sondaggi.inviati[0].delete.assert_awaited_once()
        self.assertEqual(len(self.sondaggi.inviati), 2)
        self.assertEqual(len(self.raduni.inviati), 1)
        testo = str(self.raduni.inviati[0].embed.to_dict())
        for atteso in ("Sabato", "21:00", "Porto", "**2**", "**1**"):
            self.assertIn(atteso, testo)
        self.assertIsNone(self.stato(mid))

    async def test_niente_annuncio_senza_maggioranza(self):
        for voti in ((), ("si", "no"), ("no",)):
            with self.subTest(voti=voti):
                prima = len(self.sondaggi.inviati)
                self.assertIsNone(self.stato(await self.chiudi(*voti)))
                self.assertEqual(len(self.sondaggi.inviati), prima + 2)
                self.assertEqual(self.raduni.inviati, [])

    async def test_messaggio_gia_eliminato(self):
        mid = await self.crea_id()
        self.sondaggi.inviati[0].delete.side_effect = errore(discord.NotFound, 404)
        self.scadi(mid)
        await self.cog.controlla()
        self.assertEqual(len(self.sondaggi.inviati), 2)
        self.assertIsNone(self.stato(mid))

    async def test_annuncio_fallito_si_riprende_senza_doppioni(self):
        self.raduni.send.side_effect = errore(discord.Forbidden, 403)
        mid = await self.chiudi("si")
        self.assertIsNotNone(self.stato(mid))
        self.raduni.send.side_effect = self.raduni._send
        await self.cog.controlla()
        self.assertEqual(len(self.sondaggi.inviati), 2)
        self.assertEqual(len(self.raduni.inviati), 1)
        self.assertIsNone(self.stato(mid))


class TestBackup(Base):
    async def test_ripristino_e_chiusura_dopo_riavvio(self):
        mid = await self.crea_id()
        await self.vota(1, "si", mid)
        self.assertEqual(len(self.log.inviati), 1)
        self.cog = self.nuovo_cog("vuoto.json")
        await self.cog.controlla()
        self.assertEqual(sr.conta(self.stato(mid)), (1, 0))
        self.scadi(mid)
        await self.cog.controlla()
        self.assertEqual(len(self.raduni.inviati), 1)

    async def test_errore_temporaneo_non_sovrascrive(self):
        mid = await self.crea_id()
        self.cog = self.nuovo_cog("vuoto.json")
        self.log.errore_lettura = errore(discord.HTTPException, 500)
        await self.cog.controlla()
        self.assertIn("poco", await self.vota(1, "si", mid))
        i = await self.crea(luogo="Altro")
        self.assertIn("poco", i.followup.send.await_args.args[0])
        self.log.errore_lettura = None
        await self.cog.controlla()
        self.assertIsNotNone(self.stato(mid))

    async def test_backup_eliminato_viene_ricreato(self):
        mid = await self.crea_id()
        self.log.inviati[0].edit.side_effect = errore(discord.NotFound, 404)
        await self.vota(1, "si", mid)
        self.assertEqual(len(self.log.inviati), 2)
        dati = json.loads(await self.log.inviati[1].attachments[0].read())
        self.assertEqual(dati["attivi"][str(mid)]["voti"], {"1": "si"})


class TestListaMembri(Base):
    async def lista(self, sondaggio_id=None):
        i = self.interazione()
        await self.cog.lista_membri_sondaggi.callback(self.cog, i, sondaggio_id)
        kw = i.response.send_message.await_args
        self.assertTrue(kw.kwargs["ephemeral"])
        return kw.kwargs.get("embed") or kw.args[0]

    async def chiudi(self, mid):
        self.scadi(mid)
        await self.cog.controlla()

    async def test_elenchi_separati_e_voto_cambiato(self):
        mid = await self.crea_id()
        for uid, v in ((11, "si"), (22, "no"), (33, "si"), (22, "si"), (11, "no")):
            await self.vota(uid, v, mid)
        campi = {f.name: f.value for f in (await self.lista()).fields}
        si = next(v for k, v in campi.items() if k.startswith("ci sarò 😀 (2)"))
        no = next(v for k, v in campi.items() if k.startswith("non ci sarò ☹️ (1)"))
        self.assertEqual(si, "1. <@22>\n2. <@33>")
        self.assertEqual(no, "1. <@11>")

    async def test_avvisi(self):
        self.assertIn("Non ci sono sondaggi", await self.lista())
        mid = await self.crea_id()
        self.assertIn("nessun voto", await self.lista())
        self.assertIn("non trovato", await self.lista("abc"))
        self.cog.pronto = False
        self.assertIn("poco", await self.lista(str(mid)))

    async def test_sondaggio_chiuso_resta_consultabile_dopo_riavvio(self):
        mid = await self.crea_id()
        await self.vota(11, "si", mid)
        await self.chiudi(mid)
        self.cog = self.nuovo_cog("vuoto.json")
        await self.cog.controlla()
        embed = await self.lista()
        self.assertIn("<@11>", str(embed.to_dict()))
        self.assertIn("Chiuso", embed.description)

    async def test_ultimo_per_default_e_scelta_esplicita(self):
        primo = await self.crea_id()
        await self.vota(11, "si", primo)
        await self.crea(giorno="Domenica")
        secondo = self.sondaggi.inviati[-1].id
        await self.vota(22, "si", secondo)
        self.assertIn("<@22>", str((await self.lista()).to_dict()))
        self.assertIn("<@11>", str((await self.lista(str(primo))).to_dict()))

    async def test_conserva_solo_gli_ultimi(self):
        ids = []
        for n in range(config.SONDAGGI_RECENTI + 2):
            await self.crea(giorno=f"Giorno {n}")
            ids.append(self.sondaggi.inviati[-1].id)
            await self.chiudi(ids[-1])
        self.assertEqual(set(self.cog.store.read()["recenti"]), {str(i) for i in ids[2:]})

    async def test_liste_enormi_entro_i_limiti(self):
        mid = await self.crea_id()
        dati = self.cog.store.read()
        s = dati["attivi"][str(mid)]
        s.update(giorno="g" * 100, ora="o" * 50, luogo="l" * 200)
        s["voti"] = {str(10**19 + n): ("si" if n % 2 else "no") for n in range(2000)}
        self.cog.store.write(dati)
        embed = await self.lista()
        self.assertLessEqual(len(embed), 6000)
        self.assertLessEqual(len(embed.fields), 25)
        self.assertTrue(all(len(f.value) <= 1024 for f in embed.fields))
        testo = str(embed.to_dict())
        self.assertIn("(1000)", testo)
        mostrati = testo.count("<@1")
        nascosti = sum(int(x) for x in re.findall(r"…e altri (\d+)", testo))
        self.assertEqual(mostrati + nascosti, 2000 + 1)  # +1: l'autore del sondaggio, <@1>

    async def test_autocomplete(self):
        await self.crea()
        await self.crea(giorno="Domenica", luogo="x" * 200)
        i = self.interazione()
        i.user = MagicMock(spec=discord.Member, guild_permissions=discord.Permissions.none())
        i.user.roles = [SimpleNamespace(id=config.RUOLO_LISTA_MEMBRI_SONDAGGI)]
        scelte = await self.cog.autocomplete_sondaggi(i, "")
        self.assertEqual([c.value for c in scelte], [str(m.id) for m in reversed(self.sondaggi.inviati)])
        self.assertTrue(all(len(c.name) <= 100 for c in scelte))
        self.assertEqual(len(await self.cog.autocomplete_sondaggi(i, "sabato")), 1)
        i.user.roles = []  # senza ruolo non deve vedere nulla nemmeno nei suggerimenti
        self.assertEqual(await self.cog.autocomplete_sondaggi(i, ""), [])


class TestPermessi(unittest.IsolatedAsyncioTestCase):
    async def test_ruolo_o_amministratore(self):
        def utente(ruolo, admin):
            u = MagicMock(spec=discord.Member)
            u.roles = [SimpleNamespace(id=ruolo)]
            u.guild_permissions = discord.Permissions(administrator=admin)
            return MagicMock(user=u)

        sondaggi, moto = 1585673423441363126, 1585678881279582378
        for comando, ruolo, altro, testo in (
            (sr.SondaggiRaduno.sondaggio_raduno, sondaggi, moto, "creare un sondaggio raduno"),
            (cm.CanaliMoto.invia_embed_moto, moto, sondaggi, "Embed dei canali moto"),
            (sr.SondaggiRaduno.lista_membri_sondaggi, 1585802428333297888, sondaggi, "chi ha votato"),
            (sr.SondaggiRaduno.chiudi_sondaggio_ora, 1585802942563221625, sondaggi, "chiudere"),
        ):
            controllo = comando.checks[-1]
            self.assertTrue(await controllo(utente(ruolo, False)))
            self.assertTrue(await controllo(utente(1, True)))
            with self.assertRaisesRegex(discord.app_commands.CheckFailure, testo):
                await controllo(utente(altro, False))


class TestScadenza(Base):
    def test_formato(self):
        for secondi, atteso in (
            (86399, "tra 23 ore e 59 minuti"),
            (86400, "tra 24 ore"),
            (3900, "tra 1 ora e 5 minuti"),
            (7260, "tra 2 ore e 1 minuto"),
            (3600, "tra 1 ora"),
            (3599, "tra 59 minuti"),
            (60, "tra 1 minuto"),
            (59.9, "tra 59 secondi"),
            (45, "tra 45 secondi"),
            (1, "tra 1 secondo"),
            (0.5, "in chiusura…"),
            (-5, "in chiusura…"),
        ):
            with self.subTest(secondi=secondi):
                self.assertEqual(sr.tempo_rimanente(1000, adesso=1000 - secondi), atteso)

    async def test_ciclo_modifica_solo_se_il_testo_cambia(self):
        mid = await self.crea_id()
        edit = self.sondaggi.inviati[0].edit
        fine = self.stato(mid)["end_timestamp"]
        with patch.object(sr.time, "time", return_value=fine - 7230):
            await self.cog.controlla()
            await self.cog.controlla()
        self.assertEqual(edit.await_count, 1)
        self.assertIn("tra 2 ore", str(edit.await_args.kwargs["embed"].to_dict()))
        with patch.object(sr.time, "time", return_value=fine - 7100):
            await self.cog.controlla()
        self.assertEqual(edit.await_count, 2)

    async def test_messaggio_eliminato_a_mano_non_viene_ritentato(self):
        mid = await self.crea_id()
        edit = self.sondaggi.inviati[0].edit
        edit.side_effect = errore(discord.NotFound, 404)
        fine = self.stato(mid)["end_timestamp"]
        for resto in (7200, 5000, 3000):
            with patch.object(sr.time, "time", return_value=fine - resto):
                await self.cog.controlla()
        self.assertEqual(edit.await_count, 1)

    async def test_intervallo_rapido_vicino_alla_scadenza(self):
        mid = await self.crea_id()
        fine = self.stato(mid)["end_timestamp"]
        self.assertEqual(self.cog.prossimo_intervallo(fine - 3600), config.INTERVALLO_CONTROLLO)
        self.assertEqual(self.cog.prossimo_intervallo(fine - 80), config.INTERVALLO_ULTIMO_MINUTO)


class TestCanaliMoto(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        for c in (config.CH_LE_VOSTRE_MOTO, config.CH_OFFICINA_ASSETTO):
            self.canali[c] = CanaleFinto(c)
        self.moto = self.canali[config.CH_LE_VOSTRE_MOTO]
        self.officina = self.canali[config.CH_OFFICINA_ASSETTO]
        self.cog_moto = cm.CanaliMoto(self.cog.bot)

    async def invia(self):
        i = self.interazione()
        await self.cog_moto.invia_embed_moto.callback(self.cog_moto, i)
        self.assertTrue(i.response.defer.await_args.kwargs["ephemeral"])
        self.assertTrue(i.followup.send.await_args.kwargs["ephemeral"])
        return i.followup.send.await_args.args[0]

    async def test_invia_poi_aggiorna_senza_duplicare(self):
        await self.invia()
        self.moto.inviati[0].pin.assert_awaited_once()
        await self.moto.send("messaggio successivo")
        testo = await self.invia()
        self.assertEqual(len(self.moto.inviati), 2)
        self.assertEqual(len(self.officina.inviati), 1)
        self.moto.inviati[0].edit.assert_awaited_once()
        self.assertEqual(testo.count("aggiornato"), 2)

    async def test_un_canale_in_errore_non_blocca_l_altro(self):
        self.moto.send.side_effect = errore(discord.Forbidden, 403)
        self.assertIn("❌", await self.invia())
        self.assertEqual(len(self.officina.inviati), 1)

    async def test_canale_mancante_e_permessi(self):
        self.canali.pop(config.CH_LE_VOSTRE_MOTO)
        self.cog.bot.fetch_channel = AsyncMock(side_effect=errore(discord.NotFound, 404))
        self.officina.permessi = discord.Permissions(view_channel=True, send_messages=True, embed_links=True)
        testo = await self.invia()
        self.assertEqual(testo.count("❌"), 2)
        # Senza cronologia non può sapere se l'Embed esiste già: non deve rischiare un doppione
        self.assertEqual(self.officina.inviati, [])

    def test_limiti_discord(self):
        for crea in (cm.embed_vostre_moto, cm.embed_officina):
            embed = crea()
            self.assertLessEqual(len(embed), 6000)
            self.assertLessEqual(len(embed.description), 4096)
            self.assertTrue(all(len(f.value) <= 1024 for f in embed.fields))


class TestServerAutorizzato(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.assertEqual(config.GUILD_CONSENTITO_ID, 1581800652072296574)
        self.assertEqual(config.GUILD_ID, config.GUILD_CONSENTITO_ID)
        self.bot = main.MohamedBot()
        self.log = CanaleFinto(config.CH_LOG)
        self.bot.get_channel = MagicMock(return_value=self.log)
        self.ok, self.altro, self.terzo = (self.guild(g) for g in (config.GUILD_CONSENTITO_ID, 1, 2))

    async def asyncTearDown(self):
        await self.bot.close()

    @staticmethod
    def guild(gid):
        g = MagicMock(id=gid, owner_id=5, member_count=3, leave=AsyncMock())
        g.name = f"Server {gid}"
        return g

    async def test_avvio_esce_dagli_altri_anche_se_uno_fallisce(self):
        self.altro.leave.side_effect = errore(discord.Forbidden, 403)
        with patch.object(main.MohamedBot, "guilds", [self.altro, self.ok, self.terzo]):
            await self.bot.on_ready()
        self.ok.leave.assert_not_awaited()
        self.altro.leave.assert_awaited_once()
        self.terzo.leave.assert_awaited_once()
        self.assertIn("fallit", str(self.log.inviati[0].embed.to_dict()))
        self.assertIn("Server 2", str(self.log.inviati[1].embed.to_dict()))

    async def test_ingresso(self):
        await self.bot.on_guild_join(self.ok)
        self.ok.leave.assert_not_awaited()
        self.bot.get_channel.return_value = None  # canale log non disponibile: esce comunque
        await self.bot.on_guild_join(self.altro)
        self.altro.leave.assert_awaited_once()

    async def test_comandi_e_pulsanti_solo_nel_server(self):
        for controllo in (self.bot.tree.interaction_check, sr.SondaggioRadunoView().interaction_check):
            for gid, atteso in ((config.GUILD_CONSENTITO_ID, True), (1, False), (None, False)):
                with self.subTest(gid=gid):
                    i = MagicMock(guild_id=gid)
                    i.response.is_done.return_value = False
                    i.response.send_message = AsyncMock()
                    self.assertIs(await controllo(i), atteso)
                    if atteso:
                        i.response.send_message.assert_not_awaited()
                    else:
                        self.assertTrue(i.response.send_message.await_args.kwargs["ephemeral"])


class TestAvvio(unittest.IsolatedAsyncioTestCase):
    async def test_setup_hook(self):
        bot = main.MohamedBot()
        bot.tree.sync = AsyncMock(return_value=[])
        with patch.object(sr.SondaggiRaduno, "cog_load", AsyncMock()):
            await bot.setup_hook()
        self.assertIsNotNone(bot.get_cog("SondaggiRaduno"))
        self.assertEqual(
            {type(v).__name__ for v in bot.persistent_views}, {"SondaggioRadunoView", "PannelloRuoliView"}
        )
        comandi = bot.tree.get_commands(guild=discord.Object(id=config.GUILD_ID))
        self.assertEqual({c.name for c in comandi}, {"sondaggio-raduno", "invia-embed-moto", "pannello_ruoli", "lista-membri-sondaggi", "chiudi-sondaggio-ora"})
        await bot.close()

    async def test_web_server(self):
        with patch.dict(os.environ, {"PORT": "18765"}):
            runner = await main.avvia_web_server()
        try:
            async with aiohttp.ClientSession() as s:
                for rotta in ("/", "/health"):
                    async with s.get(f"http://127.0.0.1:18765{rotta}") as r:
                        self.assertEqual(r.status, 200)
        finally:
            await runner.cleanup()


if __name__ == "__main__":
    unittest.main()
