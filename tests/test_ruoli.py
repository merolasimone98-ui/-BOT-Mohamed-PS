"""Test del pannello ruoli, delle candidature e del ruolo raduni."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from test_sondaggi_raduno import Base, CanaleFinto, errore

import config
import main
from cogs import ruoli as ru
from utils import JsonStore

ALTO_STAFF = config.RUOLI["presidente"]


class BaseRuoli(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.pannello = self.canali[config.CH_PANNELLO_RUOLI] = CanaleFinto(config.CH_PANNELLO_RUOLI)
        self.staff = self.canali[config.CH_COORD_STAFF] = CanaleFinto(config.CH_COORD_STAFF)
        self.bot = self.cog.bot
        self.ruoli_server = {
            rid: SimpleNamespace(id=rid, mention=f"<@&{rid}>")
            for rid in (*config.RUOLI.values(), config.RUOLO_PARTECIPANTI_RADUNI)
        }
        self.membri = {}
        self.guild = MagicMock(id=config.GUILD_ID)
        self.guild.name = "Server"
        self.guild.get_role.side_effect = self.ruoli_server.get
        self.guild.get_member.side_effect = self.membri.get
        self.guild.fetch_member = AsyncMock(side_effect=errore(discord.NotFound, 404))
        self.cog_ruoli = self.nuovo_cog_ruoli("cand.json")
        ru._ultimi_click.clear()

    def nuovo_cog_ruoli(self, nome):
        cog = ru.Ruoli(self.bot)
        cog.store = JsonStore(str(self.tmp / nome), {})
        self.bot.get_cog.return_value = cog
        return cog

    def membro(self, uid, *ruoli, admin=False):
        m = MagicMock(spec=discord.Member, id=uid, mention=f"<@{uid}>")
        m.roles = [self.ruoli_server[r] for r in ruoli]
        m.guild_permissions = discord.Permissions(administrator=admin)
        m.display_avatar.url = "https://example.com/a.png"
        m.add_roles, m.remove_roles, m.send = AsyncMock(), AsyncMock(), AsyncMock()
        self.membri[uid] = m
        return m

    def click(self, membro, messaggio=None):
        i = self.interazione(membro.id)
        i.user, i.guild, i.guild_id, i.message = membro, self.guild, config.GUILD_ID, messaggio
        i.response.send_modal = AsyncMock()
        return i

    def risposta(self, i):
        chiamata = i.followup.send.await_args or i.response.send_message.await_args
        self.assertTrue(chiamata.kwargs["ephemeral"])
        return chiamata.args[0]

    async def candida(self, membro, chiave="meccanico"):
        modal = ru.CandidaturaModal(chiave)
        modal.nickname._value, modal.motivazione._value = "Nick", "Una motivazione abbastanza lunga"
        i = self.click(membro)
        await modal.on_submit(i)
        return self.risposta(i)

    async def valuta(self, membro, azione, messaggio, utente=1, chiave="meccanico"):
        i = self.click(membro, messaggio)
        bottone = ru.CandidaturaButton(azione, utente, chiave)
        if await bottone.interaction_check(i):
            await bottone.callback(i)
        return self.risposta(i)


class TestPannello(BaseRuoli):
    async def invia(self):
        i = self.click(self.membro(1, ALTO_STAFF))
        await self.cog_ruoli.pannello_ruoli.callback(self.cog_ruoli, i)
        return self.risposta(i)

    async def test_invia_poi_aggiorna(self):
        await self.invia()
        view = self.pannello.inviati[0].view
        self.assertTrue(view.is_persistent())
        self.assertEqual(
            [c.custom_id for c in view.children], ["mprs_pannello_ruoli_select", "mprs_ruolo_raduni_toggle"]
        )
        self.assertEqual(len(view.children[0].options), 15)
        self.assertLessEqual(len(self.pannello.inviati[0].embed), 6000)
        self.assertIn("aggiornato", await self.invia())
        self.assertEqual(len(self.pannello.inviati), 1)

    async def test_gerarchia_una_riga_per_ruolo(self):
        await self.invia()
        embed = self.pannello.inviati[0].embed
        righe = [r for r in embed.description.split("\n") if "<@&" in r]
        self.assertEqual(len(righe), 15)
        for info, riga in zip(ru.RUOLI_INFO, righe):
            self.assertEqual(riga, f"{info.emoji} <@&{config.RUOLI[info.chiave]}> — {info.compito}")
            self.assertLessEqual(len(info.compito), 30)
        self.assertEqual(self.pannello.inviati[0].view.raduni.label, "ottieni il ruolo membro")
        self.assertIn("ottieni il ruolo membro", embed.fields[1].value)

    async def test_ruoli_mancanti_esclusi_e_segnalati(self):
        del self.ruoli_server[config.RUOLI["scopa"]]
        self.assertIn("Scopa", await self.invia())
        self.assertNotIn("scopa", [o.value for o in self.pannello.inviati[0].view.children[0].options])

    async def test_permessi_comando(self):
        controllo = ru.Ruoli.pannello_ruoli.checks[-1]
        self.assertTrue(await controllo(self.click(self.membro(1, ALTO_STAFF))))
        self.assertTrue(await controllo(self.click(self.membro(2, admin=True))))
        with self.assertRaises(discord.app_commands.CheckFailure):
            await controllo(self.click(self.membro(3, config.RUOLI["meccanico"])))


class TestRuoloRaduni(BaseRuoli):
    async def premi(self, membro):
        i = self.click(membro)
        await ru.PannelloRuoliView().raduni.callback(i)
        return self.risposta(i)

    async def test_toggle(self):
        m = self.membro(1)
        self.assertIn("✅", await self.premi(m))
        self.assertEqual(m.add_roles.await_args.args[0].id, 1585677023601365002)
        m = self.membro(2, config.RUOLO_PARTECIPANTI_RADUNI)
        self.assertIn("tolto", await self.premi(m))
        m.remove_roles.assert_awaited_once()
        m.add_roles.assert_not_awaited()

    async def test_cooldown_per_utente(self):
        m, altro = self.membro(1), self.membro(2)
        with patch.object(ru.time, "monotonic", return_value=100.0) as ora:
            await self.premi(m)
            ora.return_value = 100.9
            # Ogni premi() usa una View nuova: il cooldown non deve azzerarsi
            self.assertEqual(await self.premi(m), "⏳ Aspetta ancora 2.1s prima di ripremere.")
            self.assertIn("✅", await self.premi(altro))
            ora.return_value = 102.99
            self.assertIn("0.1s", await self.premi(m))
            self.assertEqual(m.add_roles.await_count, 1)
            ora.return_value = 103.0
            await self.premi(m)
        self.assertEqual(m.add_roles.await_count, 2)

    async def test_errori_segnalati_nel_log(self):
        m = self.membro(1)
        m.add_roles.side_effect = errore(discord.Forbidden, 403)
        self.assertIn("❌", await self.premi(m))
        del self.ruoli_server[config.RUOLO_PARTECIPANTI_RADUNI]
        self.assertIn("❌", await self.premi(self.membro(2)))
        self.assertEqual(len(self.log.inviati), 2)


class TestCandidature(BaseRuoli):
    async def test_menu_apre_il_modulo(self):
        view = ru.PannelloRuoliView()
        view.menu._values = ["meccanico"]
        i = self.click(self.membro(1), MagicMock(edit=AsyncMock()))
        await view.menu.callback(i)
        self.assertEqual(i.response.send_modal.await_args.args[0].chiave, "meccanico")
        i = self.click(self.membro(2, config.RUOLI["meccanico"]), MagicMock(edit=AsyncMock()))
        await view.menu.callback(i)
        i.response.send_modal.assert_not_awaited()
        self.assertIn("già", self.risposta(i))

    async def test_approvazione(self):
        m = self.membro(1)
        self.assertIn("✅", await self.candida(m))
        msg = self.staff.inviati[0]
        self.assertEqual(
            [c.custom_id for c in msg.view.children],
            ["mprs_cand_approva:1:meccanico", "mprs_cand_rifiuta:1:meccanico"],
        )
        self.assertIn("già", await self.candida(m, "scopa"))
        await self.valuta(self.membro(9, ALTO_STAFF), "approva", msg)
        self.assertEqual(m.add_roles.await_args.args[0].id, config.RUOLI["meccanico"])
        m.send.assert_awaited_once()
        dm = m.send.await_args.kwargs["embed"]
        self.assertEqual(dm.author.name, config.DM_AUTHOR_NAME)
        self.assertIn("🛡️ **Ruolo:** 🔧 Meccanico", dm.description)
        righe = dm.description.split("\n\n")[1].split("\n")
        self.assertEqual([r.split("**")[1] for r in righe], ["Ruolo:", "Esito:", "Server:"])
        self.assertNotIn(str(msg.id), str(dm.to_dict()))
        self.assertEqual(msg.components, [])
        self.assertEqual(self.cog_ruoli.store.read(), {})
        # Un secondo clic arrivato in ritardo non fa nulla
        self.assertIn("già", await self.valuta(self.membro(8, ALTO_STAFF), "rifiuta", msg))
        self.assertEqual(m.send.await_count, 1)

    async def test_rifiuto_e_dm_chiusi(self):
        m = self.membro(1)
        m.send.side_effect = errore(discord.Forbidden, 403)
        await self.candida(m)
        testo = await self.valuta(self.membro(9, ALTO_STAFF), "rifiuta", self.staff.inviati[0])
        self.assertIn("rifiutata", testo)
        self.assertIn("messaggio privato", testo)
        m.add_roles.assert_not_awaited()

    async def test_chi_puo_valutare(self):
        m = self.membro(1, ALTO_STAFF)
        await self.candida(m)
        msg = self.staff.inviati[0]
        self.assertIn("⛔", await self.valuta(self.membro(5, config.RUOLI["scopa"]), "approva", msg))
        self.assertIn("tua", await self.valuta(m, "approva", msg))
        m.add_roles.assert_not_awaited()

    async def test_forbidden_lascia_la_candidatura_aperta(self):
        m = self.membro(1)
        await self.candida(m)
        m.add_roles.side_effect = errore(discord.Forbidden, 403)
        msg = self.staff.inviati[0]
        self.assertIn("❌", await self.valuta(self.membro(9, ALTO_STAFF), "approva", msg))
        self.assertTrue(msg.components)
        self.assertEqual(len(self.cog_ruoli.store.read()), 1)
        self.assertEqual(len(self.log.inviati), 1)

    async def test_utente_uscito(self):
        await self.candida(self.membro(1))
        del self.membri[1]
        testo = await self.valuta(self.membro(9, ALTO_STAFF), "approva", self.staff.inviati[0])
        self.assertIn("non è più nel server", testo)
        self.assertEqual(self.cog_ruoli.store.read(), {})

    async def test_dopo_riavvio_senza_file(self):
        m = self.membro(1)
        await self.candida(m)
        self.cog_ruoli = self.nuovo_cog_ruoli("vuoto.json")
        self.assertIn("già", await self.candida(m, "scopa"))
        self.cog_ruoli = self.nuovo_cog_ruoli("vuoto2.json")
        await self.valuta(self.membro(9, ALTO_STAFF), "approva", self.staff.inviati[0])
        m.add_roles.assert_awaited_once()

    async def test_candidatura_eliminata_a_mano_non_blocca(self):
        m = self.membro(1)
        await self.candida(m)
        self.staff.messaggi.clear()
        self.assertIn("✅", await self.candida(m))

    async def test_pulsanti_riconosciuti_da_discord_py(self):
        modello = ru.CandidaturaButton.__discord_ui_compiled_template__
        for chiave in config.RUOLI:
            cid = ru.CandidaturaButton("approva", 2**63, chiave).custom_id
            self.assertLessEqual(len(cid), 100)
            item = await ru.CandidaturaButton.from_custom_id(None, None, modello.fullmatch(cid))
            self.assertEqual((item.azione, item.utente, item.chiave), ("approva", 2**63, chiave))
        self.assertEqual(list(config.RUOLI), [r.chiave for r in ru.RUOLI_INFO])
        self.assertTrue(main.COGS)
