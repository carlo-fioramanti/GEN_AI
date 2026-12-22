# Collaudo e definizione di completato

## A. Ambiente e test di base
- [ ] `npm install` / `npm run dev` avvia React; `npm run build` passa.
- [ ] Backend FastAPI avvia, `GET /api/health` restituisce provider e versione; `/docs` contiene API.
- [ ] `pytest` e suite frontend passano; `.env` non viene committato.
- [ ] Database SQLite creato/migrato correttamente.
- [ ] Demo offline end-to-end disponibile SENZA API key (MockProvider).

## B. Chat e persistenza
- [ ] Nuova conversazione, invio messaggi e risposta finale visibile.
- [ ] Messaggi di ruoli diversi hanno autore e timestamp leggibile.
- [ ] Refresh durante run non cancella la chat; gli eventi vengono recuperati senza duplicare bolle.
- [ ] Riconnessione SSE riprende dal `seq`/event ID.
- [ ] L'utente può fermare una run e vedere stato corretto.
- [ ] Errore API/mock: messaggio visibile, senza finta risposta completata.

## C. Modalità dibattito
- [ ] `Mai`: niente Reviewer A, Reviewer B, Judge; l'output finale è la risposta del Coding Agent.
- [ ] `Sempre`: ci sono almeno due contributi reviewer **effettivamente prodotti** e una decisione Judge; la UI li mostra in streaming.
- [ ] `Auto`: routing motivato ed esplicito; scenari demo deterministici attivano almeno direct e debate.
- [ ] `Auto` ad alto rischio: dibattito+verifica reale o fallback `verification_unavailable` visibile.
- [ ] Judge verdict e risposta finale sono distinti; nessun output finale contraddittorio col Judge.

## D. Patch e progetto
- [ ] Progetto autorizzato selezionabile, senza traversal fuori dall'allowlist.
- [ ] Diff reale creato in workspace isolato, associato alla run, visto nel drawer.
- [ ] Diff esportabile; working tree di origine non viene modificata senza autorizzazione.
- [ ] Richiesta generica senza repo produce risposta testuale senza patch finta.
- [ ] Patch Analyzer statico valida features e gestisce patch vuota/malformata.

## E. Verifica e sicurezza
- [ ] I test non disponibili non sono mostrati come passati.
- [ ] Nessun file sensibile, API key o prompt di sistema in chat/event logs.
- [ ] Markdown da agenti è sanitizzato contro script/HTML indesiderato.
- [ ] Nessuna esecuzione automatica di comandi arbitrari generati dal modello.
- [ ] Max calls/tokens/dibattito e timeout hanno un limite configurato.

## Scenari demo (MockProvider)
**Scenario 1 — direct**: utente "Aggiungi un commento alla funzione foo"; override `Mai`; attesi user bubble, coding bubble, route indicator bypass e final bubble; non Judge.

**Scenario 2 — debate**: utente "Correggi la gestione errori di login"; override `Sempre`; attesi coding, Reviewer A e Reviewer B, Judge e risposta finale; titoli e autori leggibili.

**Scenario 3 — verify/fallback**: utente "Modifica la validazione token"; `Auto` con mock high risk; attesi messaggi di dibattito, tool report `unavailable` oppure test reali isolati, Judge e finale.

## Consegna al committente
Includere screenshot del prodotto in esecuzione (se browser disponibile), `README`, comandi avvio realmente verificati, esito test, elenco funzionalità completate e limiti, distinzione demo mock/provider reale. Evitare screenshot del mockup statico presentati come applicazione implementata.


## F. Accettazione visuale V3 — tre screenshot forniti dall'utente
- [ ] **Chat**: sidebar lavanda viola con voci unificate, header, card `Analisi task / Decisione router`, card 4 agenti quando applicabile, composer bottom, pannello sessione/partecipanti. Corrisponde per gerarchia e aspetto a `mockup/01_chat_principale.webp`.
- [ ] **Dibattito**: pagina dedicata raggiungibile dalla chat, round accordion, bolle per Code/Research/Critic, card Judge, card risposta finale, status panel e partecipanti. Corrisponde a `mockup/02_dibattito_agenti.webp`.
- [ ] **Metriche**: filtro date/task/dataset, KPI derivati dal database, chart strategia, recent runs e dataset, loading/empty/error. Corrisponde a `mockup/03_dashboard_metriche.webp`.
- [ ] La navigazione Chat, Esperimenti, Dataset, Metriche, Replay, Agenti, Router, Impostazioni funziona (almeno contenuti minimi reali), senza link morti.
- [ ] Da chat si apre il dibattito corrente e si ritorna alla stessa conversazione; i contenuti restano coerenti dopo refresh.
- [ ] Prompt senza repository (`Scrivi una funzione BFS`) funziona, mostra no_patch e eventuale dibattito senza diff falso.
- [ ] Il tab Metriche non espone numeri di screenshot come dati reali: accuratezza `N/D` quando manca ground truth, costi corretti o `N/D`, token misurati/etichettati stimati, confidenza non inventata.
- [ ] Layout funzionale a 1440 px, 1024 px, 390 px, nessun overflow, contrasto e tastiera.
- [ ] Screenshot dell'app effettivamente renderizzata a confronto con ognuno dei 3 mockup (non basta consegnare screenshot input come prova).
