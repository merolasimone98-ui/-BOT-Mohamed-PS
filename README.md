# Mohamed Peto Scorreggia

Bot Discord che decide i raduni con un sondaggio di 24 ore.

Funziona solo nel server `GUILD_CONSENTITO_ID` di `config.py`: esce da solo da tutti gli altri e lo segnala nel canale log.

## Comandi

Gli amministratori del server possono usarli tutti.

`/pannello_ruoli` (alto staff) pubblica o aggiorna il pannello nel canale ruoli: un menu per candidarsi ai ruoli del club e un pulsante per prendere o togliere il ruolo raduni. Le candidature arrivano nel canale di coordinamento staff, dove l'alto staff le approva o rifiuta.

`/invia-embed-moto` (ruolo `RUOLO_INVIA_EMBED_MOTO`) pubblica le schede fisse in "le vostre moto" e "officina-e-assetto". Se ci sono già, le aggiorna.

`/sondaggio-raduno giorno ora luogo` (ruolo `RUOLO_SONDAGGIO_RADUNO`) pubblica un sondaggio nel canale sondaggi. Dopo 24 ore il bot lo elimina, pubblica l'esito e, se vince "ci sarò", annuncia il raduno nel canale raduni. Può votare solo chi ha il ruolo `RUOLO_PARTECIPANTI_RADUNI`, che si prende dal pannello ruoli. Canali e ruoli si cambiano in `config.py`.

`/lista-membri-sondaggi [sondaggio_id]` (ruolo `RUOLO_LISTA_MEMBRI_SONDAGGI`) mostra in privato chi ha votato "ci sarò" e chi "non ci sarò". Senza parametro usa l'ultimo sondaggio. Oltre a quelli aperti, si possono consultare gli ultimi 10 chiusi.

`/chiudi-sondaggio-ora [sondaggio_id]` (ruolo `RUOLO_CHIUDI_SONDAGGIO_ORA`) chiude subito un sondaggio aperto, come alla scadenza delle 24 ore.

### Promemoria

Due ore prima di un raduno confermato il bot avvisa nel canale raduni e menziona il ruolo `RUOLO_PARTECIPANTI_RADUNI`. Funziona solo se data e ora sono chiare. Giorno: `oggi`, `domani`, `Sabato`, `27/12`, `27 dicembre`. Ora: `21:00`, `21.30`, `21`. Gli orari sono quelli italiani. Nel dubbio il bot non programma il promemoria e lo segnala.

## Preparazione su Discord

1. Crea un'applicazione nel [Developer Portal](https://discord.com/developers/applications). Non servono intent privilegiati.
2. Invita il bot con gli scope `bot` e `applications.commands`.
3. Permessi del bot:
   - canali sondaggi e raduni: Vedere il canale, Inviare messaggi, Incorporare link
   - canale ruoli, "le vostre moto" e "officina-e-assetto": Vedere il canale, Inviare messaggi, Incorporare link, Leggere la cronologia, Fissare messaggi
   - canale coordinamento staff: Vedere il canale, Inviare messaggi, Incorporare link, Leggere la cronologia
   - in tutto il server: Gestisci ruoli, con il ruolo del bot **sopra** quelli che deve assegnare
   - canale raduni, per il promemoria: Menziona @everyone, @here e tutti i ruoli (oppure rendi menzionabile il ruolo raduni)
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

## Messaggi privati

Tutti i DM passano da `send_styled_dm` in `utils/dm_embed.py`, così hanno lo stesso stile. Il colore si cambia in `config.py`. Autore e immagine si cambiano anche con le variabili d'ambiente facoltative `DM_AUTHOR_NAME` e `DM_THUMBNAIL_URL` (solo indirizzi `https://`).

## Render

Web Service con build `pip install -r requirements.txt`, avvio `python main.py` e variabile d'ambiente `DISCORD_TOKEN`.

Il disco di Render si azzera a ogni riavvio: per questo il bot tiene una copia dei sondaggi in un messaggio del canale log. **Non eliminare quel messaggio.** Contiene gli ID di chi ha votato, quindi il canale log deve restare riservato allo staff.

Il piano gratuito sospende il servizio dopo 15 minuti senza richieste HTTP. Serve un monitor esterno che chiami `/health` ogni 5-10 minuti, oppure un piano a pagamento.

## Test

```bash
python -m unittest discover -s tests -v
```
