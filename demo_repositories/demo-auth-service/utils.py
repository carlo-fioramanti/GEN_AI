"""Utility di supporto per il progetto demo."""

from __future__ import annotations

from collections import deque
from typing import Dict, List, Optional


def format_greeting(name: str) -> str:
    clean = name.strip()
    return f"Ciao, {clean}!" if clean else "Ciao!"


def shortest_path_bfs(graph: Dict[str, List[str]], start: str, goal: str) -> Optional[List[str]]:
    if start == goal:
        return [start]
    visited = {start}
    queue: deque[List[str]] = deque([[start]])
    while queue:
        path = queue.popleft()
        node = path[-1]
        for neighbor in graph.get(node, []):
            if neighbor == goal:
                return path + [neighbor]
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(path + [neighbor])
    return None
