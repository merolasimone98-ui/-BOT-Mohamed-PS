"""Configurazione del bot Mohamed Peto Scorreggia: ID di server, canali e ruoli."""

NOME_BOT = "Mohamed Peto Scorreggia"

# Unico server in cui i comandi funzionano
GUILD_ID = 1581800652072296574

# CANALI
CH_SONDAGGI = 1581812445620601032
CH_RADUNI_DATE = 1581800652990841064
CH_LOG = 1581812934160416899

# RUOLI che possono creare sondaggi raduno (gli amministratori possono sempre)
RUOLI_GESTIONE_RADUNI = [
    1581809468004634704,  # presidente
    1581809501818855504,  # vicepresidente
    1581809235598123018,  # direttore evento
    1581809429274304717,  # sergeant at arms
    1581808604368076860,  # road captain
]

# SONDAGGIO RADUNO
DURATA_SONDAGGIO = 24 * 60 * 60  # secondi
INTERVALLO_CONTROLLO = 30  # secondi

# ASPETTO
COLORE_PRINCIPALE = 0xE67E22
COLORE_SUCCESSO = 0x2ECC71
COLORE_ERRORE = 0xE74C3C
COLORE_INFO = 0x3498DB
FOOTER = NOME_BOT
