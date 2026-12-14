"""Adapter for `sphinx-needs` 9.4.0 generated diagrams and charts."""

from __future__ import annotations

import copy
import re
from typing import Any, Optional

from docutils import nodes
from doxtr_theme_core import adapt_fill_and_text_for_mode

from ..dual import (
    clone_node_for_dark,
    is_already_themed,
    mark_node_themed,
    replace_with_dual,
    wrap_single_no_dark,
)
from ..guards import BaseAdapter, probe_attrs, safe_adapter_call, warn_once
from ._common import (
    builder_prefers_dark_single,
    builder_wants_dual,
    get_contexts,
    get_theme_mode,
    is_transparent_enabled,
    mark_generated_image_uris,
)
from ._plantuml_style import (
    adapt_plantuml_fills,
    build_plantuml_style_snippet,
    has_explicit_plantuml_theme,
    inject_plantuml_theme,
    mark_plantuml_node_native,
)

# Built-in default pastel need_types colors in sphinx-needs that need dark adaptation.
_DEFAULT_PASTEL_NEED_FILLS = {
    "BFD8D2",
    "DCB239",
    "99CCFF",
    "FEDCD2",
    "DF744A",
    "FFE599",
    "D9EAD3",
    "CFE2F3",
    "F4CCCC",
    "D9D2E9",
}

_DOT_GRAPH_OPEN_RE = re.compile(r"^([ \t]*(?:di)?graph\b[^{]*\{)", re.MULTILINE)
_DOT_COLOR_ATTR_RE = re.compile(
    r'(?i)\b(fillcolor|bgcolor)\s*=\s*"?#([0-9a-f]{6})"?',
)
_HTML_TD_BLOCK_RE = re.compile(r"(?is)<TD\b[^>]*>.*?</TD>")
_HTML_TD_BG_LABEL_RE = re.compile(
    r'(?is)(<TD\b[^>]*\bbgcolor\s*=\s*"?)#([0-9a-f]{6})("?[^>]*>)(.*?)(</TD>)'
)
_DOT_FONTCOLOR_RE = re.compile(r'(?i)\bfontcolor\s*=\s*"?#([0-9a-f]{6})"?')


def _collect_needs_type_fills(app: Any) -> set[str]:
    """Collect hex fill colors configured in `needs_types` (dict or list in 9.x)."""
    fills = set(_DEFAULT_PASTEL_NEED_FILLS)
    types_cfg = getattr(getattr(app, "config", None), "needs_types", None)
    items: list[Any] = []
    if isinstance(types_cfg, dict):
        items = list(types_cfg.values())
    elif isinstance(types_cfg, (list, tuple)):
        items = list(types_cfg)
    for item in items:
        if isinstance(item, dict):
            col = item.get("color")
            if isinstance(col, str) and re.fullmatch(r"#?[0-9a-fA-F]{6}", col.strip()):
                fills.add(col.strip().lstrip("#").upper())
    return fills


