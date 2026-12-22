# Kit V3 — AgentDebate: mockup ufficiali + specifiche implementazione

Questa versione aggiorna il precedente kit React/FastAPI per fare aderire **l'interfaccia finale ai tre mockup caricati dall'utente**. Il progetto rimane una **web app**, non un paper.

## Inizia da qui
1. Consegna al coding agent l'intera cartella/ZIP, con il diagramma originale e i **tre screenshot** inclusi.
2. Incolla `PROMPT_AVVIO_RAPIDO.md` oppure chiedigli di leggere `PROMPT_MASTER_CODING_AGENT.md`.
3. Evidenzia che `docs/UI_SPEC_MOCKUP_V3.md` e le immagini in `mockup/` sono **vincolanti per il design**; hanno precedenza sul vecchio esempio HTML statico.
4. Fai implementare nell'ordine Chat → Dettaglio Dibattito → Metriche → altre pagine e integrazione reale. L'interfaccia deve essere **React**, non un'immagine.
5. Prova il MockProvider offline, tre rami del router e dashboard senza KPI inventati.

## Contenuto chiave
- `PROMPT_MASTER_CODING_AGENT.md`: specifica implementazione aggiornata.
- `PROMPT_AVVIO_RAPIDO.md`: testo pronto da incollare all'agente.
- `mockup/01_chat_principale.webp`: chat + card router + agenti + composer.
- `mockup/02_dibattito_agenti.webp`: round + Judge + risposta finale.
- `mockup/03_dashboard_metriche.webp`: filtri + KPI + chart + esperimenti recenti.
- `docs/UI_SPEC_MOCKUP_V3.md`: regole di fedeltà visiva e comportamento pagina per pagina.
- `diagrams/diagramma_originale_utente.webp`: il **vostro schema di processo**.
- `docs/LOGICA_AGENTI.md`: pipeline, agenti, policy.
- `docs/CONTRATTI_API_EVENTI.md`: REST, SSE, persistenza.
- `docs/TEST_DI_ACCETTAZIONE.md`: checklist e test.

## Note di interpretazione
- **No repository:** una richiesta tipo "Scrivi BFS" genera codice/testo, **non** un Git diff; patch analyzer salta e router usa difficoltà/override.
- **No debate:** finale diretto Code Agent, nessun Judge finto.
- **Debate:** chat e pagina di dettaglio mostrano gli stessi eventi persistiti. Nome agenti coerente con screenshot.
- **Dashboard:** accuracy solo per task con ground truth; token, costo e latenza solo se misurati o marcati chiaramente come stime/demo.
- **Esperimenti/Dataset/Metriche/Replay:** funzionalità applicative, non vincolo di ricerca accademica.
- Le immagini sono riferimenti: non vanno incorporate come layout statico.
