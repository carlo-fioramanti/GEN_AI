# SPECIFICA VISIVA VINCOLANTE — AgentDebate

## Riferimenti visivi (allegati, non esempi generici)
La UI deve ispirarsi **strettamente** ai tre mockup forniti dal committente, senza interpretazioni radicali. Sono i riferimenti estetici principali:

1. `mockup/01_chat_principale.webp` — schermata principale della chat multi-agente.
2. `mockup/02_dibattito_agenti.webp` — dettaglio del dibattito, round e verdetto Judge.
3. `mockup/03_dashboard_metriche.webp` — dashboard filtri, KPI, confronti, esperimenti e dataset.

Il `mockup/chat_demo_statica.html` proviene dalla versione precedente: **non** prevale sui tre screenshot nuovi. Usalo solo come esempio di dati di chat.

Non utilizzare gli screenshot come sfondo o semplice immagine a pieno schermo. Ricostruisci layout, tipografia, componenti, dati e interazioni in React/CSS responsivo, mantenendo i testi selezionabili e le interfacce accessibili. Puoi usare icone Lucide React e un sistema di grafici reale, per esempio Recharts. Le immagini non sono pagine funzionanti.

## Design system condiviso
- Nome applicazione: **AgentDebate**. Identità purple/lavender + white/off-white, look SaaS moderno, tono professionale. Sidebar lavanda molto chiaro, body bianco, bordi sottili grigio-lilla, ombre soft, radius 12–18 px, spaziatura ariosa.
- Colore primario suggerito: viola `#6D4BE8`; viola secondario `#8D73F7`; background applicazione `#FAFAFE`; sidebar `#F6F4FF`; viola chiarissimo `#EEE8FF`. Colori di stato: green per successo/attivo; amber per warning/difficoltà; red per errori. Puoi correggere valori esatti per contrasto WCAG.
- Usa font sans moderno (es. Inter o stack system), grandi titoli scuri, dimensioni testo leggibili, gerarchie regolari e icone outline.
- Breakpoint: desktop sidebar permanente 240–260 px; tablet sidebar collassabile; mobile navigazione drawer e pannelli laterali trasformati in bottom sheet/accordion; nessun overflow orizzontale.
- Barre di stato e pill rappresentano solo dati reali: `Dibattito attivo`, `Router attivo`, `Completato`, `In corso`, `Errore`, `Verifica non disponibile`. Non usare status inventati o fissati staticamente.
- Coerenza tra pagine: stesso header, sidebar, menu, tokens, componenti, interazioni e identità visiva. Gli screenshot mostrano menu diversi per ragioni di composizione: implementa un menu **unificato**.

## Navigazione dell'app
Sidebar suggerita, nello stile esatto dei mockup:
**Chat**, **Esperimenti**, **Dataset**, **Metriche**, **Replay**; separatore; **Agenti**, **Router**, **Impostazioni**.

Le voci devono essere vere route React con contenuto significativo, almeno in versione essenziale. Se una funzione non è ancora implementata, mostra un empty state esplicito, non una schermata apparentemente completa con dati fasulli. In fondo alla sidebar: stato connessione/provider (es. `Modalità demo` o `Sistema attivo`). Su mobile menu a scomparsa.

## Pagina 1 — Chat multi-agente (`/chat` o `/chat/:id`)
**Riferimento visivo:** `01_chat_principale.webp`.