def _adapt_dot_for_context(
    dot_source: str,
    ctx: Any,
    *,
    is_dark: bool,
    transparent: bool,
    mode: str,
    known_fills: set[str],
) -> str:
    """Apply transparent canvas and WCAG colors/pastel adaptation to Needflow DOT."""
    if not dot_source:
        return dot_source

    adapted = dot_source
    if transparent:
        # Preserve legend <TD bgcolor="#HEX"> cells while setting graph canvas transparent.
        td_blocks: list[str] = []

        def _stash_td(m: re.Match[str]) -> str:
            td_blocks.append(m.group(0))
            return f"__DOXTR_TD_{len(td_blocks) - 1}__"

        adapted = _HTML_TD_BLOCK_RE.sub(_stash_td, adapted)
        adapted = re.sub(
            r'(?im)\bbgcolor\s*=\s*"[^"]*"',
            'bgcolor="transparent"',
            adapted,
        )
        for idx in range(len(td_blocks) - 1, -1, -1):
            adapted = adapted.replace(f"__DOXTR_TD_{idx}__", td_blocks[idx])

    graph_attrs = [
        f'bgcolor="transparent"' if transparent else f'bgcolor="{ctx.reference_bg}"',
        f'color="{ctx.border}"',
        f'fontcolor="{ctx.text}"',
    ]
    node_defaults = f'node [color="{ctx.border}", fontcolor="{ctx.text}"];'
    edge_defaults = f'edge [color="{ctx.line}", fontcolor="{ctx.text_muted}"];'
    injection = "\n  " + " ".join(graph_attrs) + f"\n  {node_defaults}\n  {edge_defaults}\n"

    match = _DOT_GRAPH_OPEN_RE.search(adapted)
    if match:
        adapted = adapted[: match.end()] + injection + adapted[match.end() :]

    if is_dark or mode == "force":
        adapted_tds: list[str] = []

        def _repl_td(m: re.Match[str]) -> str:
            hex_code = m.group(2).upper()
            if mode == "respect" and hex_code not in known_fills:
                out_td = m.group(0)
            else:
                new_fill, new_text = adapt_fill_and_text_for_mode(f"#{hex_code}", ctx)
                inner = m.group(4)
                body_out = inner if "<font" in inner.lower() else f'<FONT COLOR="{new_text}">{inner}</FONT>'
                out_td = f"{m.group(1)}{new_fill}{m.group(3)}{body_out}{m.group(5)}"
            adapted_tds.append(out_td)
            return f"__DOXTR_ADAPTED_TD_{len(adapted_tds) - 1}__"

        adapted = _HTML_TD_BG_LABEL_RE.sub(_repl_td, adapted)

        # Ensure black/dark hardcoded fontcolors on dark nodes/edges contrast properly
        # before per-fill contrast overrides are emitted.
        if is_dark:
            adapted = _DOT_FONTCOLOR_RE.sub(
                lambda m: f'fontcolor="{ctx.text}"',
                adapted,
            )

        def _repl_attr(m: re.Match[str]) -> str:
            attr_name = m.group(1)
            hex_code = m.group(2).upper()
            if mode == "respect" and hex_code not in known_fills:
                return m.group(0)
            new_fill, new_text = adapt_fill_and_text_for_mode(f"#{hex_code}", ctx)
            if attr_name.lower() == "fillcolor":
                return f'{attr_name}="{new_fill}" fontcolor="{new_text}"'
            return f'{attr_name}="{new_fill}"'

        adapted = _DOT_COLOR_ATTR_RE.sub(_repl_attr, adapted)

        for idx in range(len(adapted_tds) - 1, -1, -1):
            adapted = adapted.replace(f"__DOXTR_ADAPTED_TD_{idx}__", adapted_tds[idx])

    return adapted


