"""Test di /chiudi-sondaggio-ora, dell'interpretazione delle date e del promemoria pre-raduno."""

from __future__ import annotations

import asyncio
import time
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import discord

from test_sondaggi_raduno import Base, errore

import config
from cogs import sondaggi_raduno as sr
from utils.data_raduno import interpreta_raduno

ROMA = ZoneInfo("Europe/Rome")


def ts(*a):
    return int(datetime(*a, tzinfo=ROMA).timestamp())


class TestInterpretaRaduno(unittest.TestCase):
    RIF = ts(2026, 12, 25, 15, 0)  # venerdì

    def test_formati_riconosciuti(self):
        for giorno, ora, atteso in (
            ("Sabato", "21:00", ts(2026, 12, 26, 21, 0)),
            ("venerdì", "21:00", ts(2026, 12, 25, 21, 0)),
            ("venerdì", "14:00", ts(2027, 1, 1, 14, 0)),
            ("oggi", "ore 18", ts(2026, 12, 25, 18, 0)),
            ("Domani", "21.30", ts(2026, 12, 26, 21, 30)),
            ("dopodomani", "alle 9", ts(2026, 12, 27, 9, 0)),
            ("27/12", "21h15", ts(2026, 12, 27, 21, 15)),
            ("Domenica 27/12", "21:00", ts(2026, 12, 27, 21, 0)),
            ("domenica, 27 dicembre 2026", "21:00", ts(2026, 12, 27, 21, 0)),
            ("il 1° gennaio", "10:00", ts(2027, 1, 1, 10, 0)),
            ("3-1-27", "10:00", ts(2027, 1, 3, 10, 0)),
        ):
            with self.subTest(giorno=giorno, ora=ora):
                self.assertEqual(interpreta_raduno(giorno, ora, self.RIF), atteso)

    def test_ora_legale(self):
        self.assertEqual(
            interpreta_raduno("10/7", "21:00", ts(2026, 7, 1, 12, 0)),
            int(datetime.fromisoformat("2026-07-10T19:00:00+00:00").timestamp()),
        )

    def test_casi_non_sicuri(self):
        for giorno, ora in (
            ("sabato prossimo", "21:00"), ("Sabato 27/12", "21:00"), ("20/12", "21:00"), ("31/2", "21:00"),
            ("27/13", "21:00"), ("27/12/2025", "21:00"), ("oggi", "10:00"), ("boh", "21:00"), ("", "21:00"),
            ("Sabato", "sera"), ("Sabato", "25:00"), ("Sabato", "21:75"), ("Sabato", "9 di sera"), ("27/12/2099", "21:00"),
        ):
            with self.subTest(giorno=giorno, ora=ora):
                self.assertIsNone(interpreta_raduno(giorno, ora, self.RIF))


class BasePromemoria(Base):
    async def confermato(self, giorno="dopodomani", ora="21:00"):
        """Crea un sondaggio vinto dal sì e lo fa scadere."""
        await self.crea(giorno=giorno, ora=ora)
        mid = self.sondaggi.inviati[-1].id
        await self.vota(1, "si", mid)
        self.scadi(mid)
        await self.cog.controlla()
        return mid

    def promemoria(self):
        return self.cog.store.read()["promemoria"]

    async def al_tempo(self, istante):
        with patch.object(sr.time, "time", return_value=istante):
            await self.cog.controlla()

    async def comando(self, sondaggio_id=None):
        i = self.interazione(7)
        await self.cog.chiudi_sondaggio_ora.callback(self.cog, i, sondaggio_id)
        self.assertTrue(i.followup.send.await_args.kwargs["ephemeral"])
        return i.followup.send.await_args.args[0]


