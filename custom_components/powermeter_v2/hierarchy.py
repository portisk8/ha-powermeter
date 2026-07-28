"""Hierarchy tree helpers."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any


def iter_nodes(nodes: list[dict[str, Any]] | None) -> Iterator[dict[str, Any]]:
    """Yield every node in the hierarchy tree depth-first."""
    if not nodes:
        return
    for node in nodes:
        yield node
        hijos = node.get("hijos")
        if isinstance(hijos, list):
            yield from iter_nodes(hijos)


def find_by_meter_key(
    nodes: list[dict[str, Any]],
    meter_key: str,
) -> list[dict[str, Any]]:
    """Find nodes whose realtime.llave matches meter_key or meter_key-N."""
    key = meter_key.strip().upper()
    matches: list[dict[str, Any]] = []
    for node in iter_nodes(nodes):
        realtime = node.get("realtime")
        if not isinstance(realtime, dict):
            continue
        llave = realtime.get("llave")
        if not isinstance(llave, str):
            continue
        llave_u = llave.upper()
        if llave_u == key or llave_u.startswith(f"{key}-"):
            if node.get("medidor") is not None:
                matches.append(node)
    return matches


def summarize_meter_node(node: dict[str, Any]) -> dict[str, Any]:
    """Extract fields to store on the config entry."""
    realtime = node.get("realtime") or {}
    return {
        "node_id": node.get("id"),
        "medidor_id": int(node["medidor"]),
        "nombre": str(node.get("nombre") or f"Meter {node.get('medidor')}"),
        "llave": str(realtime.get("llave") or ""),
        "producto": str(
            realtime.get("producto") or node.get("producto") or "home"
        ),
        "es_trifasico": bool(node.get("es_trifasico")),
        "info_fases": node.get("info_fases") or {},
        "sn": node.get("sn"),
    }
