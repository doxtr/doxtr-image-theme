"""Registry of external Sphinx diagram extension adapters."""

from __future__ import annotations

from ..guards import BaseAdapter
from .graphviz import GraphvizAdapter
from .mermaid import MermaidAdapter
from .plantuml import PlantUMLAdapter
from .sphinx_diagrams import SphinxDiagramsAdapter
from .sphinx_needs import SphinxNeedsAdapter
from .tikz import TikZAdapter


def get_builtin_adapters() -> list[BaseAdapter]:
    """Instantiate all built-in external extension adapters in attach order."""
    return [
        # SphinxNeeds runs before standalone PlantUML/Graphviz at 450 & 520.
        SphinxNeedsAdapter(),
        PlantUMLAdapter(),
        GraphvizAdapter(),
        SphinxDiagramsAdapter(),
        MermaidAdapter(),
        TikZAdapter(),
    ]


__all__ = [
    "GraphvizAdapter",
    "MermaidAdapter",
    "PlantUMLAdapter",
    "SphinxDiagramsAdapter",
    "SphinxNeedsAdapter",
    "TikZAdapter",
    "get_builtin_adapters",
]
