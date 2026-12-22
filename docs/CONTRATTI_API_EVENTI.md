# API REST, streaming SSE, dati persistiti

Questi contratti sono guida implementativa per un MVP. I nomi possono essere adeguati in modo coerente se ragioni motivate; documentare gli scostamenti nell'OpenAPI. L'API è locale single-user per MVP, NON pronta per essere esposta pubblicamente senza auth.

## 1. Endpoint essenziali
| Metodo | URL | Scopo |
|---|---|---|
| `GET` | `/api/health` | Stato backend e provider attivo (mai secrets) |
| `GET` | `/api/projects` | Lista progetti/repo configurati e autorizzati |
| `POST` | `/api/conversations` | Crea una chat, opzionale `project_id` |
| `GET` | `/api/conversations` | Elenco chat |
| `GET` | `/api/conversations/{id}` | Metadati chat |
| `GET` | `/api/conversations/{id}/timeline` | Snapshot eventi/messaggi ordinati per seq |
| `POST` | `/api/conversations/{id}/messages` | Invia input utente, ritorna `run_id` senza bloccare |
| `GET` | `/api/conversations/{id}/events` | Streaming `text/event-stream`; resume da `Last-Event-ID` o `after_seq` |
| `GET` | `/api/runs/{run_id}` | Stato, strategy, tempi, errore sanitized |
| `POST` | `/api/runs/{run_id}/cancel` | Interrompi esecuzione se in corso |
| `GET` | `/api/runs/{run_id}/patch` | Diff/metadata con content type corretto |

**Opzionale dopo MVP**: `POST /api/runs/{run_id}/apply` con conferma esplicita e meccanismi rollback, sandbox/worktree e controllo di conflitti; NON implementare scrittura diretta del repository di origine nell'MVP.

## 2. POST del messaggio
```json
{
  "content": "Correggi la gestione del login nel repository selezionato",
  "debate_mode": "auto",
  "force_verification": false
}
```
`debate_mode`: `auto|always|never`. La conversazione possiede `project_id` opzionale. La response `202 Accepted`:
```json
{
  "message_id": "msg_123",
  "run_id": "run_123",
  "status": "queued"
}
```

## 3. Schema persistito di evento (concettuale)
```json
{
  "id": "evt_135",
  "conversation_id": "conv_123",
  "run_id": "run_123",
  "seq": 135,
  "type": "reviewer_message",
  "actor": "reviewer_a",
  "message_id": "msg_456",
  "timestamp": "2026-12-21T16:30:00Z",
  "payload": {
    "text": "Ho trovato un rischio sulla scadenza del token.",
    "display_name": "Reviewer A"
  }
}
```
Il backend deve scrivere l'evento su DB **prima** di emetterlo sulla connessione SSE. `seq` monotona e univoca per conversazione, `id` persistente. Il client deduplica per `id`/`seq`. EventSource può riconnettersi con l'ultimo ID visto. Non inviare nel payload chain-of-thought, tool secrets, system prompt o dati sensibili del repo.

## 4. Event types
| Evento | `actor` tipico | Uso UI |
|---|---|---|
| `user_message` | `user` | Bolla utente |
| `run_started` | `system` | Stato in corso |
| `agent_started` | `coding_agent`, `difficulty_estimator`, reviewer, judge | Indicatore typing |
| `agent_message_delta` | agente produttore | Append al messaggio aperto, con `message_id`, `delta`, `index` |
| `agent_message_completed` | agente | Chiudi bolla e persistila |
| `difficulty_estimated` | `difficulty_estimator` | Card compatta score/reason |
| `patch_proposed` | `coding_agent` | Card diff con `artifact_id` |
| `patch_analyzed` | `patch_analyzer` | Card compatta metriche |
| `route_selected` | `router` | Card "dibattito sì/no/perché" |
| `reviewer_message` | `reviewer_a|reviewer_b` | Bolla argomentazione (se non usi delta) |
| `verification_started` | `verification_tool` | Stato verifica |
| `verification_result` | `verification_tool` | Card pass/fail/unavailable |
| `judge_decision` | `judge` | Card giudice con verdict |
| `final_response` | `assistant` | Bolla finale per l'utente |
| `run_finished` | `system` | Stato completato |
| `run_failed` | `system` | Errore leggibile sanitized |
| `run_cancelled` | `system` | Stato annullato |

### Esempio `route_selected`
```json
{
  "type": "route_selected",
  "actor": "router",
  "payload": {
    "strategy": "debate_judge",
    "reason": "Patch su due moduli e difficoltà stimata media.",
    "inputs": {"difficulty": "medium", "files_changed": 2},
    "user_override": "auto"
  }
}
```
### Esempio `judge_decision`
```json
{
  "type": "judge_decision",
  "actor": "judge",
  "payload": {
    "verdict": "changes_requested",
    "summary": "Non è gestito il token scaduto.",
    "issues": ["Manca un test del caso edge"],
    "suggested_action": "Aggiungere gestione errore e test."
  }
}
```
### Esempio `verification_result`
```json
{
  "type": "verification_result",
  "actor": "verification_tool",
  "payload": {
    "status": "unavailable",
    "checks": [],
    "reason": "Non è stato configurato un ambiente di test isolato."
  }
}
```

