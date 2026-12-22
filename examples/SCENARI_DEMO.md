# Casi demo per MockProvider

Obiettivo: mostrare in UI i tre rami, senza chiamate LLM a pagamento. I testi di mock sono statici e vanno esplicitamente etichettati come **demo**. Non confonderli con messaggi reali o con un diff effettivamente generato su un repository.

1. **Diretto** — `debate_mode=never`: l'utente chiede un suggerimento, il Coding Agent risponde, il Router mostra "nessun dibattito", conclusione.
2. **Dibattito** — `debate_mode=always`: reviewer A e B commentano una proposta di patch, Judge restituisce un verdetto e viene mostrata la risposta finale.
3. **Dibattito + verifica** — `debate_mode=auto` e input demo high-risk: la policy seleziona terzo ramo; se sandbox non configurata, `verification_unavailable` e fallback esplicito. Non generare un finto "all tests passed".

Questo consente al frontend di essere sviluppato e testato prima di integrare API reali. Con provider reali, nessuna bolla va hardcodata.
