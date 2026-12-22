> **V3 — PRIMA DI QUESTO DOCUMENTO leggi `UI_SPEC_MOCKUP_V3.md`: per layout e stile i tre mockup allegati prevalgono su ogni wireframe sottostante.**

# Product & UX specification — chat con team di agenti

## 1. Visione e ambito
App web desktop/mobile in cui l'utente interagisce con agenti di sviluppo software in una conversazione persistente. Il focus è rendere **trasparente e comprensibile** il lavoro: chi ha scritto cosa, quando è partito il dibattito, cosa hanno detto reviewer e Judge, quali test sono stati eseguiti e qual è il risultato finale. Non è una piattaforma per pubblicare risultati scientifici.

## 2. Utente e navigazione
- Prima apertura: schermo con "Nuova conversazione", selezione opzionale di un progetto/repo autorizzato, scelta provider mock/real se disponibile.
- La sidebar elenca le conversazioni ordinate per ultimo aggiornamento. Ogni chat ha titolo ricavato dal primo messaggio, rinominabile.
- Se l'utente non seleziona repo: il sistema può comunque rispondere a richieste di programmazione, ma **non deve inventare una patch**.
- Il pannello centrale mantiene la cronologia in ordine cronologico e recupera messaggi prima del refresh.
- Alla fine il composer consente textarea, controllo modo dibattito, invio, annullamento in corso.

## 3. Wireframe logico (non è una schermata già implementata)

```text
┌───────────────────────┬─────────────────────────────────────────────────────────────┐
│ + Nuova chat          │  Team AI • Progetto: demo-repo   [Auto | Sempre | Mai]     │
│ Progetto corrente     ├─────────────────────────────────────────────────────────────┤
│                      │                             [UTENTE] Correggi login...    │
│ Conversazioni         │  [SISTEMA] Avvio Coding Agent e stima della difficoltà     │
│ • Bug login           │  [CODING AGENT] Proposta di patch: 2 file [Apri diff]     │
│ • Test endpoint       │  [ROUTER] Dibattito attivato: rischio medio                │
│ • Refactoring         │  [REVIEWER A] Il controllo token è incompleto...          │
│                      │  [REVIEWER B] Il caso token scaduto non è coperto...      │
│                      │  [JUDGE] Modifiche necessarie. Motivazione...              │
│                      │  [RISPOSTA FINALE] Ti consiglio di correggere...           │
│                      ├─────────────────────────────────────────────────────────────┤
│                      │  Scrivi una richiesta...                    [Invia] [Stop] │
└───────────────────────┴─────────────────────────────────────────────────────────────┘
```

Il mockup navigabile statico è `mockup/chat_demo_statica.html`, *esempio di linguaggio visuale e contenuto*, non componente applicativo.

## 4. Tipi di bolla e gerarchia
- **User**: a destra, una tonalità distinta, timestamp.
- **Coding Agent**: a sinistra, header "Coding Agent", stato e messaggio; action "Visualizza diff" se disponibile.
- **Reviewer A / Reviewer B**: a sinistra, bolle di gruppo; distingui nome e avatar, non necessariamente colore eccessivo.
- **Judge**: scheda dedicata con `VERDETTO`, sintesi, criticità, azione consigliata; nel flusso di chat, non in una pagina separata.
- **Finale**: risposta conclusiva dell'assistente, sempre presente; mai nascondere la decisione del Judge dentro la sola risposta finale.
- **Router / Estimator / Patch Analyzer**: messaggi di stato **compatti**, espandibili per vedere difficoltà, feature e motivazione; non simulare turni di chat se non producono messaggi reali.
- **Verification Tool**: riepilogo test run/pass/fail/unavailable; link a log sanitizzati e relativi errori.

## 5. Interazioni
- Modalità `Auto`: il sistema decide, il risultato è visibile.
- Modalità `Sempre`: forza reviewer e Judge; se non è disponibile provider/reviewer, mostra errore e non inventare scambio.
- Modalità `Mai`: risposta diretta Coding Agent, senza Judge e senza bolle dei Reviewer; indicatore `Dibattito non attivato`.
- Bottone `Mostra dettagli` per durata, token, scelta router e feature; dettagli NON devono sovrastare la chat.
- `Apri diff`: apre drawer con file tree, unified diff, syntax highlight, copia diff, chiudi.
- `Ferma`: interrompe la generazione e crea un evento `run_cancelled` persistito. Non mostra "completato".
- Retry (facoltativo MVP): crea un nuovo run, non riscrive arbitrariamente messaggi passati.
- Badge di stato in UI usa etichette comprensibili: `In generazione`, `Dibattito`, `Verifica`, `Completato`, `Errore`, `Annullato`.

## 6. Storyboard di tre percorsi
**S1: Auto→Diretto**: richiesta breve → Coding Agent propone → Router valuta low → segnale "Nessun dibattito" → risposta diretta. Non mostra reviewer, Judge o test fittizi.
**S2: Auto/Sempre→Dibattito**: richiesta → patch → route → Reviewer A → Reviewer B → eventuale replica → Judge con esito → risposta finale. Tutto visibile durante l'elaborazione.
**S3: Auto→Dibattito+Verifica**: come S2, più evento di verifica reale e Judge che incorpora i risultati. In assenza di ambiente autorizzato, segnale "Verifica non disponibile" e fallback esplicito.

## 7. Stile suggerito
Interfaccia ispirata alle chat moderne: composizione pulita, ampia leggibilità dei diff, avatar coerenti, animazione discreta sui messaggi in streaming, light/dark mode opzionale. Non clonare loghi/brand WhatsApp. Usa design tokens CSS e layout responsive: desktop split sidebar/conversation, mobile sidebar drawer.

## 8. Edge cases UX
- Nessun progetto: normale assistenza coding, no diff inventata.
- Patch vuota: show `Nessun cambiamento prodotto`, non lancia analyzer fittizio.
- Modello/API key assente: MockProvider attivo e UI esplicitamente marcata `Modalità demo`.
- Riconnessione: eventi persistiti ricaricati e unici per ID, nessuna doppia bolla.
- Chat in errore: rimane consultabile; errore spiegato senza credenziali.
- Judge rifiuta patch: non dichiarare soluzione corretta né applicare automaticamente.
- Test passati: non equivale a "patch sicuramente corretta".
