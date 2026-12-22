# AgentDebate — Web App Multi-Agente per Coding

Applicazione web full-stack (**React + TypeScript + Vite + Tailwind CSS** e **Python + FastAPI + SQLite/SQLAlchemy**) per collaborare con un team di agenti AI dedicati allo sviluppo software con routing adattivo, streaming **Server-Sent Events (SSE)** in tempo reale, dibattito trasparente a round, verdetto separato del Judge e dashboard metriche reali.

---

## Architettura e flusso multi-agente

```text
Richiesta utente + contesto progetto (opzionale)
           |                             \
           v                              v
      Agente Code                Difficulty Estimator
    (coding_agent)               (in parallelo, senza diff)
           |                              |
   Patch isolata (se repo)       Difficoltà stimata
           |                              |
     Patch Analyzer                       |
  (statico o not_applicable)              |
           \                              /
            +------------+---------------+
                         v
               Router deterministico
              (policy configurabile)
            /            |             \
      direct       debate_judge     debate_judge_verify
   (Nessun dib.)  Research↔Critic   Research↔Critic + Verifica isolata
         |               |                      |
         |            Agente Judge          Agente Judge
         \               |                     /
          +--------------+--------------------+
                         v
            Risposta finale persistita + SSE
```

### Mappatura ruoli (Backend ↔ Interfaccia)
| ID interno | Nome in UI | Ruolo |
|---|---|---|
| `coding_agent` | **Agente Code** | Analizza richiesta/repo, genera codice e propone patch in workspace isolato |
| `reviewer_a` | **Agente Research** | Valuta correttezza algoritmica, architettura e best practice (indipendente al Round 1) |
| `reviewer_b` | **Agente Critic** | Verifica casi limite, sicurezza, gestione errori e copertura di test |
| `judge` | **Agente Judge** | Emette un verdetto strutturato (`approved` / `changes_requested` / `uncertain`) distinto dalla risposta finale |
| `difficulty_estimator` | Difficulty Estimator | Stima `low / medium / high / unknown` in parallelo ad Agente Code |
| `patch_analyzer` | Patch Analyzer | Analizza staticamente gli unified diff (file, righe, test, pattern sensibili) o segnala `not_applicable` |
| `router` | Router | Funzione Python deterministica (nessun modello ML nascosto), configurabile da UI |
| `verification_tool` | Verifica Tecnica | Esegue `python -m pytest -q` solo in copia temporanea isolata se `ENABLE_SANDBOX_VERIFICATION=true` |

---

## Prerequisiti

- **Python 3.11+** (testato su Python 3.12.8)
- **Node.js 20+** e **npm 10+** (testato su Node v22.17.0 / npm 10.9.2)

---

## Avvio rapido in locale

### Opzione A — Un solo comando (Windows PowerShell)
Dalla cartella principale del progetto:
```powershell
.\start_dev.ps1
```
Lo script avvia automaticamente:
- **Backend FastAPI:** `http://127.0.0.1:8000` (Documentazione OpenAPI: `http://127.0.0.1:8000/docs`)
- **Frontend React/Vite:** `http://localhost:5173`

### Opzione B — Avvio manuale separato

#### 1. Backend (FastAPI + SQLite)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

#### 2. Frontend (React + TypeScript + Vite)
In un secondo terminale:
```powershell
cd frontend
npm install
npm run dev
```
Apri il browser su **http://localhost:5173**.

---

## Modalità Demo (MockProvider) vs Provider LLM Reale

Di default l'applicazione avvia con **`LLM_PROVIDER=mock`** (completamente offline, zero API key e zero costi). Tutti gli output e i conteggi token generati in modalità demo sono esplicitamente marcati `Demo` / `mock` e **non vengono mai sommati come spese USD reali**.

Per collegare un provider LLM reale compatibile con Chat Completions API (OpenAI, OpenRouter, Ollama/LM Studio locale, Gemini OpenAI-compatible):
1. Copia `.env.example` in `.env` nella root del progetto (non committare mai `.env`).
2. Imposta le variabili lato backend:
   ```env
   LLM_PROVIDER=openai_compatible
   LLM_BASE_URL=https://api.openai.com/v1
   LLM_API_KEY=sk-...
   LLM_MODEL=gpt-4o-mini
   ```
3. Riavvia il backend FastAPI.

> **Sicurezza:** `LLM_API_KEY` resta esclusivamente sul backend; nessuna credenziale viene mai inviata al browser, inclusa in `VITE_*` o scritta nei log degli eventi.

