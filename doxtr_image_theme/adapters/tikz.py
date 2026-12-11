"""Adapter for `sphinxcontrib-tikz` (`.. tikz::` / `:tikz:`)."""

from __future__ import annotations

import re
from typing import Any

from docutils import nodes
from doxtr_theme_core import ImageThemeContext

from ..dual import mark_node_themed
from ..guards import BaseAdapter, safe_adapter_call
from ._common import apply_dual_or_single, get_theme_mode, is_transparent_enabled

_EXPLICIT_TIKZ_COLOR_RE = re.compile(
    r"(?:\\definecolor\b|\\color\b|(?:\b(?:draw|fill|text|color)\s*=))",
    re.IGNORECASE,
)


def _inject_tikz_theme(
    tikz_code: str,
    ctx: ImageThemeContext,
    *,
    mode: str,
) -> str:
    """Inject LaTeX xcolor + TikZ default fg styling inside `node['tikz']`."""
    if not tikz_code or not tikz_code.strip():
        return tikz_code
    if mode == "respect" and _EXPLICIT_TIKZ_COLOR_RE.search(tikz_code):
        return tikz_code

    hex_no_hash = ctx.text.lstrip("#").upper()
    prelude = (
        f"\\definecolor{{doxtrtikzfg}}{{HTML}}{{{hex_no_hash}}}\n"
        "\\color{doxtrtikzfg}\n"
        "\\tikzset{every picture/.append style={draw=doxtrtikzfg,text=doxtrtikzfg}}\n"
    )
    return prelude + tikz_code


class TikZAdapter(BaseAdapter):
    """Adapter for `sphinxcontrib-tikz` (`tikz` and `tikzinline`)."""

    name = "tikz"
    extension_names = ("sphinxcontrib.tikz",)

    def _attach(self, app: Any) -> bool:
        try:
            from sphinxcontrib.tikz import tikz as tikz_node  # noqa: F401
        except ImportError:
            return False
        app.connect("builder-inited", self._on_builder_inited, priority=860)
        app.connect("doctree-resolved", self._on_doctree_resolved, priority=460)
        return True

    def _on_builder_inited(self, app: Any) -> None:
        if not self.is_active(app):
            return
        safe_adapter_call(self.name, app, self._configure_builder, app)

    def _configure_builder(self, app: Any) -> None:
        if get_theme_mode(app) == "off":
            return
        if not is_transparent_enabled(app):
            return
        if hasattr(app.config, "tikz_transparent"):
            raw_cfg = getattr(app.config, "_raw_config", None) or {}
            overrides = getattr(app.config, "_overrides", None) or {}
            explicit_false = (
                raw_cfg.get("tikz_transparent") is False
                or overrides.get("tikz_transparent") is False
            )
            if get_theme_mode(app) == "force" or not explicit_false:
                app.config.tikz_transparent = True

    def _on_doctree_resolved(
        self,
        app: Any,
        doctree: nodes.document,
        docname: str,
    ) -> None:
        if not self.is_active(app):
            return
        safe_adapter_call(self.name, app, self._process_doctree, app, doctree, docname)

    def _process_doctree(
        self,
        app: Any,
        doctree: nodes.document,
        docname: str,
    ) -> None:
        from sphinxcontrib.tikz import tikz as tikz_node

        node_types: list[type[nodes.Element]] = [tikz_node]
        try:
            from sphinxcontrib.tikz import tikzinline as tikzinline_node

            node_types.append(tikzinline_node)
        except ImportError:
            pass

        mode = get_theme_mode(app)
        if mode == "off":
            return

        for ntype in node_types:
            for node in list(doctree.findall(ntype)):
                if "tikz" not in node:
                    continue

                def _apply_one(target: nodes.Element, ctx: ImageThemeContext, _is_dark: bool) -> bool:
                    raw = str(target.get("tikz", ""))
                    if not raw.strip():
                        mark_node_themed(target)
                        return False
                    target["tikz"] = _inject_tikz_theme(raw, ctx, mode=mode)
                    mark_node_themed(target)
                    return True

                apply_dual_or_single(app, node, _apply_one)