Composizione desktop:
- Header: icona bubble e titolo `Chat multi-agente`; badge dinamico `Dibattito adattivo`/`Dibattito forzato`/`Dibattito disattivato`; badge `Router attivo` solo quando ha realmente deciso; pulsanti impostazioni/notifiche se implementati.
- Colonna principale: timeline chat, con utente a destra in bolla lavanda, system/agent a sinistra; titolo/ruolo/timestamp; Markdown e codice formattati correttamente, code block e link diff.
- L'evento di routing deve avere una **card grafica** simile allo screenshot con due riquadri affiancati: `Analisi task` (difficoltà) e `Decisione router` (es. `Attiva dibattito`), motivazione e `Apri dettagli`.
- Quando il dibattito comincia, mostra una card `Avvio dibattito tra N agenti` con mini-card/avatar colorati: **Agente Code** (viola), **Agente Research** (azzurro), **Agente Critic** (verde), **Agente Judge** (arancio). Mostra solo agenti effettivamente partecipanti; non dichiarare sempre 4 agenti.
- A destra: pannello `Sessione` con difficoltà stimata, token (effettivi o stima marcata), latenza misurata; card `Agenti` con stato singolo (in esecuzione/in attesa/concluso). Numeri `≈ 7.200`, `≈18 s` nello screenshot sono solo segnaposto grafici: **non hardcodarli come misure reali**.
- Composer sempre accessibile in basso, textarea multilinea e pulsante viola `Invia`; selettore `Auto | Sempre | Mai` nelle opzioni della sessione; upload file SOLO se supportato, altrimenti disabilitato con spiegazione. Pulsante Stop mentre run attiva.
- Sidebar può includere `Nuova chat` e cronologia, integrando la nav senza perdere l'estetica del mockup.
- La chat è l'interfaccia primaria e deve mostrare risposta conclusiva per ogni richiesta; quando non viene attivato il dibattito, compare solo la risposta del Code Agent e badge `Nessun dibattito` (no Judge inventato).

## Pagina 2 — Dettaglio dibattito (`/debates/:runId` o drawer dalla chat)
**Riferimento visivo:** `02_dibattito_agenti.webp`.

- Header `Dibattito tra agenti`, badge dinamico `Dibattito attivo`/`Completato`/`Interrotto`.
- Card `Task`: testo dell'input originale, contesto e eventuale link alla patch.
- Rounds visivi espandibili: `Round 1 — Proposte e prime valutazioni`, `Round 2 — Validazione e convergenza`, ecc. Ogni round ha numero reale, stato, timestamp, messaggi separati con avatar/ruolo e contenuto ricevuto via SSE.
- Membri: `Agente Code`, `Agente Research`, `Agente Critic`, `Agente Judge`. **Il Code Agent** produce la proposta iniziale, Research/Critic eseguono review; Judge decide alla fine. Le denominazioni UI non obbligano a usare 4 LLM differenti: condividere un modello con system prompt diversi è lecito, ma ogni intervento deve corrispondere a una vera invocazione o a un output mock esplicitamente marcato.
- La card `Decisione del giudice` mostra verdetto reale (approvata / modifiche richieste / incerta / non conclusa) e motivazione pubblica sintetica.
- La card `Risposta finale` mostra testo effettivo della pipeline, distinto dal verdetto, copiabile; diff e risultati di verifica collegati se disponibili.
- Pannello destro con `Stato del dibattito` (round corrente/totale reale, token misurati o stimati, stato) e `Agenti partecipanti`. **Non mostrare “Confidenza 96%”** a meno che esista una definizione, uno score verificabile e una fonte chiara; non attribuire a una probabilità un numero inventato.
- Gli aggiornamenti devono apparire *durante* la discussione; un utente può espandere/collassare round precedenti senza bloccare lo streaming; link `Torna alla chat` e apertura dalla card routing/messaggio dibattito.
- Numero di round variabile; non fissare sempre due turni o convergenza artificiale.

## Pagina 3 — Dashboard metriche (`/metrics`)
**Riferimento visivo:** `03_dashboard_metriche.webp`.

