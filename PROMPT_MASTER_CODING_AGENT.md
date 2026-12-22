# AGGIORNAMENTO VINCOLANTE V3 — MOCKUP UFFICIALI DEL COMMITTENTE

**Priorità:** per il design, questa sezione e `docs/UI_SPEC_MOCKUP_V3.md` **prevalgono** su ogni scelta estetica o vincolo di ambito in contrasto presente nei documenti V2. Non perdere però i requisiti della pipeline Coding Agent → Difficulty Estimator / Patch Analyzer → Router → nessun dibattito / dibattito+giudice / dibattito+giudice+verifica.

Il committente ha fornito **tre mockup reali**, già nel kit:
- `mockup/01_chat_principale.webp` — Chat multi-agente (pagina prioritaria).
- `mockup/02_dibattito_agenti.webp` — Pagina dettagli round, Judge e risposta finale.
- `mockup/03_dashboard_metriche.webp` — Dashboard metriche, filtri, KPI, grafici.

**VINCOLO DESIGN:** ricostruisci quelle pagine come componenti React interattivi e responsive, con grande fedeltà a layout, gerarchia, sidebar color lavanda, cards bianche arrotondate, viola di accento, status chips, icone e densità. NON incollare gli screenshot nell'interfaccia. Non sostituirli con un generico layout ChatGPT. Preferisci React + TypeScript + Vite + CSS/Tailwind, FastAPI + Python, SSE.

**Navigazione unificata:** Chat, Esperimenti, Dataset, Metriche, Replay, Agenti, Router, Impostazioni. Le ultime sei sezioni sono funzionalità dell'**app operativa**, non obblighi di scrivere paper o di fare ricerca. Realizza almeno il nucleo operativo di ogni pagina o un empty state onesto. Gli esperimenti permettono confronti/batch facoltativi; i dataset input strutturati; le metriche sono calcolate su run realmente persistite; replay riproduce gli eventi. Le statistiche dimostrative negli screenshot (accuratezza 88,4%, 96% confidenza, 1.248 task, costi, ecc.) NON SONO VALORI REALI e NON devono comparire senza dati a supporto. Accuracy solo con ground truth; le normali chat non hanno accuracy misurabile.

**Coerenza funzionale:** supporta anche richieste di programmazione **senza repository** (come esempio BFS nei mockup); in tal caso Patch Analyzer `not_applicable`, nessun diff inventato e il router decide da difficoltà issue-only + modalità utente. Con repository, conserva analisi patch e tre rami.

**Modello degli agenti visibili:** UI `Agente Code`, `Agente Research`, `Agente Critic`, `Agente Judge` (nomi come nei mockup), distinguendo role operativo dal componente backend Difficulty Estimator e dal Router. Una decisione Judge deve apparire come card separata dalla risposta finale. Mantieni i round come eventi persistiti realmente ricevuti; non obbligare due round se ne sono stati effettuati altri.

**Priorità di sviluppo:** A) chat fedele + streaming; B) dettaglio dibattito; C) metriche e funzioni essenziali di Esperimenti/Dataset/Replay; D) integrazioni. Per finire non bastano mockup statici: pagine funzionanti con backend, dati reali o demo dichiarata.

---

# PROMPT MASTER PER CODING AGENT — Multi-Agent Coding Chat (Web App)

> **Questo documento è una specifica di implementazione, non un paper scientifico.**
> Analizza tutti i file del kit prima di scrivere codice. Realizza effettivamente il software e verifica di averlo avviato.

## 0. Ruolo e mandato
Agisci come **Senior Full-Stack Engineer + AI Agent Engineer + Product Designer**. Sviluppa una **web app funzionante** per lavorare con un team di agenti AI dedicati alla programmazione. L'interfaccia principale è **una chat stile messaggistica (ispirazione WhatsApp, senza copiarne marchio/grafica)**: l'utente scrive una richiesta software, il Coding Agent propone modifiche al codice, il sistema decide se coinvolgere o meno altri agenti, e **tutti i messaggi pubblici degli agenti che hanno partecipato devono comparire nella chat**, in ordine cronologico, assieme a routing, decisione del Judge e risposta finale.

