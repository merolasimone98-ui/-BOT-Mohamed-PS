"""Test dello stile unico dei messaggi privati."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import discord

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import utils  # noqa: E402
from utils.dm_embed import build_dm_embed, send_styled_dm  # noqa: E402

RIGHE = [("🛡️", "Ruolo", "Meccanico"), ("📌", "Esito", "Approvata")]


class TestDmEmbed(unittest.IsolatedAsyncioTestCase):
    def test_stile(self):
        e = build_dm_embed("Titolo", "Descrizione.", RIGHE)
        self.assertEqual(e.color.value, config.DM_EMBED_COLOR)
        self.assertEqual(e.author.name, config.DM_AUTHOR_NAME)
        self.assertEqual(e.title, "Titolo")
        self.assertEqual(e.description, "Descrizione.\n\n🛡️ **Ruolo:** Meccanico\n📌 **Esito:** Approvata")
        self.assertAlmostEqual(e.timestamp.timestamp(), discord.utils.utcnow().timestamp(), delta=5)

    def test_thumbnail_solo_se_valida(self):
        for url, valida in (
            ("https://example.com/logo.png", True),
            ("", False),
            (None, False),
            ("http://example.com/a.png", False),
            ("https://", False),
            ("https://exa mple.com/a.png", False),
            ("https://[rotto", False),
            ("logo.png", False),
        ):
            with self.subTest(url=url), patch.object(config, "DM_THUMBNAIL_URL", url):
                self.assertEqual(build_dm_embed("T", "D").thumbnail.url, url if valida else None)

    def test_testi_lunghi_entro_i_limiti(self):
        e = build_dm_embed("t" * 500, "d" * 5000, [("📌", "Motivo", "v" * 5000)] * 5, autore="a" * 500)
        self.assertLessEqual(len(e.title), 256)
        self.assertLessEqual(len(e.author.name), 256)
        self.assertLessEqual(len(e.description), 4096)
        self.assertLessEqual(len(e), 6000)

    async def test_invio(self):
        utente = MagicMock(send=AsyncMock())
        self.assertIs(await send_styled_dm(utente, "Titolo", "Descrizione.", RIGHE), True)
        self.assertEqual(utente.send.await_args.kwargs["embed"].title, "Titolo")

    async def test_errori_restituiscono_false(self):
        risposta = MagicMock(status=400, reason="x")
        for exc in (
            discord.Forbidden(risposta, "x"),
            discord.NotFound(risposta, "x"),
            discord.HTTPException(risposta, "x"),
            aiohttp.ClientConnectionError(),
            TimeoutError(),
        ):
            with self.subTest(exc=type(exc).__name__):
                utente = MagicMock(send=AsyncMock(side_effect=exc))
                self.assertIs(await send_styled_dm(utente, "T", "D"), False)

    def test_cartella_dati_invariata(self):
        self.assertEqual(utils.DATA_DIR, Path(__file__).resolve().parent.parent / "data")


if __name__ == "__main__":
    unittest.main()