- Header `Dashboard metriche`, descrizione delle prestazioni del sistema multi-agente. Barra filtri: dataset, task/tipo di run, intervallo date, aggiorna.
- Quattro KPI in alto: `Accuratezza` solo se esiste **ground truth** (altrimenti `Non disponibile` o sostituisci con `Run completate`); `Costo` reale/stimato con fonte; `Tempo medio` misurato; `Task` numero di run considerati. Badge variazione soltanto con periodo/base di confronto disponibili.
- Grafico `Accuratezza per strategia` **solo per run etichettate** (benchmark caricati). Per chat normali mostra invece `% run completate` o conteggi per strategia, con titolo corretto. Grafico `Costo per strategia` usa misure/somme reali, unità e denominatore chiari (per run o totale).
- Card `Esperimenti recenti` con righe da DB (strategy, task/dataset, metriche presenti, costo, stato, link); card `Dataset` con numero di dataset registrati e task disponibili, o empty state.
- Mantenere filtraggio reale, asse/bar tooltip e stati loading/empty/error. Nessuna tabella finta precompilata con HumanEval/MBPP/LiveCodeBench salvo quando **sono davvero importati**; gli screenshot usano valori dimostrativi.

## Pagine correlate di supporto
- `/experiments`: lancia batch controllati (o confronta run salvate) su un dataset importato, seleziona strategia (`single`, `always debate`, `adaptive`, `verify`), stop, lista risultati, dettaglio. NON significa obbligo di scrivere un paper.
- `/datasets`: importa un piccolo dataset JSON/JSONL di input, soluzione attesa/etichetta facoltativa, nome e conteggio; convalida schema, preview e rimozione. In prima milestone basta CRUD/import semplici e dataset demo esplicito.
- `/replay/:runId`: riproduce gli eventi persistiti con controlli play/pause, step/seek e velocità; non riesegue chiamate LLM e non modifica il risultato storico. Può essere fase successiva dopo SSE e persistenza.
- `/agents`: ruoli, descrizioni, modello assegnato, stato, prompt pubblici/config non riservate. No prompt interni/segreti esposti a utenti non autorizzati.
- `/router`: visualizza la politica deterministica, soglie, routing mode attivo, log decisione e motivazioni. Modifiche alle soglie solo se implementate con validazione e persistenza.
- `/settings`: provider/model, limiti costi/turni, tema, preferenze UX, gestione progetto/repo approvato. API key backend-only.

## Caso senza repository o senza patch
Uno dei vostri mockup chiede: `Scrivi una funzione Python che trova il cammino più breve fra due nodi usando BFS.` Questo **non** richiede necessariamente una patch Git. L'app deve supportare sia **chat generica di coding** sia **modifica di repository**.

- Senza repository: il Code Agent risponde con codice/testo; il Patch Analyzer segnala `not_applicable`/`no_patch`; il router può usare la difficoltà issue-only e l'override utente. Non creare un diff finto, non bloccare il dibattito.
- Con repository approvato: il Code Agent può proporre diff, Patch Analyzer fornisce feature, il router le combina con la difficoltà e il workflow si svolge come nel diagramma.
- Modalità `Mai`: è una risposta diretta **senza Judge né reviewers**; una risposta non revisionata non deve essere presentata come “approvata”.

## Fasi di implementazione per evitare tre dashboard statiche
**Fase A — Core chat:** shell React fedele al mockup 1 + mock provider + chat, agenti, router e final card, SSE, storage.
**Fase B — Dibattito:** dettaglio mockup 2, rounds/espansione/stato, verdict e finale, link bidirezionali con chat.
**Fase C — Analytics UX:** mockup 3 con metriche reali da backend; implementa dataset/esperimenti/replay in forma essenziale, non voci vuote.
**Fase D — Integrazione reale:** modelli LLM, repository, patch diff, verification sandbox se autorizzata; responsive, test e rifiniture.

## Qualità e accessibilità
- Evidenzia la route attiva, tooltip e keyboard navigation; aria labels; palette contrastata; loading e skeleton, offline e riconnessione.
- Test UI snapshot/componenti per routing card, rounds, verdict, final answer, filtri dashboard; test E2E per direct/debate/verify, routing con e senza repository e mobile.
- No UI ingannevole: l'interfaccia deve derivare da run persistite; numeri demo etichettati come demo e mai confusi con dati provider reali.
