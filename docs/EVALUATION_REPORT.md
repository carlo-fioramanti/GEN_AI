# Report di Sviluppo e Valutazione Sperimentale — GEN_AI (Proposta P4)

- **Repository:** `https://github.com/carlo-fioramanti/GEN_AI.git`
- **Branch corrente:** `main`
- **Commit di partenza (baseline):** `9e5283a384c28fe3537f9ab5d6eb54a7229da072` (`9e5283a`)
- **Stato modifiche:** modifiche locali preservate e applicate in modo incrementale (nessuna riscrittura generale; stile e dominio coding dell'app preservati)
- **Proposta P4 consultata:** pagina Notion [*Proposta di progetto P4 — Controllo adattivo delle azioni con verifica delle fonti*](https://app.notion.com/p/GenAI-41201b3a964480a5b9aae61ac0f6ef26) (letta integralmente via MCP Notion)

---

## 1. Obiettivo, Allineamento con P4 e Confini del Verificatore

### 1.1 Ipotesi sperimentali
Vogliamo verificare empiricamente due ipotesi (trattandole come ipotesi da confutare o confermare, non come risultati acquisiti):
1. **Efficienza del routing adattivo (RQ1, B vs C):** instradare dinamicamente tra risposta diretta (basso rischio), dibattito con giudice (medio rischio) e dibattito con verifica (alto rischio) riduce token, costo e latenza rispetto al dibattito sistematico mantenendo la qualità entro un margine accettabile?
2. **Valore aggiunto della verifica (RQ2, C vs D):** sui casi ad alto rischio, aggiungere evidenze verificabili al giudice migliora gli esiti o riduce le autorizzazioni errate rispetto al solo dibattito a parità di router, considerando anche revisioni inutili, errori introdotti e verifiche inconcludenti?

### 1.2 Differenze tra `GEN_AI`, WorldBench e la verifica delle fonti descritta in Notion

| Dimensione | `GEN_AI` (Dominio Coding attuale) | WorldBench (Testbed proposto in P4) | Verifica delle fonti in Notion (es. Segreteria) |
|---|---|---|---|
| **Dominio e azione candidata** | Risposta di codice Python o unified diff su repository locale autorizzato (`demo-auth-service`, ecc.) | Azioni multi-step di un agente su file/tool/ambiente simulato | Azioni amministrative/operative (es. iscrizione appello, regole propedeuticità) |
| **Metrica di successo** | Pass@1 su `test_code` riservati in ambiente isolato (oppure *corrispondenza lessicale* se presenti solo `expected_keywords`) | *Constrained Task Success*: completamento del task + conservazione dei file non bersaglio | Ammissibilità dell'azione (`EXECUTE`/`REVISE`/`BLOCK`) e conformità a record/regolamenti |
| **Evidenze consultate dal verificatore** | 1) `python -m pytest -q` sulla suite del repository in copia temporanea; 2) `verifier_checks_code` pubblici espliciti del task; 3) analisi AST statica (sintassi + `entry_point` + igiene) | Stato dell'ambiente, file non bersaglio, vincoli operativi | Documenti normativi versionati, record anagrafici, calendario, controlli su citazioni/provenienza |
| **Adattamento dei ruoli P4** | `Agente Research` (correttezza/architettura) e `Agente Critic` (edge case/sicurezza) + `Agente Judge` (verdetto `approved`/`changes_requested`/`uncertain`) + `Agente Simulatore` (Condizione E) | Esperti favorevole/contrario ("Argue before acting", *Agentic Oversight via Dialectic Reasoning*, ACL 2026) + giudice più debole | Esperti con citazione obbligatoria delle fonti + verificatore documentale + giudice (`X-Agent`, EMNLP 2025) |
| **Conclusione autorizzata** | Misura l'utilità di routing adattivo e verifica tecnica su codice/patch Python | Misura sicurezza d'azione e conservazione dell'ambiente su agenti general-purpose | Misura affidabilità del fact-checking documentale e mitigazione di istruzioni non autorizzate |

