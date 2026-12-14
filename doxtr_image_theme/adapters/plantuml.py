"""Adapter for `sphinxcontrib-plantuml` (`.. uml::`)."""

from __future__ import annotations

from typing import Any

from docutils import nodes

from ..dual import mark_node_themed
from ..guards import BaseAdapter, probe_attrs, safe_adapter_call
from ._common import apply_dual_or_single, get_theme_mode, is_transparent_enabled, load_dark_sibling_text
from ._plantuml_style import inject_plantuml_theme, mark_plantuml_node_native


class PlantUMLAdapter(BaseAdapter):
    """Apply transparent + WCAG-adaptive styling to standalone `uml` nodes."""

    name = "plantuml"
    extension_names = ("sphinxcontrib.plantuml",)

    def _attach(self, app: Any) -> bool:
        try:
            from sphinxcontrib.plantuml import plantuml as plantuml_node  # noqa: F401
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
        safe_adapter_call(
            self.name,
            app,
            self._process_doctree,
            app,
            doctree,
            docname,
        )

    def _process_doctree(
        self,
        app: Any,
        doctree: nodes.document,
        docname: str,
    ) -> None:
        from sphinxcontrib.plantuml import plantuml as plantuml_node

        transparent = is_transparent_enabled(app)
        mode = get_theme_mode(app)
        if mode == "off":
            return

        # Materialize list before mutating tree in-place.
        for node in list(doctree.findall(plantuml_node)):
            if not probe_attrs(node, (), adapter_name=self.name, app=app, location=node):
                continue
            if "uml" not in node:
                continue

            # If the directive came from an external `:file:` / argument file, resolve
            # an optional `_dark` sibling for dark mode.
            src_rel = node.get("filename") or node.get("alt_file") or getattr(node, "_doxtr_source_file", None)
            dark_override = load_dark_sibling_text(app, docname, src_rel) if src_rel else None

            def _apply_one(target: nodes.Element, ctx: Any, is_dark: bool, *, _dark_ov: str | None = dark_override) -> bool:
                raw_uml = str(target.get("uml", ""))
                if not raw_uml.strip():
                    mark_node_themed(target)
                    return False
                if is_dark and _dark_ov is not None:
                    if transparent:
                        target["uml"] = inject_plantuml_theme(
                            raw_uml,
                            ctx,
                            transparent=True,
                            mode="respect",
                            override_source=_dark_ov,
                        )
                    else:
                        target["uml"] = _dark_ov
                    mark_node_themed(target)
                    mark_plantuml_node_native(app, target)
                    return True
                target["uml"] = inject_plantuml_theme(
                    raw_uml,
                    ctx,
                    transparent=transparent,
                    mode=mode,
                )
                mark_node_themed(target)
                mark_plantuml_node_native(app, target)
                return True

            apply_dual_or_single(app, node, _apply_one)