**NON** trasformare l’app in un progetto per scrivere un paper o imporre SWE-bench. Implementa però la dashboard metriche richiesta dai nuovi mockup; accuracy/F1 vanno calcolate solo per dataset con ground truth. Il fine è **l'esperienza interattiva dell'utente**. Mantieni strumenti di logging, diagnostica e cost accounting semplici per operatività, non per ricerca.

Il **diagramma originale** allegato (`diagrams/diagramma_originale_utente.webp`) è la fonte per il flusso di business; `diagrams/architettura_app.mmd` lo traduce in implementazione con UI e streaming. Non dare per scontato che l'utente abbia altri diagrammi, paper o repository: tutti i documenti indispensabili sono nel kit.

## 1. Stack tecnico OBBLIGATORIO
- **Frontend:** React + TypeScript + Vite. Stile CSS con Tailwind CSS oppure CSS Modules (scegli uno, documenta). React Router se utile, senza complessità gratuita. Nessun framework frontend diverso da React.
- **Backend:** Python 3 + FastAPI + Pydantic; orchestrazione degli agenti tramite moduli Python propri, senza introdurre framework agentici pesanti se non motivati.
- **Database:** SQLite per MVP, SQLAlchemy + migrazioni Alembic se utile; persisti conversazioni, messaggi, esecuzioni ed eventi (non soltanto stato in RAM).
- **Realtime:** invio messaggi via POST; streaming server→client tramite **Server-Sent Events (SSE)** su endpoint dedicato, con replay/ripresa via ID sequenziale (WebSocket opzionale solo come estensione motivata). Se la versione disponibile di FastAPI offre API SSE native, adottale; altrimenti risposta `text/event-stream` valida.
- **LLM:** layer provider intercambiabile (`MockProvider` sempre; `RealProvider` almeno uno). API key SOLO nel backend via `.env`, mai nel browser, nei log o nel repository. Non bloccare l'MVP se mancano credenziali reali: demo mock deve essere completa.
- **Test:** pytest per backend e Vitest/React Testing Library per frontend; almeno uno smoke test end-to-end con backend e browser oppure una procedura automatizzata documentata.
- **Sviluppo:** monorepo `/frontend` e `/backend`, README con comandi esatti, script per avvio locale (anche con un solo comando se possibile).

Non fissare versioni arbitrarie: usa versioni stabili e compatibili verificate nell'ambiente, poi registra i lockfile. Non usare Create React App.

## 2. Esperienza di prodotto richiesta
### 2.1 Layout della web app
**Sidebar**: menu unificato Chat, Esperimenti, Dataset, Metriche, Replay, Agenti, Router, Impostazioni, stato in basso; nella pagina Chat aggiungi accesso a nuova chat e conversazioni persistite. Mantieni stile identico ai tre mockup.
**Centro (chat)**: messaggi con avatar/nome/ruolo, timestamp e stati. L'utente vede le proprie richieste, l'attività del Coding Agent, eventuale discussione Reviewer A ↔ Reviewer B, decisione del Judge, esito di eventuali test, risposta finale dell'assistente.
**Composer**: textarea multilinea, Invio per inviare e Shift+Invio per nuova linea, indicatore di invio, possibilità di fermare run, selezione `Modalità dibattito: Auto | Sempre | Mai`; facoltativo toggle "verifica aggiuntiva" se il backend la supporta.
**Sezione patch**: pannello espandibile/drawer con diff syntax-highlighted per file, file aggiunti/rimossi, riassunto e pulsante "Copia/esporta diff". Non applicare patch al repository senza conferma esplicita dell'utente.
**Responsive**: utilizzabile anche da telefono; sidebar collapsible; leggibilità e navigazione tastiera.