## 5. Stato delle run
`queued -> coding/estimating -> analyzing -> routing -> (debating -> verifying?) -> finalizing -> completed`, con possibili finali `failed|cancelled`. La logica di stato non va derivata esclusivamente dalle bolle e non deve restare inconsistente in caso di disconnessione.

## 6. Modelli dati persistiti
- `Project(id, name, server_repo_path, config)`: path interno al server, non esporre valori riservati oltre il necessario.
- `Conversation(id, project_id?, title, created_at, updated_at)`.
- `Message(id, conversation_id, run_id?, actor, text, created_at, status)`; se messaggio streamato, collegato agli eventi delta.
- `Run(id, conversation_id, user_message_id, selected_strategy?, status, started_at, ended_at, provider, error?)`.
- `RunEvent(id, conversation_id, run_id, seq, type, actor, payload_json, timestamp)`.
- `PatchArtifact(id, run_id, diff, files_json, source, status, created_at)`.
- `AgentDecision(id, run_id, issue_difficulty?, patch_features_json?, route_reason?, judge_verdict?, metadata_json?)`.

## 7. Streaming e coerenza
- Un consumatore SSE in ascolto legge eventi nuovi; all'apertura il client carica `/timeline` poi si iscrive a SSE con `after_seq`, evitando race e duplicati.
- Il client non deve perdere eventi se la connessione si interrompe durante il dibattito.
- Delta su `message_id` devono assemblarsi senza duplicati; i messaggi completati sono autoritativi rispetto ai delta.
- Evitare implementazioni in cui SSE blocca il worker HTTP per l'intera durata della run; l'esecuzione deve continuare anche se il browser si disconnette.
- Per MVP single-worker, gestore task in-process persistito può bastare, purché riavvii/abbandoni siano gestiti e dichiarati. Per produzione: coda/job runner.


## 8. Estensione V3: rounds, replay e dashboard (richieste dai mockup)

Implementare queste risorse dopo la chat base, con dati realmente persistiti:

| Metodo | URL | Scopo |
|---|---|---|
| `GET` | `/api/runs/{run_id}/debate` | Round, interventi, Judge, risposta finale per la pagina Dibattito |
| `GET` | `/api/runs/{run_id}/replay` | Sequenza eventi/timestamp per riproduzione storica senza richiamare modelli |
| `GET` | `/api/metrics/summary` | KPI filtrati per date, task, dataset, strategy; distingue dati misurati da stimati |
| `GET` | `/api/metrics/by-strategy` | Aggregati per strategy, denominatore e unità chiari |
| `GET` | `/api/datasets` | Lista e conteggi dataset importati |
| `POST` | `/api/datasets` | Import JSON/JSONL validato e limitato nelle dimensioni |
| `GET` | `/api/datasets/{dataset_id}` | Preview task ed eventuali ground truth |
| `GET` | `/api/experiments` | Batch/run recenti e stato |
| `POST` | `/api/experiments` | Crea batch limitato su dataset, con strategy e budget |
| `GET` | `/api/agents` | Ruoli e modelli configurati, senza segreti |
| `GET` | `/api/router/config` | Policy e soglie visibili (solo non-sensitive) |

Per dettaglio dibattito aggiungere eventi `debate_round_started`, `debate_round_completed` con `round_index`, `total_rounds` se noto, `participants`, `run_id`. Eventi `agent_message_*` e `judge_decision` includono `round_index` quando pertinenti. La pagina chat e quella dibattito derivano dagli stessi eventi persistiti (single source of truth).

Dati minimi di metrics: `run_id`, `strategy`, `status`, `started_at`, `ended_at`, `latency_ms`, `input_tokens?`, `output_tokens?`, `cost_usd?`, `provider?`, `model?`, `dataset_id?`, `ground_truth?`, `predicted_correctness?` e `measurement_source` (`provider_reported|estimated|unavailable|mock`). Non sommare provider mock come spesa reale. `accuracy` è `null` senza dataset etichettato con predizioni e ground truth; l'API deve esporre `sample_size` e definizione della metrica. Il dashboard deve mostrare l'empty state corretto.

Per task senza repository o patch, `patch_analyzed` opzionale con payload `status: not_applicable`; il router registra `signals: {issue_difficulty, patch_features: null}`. UI non inventa diff o file modificati.

### Mappatura degli agenti nel frontend (V3)

`coding_agent`→`Agente Code`, `reviewer_a`→`Agente Research`, `reviewer_b`→`Agente Critic`, `judge`→`Agente Judge`. Usare lo stesso mapping in Chat, Debate, Replay e metriche.
