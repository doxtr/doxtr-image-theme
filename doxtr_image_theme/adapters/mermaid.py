"""Adapter for `sphinxcontrib-mermaid` (static `mmdc` and client-side `raw` JS)."""

from __future__ import annotations

import html
import json
import re
from typing import Any

from docutils import nodes
from doxtr_theme_core import ImageThemeContext, blend_hex

from ..dual import is_already_themed, mark_node_themed, wrap_single_no_dark
from ..guards import BaseAdapter, safe_adapter_call
from ._common import (
    apply_dual_or_single,
    builder_prefers_dark_single,
    get_contexts,
    get_theme_mode,
    is_transparent_enabled,
    load_dark_sibling_text,
)

_INIT_DIRECTIVE_RE = re.compile(r"^\s*%%\s*\{.*?\}\s*%%", re.DOTALL)
_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?\n)---\s*\n", re.DOTALL)


def _build_mermaid_theme_vars(
    ctx: ImageThemeContext,
    *,
    transparent: bool,
) -> dict[str, Any]:
    """Compute Mermaid `themeVariables` from a WCAG-resolved `ImageThemeContext`."""
    tertiary = blend_hex(ctx.accent, ctx.reference_bg, 0.20 if ctx.is_dark else 0.14)
    edge_bg = "transparent" if transparent else ctx.reference_bg
    return {
        "darkMode": ctx.is_dark,
        "background": "transparent" if transparent else ctx.reference_bg,
        "fontFamily": "inherit",
        "primaryColor": ctx.surface,
        "primaryTextColor": ctx.text,
        "primaryBorderColor": ctx.border,
        "secondaryColor": ctx.surface_alt,
        "secondaryTextColor": ctx.text,
        "secondaryBorderColor": ctx.border,
        "tertiaryColor": tertiary,
        "tertiaryTextColor": ctx.text,
        "tertiaryBorderColor": ctx.border,
        "lineColor": ctx.line,
        "textColor": ctx.text,
        "mainBkg": ctx.surface,
        "nodeBkg": ctx.surface,
        "nodeBorder": ctx.border,
        "clusterBkg": ctx.surface_alt,
        "clusterBorder": ctx.border,
        "defaultLinkColor": ctx.line,
        "titleColor": ctx.text,
        "edgeLabelBackground": edge_bg,
        "actorBkg": ctx.surface,
        "actorBorder": ctx.border,
        "actorTextColor": ctx.text,
        "actorLineColor": ctx.line,
        "signalColor": ctx.line,
        "signalTextColor": ctx.text,
        "labelBoxBkgColor": ctx.surface_alt,
        "labelBoxBorderColor": ctx.border,
        "labelTextColor": ctx.text,
        "loopTextColor": ctx.text,
        "noteBkgColor": ctx.surface_alt,
        "noteBorderColor": ctx.info,
        "noteTextColor": ctx.text,
        "pieSectionTextColor": ctx.text,
        "pieLegendTextColor": ctx.text,
    }


def _has_explicit_mermaid_theme(code: str) -> bool:
    """Return True if Mermaid diagram contains explicit `%%{init:...}%%` or frontmatter theme."""
    if _INIT_DIRECTIVE_RE.search(code):
        return True
    fm = _FRONTMATTER_RE.match(code)
    if fm and re.search(r"(?im)^\s*theme\s*:", fm.group(1)):
        return True
    return False


def _inject_mermaid_init(
    code: str,
    ctx: ImageThemeContext,
    *,
    transparent: bool,
    mode: str,
) -> str:
    """Inject Mermaid `%%{init:...}%%` directive after optional YAML frontmatter."""
    if not code or not code.strip():
        return code
    if mode == "respect" and _has_explicit_mermaid_theme(code):
        return code

    init_payload = {
        "theme": "base",
        "themeVariables": _build_mermaid_theme_vars(ctx, transparent=transparent),
    }
    init_line = f"%%{{init: {json.dumps(init_payload, sort_keys=True)}}}%%\n"

    stripped = code.lstrip()
    fm = _FRONTMATTER_RE.match(stripped)
    if fm:
        end = fm.end()
        return stripped[:end] + init_line + stripped[end:]
    if _INIT_DIRECTIVE_RE.match(stripped):
        stripped = _INIT_DIRECTIVE_RE.sub("", stripped, count=1).lstrip("\r\n")
    return init_line + stripped


