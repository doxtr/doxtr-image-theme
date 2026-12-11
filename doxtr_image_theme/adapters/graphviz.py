"""Adapter for `sphinx.ext.graphviz` and `sphinx.ext.inheritance_diagram`."""

from __future__ import annotations

import copy
import re
from typing import Any

from docutils import nodes
from doxtr_theme_core import ImageThemeContext, adapt_fill_and_text_for_mode

from ..dual import mark_node_themed
from ..guards import BaseAdapter, probe_attrs, safe_adapter_call
from ._common import apply_dual_or_single, get_theme_mode, is_transparent_enabled, load_dark_sibling_text

_DOT_GRAPH_OPEN_RE = re.compile(r"^([ \t]*(?:strict\s+)?(?:di)?graph\b[^{]*\{)", re.IGNORECASE | re.MULTILINE)
_DOT_EXPLICIT_BG_RE = re.compile(r'(?i)\bbgcolor\s*=\s*"?(?!transparent\b)[^;\]\s]+')
_DOT_HAS_STYLE_RE = re.compile(r"(?i)\b(?:graph|node|edge)\s*\[\s*[^\]]*\b(?:color|fontcolor)\b")
_DOT_FILL_RE = re.compile(r'(?i)\b(fillcolor|bgcolor)\s*=\s*"?#([0-9a-f]{6})"?')


def _inject_dot_theme(
    dot_source: str,
    ctx: ImageThemeContext,
    *,
    transparent: bool,
    mode: str,
) -> str:
    """Inject transparent background and WCAG graph/node/edge attributes into DOT."""
    if not dot_source or not dot_source.strip():
        return dot_source

    explicit_bg = bool(_DOT_EXPLICIT_BG_RE.search(dot_source))
    explicit_style = bool(_DOT_HAS_STYLE_RE.search(dot_source))

    result = dot_source
    if mode == "force" and explicit_bg and transparent:
        result = _DOT_EXPLICIT_BG_RE.sub('bgcolor="transparent"', result)

    if mode == "respect" and explicit_bg and explicit_style:
        return result

    lines: list[str] = []
    if transparent and (mode == "force" or not explicit_bg):
        lines.append('bgcolor="transparent";')
    elif not transparent:
        lines.append(f'bgcolor="{ctx.reference_bg}";')

    if mode == "force" or not explicit_style:
        lines.extend(
            [
                f'graph [color="{ctx.border}", fontcolor="{ctx.text}"];',
                f'node [color="{ctx.border}", fontcolor="{ctx.text}", fillcolor="{ctx.surface}"];',
                f'edge [color="{ctx.line}", fontcolor="{ctx.text_muted}"];',
            ]
        )

    if not lines:
        return result

    injection = "\n  " + "\n  ".join(lines) + "\n"
    match = _DOT_GRAPH_OPEN_RE.search(result)
    if match:
        result = result[: match.end()] + injection + result[match.end() :]
    else:
        result = f"// doxtr-image-theme\n{injection}{result}"

    if mode == "force" and ctx.is_dark:
        result = _DOT_FILL_RE.sub(
            lambda m: f'{m.group(1)}="{adapt_fill_and_text_for_mode("#" + m.group(2), ctx)[0]}"',
            result,
        )
    return result


class _ThemedInheritanceGraphProxy:
    """Per-node proxy around `InheritanceGraph` that injects mode colors in `_generate_dot`."""

    def __init__(
        self,
        wrapped: Any,
        ctx: ImageThemeContext,
        *,
        transparent: bool,
        mode: str,
    ) -> None:
        self._wrapped = wrapped
        self._ctx = ctx
        self._transparent = transparent
        self._mode = mode

    def __getattr__(self, item: str) -> Any:
        return getattr(self._wrapped, item)

    def _generate_dot(self, *args: Any, **kwargs: Any) -> str:
        dot = self._wrapped._generate_dot(*args, **kwargs)
        ctx = self._ctx
        config = kwargs.get("config")
        has_user_node_cfg = bool(getattr(config, "inheritance_node_attrs", None))
        has_user_edge_cfg = bool(getattr(config, "inheritance_edge_attrs", None))

        if self._mode == "respect" and has_user_node_cfg and has_user_edge_cfg:
            if not self._transparent:
                return dot
            return _inject_dot_theme(dot, ctx, transparent=True, mode="respect")

        # InheritanceDiagram hardcodes node fillcolor=white in default_node_attrs.
        # Replace default white fill with theme surface & WCAG text/border/edge colors.
        if self._mode == "force" or not has_user_node_cfg:
            dot = re.sub(
                r"\bfillcolor=white\b",
                f'fillcolor="{ctx.surface}",color="{ctx.border}",fontcolor="{ctx.text}"',
                dot,
            )
        if self._mode == "force" or not has_user_edge_cfg:
            dot = re.sub(
                r"\barrowsize=([0-9.]+)\b",
                f'arrowsize=\\1,color="{ctx.line}",fontcolor="{ctx.text_muted}"',
                dot,
            )
        return dot


class GraphvizAdapter(BaseAdapter):
    """Adapter for `sphinx.ext.graphviz` and `sphinx.ext.inheritance_diagram`."""

    name = "graphviz"
    extension_names = ("sphinx.ext.graphviz", "sphinx.ext.inheritance_diagram")

    def _attach(self, app: Any) -> bool:
        try:
            from sphinx.ext.graphviz import graphviz as graphviz_node  # noqa: F401
        except ImportError:
            return False
        app.connect("doctree-resolved", self._on_doctree_resolved, priority=460)
        return True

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
        from sphinx.ext.graphviz import graphviz as graphviz_node

        try:
            from sphinx.ext.inheritance_diagram import inheritance_diagram
        except ImportError:
            inheritance_diagram = None  # type: ignore[assignment]

        transparent = is_transparent_enabled(app)
        mode = get_theme_mode(app)
        if mode == "off":
            return

        for node in list(doctree.findall(graphviz_node)):
            if inheritance_diagram is not None and isinstance(node, inheritance_diagram):
                if not probe_attrs(node, ("attributes",), adapter_name=self.name, app=app, location=node):
                    continue
                if "graph" not in node:
                    continue

                def _apply_inh(target: nodes.Element, ctx: ImageThemeContext, _is_dark: bool) -> bool:
                    graph_obj = copy.copy(target["graph"])
                    target["graph"] = _ThemedInheritanceGraphProxy(
                        graph_obj,
                        ctx,
                        transparent=transparent,
                        mode=mode,
                    )
                    mark_node_themed(target)
                    return True

                apply_dual_or_single(app, node, _apply_inh)
                continue

            if "code" not in node:
                continue

            options = node.get("options") or {}
            src_rel = options.get("docname_src") or node.get("filename") or node.get("alt_file")
            dark_ov = load_dark_sibling_text(app, docname, src_rel) if src_rel else None

            def _apply_dot(
                target: nodes.Element,
                ctx: ImageThemeContext,
                is_dark: bool,
                *,
                _dark_ov: str | None = dark_ov,
            ) -> bool:
                raw_code = str(target.get("code", ""))
                if not raw_code.strip():
                    mark_node_themed(target)
                    return False
                if is_dark and _dark_ov is not None:
                    target["code"] = (
                        _inject_dot_theme(_dark_ov, ctx, transparent=True, mode="respect")
                        if transparent
                        else _dark_ov
                    )
                    mark_node_themed(target)
                    return True
                target["code"] = _inject_dot_theme(
                    raw_code,
                    ctx,
                    transparent=transparent,
                    mode=mode,
                )
                mark_node_themed(target)
                return True

            apply_dual_or_single(app, node, _apply_dot)