### 2.2 Comportamenti che devono essere visibili (REQUISITO ESSENZIALE)
- `Auto`: mostra quando il router sceglie `NESSUN_DIBATTITO`, `DIBATTITO_GIUDICE` o `DIBATTITO_GIUDICE_VERIFICA`; mostra una motivazione breve e non sensibile.
- `Sempre`: l'utente forza il dibattito e il Judge, scavalcando il routing automatico (non necessariamente forza test/verifica aggiuntiva).
- `Mai`: l'utente forza l'assenza di dibattito. **La risposta finale arriva direttamente dal Coding Agent** e la chat comunica chiaramente che non si è svolta una revisione multi-agente. Non inserire un agente verificatore nascosto in questo ramo.
- `DIBATTITO_GIUDICE`: mostra almeno i contributi effettivi di due revisori, uno o più scambi argomentativi configurabili, poi messaggio del Judge con giudizio e motivazione sintetica, quindi risposta finale comprensibile all'utente. **Non inventare divergenze forzate**: i revisori possono concordare.
- `DIBATTITO_GIUDICE_VERIFICA`: come sopra ma aggiungi una verifica tecnica reale, se disponibile in ambiente autorizzato (test, lint o controlli statici) e mostrane l'esito. Se non è disponibile, segnala `verification_unavailable`; non spacciare test mancanti per eseguiti. Specifica se il Judge vede i risultati della verifica.
- Mostra lo **streaming** dei messaggi mentre si generano, indicatore di agente attivo e stato `in corso/completato/errore/annullato`. Le discussioni non devono comparire tutte insieme solo al termine.
- Mantieni **cronologia persistente** e recupero dopo refresh/riconnessione, senza duplicare bolle.
- I testi visualizzati degli agenti sono **messaggi pubblici deliberati**, con risultati/argomenti brevi, NON chain-of-thought interne, prompt di sistema o credenziali.
- Distinzione chiara tra **valutazione del rischio** (input router), **verdetto del Judge** (sulla patch) e **messaggio finale** (per l'utente).

### 2.3 Due casi d'uso necessari
**Caso A: task di coding con repository**: utente seleziona un progetto autorizzato, descrive il bug/funzionalità; Coding Agent legge il contesto consentito e prepara una patch in un workspace isolato; Difficulty Estimator stima la complessità in parallelo; Patch Analyzer estrae segnali; Router seleziona il flusso; in chat arrivano risultati, discussioni e messaggio finale; diff visionabile/esportabile. Non modificare la working tree originale in automatico.
**Caso B: richiesta di programmazione senza repository**: utente chiede spiegazioni o snippet; sistema risponde in chat anche senza diff. Non creare patch fittizie. Puoi usare la modalità normale (risposta diretta) e segnalare che le funzionalità legate al patch routing non sono applicabili. Per forzare un dibattito su una domanda testuale, permetti ai revisori di discutere la proposta del Coding Agent, senza fingere una diff.

## 3. Flusso degli agenti — riprodurre il diagramma allegato

```
Richiesta utente + contesto progetto
           |                           \
           v                            v
       Coding Agent           LLM Difficulty Estimator
           |                            |
       Patch proposta              Difficoltà stimata
           |                            |
       Patch Analyzer                  |
           |                            |
       Analisi patch -------------------+
                            |
                          Router
                      /      |       \
           Nessun dibattito  Dibattito   Dibattito + Judge
             (diretto)     + Judge     + verifica aggiuntiva
                     \       |        /
                      Risposta finale in chat
```

**Parallelismo**: esegui il Difficulty Estimator mentre il Coding Agent lavora, quando disponibili issue e repository context; il router **attende entrambi** i risultati necessari. Evita task orfani e preserva ordine logico degli eventi. La Patch Analysis può usare metriche statiche come default (diff size, files changed, file paths, test files touched, aree sensibili configurabili); interfaccia opzionale per analisi LLM successiva. Le feature sono euristiche, non verità sulla qualità.

**Router**: implementa inizialmente una funzione Python **deterministica e configurabile**, con input `issue_difficulty`, `patch_features`, `user_override`, `verification_available`, output `strategy`, `reason`, `signals`. **Non addestrare un modello ML**. Esempio: basso rischio → diretto; rischio medio → dibattito+giudice; rischio alto → dibattito+giudice+verifica (se disponibile). Definisci soglie semplici e commentate nei file config. Mostra la motivazione in linguaggio leggibile. Override `Sempre/Mai` prevale.

**Agenti richiesti**: `coding_agent`, `difficulty_estimator`, `patch_analyzer`, `router`, `reviewer_a`, `reviewer_b`, `judge`, `verification_tool`. Il router non deve essere un LLM nascosto; `patch_analyzer` può essere codice Python. Ogni agente che comunica all'utente emette eventi salvati e mostrati nella chat.

**Verifica e sicurezza**: le patch sono artefatti, NON comandi da eseguire automaticamente. Se abiliti test o tool, usa un workspace isolato/ambiente sandbox e controlli di autorizzazione, timeout e limiti di risorse. Se non puoi eseguire davvero la verifica, fallisci in modo esplicito o degrada in modo trasparente al dibattito senza test, registrando la differenza. Non eseguire shell arbitraria suggerita dall'LLM.

## 4. Eventi e persistenza: vedere le discussioni REALI
Usa gli schemi e l'API di `docs/CONTRATTI_API_EVENTI.md`. Ogni step significativo produce eventi server-side **prima** di essere inviato via SSE. Le bolle chat devono derivare da questi eventi reali: niente messaggi finti in modalità reale e niente Judge/Reviewer quando non eseguiti.

Tipi minimi: `user_message`, `run_started`, `agent_started`, `agent_message_delta` (stream), `agent_message_completed`, `difficulty_estimated`, `patch_proposed`, `patch_analyzed`, `route_selected`, `reviewer_message`, `judge_decision`, `verification_started`, `verification_result`, `final_response`, `run_failed`, `run_cancelled`, `run_finished`.

Quando il provider LLM non supporta streaming per uno step, invia comunque eventi `started` + `completed` appena disponibili. Il mock deve usare eventi differiti ma riproducibili, con **messaggi distinti per i rami** per dimostrare la UI, senza mascherarli come chiamate reali.

## 5. Design e componenti React
Crea almeno: `AppShell`, `UnifiedSidebar`, `ChatPage`, `DebateDetailPage`, `MetricsDashboardPage`, `ExperimentsPage`, `DatasetsPage`, `ReplayPage`, `AgentsPage`, `RouterPage`, `SettingsPage`, `ConversationSidebar`, `MessageList`, `MessageBubble`, `RoleAvatar`, `AgentStatusIndicator`, `DebateModeSelector`, `ChatComposer`, `RoutingDecisionCard`, `DebateRoundAccordion`, `AgentParticipantsCard`, `SessionStatsCard`, `PatchDiffPanel`, `JudgeVerdictCard`, `FinalAnswerCard`, `VerificationResultCard`, `RunTimeline`, `ErrorNotice`, `MetricsFilters`, `MetricsKpiCard`, `MetricsStrategyChart`.

Usa componenti modulari, type-safe, non un singolo file monolitico. `docs/UI_SPEC_MOCKUP_V3.md` è la specifica visuale vincolante; `docs/PRODOTTO_UI_UX.md` completa i comportamenti della chat. Evidenzia visivamente che un messaggio è del Coding Agent, di Reviewer A, Reviewer B, del Judge o della risposta finale, ma mantieni contrasto accessibile. L'interfaccia deve restare ordinata: gli eventi tecnici possono essere compatti/espandibili; i messaggi effettivi degli agenti devono essere leggibili come in una chat di gruppo.

Esempio richiesto:
- Utente: "Correggi il bug nel login e proponi una patch"
- Sistema: "Sto analizzando la richiesta..."
- Coding Agent: "Ho modificato `auth.py`. Ecco la patch."
- Sistema: "Dibattito attivato: modifiche a file sensibili."
- Reviewer A: "La validazione del token è coerente, ma manca..."
- Reviewer B: "Concordo sul punto... propongo di aggiungere..."
- Judge: "Verdetto: modifiche necessarie. Motivazione: ..."
- Assistente finale: "Ho preparato una patch, ma la revisione ha individuato..."
Questi sono esempi **illustrativi**, non risposte hardcodate del provider reale.

## 6. API e backend
Implementa l'API specificata in `docs/CONTRATTI_API_EVENTI.md`, con validazione, error handling e schema OpenAPI. Mantieni la pipeline come service separato dai controller HTTP e dal provider LLM, evitando che il frontend contenga logica di routing.

Database minimo: `Project`, `Conversation`, `Message`, `Run`, `RunEvent`, `PatchArtifact`, `AgentDecision`; timestamps UTC, ID stabili, sequenze monotone per conversazione; la UI può ordinare per sequenza e riconnettere via Last-Event-ID. Eventuali token/costi possono essere metadati tecnici visibili in un pannello dettagli, non nella timeline principale.

Repository/project context: per MVP seleziona repository locali in un'**allowlist server-side** configurata, senza permettere input arbitrario di percorsi o comandi. I file grandi/secret e `.env` non vanno esposti al provider senza selezione; imposta limiti su dimensione e numero di file. Diff e file contenuti devono passare da controlli appropriati. Eventuali integrazioni GitHub sono successive, non un prerequisito.

## 7. Configurazioni e requisiti non funzionali
- README con installazione, prerequisiti, `frontend` e `backend`, `.env.example`, provider mock e provider reale, modalità operative e screenshot/demo.
- Funzionamento base completamente **offline col MockProvider**, senza token API.
- Per provider reali, limiti: max turni di dibattito, timeout per call, max tokens per run, max costo stimato, cancellazione dal client, handling di rate limit e parsing non valido.
- Errori visibili e onesti; se la patch non può essere prodotta, non dichiarare di averla creata; se Judge è indisponibile, non inventarne il responso.
- Frontend accessibile: focus visibile, ARIA, contrasto, tastiera, mobile.
- Sicurezza: sanitizzazione Markdown e diff (nessuna HTML injection), CORS stretta, segreti mai al browser, controlli per input non affidabili da repository/patch, niente esecuzione automatica di script non autorizzati, nessun accesso unrestricted al filesystem.
- Nessuna autenticazione multiutente obbligatoria nell'MVP locale; esplicita che per deployment pubblico servirebbero auth, isolamento tra utenti e hardening.

## 8. Milestone: implementa, non limitarti a descrivere
**M1 — Scaffolding e mock**: monorepo, backend FastAPI, frontend React+TS+Vite, database/ORM, modelli, MockProvider. UI navigabile e mock di una conversazione.
**M2 — Chat persistente real-time**: invio messaggi, SSE, delta/complete, replay dopo refresh, indicatori stato, errore/cancel.
**M3 — Team agenti e router**: Coding Agent, Difficulty Estimator in parallelo, Patch Analyzer statico, routing auto/manuale, vero dibattito A/B, Judge, flusso senza dibattito.
**M4 — Patch e progetti**: selezione repository approvati, diff reale, viewer, esportazione, gestione dell'assenza patch, verifica opzionale solo se isolata.
**M5 — Provider reale**: adapter con key server-side, gestione limiti/rate limit, esercitazione manuale verificata su un piccolo repo di test; le chiamate reali non devono essere obbligatorie nei test automatici.
**M6 — Pagine richieste dai mockup**: dettaglio dibattito a round, dashboard metriche da dati reali, pagine Esperimenti/Dataset/Replay/Agenti/Router/Impostazioni minime ma funzionanti. **M7 — Test e consegna**: test unitari/integrativi, scenari E2E (diretto, dibattito, dibattito+verifica/fallback, chat generica senza patch, pagina metriche), screenshot della UI realmente in esecuzione, README, architettura, note di sicurezza e limiti.

Lavora progressivamente. Se c'è un repository esistente, prima analizzalo e riutilizza ciò che è compatibile. Puoi creare commit per milestone se hai accesso. Non aspettare conferme su dettagli minori: fai scelte ragionevoli e documentale. Chiedi input solo se assolutamente bloccante (es. credenziali necessarie per un'integrazione esterna), ma il **mock resta sempre utilizzabile**.

