"""Shared PlantUML theme snippet generation, override detection, and color adaptation."""

from __future__ import annotations

import re
from typing import Optional

from doxtr_theme_core import ImageThemeContext, adapt_fill_and_text_for_mode, blend_hex

_START_TAG_RE = re.compile(r"(?im)^([ \t]*@start([a-z0-9_]+)[^\r\n]*)$")
_EXPLICIT_THEME_RE = re.compile(r"(?im)^\s*!theme\b")
_EXPLICIT_BG_RE = re.compile(
    r"(?im)(?:^\s*skinparam\s+backgroundcolor\b|\bBackgroundColor\s*:?\s*(?!transparent\b)\S+)"
)
_PLANTUML_FILL_RE = re.compile(
    r"(?i)#([0-9a-f]{6})(;line:([0-9a-f]{6}))?(;text:([0-9a-f]{6}))?"
)

_DIAGRAM_ROOT_SELECTOR: dict[str, str] = {
    "gantt": "ganttDiagram",
    "mindmap": "mindmapDiagram",
    "wbs": "wbsDiagram",
    "json": "jsonDiagram",
    "yaml": "yamlDiagram",
}


def detect_diagram_kind(uml_source: str) -> str:
    """Detect PlantUML `@start<kind>` tag (e.g. 'uml', 'gantt', 'mindmap')."""
    match = _START_TAG_RE.search(uml_source or "")
    if not match:
        return "uml"
    return match.group(2).lower()


def has_explicit_plantuml_theme(uml_source: str) -> bool:
    """Return True if UML source already sets `!theme` or a non-transparent background."""
    if not uml_source:
        return False
    return bool(_EXPLICIT_THEME_RE.search(uml_source) or _EXPLICIT_BG_RE.search(uml_source))


def build_plantuml_style_snippet(
    ctx: ImageThemeContext,
    *,
    kind: str = "uml",
    transparent: bool = True,
    transparent_only: bool = False,
) -> str:
    """Build a PlantUML `<style>` configuration snippet for `ctx`."""
    selector = _DIAGRAM_ROOT_SELECTOR.get(kind.lower(), "root")
    bg_value = "transparent" if transparent else ctx.reference_bg

    if transparent_only:
        return f"<style>\n{selector} {{\n  BackgroundColor {bg_value}\n}}\n</style>"

    # Derive cohesive soft accent fills for dark/light diagrams from ctx palette.
    node_bg = ctx.surface
    alt_bg = ctx.surface_alt
    note_bg = blend_hex(ctx.info, ctx.reference_bg, 0.22 if ctx.is_dark else 0.14)
    if kind.lower() == "gantt":
        lines = [
            "<style>",
            f"{selector} {{",
            f"  BackgroundColor {bg_value}",
            f"  FontColor {ctx.text}",
            f"  LineColor {ctx.line}",
            "  task {",
            f"    BackgroundColor {node_bg}",
            f"    BorderColor {ctx.border}",
            f"    FontColor {ctx.text}",
            "  }",
            "  milestone {",
            f"    BackgroundColor {ctx.accent}",
            f"    BorderColor {ctx.border}",
            f"    FontColor {ctx.text}",
            "  }",
            "  arrow {",
            f"    LineColor {ctx.line}",
            "  }",
            "  timeline {",
            f"    BackgroundColor {alt_bg}",
            f"    FontColor {ctx.text}",
            f"    LineColor {ctx.grid}",
            "  }",
            "  separator {",
            f"    BackgroundColor {alt_bg}",
            f"    FontColor {ctx.text}",
            f"    LineColor {ctx.border}",
            "  }",
            "}",
            "</style>",
        ]
        return "\n".join(lines)

    if kind.lower() in {"mindmap", "wbs", "json", "yaml"}:
        lines = [
            "<style>",
            f"{selector} {{",
            f"  BackgroundColor {bg_value}",
            f"  BackgroundColor {bg_value}",
            f"  FontColor {ctx.text}",
            f"  LineColor {ctx.line}",
            "  node {",
            f"    BackgroundColor {node_bg}",
            f"    BorderColor {ctx.border}",
            f"    FontColor {ctx.text}",
            "  }",
            "  arrow {",
            f"    LineColor {ctx.line}",
            "  }",
            "}",
            "</style>",
        ]
        # Avoid duplicate BackgroundColor line cleanly
        del lines[3]
        return "\n".join(lines)

    lines = [
        "<style>",
        f"{selector} {{",
        f"  BackgroundColor {bg_value}",
        f"  FontColor {ctx.text}",
        f"  LineColor {ctx.line}",
        "}",
        "element {",
        f"  BackgroundColor {node_bg}",
        f"  BorderColor {ctx.border}",
        f"  FontColor {ctx.text}",
        "}",
        "arrow {",
        f"  LineColor {ctx.line}",
        f"  FontColor {ctx.text}",
        "}",
        "note {",
        f"  BackgroundColor {note_bg}",
        f"  BorderColor {ctx.info}",
        f"  FontColor {ctx.text}",
        "}",
        "legend {",
        f"  BackgroundColor {alt_bg}",
        f"  BorderColor {ctx.border}",
        f"  FontColor {ctx.text}",
        "}",
        "</style>",
    ]
    return "\n".join(lines)


