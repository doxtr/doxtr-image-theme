"""Adapter for `sphinx-diagrams` (`.. diagrams::`)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from docutils import nodes
from doxtr_theme_core import ImageThemeContext, adapt_fill_and_text_for_mode

from ..dual import mark_node_themed
from ..guards import BaseAdapter, probe_attrs, safe_adapter_call
from ._common import apply_dual_or_single, get_theme_mode, is_transparent_enabled, load_dark_sibling_text

_CLUSTER_PASTELS = ("#E5F5FD", "#EBF3E7", "#ECE8F6", "#FDF7E3")
_FUTURE_LINE_RE = re.compile(r"^\s*from\s+__future__\s+import\b")


def _build_diagrams_preamble(
    ctx: ImageThemeContext,
    *,
    transparent: bool,
    mode: str,
) -> str:
    """Return safe Python preamble patching `diagrams.Diagram` & `Cluster` per-run."""
    cluster_fills = [adapt_fill_and_text_for_mode(bg, ctx)[0] for bg in _CLUSTER_PASTELS]
    payload = {
        "bgcolor": "transparent" if transparent else ctx.reference_bg,
        "text": ctx.text,
        "text_muted": ctx.text_muted,
        "border": ctx.border,
        "line": ctx.line,
        "cluster_fills": cluster_fills,
        "force": mode == "force",
        "is_dark": ctx.is_dark,
        "transparent": transparent,
    }
    cfg_json = json.dumps(payload, sort_keys=True)
    return (
        "# --- doxtr-image-theme start ---\n"
        "try:\n"
        "    import json as _doxtr_json\n"
        "    import diagrams as _doxtr_diagrams\n"
        f"    _doxtr_cfg = _doxtr_json.loads({cfg_json!r})\n"
        "    if not getattr(_doxtr_diagrams.Diagram, '_doxtr_patched', False):\n"
        "        _doxtr_orig_diag_init = _doxtr_diagrams.Diagram.__init__\n"
        "        def _doxtr_diag_init(self, *args, **kwargs):\n"
        "            g = dict(kwargs.get('graph_attr') or {})\n"
        "            n = dict(kwargs.get('node_attr') or {})\n"
        "            e = dict(kwargs.get('edge_attr') or {})\n"
        "            if _doxtr_cfg['force'] or 'bgcolor' not in g:\n"
        "                g['bgcolor'] = _doxtr_cfg['bgcolor']\n"
        "            if _doxtr_cfg['force'] or 'fontcolor' not in g:\n"
        "                g['fontcolor'] = _doxtr_cfg['text']\n"
        "            if _doxtr_cfg['force'] or 'fontcolor' not in n:\n"
        "                n['fontcolor'] = _doxtr_cfg['text']\n"
        "            if _doxtr_cfg['force'] or 'color' not in n:\n"
        "                n['color'] = _doxtr_cfg['border']\n"
        "            if _doxtr_cfg['force'] or 'color' not in e:\n"
        "                e['color'] = _doxtr_cfg['line']\n"
        "            if _doxtr_cfg['force'] or 'fontcolor' not in e:\n"
        "                e['fontcolor'] = _doxtr_cfg['text_muted']\n"
        "            kwargs['graph_attr'] = g\n"
        "            kwargs['node_attr'] = n\n"
        "            kwargs['edge_attr'] = e\n"
        "            return _doxtr_orig_diag_init(self, *args, **kwargs)\n"
        "        _doxtr_diagrams.Diagram.__init__ = _doxtr_diag_init\n"
        "        _doxtr_diagrams.Diagram._doxtr_patched = True\n"
        "    if not getattr(_doxtr_diagrams.Cluster, '_doxtr_patched', False):\n"
        "        _doxtr_orig_cluster_init = _doxtr_diagrams.Cluster.__init__\n"
        "        def _doxtr_cluster_init(self, *args, **kwargs):\n"
        "            user_g = dict(kwargs.get('graph_attr') or {})\n"
        "            _doxtr_orig_cluster_init(self, *args, **kwargs)\n"
        "            if _doxtr_cfg['is_dark'] or _doxtr_cfg['force']:\n"
        "                if _doxtr_cfg['force'] or 'bgcolor' not in user_g:\n"
        "                    idx = getattr(self, 'depth', 0) % len(_doxtr_cfg['cluster_fills'])\n"
        "                    self.dot.graph_attr['bgcolor'] = _doxtr_cfg['cluster_fills'][idx]\n"
        "            if _doxtr_cfg['force'] or 'fontcolor' not in user_g:\n"
        "                self.dot.graph_attr['fontcolor'] = _doxtr_cfg['text']\n"
        "            if _doxtr_cfg['force'] or 'pencolor' not in user_g:\n"
        "                self.dot.graph_attr['pencolor'] = _doxtr_cfg['border']\n"
        "        _doxtr_diagrams.Cluster.__init__ = _doxtr_cluster_init\n"
        "        _doxtr_diagrams.Cluster._doxtr_patched = True\n"
        "except Exception:\n"
        "    pass\n"
        "# --- doxtr-image-theme end ---\n"
    )


def _inject_python_preamble(code: str, preamble: str) -> str:
    """Insert preamble after any docstring / `__future__` imports."""
    lines = code.splitlines(keepends=True)
    insert_idx = 0
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            insert_idx = idx + 1
            continue
        if _FUTURE_LINE_RE.match(line):
            insert_idx = idx + 1
            continue
        break
    return "".join(lines[:insert_idx]) + preamble + "".join(lines[insert_idx:])


def _suffix_diagram_filename(options: dict[str, Any], code: str, mode_tag: str) -> None:
    """Ensure unique per-hash, per-mode output filename for `sphinx_diagrams` cache."""
    raw_name = str(options.get("filename") or "diagrams_image").strip()
    if raw_name.lower().endswith(".png"):
        stem = raw_name[:-4]
        ext = ".png"
    else:
        stem = raw_name
        ext = ".png"
    digest = hashlib.sha256(f"{mode_tag}\n{code}".encode("utf-8")).hexdigest()[:8]
    if f"-{digest}-{mode_tag}" not in stem:
        options["filename"] = f"{stem}-{digest}-{mode_tag}{ext}"


class SphinxDiagramsAdapter(BaseAdapter):
    """Adapter for `sphinx-diagrams` (`sphinx_diagrams`)."""

    name = "sphinx_diagrams"
    extension_names = ("sphinx_diagrams.sphinx_diagrams", "sphinx_diagrams")

    def _attach(self, app: Any) -> bool:
        try:
            from sphinx_diagrams.sphinx_diagrams import diagrams as diagrams_node  # noqa: F401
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
        from sphinx_diagrams.sphinx_diagrams import diagrams as diagrams_node

        transparent = is_transparent_enabled(app)
        mode = get_theme_mode(app)
        if mode == "off":
            return

        for node in list(doctree.findall(diagrams_node)):
            if not probe_attrs(node, (), adapter_name=self.name, app=app, location=node):
                continue
            if "code" not in node:
                continue

            options = dict(node.get("options") or {})
            src_rel = options.get("source") or node.get("filename")
            dark_ov = load_dark_sibling_text(app, docname, src_rel) if src_rel else None

            def _apply_one(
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

                opts = dict(target.get("options") or {})
                target["options"] = opts

                if is_dark and _dark_ov is not None:
                    code_to_use = (
                        _inject_python_preamble(
                            _dark_ov,
                            _build_diagrams_preamble(ctx, transparent=True, mode="respect"),
                        )
                        if transparent
                        else _dark_ov
                    )
                else:
                    preamble = _build_diagrams_preamble(ctx, transparent=transparent, mode=mode)
                    code_to_use = _inject_python_preamble(raw_code, preamble)

                target["code"] = code_to_use
                _suffix_diagram_filename(opts, code_to_use, "dark" if is_dark else "light")
                mark_node_themed(target)
                return True

            apply_dual_or_single(app, node, _apply_one)
