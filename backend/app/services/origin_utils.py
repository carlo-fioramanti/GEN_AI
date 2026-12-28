"""Classificazione rigorosa dell'origine delle run (Chat vs Esperimenti vs Record ambigui).

Regole non distruttive per garantire l'isolamento tra richieste manuali in Chat ed esecuzioni batch:
- Una run è `experiment` se è associata persistentemente a un esperimento (`experiment_id != None`)
  e priva di `conversation_id`.
- Una run è `chat` se è associata a una conversazione manuale (`conversation_id != None`)
  senza associazioni a esperimenti o dataset.
- Qualsiasi record preesistente o orfano con entrambe le associazioni valorizzate
  (`conversation_id != None` e `experiment_id != None` oppure `dataset_id != None`)
  oppure privo di entrambe (`conversation_id is None` e `experiment_id is None`)
  viene classificato esplicitamente come `ambiguous` e mai confuso silenziosamente
  con la Chat o incluso nei confronti scientifici di Esperimenti.
"""

from __future__ import annotations

from typing import Literal

from app.models import Run

RunOrigin = Literal["chat", "experiment", "ambiguous"]


def classify_run_origin(run: Run) -> RunOrigin:
    """Determina l'origine canonica di una Run senza mutare o cancellare record preesistenti."""
    has_conv = bool(run.conversation_id)
    has_exp = bool(run.experiment_id)
    has_ds = bool(run.dataset_id)

    if has_exp and not has_conv:
        return "experiment"
    if has_conv and not has_exp and not has_ds:
        return "chat"
    return "ambiguous"


def is_mock_provider(provider: str | None, measurement_source: str | None = None) -> bool:
    """Distingue in modo esplicito esecuzioni MockProvider da esecuzioni con provider LLM reali."""
    prov = (provider or "").strip().lower()
    src = (measurement_source or "").strip().lower()
    return prov == "mock" or src == "mock"
