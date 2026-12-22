"""Modulo algoritmi su grafi di esempio."""

from __future__ import annotations

from typing import Dict, List


def list_neighbors(graph: Dict[str, List[str]], node: str) -> List[str]:
    """Restituisce la lista dei vicini di un nodo."""
    return list(graph.get(node, []))
