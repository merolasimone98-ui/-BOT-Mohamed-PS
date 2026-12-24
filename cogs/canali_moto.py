"""Schede fisse dei canali "le vostre moto" e "officina-e-assetto"."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils import embed_base, rispondi, ruolo_o_admin

log = logging.getLogger("mohamed.canali_moto")

LIMITE_RICERCA = 1000  # messaggi controllati se la scheda non è tra quelli fissati


def embed_vostre_moto() -> discord.Embed:
    embed = embed_base(
        "🏍️✨ LE VOSTRE MOTO ✨🏍️",
        "Benvenuti nel **garage della community**! 🎉\n\n"
        "Qui le protagoniste sono loro: le vostre moto. Che sia una supersportiva appena uscita dal "
        "concessionario, una naked da tutti i giorni, una custom, un cinquantino o un ferro vecchio salvato "
        "dalla ruggine, **ogni moto è la benvenuta** e ha una storia da raccontare. ❤️\n\n"
        "📸 Scattate, pubblicate e fateci innamorare!",
        config.COLORE_MOTO,
    )
    embed.add_field(
        name="📝 Raccontaci la tua moto",
        value=(
            "🏷️ **Marca e modello**\n"
            "📅 **Anno**\n"
            "⚙️ **Cilindrata e potenza**\n"
            "🎨 **Colore o livrea**\n"
            "🛣️ **Chilometri percorsi**\n"
            "💖 **Cosa ti piace di più**"
        ),
        inline=False,
    )
    embed.add_field(
        name="📖 La sua storia",
        value=(
            "Come vi siete trovati? È la prima moto o l'ultima di una lunga serie? Ha un nome? "
            "Qual è il viaggio più bello che avete fatto insieme? Più dettagli metti, meglio è! 🌄"
        ),
        inline=False,
    )
    embed.add_field(
        name="📷 Consigli per la foto",
        value=(
            "☀️ Scegli una bella luce, magari al tramonto\n"
            "🔄 Mostrala da più lati e aggiungi un dettaglio che ami\n"
            "🔒 Copri la targa prima di pubblicare"
        ),
        inline=False,
    )
    embed.add_field(
        name="🤝 Lo spirito del canale",
        value=(
            "🔥 Lascia una reazione alle moto che ti piacciono\n"
            "💬 Fai domande e complimenti\n"
            "🚫 Niente prese in giro: qui si rispetta ogni moto e chi la guida\n"
            f"🔧 Hai fatto delle modifiche? Raccontale in <#{config.CH_OFFICINA_ASSETTO}>"
        ),
        inline=False,
    )
    embed.add_field(name="🏁 Tocca a te!", value="**Qual è la tua moto?** Mostracela qui sotto! 👇", inline=False)
    embed.set_footer(text=f"{config.FOOTER} • Le vostre moto")
    return embed


def embed_officina() -> discord.Embed:
    embed = embed_base(
        "🔧🔥 OFFICINA E ASSETTO 🔥🔧",
        "Benvenuti in **officina**: tute addosso e chiavi alla mano! 🧰\n\n"
        "Questo è il posto giusto per mostrare come avete trasformato la vostra moto, dentro e fuori. "
        "Dal piccolo accessorio montato in garage al progetto completo, **ogni lavoro merita di essere visto** "
        "e ogni esperienza può aiutare qualcun altro. 💡",
        config.COLORE_OFFICINA,
    )
    embed.add_field(
        name="⚙️ Modifiche meccaniche",
        value=(
            "💨 **Scarico:** terminale, collettori, sound\n"
            "🛞 **Gomme:** modello, mescola, pressioni\n"
            "🛑 **Freni:** pastiglie, dischi, tubi, pompa\n"
            "🌀 **Sospensioni:** forcella, mono, regolazioni\n"
            "🔗 **Trasmissione:** catena, corona, pignone"
        ),
        inline=False,
    )
    embed.add_field(
        name="🎨 Modifiche estetiche",
        value=(
            "🖌️ **Livrea:** verniciatura, wrapping, adesivi\n"
            "💡 **Luci:** frecce, faro, portatarga\n"
            "🪞 **Accessori:** specchietti, manopole, leve, cupolino\n"
            "🪑 **Comfort:** sella, pedane, manubrio"
        ),
        inline=False,
    )
    embed.add_field(
        name="📸 Prima e dopo",
        value=(
            "Pubblica la foto **prima** e quella **dopo**: il confronto è sempre la parte più bella! 🤩\n"
            "Racconta anche che pezzi hai usato, quanto tempo ci hai messo e quali problemi hai incontrato. "
            "🚧 I lavori in corso sono i benvenuti."
        ),
        inline=False,
    )
    embed.add_field(
        name="📐 Parliamo di assetto",
        value=(
            "Cerchi il setup giusto? Scrivi **moto, peso del pilota, gomme, uso** (strada, pista, viaggi) "
            "e **cosa senti** alla guida. Così gli altri possono darti consigli precisi. 🎯"
        ),
        inline=False,
    )
    embed.add_field(
        name="🦺 Sicurezza prima di tutto",
        value=(
            "✅ Controlla che le modifiche siano omologate per l'uso su strada\n"
            "👨‍🔧 Per freni, sospensioni e parti vitali, nel dubbio rivolgiti a un professionista\n"
            "🤝 Critiche costruttive sì, polemiche no"
        ),
        inline=False,
    )
    embed.add_field(
        name="🏁 Apri il garage!",
        value=(
            "**A cosa stai lavorando?** Mostracelo qui sotto! 👇\n"
            f"🏍️ Per presentare la moto completa c'è <#{config.CH_LE_VOSTRE_MOTO}>"
        ),
        inline=False,
    )
    embed.set_footer(text=f"{config.FOOTER} • Officina e assetto")
    return embed


SCHEDE: tuple[tuple[int, str, Callable[[], discord.Embed]], ...] = (
    (config.CH_LE_VOSTRE_MOTO, "le vostre moto", embed_vostre_moto),
    (config.CH_OFFICINA_ASSETTO, "officina-e-assetto", embed_officina),
)


class CanaliMoto(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._lock = asyncio.Lock()  # due comandi simultanei non devono creare doppioni

    @app_commands.command(name="invia-embed-moto", description="Pubblica o aggiorna le schede dei canali moto")
    @app_commands.guild_only()
    @ruolo_o_admin(config.RUOLO_SONDAGGIO_RADUNO, "❌ Non hai il permesso di inviare gli Embed dei canali moto.")
    async def invia_embed_moto(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        async with self._lock:
            esiti = [await self._pubblica(canale_id, nome, crea()) for canale_id, nome, crea in SCHEDE]
        await rispondi(interaction, "\n".join(esiti))

    async def _pubblica(self, canale_id: int, nome: str, embed: discord.Embed) -> str:
        """Aggiorna la scheda se esiste, altrimenti la crea. Restituisce la riga di esito."""
        try:
            canale = self.bot.get_channel(canale_id) or await self.bot.fetch_channel(canale_id)
            if not isinstance(canale, discord.abc.Messageable):
                return f"❌ **{nome}**: non è un canale di testo."
            p = canale.permissions_for(canale.guild.me)
            # Senza cronologia non si può sapere se la scheda esiste già.
            if not (p.view_channel and p.send_messages and p.embed_links and p.read_message_history):
                return (
                    f"❌ **{nome}**: mi servono i permessi Vedere il canale, Inviare messaggi, "
                    "Incorporare link e Leggere la cronologia."
                )
            esistente = await self._cerca(canale, embed.footer.text)
            if esistente is not None:
                await esistente.edit(embed=embed)
                return f"♻️ {canale.mention}: Embed aggiornato."
            messaggio = await canale.send(embed=embed)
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

    async def _cerca(self, canale: Any, footer: str) -> discord.Message | None:
        def valido(m: discord.Message) -> bool:
            return m.author.id == self.bot.user.id and any(e.footer.text == footer for e in m.embeds)

        async for messaggio in canale.pins():
            if valido(messaggio):
                return messaggio
        async for messaggio in canale.history(limit=LIMITE_RICERCA):
            if valido(messaggio):
                return messaggio
        return None


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CanaliMoto(bot))
