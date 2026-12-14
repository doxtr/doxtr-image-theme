"""doxtr-image-theme: safe transparent & WCAG light/dark sidecar for Sphinx extensions."""

from __future__ import annotations

from typing import Any

from sphinx.application import Sphinx

from .adapters import (
    GraphvizAdapter,
    MermaidAdapter,
    PlantUMLAdapter,
    SphinxDiagramsAdapter,
    SphinxNeedsAdapter,
    TikZAdapter,
    get_builtin_adapters,
)
from .guards import safe_adapter_call

__version__ = "0.1.1"


def _add_config_if_missing(
    app: Sphinx,
    name: str,
    default: Any,
    rebuild: str = "env",
) -> None:
    if name not in getattr(app.config, "values", {}):
        app.add_config_value(name, default, rebuild)


def _on_config_inited(app: Sphinx, config: Any) -> None:
    """Inspect loaded extensions once all conf.py extensions are initialized."""
    for adapter in get_builtin_adapters():
        safe_adapter_call(adapter.name, app, adapter.attach, app)


def setup(app: Sphinx) -> dict[str, Any]:
    """Register `doxtr_image_theme` configuration and safe adapter attachment."""
    # Ensure config keys exist even if loaded standalone without doxtr-theme-core setup.
    _add_config_if_missing(app, "doxtr_image_transparent", True, "env")
    _add_config_if_missing(app, "doxtr_image_reference_bg", None, "env")
    _add_config_if_missing(app, "doxtr_image_reference_bg_dark", None, "env")
    _add_config_if_missing(app, "doxtr_image_theme_mode", "respect", "env")
    _add_config_if_missing(app, "doxtr_external_image_theming", True, "env")
    _add_config_if_missing(app, "doxtr_external_image_theming_exclude", [], "env")

    # Priority 850 runs after sphinx-needs (default 500) and conf extensions setup.
    app.connect("config-inited", _on_config_inited, priority=850)

    return {
        "version": __version__,
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }


__all__ = [
    "GraphvizAdapter",
    "MermaidAdapter",
    "PlantUMLAdapter",
    "SphinxDiagramsAdapter",
    "SphinxNeedsAdapter",
    "TikZAdapter",
    "__version__",
    "get_builtin_adapters",
    "setup",
]