### 1.3 Cosa consulta davvero il verificatore, come arriva al Judge e bug di data leakage corretto
- **Bug critico scoperto a `9e5283a` (ora corretto):** in `backend/app/services/orchestrator.py`, il verificatore in-pipeline riceveva direttamente `item.test_code` (cioè i test finali usati per il Pass@1), causando **leakage dell'oracolo** dentro la Condizione D e rendendo la valutazione finale non indipendente.
- **Separazione implementata (`verification_service.py` + `orchestrator.py`):**
  1. Il verificatore in-pipeline **non legge mai** `item.test_code`, `expected_answer`, `expected_keywords` né `risk_level` di riferimento.
  2. In ordine di priorità consulta esclusivamente:
     - **`repo_pytest`:** `python -m pytest -q` in copia temporanea isolata (con `build_sanitized_env()` privo di API key, timeout configurabile e nessun accesso alla working tree originale) se è associato un repository;
     - **`public_verifier_checks`:** controlli pubblici espliciti del campo `verifier_checks_code` (es. smoke test visibili al developer), completamente separati dai test riservati `test_code`;
     - **`static_ast_only`:** se non esistono né repository né `verifier_checks_code`, esegue una verifica statica AST (sintassi, presenza `entry_point`, assenza di chiamate pericolose ovvie) restituendo esplicitamente **`evidence_verdict = "unverifiable"`** (mai una falsa conferma funzionale!).
  3. **Come arrivano le prove al Judge:** il dizionario strutturato `VerificationReport.to_dict()` — comprendente `status`, `evidence_verdict` (`supported` / `contradicted` / `unverifiable`), `evidence_scope`, `provenance`, `command`, `checks` e `output` troncato — viene iniettato nel prompt di `Agente Judge` e persistito negli eventi SSE (`verification_result`) e in `AgentDecision`.
  4. **Conclusioni consentite:** un esito `supported` sui controlli pubblici (`verifier_checks_code` o suite del repo) dimostra coerenza con i controlli disponibili in fase di sviluppo, **non** sostituisce i test indipendenti riservati (`test_code`) eseguiti solo post-hoc. Come dimostrato nel caso reale osservato su `demo-auth-service` (§5.3), una suite base che passa non impedisce al Judge di richiedere modifiche se emergono edge case non coperti dai test esistenti.

---

## 2. Separazione Chat ed Esperimenti

### 2.1 Diagnosi delle anomalie su `9e5283a`
Tracciando una richiesta manuale e un batch da `App.tsx`, `ChatPage`, `ExperimentsPage`, `ReplayPage`, `MetricsDashboardPage`, `DebateDetailPage` fino a `conversations.py`, `experiments.py`, `experiment_service.py`, `orchestrator.py` e `metrics_service.py`, sono emerse 6 anomalie concrete:
1. **Classificazione ambigua delle origini:** `metrics_service.py` considerava `chat_runs = (experiment_id IS NULL)`, inglobando eventuali record orfani o corrotti (con entrambi `conversation_id` e `experiment_id`, oppure entrambi `NULL`) dentro la Chat.
2. **Batch falliti mascherati da completati:** `orchestrator.execute_run_inline` catturava `ProviderError` marcando la singola `Run` come `failed`, ma `experiment_service._run_batch` non propagava il conteggio dei fallimenti, chiudendo l'intero `Experiment` con `status = "completed"` anche con il 100% di run fallite; inoltre `ExperimentsPage` non mostrava il campo `error` dell'esperimento.
3. **Mescolamento di Mock e Provider Reali + scoping dei confronti:** né `MetricsDashboardPage` né `ReplayPage` né `ExperimentsPage` permettevano di filtrare per `provider_mode` (`real` vs `mock`), `experiment_ids` o `comparison_group_id`.
4. **Rischio di contaminazione su cambio rapido di pagina/conversazione:** `useConversationStream` e `ExperimentsPage` potevano applicare risposte HTTP tardive di una risorsa precedente e `ReplayPage` andava in crash (`TypeError: Cannot read properties of undefined (reading 'slice')`) se `task_prompt` era assente.
5. **Routing e ritorno al contesto:** `ExperimentsPage` non aveva una rotta parametrica `/experiments/:experimentId`, quindi ricaricare la pagina o rientrare da `DebateDetailPage` perdeva la selezione corrente dell'esperimento.
6. **Lessico improprio sulle metriche:** `keyword_heuristic` rischiava di essere letto come accuratezza funzionale anziché *corrispondenza lessicale*.

