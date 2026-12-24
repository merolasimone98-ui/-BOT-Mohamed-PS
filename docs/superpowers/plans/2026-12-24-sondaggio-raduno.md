# Sondaggio raduno Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** bot Discord separato con `/sondaggio-raduno`, chiusura dopo 24 ore e annuncio automatico.

**Architecture:** `main.py` avvia web server e bot; `utils.py` offre archivio JSON, permessi ed Embed; `cogs/sondaggi_raduno.py` contiene tutta la logica del sondaggio.

**Tech Stack:** Python 3.11+, discord.py >= 2.6, aiohttp, python-dotenv, unittest.

**Spec:** `docs/superpowers/specs/2026-12-24-sondaggio-raduno-design.md`

## Global Constraints

- `CH_SONDAGGI = 1581812445620601032`, `CH_RADUNI_DATE = 1581800652990841064`, `CH_LOG = 1581812934160416899`
- Durata 24 ore, controllo ogni 30 secondi, View con `timeout=None`
- Testi in italiano; errori e conferme `ephemeral=True`
- Token solo in `.env` o nelle variabili d'ambiente

## Review Focus

- Voto dopo la scadenza ma prima della chiusura: rifiutato, il conteggio non cambia.
- Annuncio fallito dopo l'esito: il giro successivo invia solo l'annuncio.
- Messaggio del sondaggio già eliminato a mano: l'esito esce comunque.
- Errore temporaneo durante il recupero della copia: nessuna sovrascrittura, si riprova.
- Messaggio di backup eliminato: ne viene creato uno nuovo.

### Task 1: logica e cog del sondaggio

**Files:** `config.py`, `utils.py`, `cogs/__init__.py`, `cogs/sondaggi_raduno.py`, `tests/test_sondaggi_raduno.py`

**Produces:** `SondaggioRadunoView()`, `SondaggiRaduno(bot)`, `conta(sondaggio) -> tuple[int, int]`

- [x] Scrivere i test, compresi quelli del Review Focus, e vederli fallire
- [x] Implementare e vedere passare `python -m unittest discover -s tests -v`

### Task 2: avvio e deploy

**Files:** `main.py`, `requirements.txt`, `.env.example`, `.gitignore`, `README.md`

**Consumes:** `SondaggioRadunoView` da registrare in `setup_hook`

- [x] Test: `setup_hook` carica il cog e registra la View; `/` e `/health` rispondono 200
- [x] `python -m py_compile main.py config.py cogs/sondaggi_raduno.py` senza errori
