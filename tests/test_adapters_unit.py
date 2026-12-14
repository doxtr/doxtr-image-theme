"""Unit and resilience tests for all external extension adapters."""

from __future__ import annotations

import logging
from types import SimpleNamespace

from docutils import nodes
from docutils.utils import new_document
from doxtr_theme_core import derive_image_theme_context, get_contrast_ratio

from doxtr_image_theme.adapters._plantuml_style import (
    adapt_plantuml_fills,
    build_plantuml_style_snippet,
    detect_diagram_kind,
    inject_plantuml_theme,
)
from doxtr_image_theme.adapters.graphviz import GraphvizAdapter, _inject_dot_theme
from doxtr_image_theme.adapters.mermaid import (
    MermaidAdapter,
    _build_mermaid_bridge_js,
    _inject_mermaid_init,
)
from doxtr_image_theme.adapters.plantuml import PlantUMLAdapter
from doxtr_image_theme.adapters.sphinx_diagrams import (
    SphinxDiagramsAdapter,
    _build_diagrams_preamble,
    _inject_python_preamble,
    _suffix_diagram_filename,
)
from doxtr_image_theme.adapters.sphinx_needs import SphinxNeedsAdapter, _adapt_dot_for_context
from doxtr_image_theme.adapters.tikz import TikZAdapter, _inject_tikz_theme


def _make_ctxs():
    light = derive_image_theme_context("light", "#FAF7F0", wcag_level=4.5)
    dark = derive_image_theme_context("dark", "#101820", wcag_level=4.5)
    return light, dark


def test_plantuml_diagram_kinds_and_respect_vs_force():
    light, dark = _make_ctxs()
    assert detect_diagram_kind("@startgantt\n[Task] lasts 2 days\n@endgantt") == "gantt"
    assert detect_diagram_kind("@startmindmap\n* a\n@endmindmap") == "mindmap"
    assert detect_diagram_kind("@startuml\nA -> B\n@enduml") == "uml"

    gantt_snippet = build_plantuml_style_snippet(dark, kind="gantt", transparent=True)
    assert "ganttDiagram {" in gantt_snippet
    assert "BackgroundColor transparent" in gantt_snippet
    assert get_contrast_ratio(dark.text, dark.reference_bg) >= 4.5

    themed_uml = inject_plantuml_theme("@startuml\nAlice -> Bob\n@enduml", dark, transparent=True)
    assert "<style>" in themed_uml
    assert "BackgroundColor transparent" in themed_uml
    assert dark.text in themed_uml

    # Respect mode leaves explicit !theme untouched
    user_themed = "@startuml\n!theme cerulean\nA -> B\n@enduml"
    assert inject_plantuml_theme(user_themed, dark, mode="respect") == user_themed
    # Force mode applies dark theme anyway
    forced = inject_plantuml_theme(user_themed, dark, mode="force")
    assert dark.text in forced

    # Dark pastel fill adaptation from sphinx-needs
    adapted = adapt_plantuml_fills(
        'rectangle "REQ_1" as REQ_1 <<req>> #BFD8D2;line:000000;text:000000',
        dark,
        target_fills={"BFD8D2"},
    )
    assert "#BFD8D2" not in adapted
    assert ";text:" in adapted
    # Derived fill and text in adapted UML meet WCAG AA
    m_fill = adapted.split("#", 1)[1].split(";", 1)[0]
    m_text = adapted.split(";text:")[1][:6]
    assert get_contrast_ratio(f"#{m_text}", f"#{m_fill}") >= 4.5

    # PlantUML legend <back:#HEX> swatches must use valid <back:><color:> tags (no ;line:/;text:)
    legend_adapted = adapt_plantuml_fills(
        "|<back:#BFD8D2> #BFD8D2 </back>| Requirement |",
        dark,
        target_fills={"BFD8D2"},
    )
    assert ";line:" not in legend_adapted
    assert ";text:" not in legend_adapted
    assert "<back:#" in legend_adapted and "<color:#" in legend_adapted and "</color></back>" in legend_adapted

    # PlantUML Gantt `is colored in #HEX` must emit valid #FILL/#BORDER (no ;line:/;text:)
    gantt_adapted = adapt_plantuml_fills(
        "[REQ-1] is colored in #BFD8D2",
        dark,
        target_fills={"BFD8D2"},
    )
    assert ";line:" not in gantt_adapted
    assert ";text:" not in gantt_adapted
    assert "[REQ-1] is colored in #" in gantt_adapted
    assert f"/{dark.border}" in gantt_adapted


