"""Test del sondaggio raduno con canali Discord finti: nessuna connessione reale."""

from __future__ import annotations

import json
import os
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
        msg.edit, msg.delete, msg.pin = AsyncMock(), AsyncMock(), AsyncMock()
        self._allega(msg, file)

        async def edit(**kw):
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
        i.user.id = uid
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
        self.assertIn(f"<t:{s['end_timestamp']}:R>", str(msg.embed.to_dict()))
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


class TestAvvio(unittest.IsolatedAsyncioTestCase):
    async def test_setup_hook(self):
        bot = main.MohamedBot()
        bot.tree.sync = AsyncMock(return_value=[])
        with patch.object(sr.SondaggiRaduno, "cog_load", AsyncMock()):
            await bot.setup_hook()
        self.assertIsNotNone(bot.get_cog("SondaggiRaduno"))
        self.assertIn("SondaggioRadunoView", [type(v).__name__ for v in bot.persistent_views])
        comandi = bot.tree.get_commands(guild=discord.Object(id=config.GUILD_ID))
        self.assertEqual([c.name for c in comandi], ["sondaggio-raduno"])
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