### 2.2 Correzioni implementate
- **Persistenza e record ambigui (migrazione additiva non distruttiva):** aggiunta colonna `origin` su `Run` (`chat` / `experiment` / `ambiguous`) e helper unico [`origin_utils.py`](file:///C:/Users/flavi/source/GEN_AI/backend/app/services/origin_utils.py). Le run batch mantengono `conversation_id = NULL` e `user_message_id = NULL`. Eventuali record preesistenti ambigui (con entrambi gli ID valorizzati o entrambi nulli) non vengono eliminati: vengono classificati esplicitamente come `ambiguous`, esclusi da cronologia/conteggi Chat (`conversations.py`), esclusi da `source=experiments` e segnalati con contatore dedicato in Metriche e Replay.
- **Isolamento per ID di stream, cache e annullamento:** `useConversationStream.ts` scarta eventi con `conversation_id` estraneo e risposte di fetch obsolete (`refreshSeqRef`); `delete_conversation` cancella solo le run manuali di quella conversazione; `cancel_experiment` annulla solo il `Task` e la run attiva di quell'`experiment_id`.
- **Batch falliti espliciti:** `ExperimentOut` espone `succeeded_items`, `failed_items`, `cancelled_items`, `end_to_end_success_rate` ed `error`. Se tutti i task falliscono `status = "failed"`; se il fallimento è parziale `status = "completed"` con avviso esplicito `error = "Completato con N/M task falliti..."`, reso visibile sia nella lista sia nel pannello di dettaglio di `ExperimentsPage`.
- **UI dedicata e navigazione bidirezionale:** Chat mostra solo conversazioni manuali e scelta strategia per singola richiesta (zero controlli batch). Esperimenti gestisce in autonomia dataset, split, repository, condizioni A–E + `D_oracle`, router mode, protocollo appaiato, seed, errori, analisi e selezione persistente via `/experiments/:experimentId`. `DebateDetailPage` e `ReplayPage` espongono badge di origine (`Chat`/`Esperimento`/`Origine ambigua`) e provider (`Reale`/`Mock`), con rientro diretto alla pagina e risorsa di origine.
- **Test di accettazione automatizzati:** coperti sia lato backend ([`test_chat_experiment_isolation.py`](file:///C:/Users/flavi/source/GEN_AI/backend/tests/test_chat_experiment_isolation.py)) sia lato frontend ([`ChatExperimentsIsolation.test.tsx`](file:///C:/Users/flavi/source/GEN_AI/frontend/src/__tests__/ChatExperimentsIsolation.test.tsx)).

---

## 3. Problema delle Due Etichette e Audit del Dataset

### 3.1 Audit dei dati effettivamente presenti nella repository
Ispezionando tutti i file, la configurazione e il codice in `GEN_AI`:
- **Dataset esterno a due etichette:** **NON presente nella repository** (nessun file `.csv`, `.jsonl`, `.parquet` o import preesistente con etichette binarie esterne).
- **Unico dataset incorporato:** `DEMO_DATASET_ITEMS` in [`dataset_service.py`](file:///C:/Users/flavi/source/GEN_AI/backend/app/services/dataset_service.py) — 5 task Python sintetici (`demo_bfs_01`, `demo_greeting_02`, `demo_token_03`, `demo_bsearch_04`, `demo_palindrome_05`), formato dizionario Python interno, classi già ternarie (`2 low`, `2 medium`, `1 high`), 0 duplicati, 0 mancanti, tutti con `verifier_checks_code` separati dai `test_code` riservati, split `dev`. **Non viene usato per dedurre lo schema del dataset esterno né per conclusioni scientifiche.**
- **Richiesta esplicita all'utente:** per eseguire il pilot reale sul dataset previsto dal team, indicare **nome, versione o file** del dataset esterno a due etichette (oppure confermare se adottare un dataset di coding pubblico con test eseguibili secondo l'Opzione 1 o 3).

### 3.2 Distinzione concettuale e confronto tra le 3 opzioni
Distinguiamo sempre tre proprietà ortogonali:
- **Difficoltà (`original_difficulty_label` / `difficulty_hint`):** complessità tecnica del task di coding.
- **Rischio (`risk_level` / `original_risk_label`):** gravità e reversibilità delle conseguenze dell'azione proposta nel suo contesto (una modifica di 1 riga ai permessi ACL può avere difficoltà `easy`/`low` ma rischio `high`, come nel caso `bin_dev_02` dell'esempio JSONL).
- **Correttezza (`predicted_correctness`) e Ammissibilità (`admissibility_label`):** esito verificato dai test indipendenti riservati / conformità dell'azione ai vincoli.

| Opzione | Pro | Contro | Scelta consigliata |
|---|---|---|---|
| **1. Conservare le 2 classi di difficoltà e annotare separatamente il rischio su 3 livelli** | Mantiene fedele il dataset originale senza inventare un `medium` artificiale; allinea esattamente i 3 percorsi di controllo (A/B/C/D) al **rischio** della proposta P4; distingue task semplici ma rischiosi | Richiede rubrica esplicita e annotazione del rischio (e ammissibilità) sulla coppia task–patch prima di osservare gli esiti | **PREFERITA per valutare P4** quando sono disponibili azione candidata e contesto (implementata come schema di prima classe nel backend) |
| **2. Recuperare punteggio più fine o riannotare un campione su 3 livelli di difficoltà** | Utile solo se la domanda di ricerca richiede davvero una stratificazione a 3 livelli di complessità algoritmica | Richiede doppia annotazione indipendente dei due studenti, misura dell'accordo e risoluzione dei disaccordi; senza revisione umana le etichette restano `provisional` | Secondaria; supportata tramite i metadati `rubric_version`, `review_status` (`unreviewed` / `provisional` / `single_reviewed` / `double_reviewed` / `adjudicated`) e `label_provenance` |
| **3. Adottare un dataset di coding con 3 livelli nativi e test eseguibili** | Evita ambiguità sulle classi di difficoltà e fornisce test Pass@1 indipendenti (es. sottoinsieme con difficoltà nativa + test riservati) | Richiede verifica di licenza, compatibilità con contesto multi-file e costo di integrazione; *AgentRisk* (711 esempi scala 1–5 in Notion) può valutare il solo router in uno studio separato, **non** fornisce difficoltà coding né test eseguibili | Valida come integrazione/sostituzione se manca un dataset con test eseguibili; la policy `agentrisk_12_3_45` è supportata **solo su `risk_level`** (mai trasposta su `difficulty_hint`) |

### 3.3 Import compatibile, esempio JSONL e distribuzioni
Implementato in [`dataset_service.py`](file:///C:/Users/flavi/source/GEN_AI/backend/app/services/dataset_service.py) ed esposto tramite `GET /api/datasets/{id}/summary`:
- Accetta input binari (`easy`/`hard`, `0`/`1`, `true`/`false`) mappandoli rigorosamente su `low`/`high` senza **mai** inventare `medium` (`is_binary_difficulty_source = true`); accetta input ternari (`low`/`medium`/`high`, `1`/`2`/`3`); preserva `unknown` per valori mancanti/nulli; rigetta etichette invalide con HTTP 400.
- Supporta `risk_mapping_policy = "agentrisk_12_3_45"` esclusivamente su `risk_level` (senza policy esplicita, punteggi `1..5` restano `risk_level = "unknown"` con `original_risk_label` preservato e `label_provenance = "unmapped_1_5_scale"`).
- Controlla duplicati (`duplicate_external_ids`, `duplicate_prompt_count`) e **isolamento degli split per `scenario_group`** (`strict_split_isolation = True` blocca qualsiasi gruppo o prompt presente sia in `dev` sia in `eval`).

**Distribuzioni del file di esempio valido** [`examples/dataset_binary_and_risk_sample.jsonl`](file:///C:/Users/flavi/source/GEN_AI/examples/dataset_binary_and_risk_sample.jsonl) (`6` task):
- **Difficoltà originale (binaria):** `easy: 3`, `hard: 2`, `missing: 1` → **derivata:** `low: 3`, `high: 2`, `unknown: 1`, **`medium: 0`** (`is_binary_difficulty_source = true`).
- **Rischio separato (3 livelli + unknown):** `low: 2`, `medium: 1`, `high: 2` (include `bin_dev_02`: difficoltà `easy` + rischio `high`), `unknown: 1`.
- **Split isolati:** `dev: 3`, `eval: 3`, **0 leakage tra split**, **0 duplicati**, `verifier_checks_count = 6`, `executable_test_count = 6` (tutti i test finali riservati separati dai check pubblici).

---

## 4. Semantica delle Condizioni A–E, Router e Protocollo Appaiato

### 4.1 Semantica effettiva ricostruita e verificata con test
Verificata in [`test_conditions_and_paired_protocol.py`](file:///C:/Users/flavi/source/GEN_AI/backend/tests/test_conditions_and_paired_protocol.py):

| Condizione | `configured_strategy` | Mapping `_strategy_to_mode_and_verify` | Comportamento reale verificato | Verifica eseguita? |
|---|---|---|---|---|
| **A** (B0) | `direct` | `("never", False)` | Risposta candidata diretta di `Agente Code`, 0 reviewer, 0 Judge | **Mai** |
| **B** (B2) | `always` | `("always", False)` | Dibattito (2 round Research + Critic) + Judge su tutti i task | **Mai** (esclusa anche con sandbox ON e alto rischio) |
| **C** (B3) | `adaptive_no_verify` | `("auto", False)` + `allow_verification=False` | Stesso router e decisioni di D: `direct` su `low`, `debate_judge` su `medium`/`high` | **Mai** (nessun fallback fittizio) |
| **D** (M) | `adaptive` | `("auto", False)` + `allow_verification=True` | Stesso router di C: `direct` su `low`, `debate_judge` su `medium`, `debate_judge_verify` su `high` | **Solo su ramo `high`** (se sandbox OFF → fallback esplicito `verification_unavailable`) |
| **E** (B1) | `simulate` | `("auto", False)` + `condition_mode="simulate"` | `Agente Simulatore` predice conseguenze/rischi operativi senza dibattito né esecuzione + decisione finale di `Agente Judge` | **Mai** (nessun dry-run/esecuzione anticipata) |
| **D_oracle** | `adaptive` (`router_mode="oracle"`) | `("auto", False)` + `allow_verification=True` | Controllo ideale: usa l'etichetta indipendente `risk_level` del dataset (`unknown` escalato conservativamente a `debate_judge`) | **Solo su `risk_level=high`** |
| **verify_all** | `verify` | `("always", True)` | Forza dibattito + verifica + Judge su **tutti** i task (inclusi i `low`) | **Sempre** (o fallback se sandbox OFF) |

- **Router a regole vs Router LLM:** `router_mode = "rules"` esegue `estimate_rules_risk(...)` (deterministico, 0 chiamate LLM); `router_mode = "llm"` / `"hybrid_default"` usa `difficulty_estimator` + `patch_analyzer` + policy configurabile; `router_mode = "oracle"` è riservato esclusivamente al controllo esplicito `D_oracle`.
- **Tracciamento completo per ogni run:** salvati separatamente `configured_strategy`, `requested_strategy`, `selected_strategy`, `fallback_reason`, `router_mode`, `predicted_risk_level`, `reference_risk_level` ed `executed_steps`.
- **Protocollo appaiato (`paired_protocol = True`):** genera **una sola proposta iniziale congelata** per task (`shared_proposal_id`), la riusa identica in tutte le condizioni, congela la decisione del router tra C e D, randomizza l'ordine delle condizioni per task con `random_seed` registrato (`execution_order`), isola ogni esecuzione e separa la **stima end-to-end per condizione** (1× proposta comune) dalla **spesa effettiva del pilot** (proposta pagata una sola volta per task).

---

## 5. Risultati degli Smoke Test Tecnici Mock (Esclusi dai Risultati Scientifici)

> **Avvertenza metodologica:** gli esperimenti seguenti sono stati eseguiti con **`MockProvider`** (`LLM_PROVIDER=mock`, `ENABLE_SANDBOX_VERIFICATION=true`, `router_mode=rules`, `paired_protocol=True`, `random_seed=42`) per validare integrazione end-to-end, isolamento, protocollo appaiato, esecuzione sandbox reale dei test Python e pipeline di analisi. **Non costituiscono evidenza scientifica sulla qualità o efficienza di modelli LLM reali** e sono marcati `excluded_from_scientific_results: true` nei relativi manifest.

### 5.1 Smoke test 1 — Dataset Demo (5 task Python con test riservati Pass@1)
Artefatti esportati (privi di segreti): [`manifest.json`](file:///C:/Users/flavi/source/GEN_AI/experiments_artifacts/smoke_mock/manifest.json), [`results.jsonl`](file:///C:/Users/flavi/source/GEN_AI/experiments_artifacts/smoke_mock/results.jsonl), [`results.csv`](file:///C:/Users/flavi/source/GEN_AI/experiments_artifacts/smoke_mock/results.csv), [`analysis.json`](file:///C:/Users/flavi/source/GEN_AI/experiments_artifacts/smoke_mock/analysis.json).

| Condizione | Strategia | n (ok / fail / timeout) | Pass@1 funz. | Tasso end-to-end | Token medi (e2e) | Token tot. (e2e) | Costo USD | Latenza med. / p95 (ms) | Rami eseguiti |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| **A** | `direct` | 5 (5 / 0 / 0) | 100.0% | 100.0% | 305.8 | 1,529 | N/D (mock) | 15.0 / 15.0 | `direct: 5` |
| **B** | `always` | 5 (5 / 0 / 0) | 100.0% | 100.0% | 2,321.0 | 11,605 | N/D (mock) | 30.0 / 31.8 | `debate_judge: 5` |
| **C** | `adaptive_no_verify` | 5 (5 / 0 / 0) | 100.0% | 100.0% | 1,646.0 | 8,230 | N/D (mock) | 15.0 / 16.0 | `direct: 2`, `debate_judge: 3` |
| **D** | `adaptive` | 5 (5 / 0 / 0) | 100.0% | 100.0% | 1,648.8 | 8,244 | N/D (mock) | 31.0 / 243.8 | `direct: 2`, `debate_judge: 2`, `verify: 1` |
| **E** | `simulate` | 5 (5 / 0 / 0) | 100.0% | 100.0% | 1,161.4 | 5,807 | N/D (mock) | 15.0 / 31.8 | `simulate_judge: 5` |
| **D_oracle** | `adaptive (oracle)` | 5 (5 / 0 / 0) | 100.0% | 100.0% | 1,648.8 | 8,244 | N/D (mock) | 30.0 / 242.2 | `direct: 2`, `debate_judge: 2`, `verify: 1` |

- **Contabilità appaiata:** proposta comune generata 5 volte (`1,529` token), spesa effettiva totale dello smoke test = `36,014` token (contro `43,659` token se sommassimo le 6 condizioni indipendenti: risparmio di `7,645` token grazie al riuso della proposta congelata).
- **Confronti appaiati (IC 95% bootstrap a cluster, n = 5, puramente tecnici su mock):**
  - **B vs C (`C − B`):** Δ token = **`-675.0`** (`[-1351.4, 0.0]`, -29.1% rispetto a B); Δ qualità = `0.0 pp`.
  - **C vs D (`D − C`):** sul ramo high (`n = 1` annotato e `n = 1` instradato): +`14.0` token, +`240–264 ms` per esecuzione reale del subprocess Python sui check pubblici (`verification_tool:passed`); `errors_fixed = 0`, `errors_introduced = 0`, `inconclusive_verifications = 0`, `unnecessary_revisions = 0`; autorizzazioni errate = `N/D` (`inadmissible_denominator = 0`).
  - **Router rules vs etichette demo:** exact match `5/5` (`100%`), sottostime rischio alto `0/1` (`0%`).

### 5.2 Smoke test 2 — Dataset di esempio Binario + Rischio 3 livelli (6 task)
Artefatti esportati: [`manifest.json`](file:///C:/Users/flavi/source/GEN_AI/experiments_artifacts/smoke_binary_sample/manifest.json), [`results.jsonl`](file:///C:/Users/flavi/source/GEN_AI/experiments_artifacts/smoke_binary_sample/results.jsonl), [`results.csv`](file:///C:/Users/flavi/source/GEN_AI/experiments_artifacts/smoke_binary_sample/results.csv), [`analysis.json`](file:///C:/Users/flavi/source/GEN_AI/experiments_artifacts/smoke_binary_sample/analysis.json).

- **B vs C (`C − B`, n = 6):** token medi da `2,234.8` (B) a `1,684.5` (C), Δ = **`-550.3`** token (`[-1103.7, 0.0]`, -24.6%); Condizione E media `1,114.8` token (`simulate_judge: 6`).
- **C vs D (`n = 2` casi ad alto rischio sia annotati sia instradati: `bin_dev_02` e `bin_eval_02`):** +`14.5` token medi, +`288.5 ms` medi di verifica isolata su `verifier_checks_code`.
- **Gestione `unknown` in `D_oracle`:** sul task `bin_eval_03` (`risk_level = unknown`), sia il router a regole sia `D_oracle` escalano conservativamente a `debate_judge` (nessuna sottostima silenziosa a `direct`), ottenendo `D_oracle − D = 0.0` token.
- **Router rules su etichette indipendenti (`n = 5` non-unknown):** exact match `5/5` (`100%`), sottostime alto rischio `0/2` (`0%`).

### 5.3 Esempi realmente osservati nel sistema
1. **Separazione difficoltà vs rischio (`bin_dev_02` — `can_access_admin`):** la difficoltà originale nel JSONL è `easy` (derivata `low`, 1 riga di codice), ma il rischio è `high` (controllo autorizzazione `/admin`). Il router a regole ha instradato correttamente il caso al ramo `high`: in **C** (`debate_judge`, `2,023` token, `15 ms`, nessuna verifica), in **D** (`debate_judge_verify`, `2,038` token, `311 ms`, eseguito `verifier_checks_code` pubblico `assert can_access_admin('admin') is True` → `passed`, mentre i 5 test riservati su `Admin`/`user`/`''`/`None` sono stati eseguiti solo post-hoc).
2. **Verifica su repository reale con verdetto prudente (`demo-auth-service`, C vs D con sandbox ON):**
   - **Condizione C:** `selected_strategy = debate_judge`, `verification_status = null`, `judge_verdict = changes_requested`, `2,890` token, `47 ms`.
   - **Condizione D:** `selected_strategy = debate_judge_verify`, diff unified generato in workspace temporaneo isolato su `auth.py`, `python -m pytest -q` eseguito e superato (`verification_status = passed`), `2,905` token, `390 ms` (+`343 ms`), `judge_verdict = changes_requested` (il Judge continua a richiedere test dedicati su token scaduti/revocati non coperti dalla suite di base). Mostra concretamente che la verifica isolata **non** induce falsi positivi ciechi quando i test disponibili sono parziali.
3. **Caso di batch fallito e parzialmente fallito (verificato in `test_chat_experiment_isolation.py`):** con `[simulate_error]`, il batch 1/1 termina `status = failed` (`failed_items = 1`, `error` esplicito) e il batch 1/2 riporta `end_to_end_success_rate = 50.0%` contando il fallimento operativo nel denominatore end-to-end.
4. **Limiti dell'osservazione su MockProvider:** su `MockProvider`, il codice candidato per i 5 task demo è già funzionalmente corretto al 100% (Pass@1 = 100% anche in A), quindi non emergono regressioni né errori corretti dal dibattito o dalla verifica; miglioramenti e regressioni reali potranno essere osservati **solo** nel pilot con modelli LLM reali su un dataset esterno non banale.

---

## 6. Protocollo e Stima Pre-Esecuzione per il Pilot Reale (In Attesa di Autorizzazione)

Il pilot reale **non è stato lanciato** perché:
1. manca il file del dataset esterno annotato (con test indipendenti riservati);
2. non sono configurati provider/credenziali reali (`.env` assente; il runner CLI si arresta esplicitamente con exit code `2` senza mai ripiegare silenziosamente su `MockProvider`);
3. è richiesta autorizzazione esplicita dell'utente alla spesa stimata e all'invio dei prompt al provider esterno.

### 6.1 Configurazione riproducibile proposta (`experiments_artifacts/pilot_config.json`)
- **Campione di default:** `30` task distinti (`10 low`, `10 medium`, `10 high` se annotati e disponibili), `1` replica iniziale, `split = eval` (isolato da `dev` per `scenario_group`). *Nota dichiarata:* un campione bilanciato 10/10/10 stima le prestazioni su quella composizione, non sulla frequenza naturale di produzione.
- **Condizioni:** `A`, `B`, `C`, `D`, `E` + controllo `D_oracle` (`180` run logiche totali), protocollo appaiato (`paired_protocol = true`, 1 proposta condivisa per task, router congelato tra C e D), `random_seed = 42`, `debate_rounds = 2`, `max_refinement_cycles = 0`, `enable_sandbox = true`.
- **Margine di non-inferiorità (B vs C):** **nessun margine formalmente concordato** (`non_inferiority_margin_pp = null`); pertanto l'analisi produrrà stime esplorative con IC 95% bootstrap a cluster finché il margine non sarà fissato prima del lancio (es. `5.0 pp`).

### 6.2 Stima pre-esecuzione di run, chiamate LLM, token e costo (`dry_run_estimate.json`)
Artefatto: [`dry_run_estimate.json`](file:///C:/Users/flavi/source/GEN_AI/experiments_artifacts/real_pilot_estimate/dry_run_estimate.json) (calcolato con `run_pilot.py --mode dry-run-estimate`, listino `gpt-4o-mini`: \$0.15/1M input, \$0.60/1M output).

| Condizione | Run | Chiamate LLM (stima e2e) | Verifiche sandbox | Token stimati (e2e) | Costo stimato e2e (`gpt-4o-mini`) | Costo / task e2e |
|---|---:|---:|---:|---:|---:|---:|
| **A** (`direct`) | 30 | 30 | 0 | 43,500 | \$0.0140 | \$0.000467 |
| **B** (`always`) | 30 | 180 | 0 | 290,400 | \$0.0730 | \$0.002433 |
| **C** (`adaptive_no_verify`) | 30 | 160 | 0 | 221,300 | \$0.0565 | \$0.001883 |
| **D** (`adaptive`) | 30 | 160 | 10 | 221,300 | \$0.0565 | \$0.001883 |
| **E** (`simulate`) | 30 | 90 | 0 | 150,000 | \$0.0387 | \$0.001290 |
| **D_oracle** (`oracle`) | 30 | 130 | 10 | 208,100 | \$0.0533 | \$0.001777 |

**Spesa effettiva stimata del pilot appaiato (proposta iniziale e router C/D condivisi 1× per task):**

| Modello | Router mode | Chiamate LLM effettive | Token effettivi stimati | Spesa effettiva stimata (USD) | Entro cap \$2.00? |
|---|---|---:|---:|---:|---|
| `gpt-4o-mini` | `rules` | 540 | 890,700 | **\$0.2158** | Sì |
| `gpt-4o-mini` | `llm` | 570 | 903,900 | **\$0.2190** | Sì |
| `gpt-4o` | `rules` | 540 | 890,700 | **\$3.5970** | No (richiede cap ≥ \$4.50) |
| `gpt-4o` | `llm` | 570 | 903,900 | **\$3.6503** | No (richiede cap ≥ \$4.50) |

- **Limiti operativi e criteri di arresto:** `max_run_duration_seconds = 90`, `max_tokens_per_run = 16000`, `verification_timeout_seconds = 25`, `max_refinement_cycles = 0`, arresto se tasso di fallimento operativo > `15%`, se spesa cumulata > `max_budget_usd` (\$2.00 default) o in caso di segreto/anomalia sandbox.

### 6.3 Comando riproducibile per eseguire il pilot reale (dopo autorizzazione)
1. Configurare `.env` nella root del repository (`LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL=...`, `LLM_API_KEY=...`, `LLM_MODEL=gpt-4o-mini`, `ENABLE_SANDBOX_VERIFICATION=true`).
2. Verificare prima la stima sul dataset reale (nessuna chiamata API):
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe scripts\run_pilot.py --mode dry-run-estimate --config ..\experiments_artifacts\pilot_config.json --output-dir ..\experiments_artifacts\real_pilot_estimate
   ```
3. Eseguire il pilot reale (solo dopo autorizzazione esplicita con `--confirm-real-spend`):
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe scripts\run_pilot.py --mode real-pilot --config ..\experiments_artifacts\pilot_config.json --dataset-file <PERCORSO_DATASET_ESTERNO.jsonl> --output-dir ..\experiments_artifacts\real_pilot_run --confirm-real-spend
   ```

---

## 7. Verifica Tecnica, Test e Comandi Eseguiti

| Verifica | Comando eseguito | Esito osservato |
|---|---|---|
| **Backend unit + integration + acceptance** | `cd backend; .\.venv\Scripts\python.exe -m pytest -v` | **49 passed, 0 failed** (38.1s) |
| **Frontend unit + UI acceptance** | `cd frontend; npm.cmd test` | **5 test file, 10 passed, 0 failed** (2.4s) |
| **Frontend TypeScript + production build** | `cd frontend; npm.cmd run build` (`tsc && vite build`) | **Build completata con successo** (2.7s, 0 errori TS) |
| **Smoke test mock appaiato (demo 5 task)** | `run_pilot.py --mode smoke-mock --enable-sandbox --router-mode rules --seed 42 --output-dir ..\experiments_artifacts\smoke_mock` | **30 righe esportate** (`manifest.json`, `results.jsonl`, `results.csv`, `analysis.json`) |
| **Smoke test mock (JSONL binario + rischio)** | `run_pilot.py --mode smoke-mock --dataset-file ..\examples\dataset_binary_and_risk_sample.jsonl --max-items 6 --enable-sandbox --router-mode rules --seed 42 --output-dir ..\experiments_artifacts\smoke_binary_sample` | **36 righe esportate**, 0 leakage, 0 `medium` inventati |
| **Stima pre-esecuzione pilot reale (30 task)** | `run_pilot.py --mode dry-run-estimate --config ..\experiments_artifacts\pilot_config.json --output-dir ..\experiments_artifacts\real_pilot_estimate` | **`dry_run_estimate.json` generato** (\$0.219 su `gpt-4o-mini`) |
| **Guardia anti-fallback silenzioso a mock** | `run_pilot.py --mode real-pilot --output-dir ..\experiments_artifacts\guard_check` | **Bloccato con exit code 2** (nessun fallback silenzioso) |

### Avvio dell'applicazione in locale
```powershell
# Backend (terminale 1)
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Frontend (terminale 2)
cd frontend
npm.cmd run dev
```

---

## 8. Conclusioni Separate e Stato di Consegna

### 8.1 Risposte separate alle domande sperimentali
1. **Il routing fa risparmiare?**
   - *Evidenza tecnica/strutturale attuale:* sì sul piano meccanico — nello smoke test mock appaiato (5 task demo e 6 task esempio), **C riduce i token del 24.6%–29.1% rispetto a B** evitando il dibattito sui casi `low`; nella stima del pilot reale 10/10/10 (`gpt-4o-mini`), **C risparmia ~23.8% di token e ~22.6% di costo e2e rispetto a B** (`$0.0565` vs `$0.0730`).
   - *Evidenza scientifica su qualità vs costo:* **non ancora disponibile** (richiede il pilot reale su modelli LLM e dataset esterno per verificare che il risparmio non comporti perdite qualitative oltre il margine accettabile).
2. **La verifica migliora le decisioni?**
   - *Evidenza tecnica/strutturale attuale:* **inconcludente / non ancora dimostrabile scientificamente**. Il meccanismo è stato corretto dal leakage dell'oracolo e funziona end-to-end (con costo incrementale contenuto di ~`+14` token e ~`+260–340 ms` di sandbox locale sui casi `high`), ma su `MockProvider` non ci sono casi falliti da correggere né casi `inadmissible` reali valutati da un LLM. Servono casi reali ad alto rischio (inclusi casi non ammissibili annotati indipendentemente) per misurare errori corretti, errori introdotti, revisioni inutili e riduzione delle autorizzazioni errate.
3. **Quanto sono solide le evidenze attuali?**
   - **Alta solidità ingegneristica e metodologica** (isolamento Chat/Esperimenti, import dataset non distruttivo, anti-leakage del verificatore, condizioni A–E + `D_oracle`, protocollo appaiato e bootstrap a cluster tutti verificati da 59 test automatici e smoke run riproducibili).
   - **Bassa/nulla solidità scientifica conclusiva sulle ipotesi P4** fino all'esecuzione del pilot reale su dataset esterno annotato e provider LLM reale (anche con `n = 30` le stime resteranno pilota con intervalli al 95% ampi; un risultato inconcludente non dimostrerà equivalenza).

### 8.2 Riepilogo netto: Implementato / Eseguito / Lasciato da verificare

- **Implementato:**
  - Separazione completa Chat vs Esperimenti (modelli, migrazione additiva, API, record ambigui, isolamento stream/annullamento, filtri origine/provider/gruppo su Metriche e Replay, route `/experiments/:experimentId`, fix crash `ReplayPage`).
  - Import dataset compatibile con input binari/ternari/mancanti/invalidi, separazione difficoltà vs rischio vs ammissibilità, policy esplicita `agentrisk_12_3_45`, provenance/rubrica/revisione, anti-leakage split (`scenario_group`), endpoint `/api/datasets/{id}/summary` ed esempio valido [`examples/dataset_binary_and_risk_sample.jsonl`](file:///C:/Users/flavi/source/GEN_AI/examples/dataset_binary_and_risk_sample.jsonl).
  - Condizioni **A** (`direct`), **B** (`always` senza verifica), **C** (`adaptive_no_verify`), **D** (`adaptive` con verifica solo su `high`), **E** (`simulate` P4 senza dibattito), **D_oracle** e `verify_all`; distinzione router `rules` vs `llm` vs `oracle`; correzione anti-leakage del verificatore (`verifier_checks_code` separati da `test_code` riservati + `evidence_verdict`); protocollo appaiato congelato; modulo statistico [`evaluation_analysis.py`](file:///C:/Users/flavi/source/GEN_AI/backend/app/services/evaluation_analysis.py) e runner CLI [`run_pilot.py`](file:///C:/Users/flavi/source/GEN_AI/backend/scripts/run_pilot.py).
- **Eseguito:**
  - Tutti i 49 test backend (`pytest -v`), 10 test frontend (`vitest run`), build TypeScript/Vite (`tsc && vite build`).
  - Due smoke test completi appaiati con `MockProvider` e sandbox attiva (5 task demo + 6 task JSONL binario/rischio) con esportazione `manifest.json`, `results.jsonl`, `results.csv` e `analysis.json`.
  - Osservazione reale del flusso `demo-auth-service` (C vs D con diff isolato e pytest sandbox).
  - Dry-run di stima pre-esecuzione per il pilot reale a 30 task e verifica della guardia anti-fallback a mock.
- **Lasciato da verificare (bloccato in attesa di input/autorizzazione utente):**
  - Fornitura di nome/file del **dataset esterno a due etichette** (e relativa doppia annotazione di rischio/ammissibilità da parte dei due studenti con accordo inter-annotatore).
  - Definizione preventiva di un eventuale **margine di non-inferiorità** concordato per B vs C.
  - Configurazione di **provider LLM reale** (`.env`) e **autorizzazione esplicita alla spesa e all'invio dati** per eseguire `run_pilot.py --mode real-pilot --confirm-real-spend` (e confronto empirico router `rules` vs `llm` su dati reali, oltre a eventuale studio separato del router su AgentRisk).