### Abilitare la verifica tecnica isolata (opzionale)
Di default `ENABLE_SANDBOX_VERIFICATION=false`: quando il router seleziona `debate_judge_verify`, l'app segnala in modo trasparente `Verifica non disponibile` senza fingere test superati.
Impostando `ENABLE_SANDBOX_VERIFICATION=true` in `.env`, il backend esegue il comando fisso autorizzato `python -m pytest -q` dentro una copia temporanea del repository selezionato (mai sulla working tree originale).

---

## Test automatici

### Backend (`pytest`)
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
Copre:
- Patch Analyzer statico (diff validi, file sensibili, assenza repo `not_applicable`, vuoti, malformati)
- Router deterministico (`never`, `always`, `auto` low/medium/high, fallback `verification_unavailable`)
- Pipeline completa dei 3 rami + scenario BFS senza repository + errore simulato `[simulate_error]`
- Diff reale in workspace isolato e verifica pytest in sandbox temporanea
- Sicurezza allowlist (blocco path traversal, blocco `.env`/`.key`, immutabilità working tree, assenza leak API key)
- Dataset JSON/JSONL, Esperimenti batch con ground truth, Metriche senza KPI inventati
- Provider reale `OpenAICompatibleProvider` testato offline con `httpx.MockTransport` (streaming SSE, usage, JSON parsing, redazione segreti)

### Frontend (`Vitest` + Build TypeScript)
```powershell
cd frontend
npm run build
npm test
```

---

## Scenari verificabili subito dalla UI (offline con MockProvider)

1. **Richiesta generica senza repository (`Auto → Dibattito`):** seleziona *Nessun repository* e invia `"Scrivi una funzione Python che trova il cammino più breve tra due nodi usando BFS."` → `Patch Analyzer: Non applicabile`, nessun diff inventato, 2 round di dibattito, verdetto `Soluzione approvata`, risposta finale coerente.
2. **Task su repository ad alto rischio (`Auto → Dibattito + Verifica`):** seleziona `demo-auth-service` e invia `"Correggi il bug nella validazione del token scaduto e proponi una patch."` → diff reale visionabile/esportabile nel drawer senza modificare i file originali, `VerificationResultCard` trasparente (`unavailable` o `passed` se sandbox attiva), verdetto `Modifiche richieste`.
3. **Risposta diretta (`Mai`):** imposta modalità `Mai` e invia `"Aggiungi un commento alla funzione foo."` → risposta diretta di Agente Code, badge `Nessun dibattito eseguito`, nessun revisore né Judge.
4. **Dataset, Esperimenti, Metriche e Replay:** vai su **Dataset** → *Carica Dataset Demo (5 task)* → vai su **Esperimenti** → avvia un batch → consulta **Metriche** (accuratezza reale con `n=5`, zero costi inventati) e **Replay** passo-passo senza richiamare modelli.

---

## Stato di consegna: cosa funziona e limiti dell'MVP

### Implementato e verificato
- Tutte le 9 pagine della navigazione unificata: **Chat**, **Dettaglio Dibattito**, **Metriche**, **Esperimenti**, **Dataset**, **Replay**, **Agenti**, **Router**, **Impostazioni**.
- Streaming SSE DB-first con sequenze monotone `seq`, riconnessione tramite `Last-Event-ID`/`after_seq`, deduplicazione client-side, persistenza dopo refresh e annullamento run (`Ferma`).
- Generazione unified diff reale in workspace temporaneo isolato con esportazione `.diff` e blocco path traversal / file sensibili.
- Provider intercambiabile (`MockProvider` + `OpenAICompatibleProvider`) con limiti di token, costo, durata e sanitizzazione errori.
- Sanitizzazione Markdown contro HTML/script injection.

### Limiti noti / opzionali oltre MVP
- Applicazione **locale single-user**: per deployment pubblico in rete sarebbero necessari autenticazione multiutente, isolamento tenant, rate-limiting HTTP e containerizzazione dedicata per la sandbox dei test.
- L'applicazione diretta di patch alla working tree (`POST /api/runs/{run_id}/apply`) è intenzionalmente omessa nell'MVP per sicurezza; l'utente può ispezionare, copiare ed esportare il file `.diff`.
- L'upload di file arbitrari nel composer è disabilitato in modo esplicito a favore della selezione di repository nell'allowlist server-side.
