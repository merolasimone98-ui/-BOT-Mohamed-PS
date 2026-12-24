# Mohamed Peto Scorreggia — design di `/sondaggio-raduno`

**Stato:** approvato il 24/12/2026.

## Scopo

Un sondaggio di 24 ore decide se un raduno si fa. Se vince "ci sarò", il bot lo annuncia da solo.

**Fuori dallo scopo:** ticket, moderazione, iscrizioni ai raduni, ping a @everyone.

## Approcci valutati

1. **Bot separato in questo repo (scelto).** Token proprio; riusa solo avvio, web server, configurazione e utility di Fantasy Raduni SF. Costo: un secondo servizio da tenere acceso.
2. Comando dentro Fantasy Raduni SF: un solo servizio, ma il codice non starebbe qui.

Per i dati: JSON locale più copia nel canale log (scelto), perché il disco di Render è effimero. Un database o un disco persistente richiederebbero un altro servizio o un piano a pagamento.

## Comportamento

- `/sondaggio-raduno giorno ora luogo`: per il ruolo `RUOLO_SONDAGGIO_RADUNO` (1585673423441363126) e gli amministratori.
- Il sondaggio esce in `CH_SONDAGGI` (1581812445620601032) con conteggio live, tempo rimanente in ore e minuti (secondi nell'ultimo minuto, con controllo ogni 10 secondi) e due pulsanti persistenti con `custom_id` fissi (`mprs_voto_si`, `mprs_voto_no`). Il sondaggio si riconosce da `interaction.message.id`.
- Vota solo chi ha `RUOLO_PARTECIPANTI_RADUNI`, amministratori compresi. Un voto a testa, modificabile. Rivotare uguale dà un avviso privato. Errori e conferme sono sempre privati.
- Un sondaggio attivo con stesso giorno, ora e luogo viene rifiutato come duplicato.
- Ogni 30 secondi il bot chiude i sondaggi scaduti, anche quelli scaduti mentre era spento: elimina il messaggio, pubblica l'esito nello stesso canale e, solo se `si > no`, l'annuncio in `CH_RADUNI_DATE` (1581800652990841064).
- Pareggio, zero voti o vittoria del no: solo l'esito.
- I passi di chiusura già fatti vengono salvati: se uno fallisce, si riprende da lì senza doppioni.

- `/chiudi-sondaggio-ora` fa scadere subito un sondaggio e usa lo stesso `chiudi_sondaggio` del ciclo.
- Se il raduno è confermato e la data è chiara, il promemoria esce 2 ore prima in `CH_PROMEMORIA_RADUNI`. Date ambigue o passate: nessun promemoria, avviso in `CH_LOG`.

## Schede dei canali moto

`/invia-embed-moto` (ruolo `RUOLO_INVIA_EMBED_MOTO` e amministratori) pubblica un Embed fisso in `CH_LE_VOSTRE_MOTO` e uno in `CH_OFFICINA_ASSETTO`. Il bot riconosce le proprie schede dal footer, cercando tra i messaggi fissati e poi nella cronologia: se esistono le modifica, altrimenti le crea e le fissa.

## Dati

`data/sondaggi_raduno.json`: `{"attivi": {"<message_id>": {...}}, "recenti": {...}, "promemoria": {...}, "revisione": N}`, protetto da `asyncio.Lock` ed escluso da Git (il repo è pubblico e contiene ID utente). `recenti` conserva gli ultimi 10 sondaggi chiusi, consultabili con `/lista-membri-sondaggi`.

La copia è un allegato JSON in un messaggio di `CH_LOG`, modificato a ogni cambiamento e fissato se il bot ne ha il permesso. All'avvio vince la versione con `revisione` più alta. Finché il recupero non è riuscito, comando e voti rispondono "riprova tra poco", così la copia buona non viene sovrascritta.

## Scelte lasciate a chi implementa

Testi e colori degli Embed, struttura interna del cog.
