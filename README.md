# Mohamed Peto Scorreggia

Bot Discord che decide i raduni con un sondaggio di 24 ore.

Funziona solo nel server `GUILD_CONSENTITO_ID` di `config.py`: esce da solo da tutti gli altri e lo segnala nel canale log.

## Comandi

Li può usare chi ha il ruolo `RUOLO_SONDAGGIO_RADUNO` e chi è amministratore del server.

`/invia-embed-moto` pubblica le schede fisse in "le vostre moto" e "officina-e-assetto". Se ci sono già, le aggiorna.

`/sondaggio-raduno giorno ora luogo` pubblica un sondaggio nel canale sondaggi. Dopo 24 ore il bot lo elimina, pubblica l'esito e, se vince "ci sarò", annuncia il raduno nel canale raduni. Canali e ruoli si cambiano in `config.py`.

## Preparazione su Discord

1. Crea un'applicazione nel [Developer Portal](https://discord.com/developers/applications). Non servono intent privilegiati.
2. Invita il bot con gli scope `bot` e `applications.commands`.
3. Permessi del bot:
   - canali sondaggi e raduni: Vedere il canale, Inviare messaggi, Incorporare link
   - "le vostre moto" e "officina-e-assetto": Vedere il canale, Inviare messaggi, Incorporare link, Leggere la cronologia, Fissare messaggi
   - canale log: Vedere il canale, Inviare messaggi, Allegare file, Leggere la cronologia, Fissare messaggi

## Avvio in locale

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python main.py
```

Prima dell'ultimo comando scrivi il token in `.env`. Non pubblicare mai quel file.

## Render

Web Service con build `pip install -r requirements.txt`, avvio `python main.py` e variabile d'ambiente `DISCORD_TOKEN`.

Il disco di Render si azzera a ogni riavvio: per questo il bot tiene una copia dei sondaggi in un messaggio del canale log. **Non eliminare quel messaggio.** Contiene gli ID di chi ha votato, quindi il canale log deve restare riservato allo staff.

Il piano gratuito sospende il servizio dopo 15 minuti senza richieste HTTP. Serve un monitor esterno che chiami `/health` ogni 5-10 minuti, oppure un piano a pagamento.

## Test

```bash
python -m unittest discover -s tests -v
```