## 9. Criteri di accettazione: progetto FINITO solo quando
1. Avvio locale di frontend e backend documentato e realmente testato.
2. Invio messaggio e ricezione di **risposta finale** anche senza API key (mock).
3. Tre rami esercitabili dall'interfaccia; `Mai` = nessuna discussione/giudice; `Sempre` = discussione vera e giudizio; `Auto` = decisione esplicita del router con motivazione.
4. Chat in streaming che visualizza **messaggi reali dei revisori e del giudice**, con ruoli, timestamp e ordine corretto.
5. Storico persistente dopo refresh, stream che riprende senza duplicati, gestione errori e annullamento.
6. Patch reali visualizzabili quando il Coding Agent opera su repo autorizzato; assenza di diff gestita correttamente.
7. Branch con verifica aggiuntiva distingue esito vero, test falliti, test non disponibili ed errore infrastrutturale.
8. Nessun segreto sul frontend, nessuna modifica automatica del repo originale, niente tool execution non autorizzata.
9. Test backend e frontend passati, smoke E2E documentato, codice leggibile e typed.
10. Nessun requisito di pubblicazione o report scientifico; sì a Esperimenti, Dataset, Metriche e Replay come funzionalità operative rappresentate dai mockup.
11. Le schermate Chat, Dibattito e Metriche sono molto fedeli ai mockup allegati e sono costruite in React, non immagini statiche.
12. La dashboard non inventa accuracy/confidenza/costi; in assenza di dataset etichettato mostra KPI operativi o empty state.

