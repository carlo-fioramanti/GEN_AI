# Prompt breve per avviare il coding agent — V3 mockup

Sei un Senior Full-Stack + AI Engineer. Nel workspace trovi il kit **AgentDebate V3**. Devi IMPLEMENTARE e COLLAUDARE una web app multi-agente in **React + TypeScript + Vite** (frontend) e **Python/FastAPI** (backend) con SSE, persistenza e adapter LLM mock/real.

Leggi e segui nell'ordine:
1. `PROMPT_MASTER_CODING_AGENT.md`;
2. `docs/UI_SPEC_MOCKUP_V3.md`;
3. i TRE screenshot `mockup/01_chat_principale.webp`, `02_dibattito_agenti.webp`, `03_dashboard_metriche.webp`;
4. il diagramma processo `diagrams/diagramma_originale_utente.webp`;
5. `docs/CONTRATTI_API_EVENTI.md`, `docs/LOGICA_AGENTI.md`, `docs/TEST_DI_ACCETTAZIONE.md`.

I tre mockup caricati dal committente sono il **reference design principale**: sidebar lavanda, viola, cards bianche, chat, round espandibili, badge, dashboard. Le schermate devono essere vere pagine React responsive, non screenshot statici.

Implementa Chat, dettaglio Dibattito, Dashboard Metriche, e sezioni funzionali minime Esperimenti/Dataset/Replay/Agenti/Router/Impostazioni. Dati da backend, metriche non inventate: accuracy solo con ground truth; confidenza mai fittizia. Supporta richieste coding generiche senza Git patch e repository con Patch Analyzer.

Flusso: richiesta → Coding Agent e Difficulty Estimator in parallelo; patch analyzer se esiste una patch → router → risposta diretta O dibattito Research/Critic + Judge O dibattito+verifica → risposta finale. Mostra tutto nella chat in tempo reale con SSE e dettaglio dibattito sincronizzato. Le bolle dei revisori sono messaggi pubblici deliberati, non chain-of-thought private.

Procedi per milestone con MockProvider prima e test dopo ogni milestone. Crea codice realmente eseguibile, README e istruzioni riproducibili; prova i tre rami, la UI mobile, persistenza dopo refresh e dashboard senza dati finti. Non fermarti a wireframe o scaffolding.
