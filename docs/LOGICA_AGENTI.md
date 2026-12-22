> **Mappatura ruoli visibili V3:** nei mockup `Agente Code` = `coding_agent`, `Agente Research` = `reviewer_a`, `Agente Critic` = `reviewer_b`, `Agente Judge` = `judge`. Mantieni gli ID interni stabili (`reviewer_a`, `reviewer_b`) e mostra in frontend queste etichette; `difficulty_estimator`, `patch_analyzer` e `router` sono componenti di processo, non membri obbligatori del dibattito. Per domande senza patch i reviewer valutano la soluzione o il codice proposto.

# Orchestrazione agenti, router, patch analyzer

## Componenti applicativi
1. **Coding Agent** legge la richiesta, eventuale chat history rilevante e repository context consentito. Produce `public_message`, eventuale `patch_unified_diff`, `changed_files`, `notes`. In assenza repo può rispondere con snippet ma non affermare di aver modificato file.
2. **Difficulty Estimator** riceve richiesta + repository context (NON la patch) e stima `low|medium|high` + `reason`, eventualmente uno score euristico non calibrato. Inizia in parallelo al Coding Agent. Fallback se indisponibile `unknown`.
3. **Patch Analyzer** usa metriche statiche sul diff: numero file, linee aggiunte/rimosse, file di test toccati, path configurati come sensibili; segnala anomalie di parsing. LLM non necessario per l'MVP; interfaccia estendibile.
4. **Router** riceve difficulty, static features, disponibilità verifica e override utente. Determina la strategia e produce `reason`. Regole in YAML/config con test unitari; nessuna "intelligenza" finta in un LLM nascosto.
5. **Reviewer A e B** ricevono issue, contesto necessario e patch; prima valutazione indipendente, poi scambio pubblico. Non costringerli ad essere in disaccordo. Ognuno espone `verdict tentative`, criticità, evidenza e proposta. Output destinato alla chat e al Judge (nessun ragionamento interno nascosto).
6. **Judge** riceve patch, richiesta e argomenti prodotti; restituisce verdetto strutturato (`approved|changes_requested|uncertain`), motivazione, issue principale e raccomandazione. Nel ramo con verifica può integrare l'esito del tool reale. Il Judge NON è un esecutore di test.
7. **Verification Tool** può effettuare lint/unit test o analisi statiche consentite in ambiente isolato. Distinguere: `passed`, `failed`, `unavailable`, `infrastructure_error`, `cancelled`; includere comando autorizzato e output ridotto e sanitizzato. Non eseguire comandi forniti dal modello senza controllo.

## Politica di routing iniziale (euristica, da poter modificare)
- Override `never` → `direct`, bypass review e Judge, senza chiamate extra non necessarie.
- Override `always` → `debate_judge` (oppure `debate_judge_verify` solo con spunta esplicita e disponibilità del tool).
- Auto + `high` o feature critiche → `debate_judge_verify` **se** verifica fattibile, altrimenti `debate_judge` e reason `verification_unavailable`.
- Auto + `medium` oppure diff ampia → `debate_judge`.
- Auto + `low` e diff semplice → `direct`.
- Difficulty sconosciuta, analyzer fallito o rischio non determinabile → percorso conservativo `debate_judge` se modelli disponibili; se non disponibili, mostra errore invece di spacciare direct per approvato. Nel caso senza patch ma domanda di programmazione generica, tratta il percorso come conversazione diretta o dibattito manuale e informa della non applicabilità del patch analyzer.

Queste sono regole di **prodotto** esemplificative; definisci configurazioni esplicite e documenta i default. Nessuna pretesa di validità scientifica.

## Protocollo minimo del dibattito
1. Reviewer A valuta la proposta autonomamente.
2. Reviewer B valuta la stessa proposta autonomamente, senza leggere preventivamente A.
3. Pubblica i due messaggi nel flusso chat, con label e provenienza.
4. Un round breve facoltativo di risposta di A/B, con cost cap e limite turni; ogni risposta pubblicata.
5. Judge riceve le valutazioni pubbliche. In modalità `debate_judge_verify`, il tool di verifica viene eseguito (se consentito) e il suo report viene passato al Judge prima del verdetto.
6. Assistant finale sintetizza risultato e prossimi passi, **senza contraddire** il verdict e senza sostenere che la patch sia stata applicata se non lo è.

La UI deve mostrare i messaggi man mano che arrivano; il backend può gestire con sequenza interna asincrona. Non registrare reasoning privato o system prompts.

## Esempio di outcome per ramo
- `direct`: output del Coding Agent e conclusione `Nessun dibattito eseguito`; non c'è verdict Judge.
- `debate_judge`: contributi A/B, Judge, finale; se verdict = changes_requested, non auto-applicare.
- `debate_judge_verify`: contributi A/B, report verifica reale, Judge, finale; se tool non disponibile, mostra fallback (non nascondere).

## Isolamento dei progetti
Per sviluppo locale autorizza solo percorsi dentro una directory impostata dal gestore (`ALLOWED_REPOS_ROOT`) e verifica symlink/path traversal. Preferisci workspace temporaneo o git worktree per evitare danni alla working tree. Vietato far eseguire a un LLM shell arbitraria. Se la generazione di patch reale è bloccata dall'ambiente, fai funzionare demo mock e documenta la limitazione in modo evidente; non sostituire silentemente con diff inventati.