class SphinxNeedsAdapter(BaseAdapter):
    """Safe transparent + light/dark adapter for `sphinx-needs` 9.x charts/diagrams."""

    name = "sphinx_needs"
    extension_names = ("sphinx_needs",)

    def _attach(self, app: Any) -> bool:
        try:
            import sphinx_needs  # noqa: F401
        except ImportError:
            return False
        # Run before sphinx-needs process_creator (priority 500) and cleanly after it (520).
        app.connect("doctree-resolved", self._on_doctree_pre, priority=450)
        app.connect("doctree-resolved", self._on_doctree_post, priority=520)
        return True

    def _on_doctree_pre(
        self,
        app: Any,
        doctree: nodes.document,
        docname: str,
    ) -> None:
        if not self.is_active(app):
            return
        safe_adapter_call(self.name, app, self._pre_process, app, doctree, docname)

    def _on_doctree_post(
        self,
        app: Any,
        doctree: nodes.document,
        docname: str,
    ) -> None:
        if not self.is_active(app):
            return
        safe_adapter_call(self.name, app, self._post_process, app, doctree, docname)

    def _pre_process(
        self,
        app: Any,
        doctree: nodes.document,
        docname: str,
    ) -> None:
        mode = get_theme_mode(app)
        if mode == "off":
            return

        # Snapshot matplotlib rcParams before Needpie/Needbar mutate them in-place at 500.
        try:
            import matplotlib

            app._doxtr_saved_matplotlib_rcparams = matplotlib.rcParams.copy()
        except Exception:
            pass

        light_ctx, dark_ctx = get_contexts(app)
        transparent = is_transparent_enabled(app)
        dual_default = builder_wants_dual(app)
        single_dark = builder_prefers_dark_single(app)

        self._handle_matplotlib_nodes(
            app, doctree, light_ctx, dark_ctx, transparent=transparent, mode=mode
        )
        self._handle_plantuml_need_nodes(
            app, doctree, light_ctx, dark_ctx, transparent=transparent, mode=mode
        )
        self._handle_needuml_nodes(
            app,
            doctree,
            light_ctx,
            dark_ctx,
            transparent=transparent,
            mode=mode,
            dual_default=dual_default,
            single_dark=single_dark,
        )

    def _handle_matplotlib_nodes(
        self,
        app: Any,
        doctree: nodes.document,
        light_ctx: Any,
        dark_ctx: Any,
        *,
        transparent: bool,
        mode: str,
    ) -> None:
        try:
            from sphinx_needs.directives.needbar import Needbar
            from sphinx_needs.directives.needpie import Needpie
        except ImportError as exc:
            warn_once(
                app,
                f"mpl_import:{exc}",
                self.name,
                f"Could not import Needpie/Needbar ({exc}); skipping matplotlib needs theming.",
            )
            return

        def _build_rc(ctx: Any, *, user_style: Any) -> Any:
            trans_rc: dict[str, Any] = {}
            if transparent:
                trans_rc.update(
                    {
                        "figure.facecolor": "none",
                        "axes.facecolor": "none",
                        "savefig.facecolor": "none",
                        "savefig.transparent": True,
                        "figure.edgecolor": "none",
                    }
                )
            else:
                trans_rc.update(
                    {
                        "figure.facecolor": ctx.reference_bg,
                        "axes.facecolor": ctx.reference_bg,
                        "savefig.facecolor": ctx.reference_bg,
                        "savefig.transparent": False,
                    }
                )

            if mode == "respect" and user_style:
                return [user_style, trans_rc]

            full_rc = {
                **trans_rc,
                "text.color": ctx.text,
                "axes.labelcolor": ctx.text,
                "axes.titlecolor": ctx.text,
                "axes.edgecolor": ctx.border,
                "xtick.color": ctx.text,
                "ytick.color": ctx.text,
                "grid.color": ctx.grid,
                "legend.facecolor": ctx.surface,
                "legend.edgecolor": ctx.border,
                "legend.labelcolor": ctx.text,
                "patch.edgecolor": ctx.reference_bg if not transparent else "none",
            }
            try:
                from cycler import cycler

                full_rc["axes.prop_cycle"] = cycler(color=list(ctx.series))
            except Exception:
                pass
            if user_style:
                return [user_style, full_rc]
            return full_rc

        for cls in (Needpie, Needbar):
            for node in list(doctree.findall(cls)):
                if is_already_themed(node):
                    continue
                if not probe_attrs(node, ("attributes",), adapter_name=self.name, app=app, location=node):
                    continue

                want_dual = builder_wants_dual(app, node)
                use_dark_single = builder_prefers_dark_single(app)

                def _style_mpl(target: nodes.Element, ctx: Any, is_dark: bool) -> None:
                    user_style = target.get("style")
                    target["style"] = _build_rc(ctx, user_style=user_style)
                    if mode == "force" or not target.get("text_color"):
                        target["text_color"] = ctx.text
                    if mode == "force" and target.get("colors"):
                        from doxtr_theme_core import adapt_series_colors

                        target["colors"] = adapt_series_colors(target["colors"], ctx)
                    target["_doxtr_need_mode"] = "dark" if is_dark else "light"
                    mark_node_themed(target)

                if want_dual:
                    dark_node = clone_node_for_dark(node, id_suffix="-doxtr-dark")
                    _style_mpl(node, light_ctx, False)
                    _style_mpl(dark_node, dark_ctx, True)
                    replace_with_dual(node, node, dark_node)
                else:
                    ctx = dark_ctx if use_dark_single else light_ctx
                    _style_mpl(node, ctx, use_dark_single)
                    fmt = str(getattr(getattr(app, "builder", None), "format", "")).lower()
                    if fmt in {"html", "epub"}:
                        wrap_single_no_dark(node)

    def _handle_plantuml_need_nodes(
        self,
        app: Any,
        doctree: nodes.document,
        light_ctx: Any,
        dark_ctx: Any,
        *,
        transparent: bool,
        mode: str,
    ) -> None:
        candidates: list[tuple[type[nodes.Element], str]] = []
        try:
            from sphinx_needs.directives.needflow._directive import NeedflowPlantuml

            candidates.append((NeedflowPlantuml, "uml"))
        except ImportError:
            pass
        try:
            from sphinx_needs.directives.needgantt import Needgantt

            candidates.append((Needgantt, "gantt"))
        except ImportError:
            pass
        try:
            from sphinx_needs.directives.needsequence import Needsequence

            candidates.append((Needsequence, "uml"))
        except ImportError:
            pass

        single_dark = builder_prefers_dark_single(app)
        fmt = str(getattr(getattr(app, "builder", None), "format", "")).lower()

        for node_cls, kind in candidates:
            for node in list(doctree.findall(node_cls)):
                if is_already_themed(node):
                    continue
                if "config" not in node:
                    continue

                def _apply_cfg(target: nodes.Element, ctx: Any, is_dark: bool) -> None:
                    existing_cfg = str(target.get("config") or "")
                    explicit = has_explicit_plantuml_theme(existing_cfg)
                    snippet = build_plantuml_style_snippet(
                        ctx,
                        kind=kind,
                        transparent=transparent,
                        transparent_only=(mode == "respect" and explicit),
                    )
                    if not (mode == "respect" and explicit):
                        target["config"] = f"{snippet}\n{existing_cfg}".strip()
                    elif transparent and not has_explicit_plantuml_theme(existing_cfg):
                        target["config"] = f"{snippet}\n{existing_cfg}".strip()
                    target["_doxtr_need_mode"] = "dark" if is_dark else "light"
                    mark_node_themed(target)

                if builder_wants_dual(app, node):
                    dark_node = clone_node_for_dark(node, id_suffix="-doxtr-dark")
                    if "debug" in dark_node:
                        dark_node["debug"] = False
                    _apply_cfg(node, light_ctx, False)
                    _apply_cfg(dark_node, dark_ctx, True)
                    replace_with_dual(node, node, dark_node)
                else:
                    ctx = dark_ctx if single_dark else light_ctx
                    _apply_cfg(node, ctx, single_dark)
                    if fmt in {"html", "epub"}:
                        wrap_single_no_dark(node)

    def _handle_needuml_nodes(
        self,
        app: Any,
        doctree: nodes.document,
        light_ctx: Any,
        dark_ctx: Any,
        *,
        transparent: bool,
        mode: str,
        dual_default: bool,
        single_dark: bool,
    ) -> None:
        try:
            from sphinx_needs.data import SphinxNeedsData
            from sphinx_needs.directives.needuml import Needuml
        except ImportError:
            return

        need_umls = list(doctree.findall(Needuml))
        if not need_umls:
            return

        uml_data = SphinxNeedsData(app.env).get_or_create_umls()
        fmt = str(getattr(getattr(app, "builder", None), "format", "")).lower()

        for node in need_umls:
            if is_already_themed(node):
                continue
            ids = node.get("ids") or []
            if not ids or ids[0] not in uml_data:
                warn_once(
                    app,
                    "needuml_missing_id",
                    self.name,
                    "Needuml node missing expected uml_data entry; skipping.",
                    location=node,
                )
                continue
            orig_id = ids[0]
            orig_entry = uml_data[orig_id]

            def _patch_entry(entry: dict[str, Any], ctx: Any) -> None:
                raw_cfg = str(entry.get("config") or "")
                raw_content = str(entry.get("content") or "")
                explicit = has_explicit_plantuml_theme(raw_cfg + "\n" + raw_content)
                snippet = build_plantuml_style_snippet(
                    ctx,
                    kind="uml",
                    transparent=transparent,
                    transparent_only=(mode == "respect" and explicit),
                )
                if not (mode == "respect" and explicit):
                    entry["config"] = f"{snippet}\n{raw_cfg}".strip()

            if builder_wants_dual(app, node):
                dark_id = f"{orig_id}-doxtr-dark"
                dark_node = clone_node_for_dark(node)
                dark_node["ids"] = [dark_id]
                dark_node.rawsource = dark_id
                dark_entry = copy.deepcopy(orig_entry)
                dark_entry["target_id"] = dark_id
                dark_entry["debug"] = False
                dark_entry["caption"] = None
                uml_data[dark_id] = dark_entry

                _patch_entry(orig_entry, light_ctx)
                _patch_entry(dark_entry, dark_ctx)
                node["_doxtr_need_mode"] = "light"
                dark_node["_doxtr_need_mode"] = "dark"
                replace_with_dual(node, node, dark_node)
            else:
                ctx = dark_ctx if single_dark else light_ctx
                _patch_entry(orig_entry, ctx)
                node["_doxtr_need_mode"] = "dark" if single_dark else "light"
                mark_node_themed(node)
                if fmt in {"html", "epub"}:
                    wrap_single_no_dark(node)

    def _post_process(
        self,
        app: Any,
        doctree: nodes.document,
        docname: str,
    ) -> None:
        # 1. Restore matplotlib rcParams mutated by Needpie/Needbar.
        saved_rc = getattr(app, "_doxtr_saved_matplotlib_rcparams", None)
        if saved_rc is not None:
            try:
                import matplotlib

                matplotlib.rcParams.update(saved_rc)
            except Exception:
                pass
            finally:
                app._doxtr_saved_matplotlib_rcparams = None

        mode = get_theme_mode(app)
        if mode == "off":
            return

        light_ctx, dark_ctx = get_contexts(app)
        transparent = is_transparent_enabled(app)
        single_dark = builder_prefers_dark_single(app)
        known_fills = _collect_needs_type_fills(app)
        fmt = str(getattr(getattr(app, "builder", None), "format", "")).lower()

        # 2. Handle NeedflowGraphiz now that process_needflow_graphviz computed resolved_content.
        try:
            from sphinx_needs.directives.needflow._graphviz import NeedflowGraphiz
        except ImportError:
            NeedflowGraphiz = None  # type: ignore[assignment]

        if NeedflowGraphiz is not None:
            for gnode in list(doctree.findall(NeedflowGraphiz)):
                if is_already_themed(gnode):
                    continue
                resolved = gnode.get("resolved_content")
                if not resolved:
                    continue

                if builder_wants_dual(app, gnode):
                    dark_gnode = clone_node_for_dark(gnode, id_suffix="-doxtr-dark")
                    gnode["resolved_content"] = _adapt_dot_for_context(
                        resolved,
                        light_ctx,
                        is_dark=False,
                        transparent=transparent,
                        mode=mode,
                        known_fills=known_fills,
                    )
                    dark_gnode["resolved_content"] = _adapt_dot_for_context(
                        resolved,
                        dark_ctx,
                        is_dark=True,
                        transparent=transparent,
                        mode=mode,
                        known_fills=known_fills,
                    )
                    replace_with_dual(gnode, gnode, dark_gnode)
                else:
                    ctx = dark_ctx if single_dark else light_ctx
                    gnode["resolved_content"] = _adapt_dot_for_context(
                        resolved,
                        ctx,
                        is_dark=single_dark,
                        transparent=transparent,
                        mode=mode,
                        known_fills=known_fills,
                    )
                    mark_node_themed(gnode)
                    if fmt in {"html", "epub"}:
                        wrap_single_no_dark(gnode)

        # 3. Hoist any nodes.title children (e.g. from captioned Needuml) out of
        #    div.doxtr-img-* wrappers so docutils visit_title never asserts, then
        #    collapse adjacent figure wrappers so captions stay single.
        self._hoist_needuml_titles(doctree)
        self._collapse_dual_figure_wrappers(doctree)

        # 4. Adapt PlantUML pastel needs_types fills emitted during step 500 and
        #    mark generated plantuml nodes as already themed so standalone PlantUMLAdapter
        #    won't re-process them.
        try:
            from sphinxcontrib.plantuml import plantuml as plantuml_node
        except ImportError:
            plantuml_node = None  # type: ignore[assignment]

        if plantuml_node is not None:
            for pnode in doctree.findall(plantuml_node):
                parent_classes = set(getattr(pnode.parent, "get", lambda *_: ())("classes", ()))
                ancestor = pnode.parent
                in_dark = "doxtr-img-dark" in parent_classes
                in_light = "doxtr-img-light" in parent_classes
                in_no_dark = "doxtr-no-dark" in parent_classes
                while ancestor is not None and not (in_dark or in_light or in_no_dark):
                    ac = set(ancestor.get("classes", ())) if isinstance(ancestor, nodes.Element) else set()
                    in_dark = "doxtr-img-dark" in ac
                    in_light = "doxtr-img-light" in ac
                    in_no_dark = "doxtr-no-dark" in ac
                    ancestor = getattr(ancestor, "parent", None)

                need_mode = pnode.get("_doxtr_need_mode")
                if in_dark or in_light or in_no_dark or need_mode:
                    mark_node_themed(pnode)
                    uml_src = str(pnode.get("uml", ""))
                    if uml_src and (in_dark or need_mode == "dark"):
                        uml_src = adapt_plantuml_fills(
                            uml_src,
                            dark_ctx,
                            target_fills=None if mode == "force" else known_fills,
                        )
                        pnode["uml"] = inject_plantuml_theme(
                            uml_src,
                            dark_ctx,
                            transparent=transparent,
                            mode="force" if "<style>" not in uml_src.lower() else mode,
                        )
                        if not in_dark and isinstance(pnode.parent, nodes.figure):
                            self._sync_single_figure_caption_uri(app, pnode)
                    elif uml_src and "<style>" not in uml_src.lower():
                        pnode["uml"] = inject_plantuml_theme(
                            uml_src,
                            light_ctx,
                            transparent=transparent,
                            mode=mode,
                        )
                        if not in_light and not in_dark and isinstance(pnode.parent, nodes.figure):
                            self._sync_single_figure_caption_uri(app, pnode)
                    mark_plantuml_node_native(app, pnode)

        # 5. Mark generated `nodes.image` URIs (e.g. Needpie / Needbar SVGs or PNGs)
        #    so PDF and HTML/EPUB pipelines skip heuristic inversion.
        for container in doctree.findall(
            lambda n: isinstance(n, nodes.Element)
            and (
                bool(set(n.get("classes", ())) & {"doxtr-img-light", "doxtr-img-dark", "doxtr-no-dark"})
                or bool(n.get("_doxtr_image_themed"))
            )
        ):
            mark_generated_image_uris(app, container)

        # Also catch PDF/single Needpie/Needbar outputs replaced directly with nodes.image.
        for img in doctree.findall(nodes.image):
            uri = str(img.get("uri") or "")
            if any(token in uri for token in ("need_pie_", "need_bar_", "needpie-", "needbar-")):
                mark_generated_image_uris(app, img)

    def _hoist_needuml_titles(self, doctree: nodes.document) -> None:
        """Move `nodes.title` out of `.doxtr-img-*`/`.doxtr-no-dark` wrappers."""
        for wrapper in list(
            doctree.findall(
                lambda n: isinstance(n, nodes.Element)
                and bool(set(n.get("classes", ())) & {"doxtr-img-light", "doxtr-img-dark", "doxtr-no-dark"})
            )
        ):
            classes = set(wrapper.get("classes", ()))
            titles = [c for c in list(wrapper.children) if isinstance(c, nodes.title)]
            if not titles:
                continue
            parent = wrapper.parent
            for title in titles:
                wrapper.remove(title)
                if "doxtr-img-dark" in classes or parent is None:
                    continue
                idx = parent.index(wrapper)
                if isinstance(parent, nodes.section):
                    title.parent = None
                    parent.insert(idx, title)
                else:
                    rubric = nodes.rubric(
                        title.rawsource,
                        "",
                        *[c for c in title.children],
                        classes=["doxtr-needuml-title"],
                    )
                    for child in rubric.children:
                        child.parent = rubric
                    parent.insert(idx, rubric)

    def _collapse_dual_figure_wrappers(self, doctree: nodes.document) -> None:
        """Keep one outer `<figure>` and one caption when both sides generated figures."""
        for light_wrap in list(
            doctree.findall(
                lambda n: isinstance(n, nodes.Element)
                and "doxtr-img-light" in n.get("classes", ())
            )
        ):
            parent = light_wrap.parent
            if parent is None:
                continue
            idx = parent.index(light_wrap)
            if idx + 1 >= len(parent):
                continue
            dark_wrap = parent[idx + 1]
            if not isinstance(dark_wrap, nodes.Element) or "doxtr-img-dark" not in dark_wrap.get("classes", ()):
                continue
            if (
                len(light_wrap) == 1
                and len(dark_wrap) == 1
                and isinstance(light_wrap[0], nodes.figure)
                and isinstance(dark_wrap[0], nodes.figure)
            ):
                fig_l = light_wrap[0]
                fig_d = dark_wrap[0]
                captions = [c for c in fig_l.children if isinstance(c, nodes.caption)]
                l_body = [c for c in fig_l.children if not isinstance(c, nodes.caption)]
                d_body = [c for c in fig_d.children if not isinstance(c, nodes.caption)]
                if l_body and d_body:
                    new_light = nodes.container("", is_div=True, classes=["doxtr-img-light"])
                    new_dark = nodes.container("", is_div=True, classes=["doxtr-img-dark"])
                    new_fig = nodes.figure("", *[])
                    new_fig.attributes = copy.deepcopy(fig_l.attributes)
                    new_fig.append(new_light)
                    new_fig.append(new_dark)
                    for cap in captions:
                        cap.parent = None
                        new_fig.append(cap)
                    parent.replace(light_wrap, new_fig)
                    parent.remove(dark_wrap)
                    for item in l_body:
                        item.parent = None
                        new_light.append(item)
                    for item in d_body:
                        item.parent = None
                        new_dark.append(item)

    def _sync_single_figure_caption_uri(self, app: Any, pnode: nodes.Element) -> None:
        """Keep single-mode captioned PlantUML figure links synced after UML hashing."""
        fig = pnode.parent
        if not isinstance(fig, nodes.figure):
            return
        try:
            from sphinxcontrib.plantuml import generate_name
        except ImportError:
            return
        fmt_cfg = str(getattr(getattr(app, "config", None), "plantuml_output_format", "png") or "png").upper()
        ext = "svg" if "SVG" in fmt_cfg else "png"
        try:
            gen_rel, _ = generate_name(app, pnode, ext)
        except Exception:
            return
        if not gen_rel:
            return
        new_name = str(gen_rel).rsplit("/", 1)[-1]
        for cap in fig.findall(nodes.caption):
            for ref in cap.findall(nodes.reference):
                uri = str(ref.get("refuri") or "")
                if "plantuml-" in uri:
                    prefix = uri.rsplit("/", 1)[0] + "/" if "/" in uri else ""
                    ref["refuri"] = f"{prefix}{new_name}"