def _build_mermaid_bridge_js(
    light_ctx: ImageThemeContext,
    dark_ctx: ImageThemeContext,
    *,
    transparent: bool,
) -> str:
    """Build client-side JS bridging `doxtr:themechange` and `data-color-scheme` to Mermaid."""
    light_vars = _build_mermaid_theme_vars(light_ctx, transparent=transparent)
    dark_vars = _build_mermaid_theme_vars(dark_ctx, transparent=transparent)
    cfg = json.dumps({"light": light_vars, "dark": dark_vars}, sort_keys=True)
    return (
        "(function () {\n"
        f"  var DOXTR_MM_THEMES = {cfg};\n"
        "  function isDarkActive() {\n"
        "    var root = document.documentElement;\n"
        "    var cs = root.getAttribute('data-color-scheme');\n"
        "    if (cs === 'dark') return true;\n"
        "    if (cs === 'light') return false;\n"
        "    var dt = root.getAttribute('data-theme');\n"
        "    if (dt === 'dark') return true;\n"
        "    if (dt === 'light') return false;\n"
        "    if (root.classList.contains('dark')) return true;\n"
        "    if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) return true;\n"
        "    return false;\n"
        "  }\n"
        "  function captureRawSources() {\n"
        "    var nodes = document.querySelectorAll('.mermaid, pre.mermaid');\n"
        "    for (var i = 0; i < nodes.length; i++) {\n"
        "      var el = nodes[i];\n"
        "      if (el.dataset.doxtrRaw) continue;\n"
        "      var prev = el.previousElementSibling;\n"
        "      if (prev && prev.tagName === 'TEMPLATE' && prev.classList.contains('doxtr-mermaid-raw')) {\n"
        "        el.dataset.doxtrRaw = prev.innerHTML\n"
        "          .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');\n"
        "      } else if (!el.getAttribute('data-processed')) {\n"
        "        el.dataset.doxtrRaw = el.textContent || '';\n"
        "      }\n"
        "    }\n"
        "  }\n"
        "  function rerenderMermaid(dark) {\n"
        "    if (typeof window.mermaid === 'undefined') return;\n"
        "    captureRawSources();\n"
        "    var vars = dark ? DOXTR_MM_THEMES.dark : DOXTR_MM_THEMES.light;\n"
        "    window.mermaid.initialize({ startOnLoad: false, theme: 'base', themeVariables: vars });\n"
        "    var nodes = document.querySelectorAll('.mermaid, pre.mermaid');\n"
        "    var targets = [];\n"
        "    for (var i = 0; i < nodes.length; i++) {\n"
        "      var el = nodes[i];\n"
        "      if (!el.dataset.doxtrRaw) continue;\n"
        "      el.removeAttribute('data-processed');\n"
        "      el.textContent = el.dataset.doxtrRaw;\n"
        "      targets.push(el);\n"
        "    }\n"
        "    if (targets.length && typeof window.mermaid.run === 'function') {\n"
        "      try { window.mermaid.run({ nodes: targets }); } catch (e) {}\n"
        "    }\n"
        "  }\n"
        "  document.addEventListener('DOMContentLoaded', function () {\n"
        "    captureRawSources();\n"
        "    setTimeout(function () { rerenderMermaid(isDarkActive()); }, 0);\n"
        "  });\n"
        "  window.addEventListener('doxtr:themechange', function (ev) {\n"
        "    var dark = ev && ev.detail && typeof ev.detail.isDark === 'boolean' ? ev.detail.isDark : isDarkActive();\n"
        "    rerenderMermaid(dark);\n"
        "  });\n"
        "  if (typeof MutationObserver !== 'undefined') {\n"
        "    var lastDark = null;\n"
        "    var obs = new MutationObserver(function () {\n"
        "      var cur = isDarkActive();\n"
        "      if (cur !== lastDark) { lastDark = cur; rerenderMermaid(cur); }\n"
        "    });\n"
        "    obs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-color-scheme', 'data-theme', 'class'] });\n"
        "  }\n"
        "})();\n"
    )


class MermaidAdapter(BaseAdapter):
    """Adapter for `sphinxcontrib-mermaid` (static mmdc + live raw JS)."""

    name = "mermaid"
    extension_names = ("sphinxcontrib.mermaid",)

    def _attach(self, app: Any) -> bool:
        try:
            from sphinxcontrib.mermaid import mermaid as mermaid_node  # noqa: F401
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
        transparent = is_transparent_enabled(app)
        mode = get_theme_mode(app)
        if mode == "off":
            return

        if transparent and hasattr(app.config, "mermaid_params"):
            params = list(getattr(app.config, "mermaid_params", None) or [])
            if "-b" not in params and "--backgroundColor" not in params:
                params.extend(["-b", "transparent"])
                app.config.mermaid_params = params

        fmt = str(getattr(getattr(app, "builder", None), "format", "")).lower()
        mm_fmt = str(getattr(app.config, "mermaid_output_format", "raw")).lower()
        if fmt == "html" and mm_fmt == "raw":
            light_ctx, dark_ctx = get_contexts(app)
            js_body = _build_mermaid_bridge_js(light_ctx, dark_ctx, transparent=transparent)
            app.add_js_file(None, body=js_body, priority=900)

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
        from sphinxcontrib.mermaid import mermaid as mermaid_node

        transparent = is_transparent_enabled(app)
        mode = get_theme_mode(app)
        if mode == "off":
            return

        builder_fmt = str(getattr(getattr(app, "builder", None), "format", "")).lower()
        mm_fmt = str(getattr(app.config, "mermaid_output_format", "raw")).lower()
        is_raw_html = builder_fmt == "html" and mm_fmt == "raw"

        light_ctx, dark_ctx = get_contexts(app)
        single_dark = builder_prefers_dark_single(app)

        for node in list(doctree.findall(mermaid_node)):
            if is_already_themed(node) or "code" not in node:
                continue

            if is_raw_html:
                raw_code = str(node.get("code", ""))
                active_ctx = dark_ctx if single_dark else light_ctx
                node["code"] = _inject_mermaid_init(
                    raw_code, active_ctx, transparent=transparent, mode=mode
                )
                # Preserve pristine source in a hidden <template> for theme switches.
                parent = node.parent
                if parent is not None:
                    raw_tmpl = nodes.raw(
                        "",
                        f'<template class="doxtr-mermaid-raw">{html.escape(raw_code)}</template>',
                        format="html",
                    )
                    idx = parent.index(node)
                    parent.insert(idx, raw_tmpl)
                wrap_single_no_dark(node)
                continue

            src_rel = node.get("filename") or (node.get("options") or {}).get("filename")
            dark_ov = load_dark_sibling_text(app, docname, src_rel) if src_rel else None

            def _apply_static(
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
                        _inject_mermaid_init(_dark_ov, ctx, transparent=True, mode="respect")
                        if transparent
                        else _dark_ov
                    )
                    mark_node_themed(target)
                    return True
                target["code"] = _inject_mermaid_init(
                    raw_code, ctx, transparent=transparent, mode=mode
                )
                mark_node_themed(target)
                return True

            apply_dual_or_single(app, node, _apply_static)