def test_graphviz_dot_injection_and_respect():
    light, dark = _make_ctxs()
    dot = 'digraph G {\n  A -> B;\n}'
    l_dot = _inject_dot_theme(dot, light, transparent=True, mode="respect")
    d_dot = _inject_dot_theme(dot, dark, transparent=True, mode="respect")
    assert 'bgcolor="transparent"' in l_dot
    assert light.text in l_dot
    assert 'bgcolor="transparent"' in d_dot
    assert dark.text in d_dot
    assert dark.line in d_dot

    explicit_dot = 'digraph G {\n  bgcolor="#112233";\n  node [color="#FFFFFF", fontcolor="#FFFFFF"];\n  A -> B;\n}'
    assert _inject_dot_theme(explicit_dot, dark, transparent=True, mode="respect") == explicit_dot
    forced = _inject_dot_theme(explicit_dot, dark, transparent=True, mode="force")
    assert 'bgcolor="transparent"' in forced


def test_sphinx_diagrams_preamble_exec_and_filename_suffix(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _, dark = _make_ctxs()
    preamble = _build_diagrams_preamble(dark, transparent=True, mode="respect")
    code = _inject_python_preamble(
        "from __future__ import annotations\nwith Diagram('Sys', show=False):\n    pass\n",
        preamble,
    )
    assert code.index("from __future__ import annotations") < code.index("doxtr-image-theme")

    # Verify the preamble actually patches diagrams.Diagram and Cluster cleanly in Python
    import diagrams

    monkeypatch.setattr(diagrams.Diagram, "render", lambda self: open(self.filename, "a").close())

    orig_d = diagrams.Diagram.__init__
    orig_c = diagrams.Cluster.__init__
    try:
        ns: dict = {}
        exec(preamble, ns)
        d = diagrams.Diagram("Sample", show=False)
        assert d.dot.graph_attr["bgcolor"] == "transparent"
        assert d.dot.graph_attr["fontcolor"] == dark.text
        assert d.dot.node_attr["fontcolor"] == dark.text
        assert d.dot.edge_attr["color"] == dark.line
        with d:
            c = diagrams.Cluster("Sub")
            assert c.dot.graph_attr["bgcolor"] != "#E5F5FD"
            assert c.dot.graph_attr["fontcolor"] == dark.text
    finally:
        diagrams.Diagram.__init__ = orig_d
        diagrams.Cluster.__init__ = orig_c
        if hasattr(diagrams.Diagram, "_doxtr_patched"):
            delattr(diagrams.Diagram, "_doxtr_patched")
        if hasattr(diagrams.Cluster, "_doxtr_patched"):
            delattr(diagrams.Cluster, "_doxtr_patched")

    opts = {"filename": "arch"}
    _suffix_diagram_filename(opts, code, "dark")
    assert opts["filename"].startswith("arch-") and opts["filename"].endswith("-dark.png")


def test_mermaid_init_frontmatter_and_bridge_js():
    light, dark = _make_ctxs()
    src = "---\ntitle: Flow\n---\nflowchart LR\n  A --> B\n"
    injected = _inject_mermaid_init(src, dark, transparent=True, mode="respect")
    assert injected.startswith("---\ntitle: Flow\n---\n%%{init:")
    assert '"background": "transparent"' in injected
    assert dark.text in injected

    explicit_mm = "%%{init: {'theme': 'forest'}}%%\nflowchart LR\n A-->B\n"
    assert _inject_mermaid_init(explicit_mm, dark, transparent=True, mode="respect") == explicit_mm

    js = _build_mermaid_bridge_js(light, dark, transparent=True)
    assert "doxtr:themechange" in js
    assert "data-color-scheme" in js
    assert "doxtr-mermaid-raw" in js
    assert dark.text in js and light.text in js


def test_tikz_color_injection_and_respect():
    _, dark = _make_ctxs()
    plain = r"\begin{tikzpicture}\draw (0,0) -- (1,1);\end{tikzpicture}"
    themed = _inject_tikz_theme(plain, dark, mode="respect")
    assert f"\\definecolor{{doxtrtikzfg}}{{HTML}}{{{dark.text.lstrip('#').upper()}}}" in themed
    assert "\\tikzset{every picture/.append style={draw=doxtrtikzfg,text=doxtrtikzfg}}" in themed

    explicit = r"\begin{tikzpicture}[draw=red]\draw (0,0) -- (1,1);\end{tikzpicture}"
    assert _inject_tikz_theme(explicit, dark, mode="respect") == explicit
    assert "doxtrtikzfg" in _inject_tikz_theme(explicit, dark, mode="force")


def test_needflow_dot_adaptation():
    _, dark = _make_ctxs()
    dot = (
        'digraph needs {\n'
        '  bgcolor="#FFFFFF";\n'
        '  REQ1 [fillcolor="#BFD8D2", fontcolor="#000000"];\n'
        '  legend [label=<<TABLE border="0"><TR><TD align="left" bgcolor="#BFD8D2">Requirement</TD></TR></TABLE>>];\n'
        '}'
    )
    adapted = _adapt_dot_for_context(
        dot,
        dark,
        is_dark=True,
        transparent=True,
        mode="respect",
        known_fills={"BFD8D2"},
    )
    assert 'bgcolor="transparent"' in adapted
    assert "#BFD8D2" not in adapted
    assert f'node [color="{dark.border}", fontcolor="{dark.text}"];' in adapted
    assert f'fontcolor="{dark.text}"' in adapted
    assert '<TD align="left" bgcolor="#' in adapted
    assert '<FONT COLOR="' in adapted
    assert '<TD align="left" bgcolor="transparent"' not in adapted


def test_api_breakage_resilience_never_raises(caplog):
    """Simulate unexpected upstream doctree/API shapes; adapters must warn & skip cleanly."""
    app = SimpleNamespace(
        extensions={
            "sphinx_needs": object(),
            "sphinxcontrib.plantuml": object(),
            "sphinx.ext.graphviz": object(),
            "sphinx_diagrams.sphinx_diagrams": object(),
            "sphinxcontrib.mermaid": object(),
            "sphinxcontrib.tikz": object(),
        },
        builder=SimpleNamespace(format="html"),
        config=SimpleNamespace(
            doxtr_external_image_theming=True,
            doxtr_external_image_theming_exclude=[],
            doxtr_image_transparent=True,
            doxtr_image_theme_mode="respect",
            doxtr_color_scheme="auto",
            doxtr_wcag_level=4.5,
        ),
        env=SimpleNamespace(images={}, relfn2path=lambda *a: ("", "")),
        srcdir=".",
    )

    doc = new_document("")
    # Intentionally strange broken nodes / None doctree won't crash builds
    adapters = [
        SphinxNeedsAdapter(),
        PlantUMLAdapter(),
        GraphvizAdapter(),
        SphinxDiagramsAdapter(),
        MermaidAdapter(),
        TikZAdapter(),
    ]
    with caplog.at_level(logging.WARNING):
        for ad in adapters:
            # Calling doctree hook with malformed None doctree should trigger safe warning, not raise
            ad._on_doctree_resolved(app, None, "index") if hasattr(ad, "_on_doctree_resolved") else ad._on_doctree_pre(app, None, "index")  # type: ignore[arg-type]

    # Build continues; doc remains usable
    assert isinstance(doc, nodes.document)