class TestPromemoria(BasePromemoria):
    async def test_inviato_una_volta_due_ore_prima(self):
        mid = await self.confermato()
        inizio = self.promemoria()[str(mid)]["raduno_timestamp"]
        await self.al_tempo(inizio - 7230)
        self.assertEqual(len(self.raduni.inviati), 1)  # solo l'annuncio
        await self.al_tempo(inizio - 7200)
        await self.al_tempo(inizio - 7100)
        self.assertEqual(len(self.raduni.inviati), 2)
        msg = self.raduni.inviati[1]
        self.assertEqual(msg.content, "<@&1585677023601365002>")
        self.assertIn(f"<t:{inizio}:R>", str(msg.embed.to_dict()))
        self.assertIn("Porto", str(msg.embed.to_dict()))
        menzioni = self.raduni.send.await_args.kwargs["allowed_mentions"]
        self.assertEqual([r.id for r in menzioni.roles], [config.RUOLO_PARTECIPANTI_RADUNI])
        self.assertFalse(menzioni.everyone)
        self.assertEqual(self.promemoria(), {})

    async def test_sopravvive_al_riavvio(self):
        mid = await self.confermato()
        inizio = self.promemoria()[str(mid)]["raduno_timestamp"]
        self.cog = self.nuovo_cog("vuoto.json")
        await self.al_tempo(inizio - 3600)
        self.assertEqual(len(self.raduni.inviati), 2)
        self.cog = self.nuovo_cog("vuoto2.json")
        await self.al_tempo(inizio - 3500)
        self.assertEqual(len(self.raduni.inviati), 2)

    async def test_raduno_gia_passato(self):
        mid = await self.confermato()
        await self.al_tempo(self.promemoria()[str(mid)]["raduno_timestamp"] + 1)
        self.assertEqual(len(self.raduni.inviati), 1)
        self.assertEqual(self.promemoria(), {})

    async def test_invio_fallito_riprova(self):
        mid = await self.confermato()
        inizio = self.promemoria()[str(mid)]["raduno_timestamp"]
        self.raduni.send.side_effect = errore(discord.Forbidden, 403)
        await self.al_tempo(inizio - 7000)
        self.assertEqual(len(self.promemoria()), 1)
        self.raduni.send.side_effect = self.raduni._send
        await self.al_tempo(inizio - 6900)
        self.assertEqual(len(self.raduni.inviati), 2)

    async def test_data_non_capita(self):
        mid = await self.confermato(giorno="quando capita")
        self.assertIsNone(self.stato(mid))
        self.assertEqual(len(self.raduni.inviati), 1)
        self.assertEqual(self.promemoria(), {})
        self.assertTrue(any(m.embed and "promemoria" in str(m.embed.to_dict()) for m in self.log.inviati))

    async def test_nessun_promemoria_senza_maggioranza(self):
        mid = await self.crea_id()
        self.scadi(mid)
        await self.cog.controlla()
        self.assertEqual(self.promemoria(), {})

    async def test_creazione_mostra_la_data_capita(self):
        i = await self.crea(giorno="dopodomani")
        self.assertRegex(i.followup.send.await_args.args[0], r"<t:\d+:F>")
        i = await self.crea(giorno="quando capita")
        self.assertIn("⚠️", i.followup.send.await_args.args[0])


class TestChiudiOra(BasePromemoria):
    async def test_chiude_il_piu_recente(self):
        primo = await self.crea_id()
        await self.crea(giorno="dopodomani")
        secondo = self.sondaggi.inviati[-1].id
        await self.vota(1, "si", secondo)
        testo = await self.comando()
        self.assertIn("✅", testo)
        self.assertIsNone(self.stato(secondo))
        self.assertIsNotNone(self.stato(primo))
        self.sondaggi.messaggi[secondo].delete.assert_awaited_once()
        self.assertEqual(len(self.sondaggi.inviati), 3)
        self.assertEqual(len(self.raduni.inviati), 1)
        self.assertIn(str(secondo), self.promemoria())
        self.assertIn("chiuso", await self.vota(2, "si", secondo))

    async def test_scelta_esplicita_e_avvisi(self):
        self.assertIn("Non ci sono sondaggi attivi", await self.comando())
        primo = await self.crea_id()
        await self.crea(giorno="dopodomani")
        self.assertIn("non trovato", await self.comando("123"))
        await self.comando(str(primo))
        self.assertIsNone(self.stato(primo))
        self.assertIn("non trovato", await self.comando(str(primo)))

    async def test_comando_e_ciclo_insieme_non_duplicano(self):
        mid = await self.crea_id()
        await self.vota(1, "si", mid)

        async def lento(*a, **k):
            await asyncio.sleep(0.01)
            return await self.sondaggi._send(*a, **k)

        self.sondaggi.send.side_effect = lento
        await asyncio.gather(self.comando(), self.cog.controlla(), self.comando(), self.cog.controlla())
        self.assertEqual(len(self.sondaggi.inviati), 2)
        self.assertEqual(len(self.raduni.inviati), 1)

    async def test_errore_a_meta_viene_completato_dal_ciclo(self):
        mid = await self.crea_id()
        await self.vota(1, "si", mid)
        self.raduni.send.side_effect = errore(discord.Forbidden, 403)
        self.assertIn("⚠️", await self.comando())
        self.raduni.send.side_effect = self.raduni._send
        await self.cog.controlla()
        self.assertEqual((len(self.sondaggi.inviati), len(self.raduni.inviati)), (2, 1))
        self.assertIsNone(self.stato(mid))

    async def test_autocomplete_solo_attivi(self):
        chiuso = await self.crea_id()
        await self.comando(str(chiuso))
        await self.crea(giorno="dopodomani")
        i = self.interazione()
        i.user = MagicMock(spec=discord.Member, guild_permissions=discord.Permissions.none())
        i.user.roles = [SimpleNamespace(id=config.RUOLO_CHIUDI_SONDAGGIO_ORA)]
        scelte = await self.cog.autocomplete_attivi(i, "")
        self.assertEqual([c.value for c in scelte], [str(self.sondaggi.inviati[-1].id)])
        i.user.roles = []
        self.assertEqual(await self.cog.autocomplete_attivi(i, ""), [])


if __name__ == "__main__":
    unittest.main()