## 10. Cosa consegnare
Repository completo, README, `.env.example`, lockfile, test, API documentata, demo mock preimpostata accessibile da UI, eventuali immagini della UI, breve report "cosa funziona / cosa resta opzionale" e comandi **verificati** per replicare. Non rispondere soltanto con una proposta architetturale; crea i file e avvia i test.

### Documenti che fanno parte della specifica
- `diagrams/diagramma_originale_utente.webp` — unico diagramma fornito dall'utente, riferimento primario per il business flow.
- `diagrams/architettura_app.mmd` — traduzione del diagramma con streaming verso chat.
- `docs/PRODOTTO_UI_UX.md` — requisiti interfaccia e storyboard.
- `docs/CONTRATTI_API_EVENTI.md` — modelli dati, endpoint ed eventi.
- `docs/LOGICA_AGENTI.md` — ruoli, router, protocollo dibattito, politiche di errore.
- `docs/TEST_DI_ACCETTAZIONE.md` — criteri verificabili e casi E2E.
- `mockup/01_chat_principale.webp`, `02_dibattito_agenti.webp`, `03_dashboard_metriche.webp` — **riferimenti visivi primari forniti dal committente**.
- `docs/UI_SPEC_MOCKUP_V3.md` — specifica visuale, mapping React e requisiti per tutte le pagine.
- `mockup/chat_demo_statica.html` — esempio precedente, **secondario** e non prodotto finito.
- `examples/` — dati demo e configurazione senza credenziali.