def inject_plantuml_theme(
    uml_source: str,
    ctx: ImageThemeContext,
    *,
    transparent: bool = True,
    mode: str = "respect",
    override_source: Optional[str] = None,
) -> str:
    """Inject `<style>` into a full PlantUML diagram (with `@start...` tags)."""
    source = override_source if override_source is not None else uml_source
    kind = detect_diagram_kind(source)
    explicit = has_explicit_plantuml_theme(source)

    if mode == "respect" and explicit:
        # User supplied an explicit !theme or background; only apply transparent
        # override if background wasn't explicitly set to a solid color or if
        # there is no explicit !theme conflict.
        if _EXPLICIT_THEME_RE.search(source) or _EXPLICIT_BG_RE.search(source):
            return source
        snippet = build_plantuml_style_snippet(
            ctx,
            kind=kind,
            transparent=transparent,
            transparent_only=True,
        )
    else:
        snippet = build_plantuml_style_snippet(
            ctx,
            kind=kind,
            transparent=transparent,
            transparent_only=False,
        )

    match = _START_TAG_RE.search(source)
    if not match:
        return f"{snippet}\n{source}"
    insert_at = match.end()
    return f"{source[:insert_at]}\n{snippet}{source[insert_at:]}"


def adapt_plantuml_fills(
    uml_source: str,
    ctx: ImageThemeContext,
    *,
    target_fills: Optional[set[str]] = None,
) -> str:
    """Adapt hex element colors in generated PlantUML source for dark/light contrast."""
    if not uml_source:
        return uml_source

    normalized_targets = (
        {f.strip().lstrip("#").upper() for f in target_fills if f}
        if target_fills is not None
        else None
    )

    def _replace(match: re.Match[str]) -> str:
        raw_fill = match.group(1).upper()
        if normalized_targets is not None and raw_fill not in normalized_targets:
            return match.group(0)
        new_fill, new_text = adapt_fill_and_text_for_mode(f"#{raw_fill}", ctx)
        line_hex = match.group(3)
        fill_code = new_fill.lstrip("#").upper()
        text_code = new_text.lstrip("#").upper()
        line_part = f";line:{line_hex.upper()}" if line_hex else f";line:{ctx.border.lstrip('#').upper()}"
        return f"#{fill_code}{line_part};text:{text_code}"

    # Skip inside <style>...</style> blocks so our own injected tokens aren't rewritten.
    style_blocks: list[str] = []

    def _stash_style(m: re.Match[str]) -> str:
        style_blocks.append(m.group(0))
        return f"__DOXTR_STYLE_BLOCK_{len(style_blocks) - 1}__"

    stashed = re.sub(r"(?is)<style\b.*?</style>", _stash_style, uml_source)
    adapted = _PLANTUML_FILL_RE.sub(_replace, stashed)
    for idx, block in enumerate(style_blocks):
        adapted = adapted.replace(f"__DOXTR_STYLE_BLOCK_{idx}__", block)
    return adapted
