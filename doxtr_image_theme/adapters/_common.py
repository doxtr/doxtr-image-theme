"""Shared context, sibling resolution, and dual-or-single application helpers."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

from docutils import nodes
from doxtr_theme_core import (
    ImageThemeContext,
    find_dark_source_sibling,
    is_dark_mode_active,
    mark_image_native_handled,
    resolve_active_image_theme_context,
    resolve_image_theme_contexts,
    should_emit_dual_theme_images,
)

from ..dual import (
    clone_node_for_dark,
    compute_node_classes,
    is_already_themed,
    replace_with_dual,
    wrap_single_no_dark,
)


def get_theme_mode(app: Any) -> str:
    """Return normalized `doxtr_image_theme_mode` ('respect', 'force', or 'off')."""
    raw = str(getattr(getattr(app, "config", None), "doxtr_image_theme_mode", "respect"))
    val = raw.strip().lower()
    if val in {"respect", "force", "off"}:
        return val
    return "respect"


def is_transparent_enabled(app: Any) -> bool:
    """Return whether generated images should default to transparent backgrounds."""
    return bool(getattr(getattr(app, "config", None), "doxtr_image_transparent", True))


def get_contexts(app: Any) -> tuple[ImageThemeContext, ImageThemeContext]:
    """Return ``(light_ctx, dark_ctx)`` for the current Sphinx config."""
    return resolve_image_theme_contexts(getattr(app, "config", None))


def get_active_context(
    app: Any,
    *,
    force_mode: Optional[str] = None,
) -> ImageThemeContext:
    """Return single active ImageThemeContext based on config or ``force_mode``."""
    return resolve_active_image_theme_context(
        getattr(app, "config", None),
        force_mode=force_mode,
    )


def builder_wants_dual(app: Any, node: Optional[nodes.Node] = None) -> bool:
    """Return True when HTML/EPUB auto theme mode requires dual light+dark emission."""
    builder = getattr(app, "builder", None)
    config = getattr(app, "config", None)
    classes = compute_node_classes(node) if node is not None else ()
    return should_emit_dual_theme_images(builder, config, classes=classes)


def builder_prefers_dark_single(app: Any) -> bool:
    """Return True when single-output mode should render the dark variant."""
    config = getattr(app, "config", None)
    if config is None:
        return False
    return bool(is_dark_mode_active(config))


def resolve_doc_source_path(
    app: Any,
    docname: str,
    rel_path: Optional[str],
) -> Optional[Path]:
    """Resolve a directive's source file path relative to doc or srcdir."""
    if not rel_path:
        return None
    env = getattr(app, "env", None)
    srcdir = Path(getattr(app, "srcdir", "."))
    cand = Path(rel_path)
    if cand.is_absolute():
        return cand if cand.exists() else None
    # Try Sphinx srcdir-relative or docname-relative
    if env is not None and hasattr(env, "relfn2path"):
        try:
            rel_fn, abs_fn = env.relfn2path(rel_path, docname)
            p = Path(abs_fn)
            if p.exists():
                return p
        except Exception:
            pass
    for base in (srcdir / Path(docname).parent / cand, srcdir / cand):
        if base.exists():
            return base
    return None


def load_dark_sibling_text(
    app: Any,
    docname: str,
    rel_path: Optional[str],
) -> Optional[str]:
    """Return text content of a `_dark` sibling asset if present."""
    src_path = resolve_doc_source_path(app, docname, rel_path)
    if src_path is None:
        return None
    dark_path = find_dark_source_sibling(src_path)
    if dark_path is None or not dark_path.exists():
        return None
    return dark_path.read_text(encoding="utf-8")


def apply_dual_or_single(
    app: Any,
    node: nodes.Element,
    apply_fn: Callable[[nodes.Element, ImageThemeContext, bool], bool],
    *,
    clone_id_suffix: Optional[str] = None,
) -> bool:
    """Apply `apply_fn(target_node, ctx, is_dark)` for dual or single-mode builds.

    In HTML/EPUB `auto` mode, clones `node` into light + dark variants wrapped in
    `.doxtr-img-light` / `.doxtr-img-dark`. In single-mode builds, applies in-place
    and wraps HTML/EPUB in `.doxtr-no-dark` so heuristic inversion is skipped.
    """
    if get_theme_mode(app) == "off" or is_already_themed(node):
        return False

    light_ctx, dark_ctx = get_contexts(app)
    if builder_wants_dual(app, node):
        dark_node = clone_node_for_dark(node, id_suffix=clone_id_suffix)
        light_ok = bool(apply_fn(node, light_ctx, False))
        dark_ok = bool(apply_fn(dark_node, dark_ctx, True))
        if light_ok or dark_ok:
            replace_with_dual(node, node, dark_node)
            return True
        return False

    use_dark = builder_prefers_dark_single(app)
    active_ctx = dark_ctx if use_dark else light_ctx
    changed = bool(apply_fn(node, active_ctx, use_dark))
    if changed:
        fmt = str(getattr(getattr(app, "builder", None), "format", "")).lower()
        if fmt in {"html", "epub"}:
            wrap_single_no_dark(node)
    return changed


def mark_generated_image_uris(app: Any, subtree: nodes.Node) -> None:
    """Register generated `nodes.image` URIs as natively themed for PDF/HTML."""
    if not isinstance(subtree, nodes.Node):
        return
    uris: list[str] = []
    for img in subtree.findall(nodes.image):
        uri = img.get("uri")
        if uri:
            uris.append(str(uri))
    if uris:
        mark_image_native_handled(app, *uris)


def strip_hash_prefix(hex_color: str) -> str:
    """Return uppercase 6-char hex without leading '#'."""
    return str(hex_color).strip().lstrip("#").upper()
