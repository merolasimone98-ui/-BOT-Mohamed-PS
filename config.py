"""Configurazione del bot Mohamed Peto Scorreggia: ID di server, canali e ruoli."""

import os

from dotenv import load_dotenv

load_dotenv()  # qui e non in main.py: le costanti sotto leggono le variabili d'ambiente

NOME_BOT = "Mohamed Peto Scorreggia"

# Unico server in cui il bot può stare: esce in automatico da tutti gli altri
GUILD_CONSENTITO_ID = 1581800652072296574
GUILD_ID = GUILD_CONSENTITO_ID  # alias usato dal resto del codice

# CANALI
CH_SONDAGGI = 1581812445620601032
CH_RADUNI_DATE = 1581800652990841064
CH_PROMEMORIA_RADUNI = CH_RADUNI_DATE
CH_LOG = 1581812934160416899
CH_LE_VOSTRE_MOTO = 1581812157614391450
CH_OFFICINA_ASSETTO = 1581812343606616074
CH_PANNELLO_RUOLI = 1581811735181009017
CH_COORD_STAFF = 1581812865793531941  # qui arrivano le candidature

# RUOLI richiesti dai singoli comandi (gli amministratori possono sempre)
RUOLO_SONDAGGIO_RADUNO = 1585673423441363126  # /sondaggio-raduno
RUOLO_INVIA_EMBED_MOTO = 1585678881279582378  # /invia-embed-moto
RUOLO_LISTA_MEMBRI_SONDAGGI = 1585802428333297888  # /lista-membri-sondaggi
RUOLO_CHIUDI_SONDAGGIO_ORA = 1585802942563221625  # /chiudi-sondaggio-ora

# Ruolo libero per chi vuole partecipare ai raduni (pulsante nel pannello ruoli). Serve per votare nei sondaggi.
RUOLO_PARTECIPANTI_RADUNI = 1585677023601365002
ETICHETTA_RUOLO_RADUNI = "ottieni il ruolo membro"

# RUOLI del club, in ordine gerarchico
RUOLI = {
    "presidente": 1581809468004634704,
    "vicepresidente": 1581809501818855504,
    "direttore_evento": 1581809235598123018,
    "sergeant_at_arms": 1581809429274304717,
    "road_captain": 1581808604368076860,
    "capo_colonna": 1581808235336310908,
    "scopa": 1581809074100510910,
    "staffetta": 1581808998120955915,
    "primo_soccorso": 1581809160872271923,
    "meccanico": 1581809103561302087,
    "tesoriere": 1581809595440169014,
    "segreteria": 1581809273422352565,
    "parcheggio": 1581809319337525338,
    "ristoro": 1581809348852711434,
    "fotografo": 1581809364547932241,
}

# Alto staff: pubblica il pannello ruoli e valuta le candidature
RUOLI_ALTO_STAFF = [
    RUOLI["presidente"],
    RUOLI["vicepresidente"],
    RUOLI["direttore_evento"],
    RUOLI["sergeant_at_arms"],
]
RUOLI_TUTTO_STAFF = list(RUOLI.values())

# SONDAGGIO RADUNO
DURATA_SONDAGGIO = 24 * 60 * 60  # secondi
INTERVALLO_CONTROLLO = 30  # secondi
INTERVALLO_ULTIMO_MINUTO = 10  # secondi, quando un sondaggio sta per scadere
SONDAGGI_RECENTI = 10  # sondaggi chiusi conservati per /lista-membri-sondaggi
ANTICIPO_PROMEMORIA = 2 * 60 * 60  # secondi prima del raduno

# ASPETTO
COLORE_PRINCIPALE = 0xE67E22
COLORE_SUCCESSO = 0x2ECC71
COLORE_ERRORE = 0xE74C3C
COLORE_INFO = 0x3498DB
COLORE_MOTO = 0x00B8D9
COLORE_OFFICINA = 0xFF5722
FOOTER = NOME_BOT

# MESSAGGI PRIVATI (autore e immagine si possono cambiare anche con le variabili d'ambiente)
DM_EMBED_COLOR = 0x0066CC
DM_AUTHOR_NAME = os.getenv("DM_AUTHOR_NAME", "").strip() or NOME_BOT
DM_THUMBNAIL_URL = os.getenv("DM_THUMBNAIL_URL", "").strip()  # https://..., vuoto = nessuna immagine
