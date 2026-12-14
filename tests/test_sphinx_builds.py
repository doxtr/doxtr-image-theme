"""End-to-end Sphinx build tests across HTML auto, EPUB auto, PDF dark, opt-outs, and _dark siblings."""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import BeautifulSoup
from PIL import Image
from sphinx.application import Sphinx

from doxtr_theme_core import resolve_image_theme_contexts


def _create_solid_png(path: Path, rgba=(240, 240, 240, 255)) -> None:
    im = Image.new("RGBA", (32, 32), rgba)
    for x in range(8, 24):
        for y in range(8, 24):
            im.putpixel((x, y), (30, 40, 50, 255))
    im.save(path)


def _create_transparent_svg_test_project(tmp_path: Path, *, extras_conf: str = "") -> tuple[Path, Path]:
    src = tmp_path / "src"
    out = tmp_path / "out"
    src.mkdir(parents=True, exist_ok=True)
    _create_solid_png(src / "static_diagram.png")

    (src / "external.puml").write_text("@startuml\nLightA -> LightB: Light\n@enduml\n", encoding="utf-8")
    (src / "external_dark.puml").write_text(
        "@startuml\nskinparam ArrowColor #00FF88\nDarkA -> DarkB: CustomDark\n@enduml\n",
        encoding="utf-8",
    )

    (src / "conf.py").write_text(
        f"""
extensions = [
    "doxtr_theme_core",
    "doxtr_html_layout_core",
    "sphinxcontrib.plantuml",
    "sphinx.ext.graphviz",
    "sphinx.ext.inheritance_diagram",
    "sphinx_diagrams",
    "sphinxcontrib.mermaid",
    "sphinxcontrib.tikz",
    "sphinx_needs",
]
project = "ImgThemeE2E"
html_theme = "doxtr_core"
doxtr_color_scheme = "auto"
doxtr_wcag_level = 4.5
doxtr_image_transparent = True
doxtr_image_reference_bg = "#FAF7F0"
doxtr_image_reference_bg_dark = "#101820"
plantuml_output_format = "svg"
plantuml_latex_output_format = "pdf"
graphviz_output_format = "svg"
mermaid_output_format = "raw"
tikz_latex_engine = "pdflatex"
tikz_transparent = True
needs_build_json = False
needs_extra_options = ["duration"]
needs_duration_option = "duration"
needs_types = [
    {{"directive": "req", "title": "Requirement", "prefix": "R_", "color": "#BFD8D2", "style": "node"}},
    {{"directive": "spec", "title": "Spec", "prefix": "S_", "color": "#FEDCD2", "style": "node"}},
]
{extras_conf}
""",
        encoding="utf-8",
    )

    (src / "index.rst").write_text(
        """
Image Theme E2E
===============

.. req:: Req One
   :id: REQ_1
   :duration: 3

   .. needarch::

      {{uml("REQ_1")}}

.. spec:: Spec One
   :id: SPEC_1
   :links: REQ_1

.. needpie:: Status Breakdown
   :labels: Req, Spec

   type == 'req'
   type == 'spec'

.. needbar:: Bar Breakdown
   :xlabels: Req, Spec
   :ylabels: Count

   type == 'req', type == 'spec'

.. needflow:: Graphviz Flow
   :engine: graphviz
   :show_legend:

.. needflow:: PlantUML Flow
   :engine: plantuml
   :show_legend:

.. needgantt:: Project Plan
   :start_date: 2026-01-01

   type == 'req'

.. needsequence:: Seq Flow
   :start: REQ_1

   REQ_1 -> SPEC_1

.. needuml:: My Captioned UML

   component CompA
   component CompB
   CompA --> CompB

.. uml::
   :caption: Captioned PlantUML

   Alice -> Bob: Hello

.. graphviz::
   :caption: Captioned Dot

   digraph G {
     A -> B;
   }

.. inheritance-diagram:: collections.OrderedDict
   :parts: 1

.. diagrams::
   :filename: cluster_arch

   from diagrams import Cluster
   from sphinx_diagrams import SphinxDiagram
   from diagrams.generic.compute import Rack
   with SphinxDiagram("TestArch", show=False):
       with Cluster("Tier"):
           Rack("node")

.. mermaid::

   flowchart LR
     M1[Alpha] --> M2[Beta]

.. tikz:: Captioned TikZ

   \\draw (0,0) rectangle (1,1);

.. image:: static_diagram.png
   :alt: Static Photo
""",
        encoding="utf-8",
    )
    return src, out


def _is_svg_transparent(svg_text: str) -> bool:
    """Return True if SVG root / background is transparent or lacks white canvas rect."""
    if "background:transparent" in svg_text.lower() or "background: transparent" in svg_text.lower():
        return True
    if 'fill="transparent"' in svg_text or "fill:transparent" in svg_text:
        return True
    soup = BeautifulSoup(svg_text, "xml")
    svg = soup.find("svg")
    if svg is None:
        return False
    style = (svg.get("style") or "").lower()
    if "background:#ffffff" in style or "background:white" in style:
        return False
    # Graphviz emits <polygon fill="#ffffff" or fill="white" only when non-transparent
    first_poly = svg.find("polygon")
    if first_poly and first_poly.get("fill") in {"#ffffff", "#FFFFFF", "white"}:
        return False
    return True


def test_e2e_html_auto_transparent_and_wcag_and_static_heuristic(tmp_path: Path):
    src, out = _create_transparent_svg_test_project(tmp_path)
    doctrees = tmp_path / "doctrees"

    app = Sphinx(str(src), str(src), str(out), str(doctrees), "html", warningiserror=False)
    # Verify autoloaded sidecar extension is registered
    assert "doxtr_image_theme" in app.extensions
    app.build(force_all=True)

    assert app.statuscode == 0
    html_text = (out / "index.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html_text, "html.parser")

    # 1. Dual containers present for generated external diagrams
    light_divs = soup.select(".doxtr-img-light")
    dark_divs = soup.select(".doxtr-img-dark")
    assert len(light_divs) >= 8
    assert len(dark_divs) == len(light_divs)

    # 2. Captioned figures retain exactly ONE figcaption inside a single <figure>,
    #    and TikZ caption/alt renders in dual light/dark images without duplicating wrappers
    figcaptions = [fc.get_text(strip=True) for fc in soup.find_all("figcaption")]
    for expected_cap in ("Captioned PlantUML", "Captioned Dot"):
        matches = [c for c in figcaptions if expected_cap in c]
        assert len(matches) == 1, f"Expected single caption for {expected_cap}, got {matches}"
    tikz_light_imgs = soup.select('.doxtr-img-light img[alt="Figure made with TikZ"]')
    tikz_dark_imgs = soup.select('.doxtr-img-dark img[alt="Figure made with TikZ"]')
    assert len(tikz_light_imgs) == 1
    assert len(tikz_dark_imgs) == 1

    # 3. Mermaid raw mode includes hidden raw template and bridge script
    assert soup.select_one("template.doxtr-mermaid-raw") is not None
    assert "doxtr:themechange" in html_text

    # 4. Static non-generated PNG still received heuristic _dark variant and pairing
    static_dark = list((out / "_images").glob("static_diagram*dark*.png"))
    assert len(static_dark) == 1

    # 5. Generated SVGs/PNGs are transparent and reflect derived light/dark text colors
    light_ctx, dark_ctx = resolve_image_theme_contexts(app.config)

    img_dir = out / "_images"
    svg_files = list(img_dir.glob("*.svg"))
    assert len(svg_files) >= 6
    svg_texts = [p.read_text(encoding="utf-8", errors="ignore") for p in svg_files]
    assert all(_is_svg_transparent(txt) for txt in svg_texts)
    assert any(light_ctx.text.lower() in txt.lower() for txt in svg_texts)
    assert any(dark_ctx.text.lower() in txt.lower() for txt in svg_texts)
    assert not any("&lt;back:" in txt or ";line:" in txt for txt in svg_texts)

    # Dark Graphviz needflow SVG includes adapted non-transparent legend cell fill
    gv_svgs = [p.read_text(encoding="utf-8", errors="ignore") for p in img_dir.glob("needflow-*.svg")]
    assert len(gv_svgs) == 2
    assert any(dark_ctx.text.lower() in txt.lower() for txt in gv_svgs)
    assert not any('bgcolor="transparent">Requirement' in txt for txt in gv_svgs)

    # Check PNGs generated inside _images (e.g. sphinx_diagrams cluster_arch & TikZ) have alpha transparency
    png_files = [p for p in img_dir.glob("*.png") if "static_diagram" not in p.name]
    assert len(png_files) >= 2
    for png in png_files:
        im = Image.open(png)
        assert im.mode in {"RGBA", "LA", "PA"}
        # Corner pixel transparent unless cropped tight onto drawing
        if "tikz" not in png.name:
            assert im.getpixel((0, 0))[-1] == 0


def test_e2e_epub_auto_and_latex_single(tmp_path: Path):
    # EPUB auto test (skipping tikz/diagrams heavy runs for speed)
    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    _create_solid_png(src / "static_pic.png")
    (src / "conf.py").write_text(
        """
extensions = [
    "doxtr_theme_core",
    "doxtr_epub_layout_core",
    "sphinxcontrib.plantuml",
    "sphinx.ext.graphviz",
    "sphinx_needs",
]
project = "ImgThemeEpubPdf"
epub_theme = "doxtr_epub_core"
doxtr_color_scheme = "auto"
plantuml_output_format = "svg"
plantuml_latex_output_format = "pdf"
graphviz_output_format = "svg"
""",
        encoding="utf-8",
    )
    (src / "index.rst").write_text(
        """
EPUB and PDF
============

.. req:: E_REQ_1
   :id: E_REQ_1

.. needpie:: Pie
   :labels: E

   type == 'req'

.. uml::

   Alpha -> Beta

.. image:: static_pic.png
   :alt: Static
""",
        encoding="utf-8",
    )

    epub_out = tmp_path / "epub_out"
    epub_app = Sphinx(str(src), str(src), str(epub_out), str(tmp_path / "dt_epub"), "epub")
    epub_app.build(force_all=True)
    assert epub_app.statuscode == 0
    xhtml = (epub_out / "index.xhtml").read_text(encoding="utf-8")
    assert "doxtr-img-light" in xhtml and "doxtr-img-dark" in xhtml
    # Static image also paired with -dark / _dark variant
    assert list((epub_out / "_images").glob("static_pic*dark*.png"))

    # PDF/LaTeX single dark build
    src_pdf = tmp_path / "src_pdf"
    src_pdf.mkdir()
    _create_solid_png(src_pdf / "static_pic.png")
    (src_pdf / "conf.py").write_text(
        """
extensions = [
    "doxtr_theme_core",
    "sphinxcontrib.plantuml",
    "sphinx.ext.graphviz",
    "sphinx_needs",
]
project = "ImgThemePdf"
doxtr_color_scheme = "dark"
doxtr_image_reference_bg_dark = "#181818"
plantuml_latex_output_format = "pdf"
""",
        encoding="utf-8",
    )
    (src_pdf / "index.rst").write_text((src / "index.rst").read_text(encoding="utf-8"), encoding="utf-8")
    latex_out = tmp_path / "latex_out"
    pdf_app = Sphinx(str(src_pdf), str(src_pdf), str(latex_out), str(tmp_path / "dt_pdf"), "latex")
    pdf_app.build(force_all=True)
    assert pdf_app.statuscode == 0
    tex = next((latex_out.glob("*.tex"))).read_text(encoding="utf-8")
    # Single mode emits only one uml / pie, never dual copies
    assert tex.count("\\sphinxincludegraphics") == 3
    # Native pie and PlantUML images tracked for PDF heuristic skip
    native_tracked = getattr(pdf_app.env, "_doxtr_native_image_files", set())
    assert any("need_pie" in f for f in native_tracked)
    assert any("plantuml-" in f for f in native_tracked)


def test_e2e_opt_out_and_exclude(tmp_path: Path):
    src = tmp_path / "src_optout"
    src.mkdir(parents=True, exist_ok=True)
    (src / "conf.py").write_text(
        """
extensions = [
    "doxtr_theme_core",
    "sphinxcontrib.plantuml",
    "sphinx.ext.graphviz",
]
html_theme = "doxtr_core"
doxtr_color_scheme = "auto"
doxtr_external_image_theming_exclude = ["plantuml"]
plantuml_output_format = "svg"
graphviz_output_format = "svg"
""",
        encoding="utf-8",
    )
    (src / "index.rst").write_text(
        """
OptOut
======

.. uml::

   A -> B

.. graphviz::

   digraph G { X -> Y; }
""",
        encoding="utf-8",
    )
    out = tmp_path / "out_optout"
    app = Sphinx(str(src), str(src), str(out), str(tmp_path / "dt_opt"), "html")
    app.build(force_all=True)
    html_text = (out / "index.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html_text, "html.parser")
    # Graphviz gets dual wrappers (1 pair = 1 light + 1 dark), PlantUML excluded!
    assert len(soup.select(".doxtr-img-light")) == 1
    assert len(soup.select(".doxtr-img-dark")) == 1


def test_e2e_global_disable_and_dark_sibling_precedence(tmp_path: Path):
    # 1. Global opt-out: doxtr_external_image_theming = False leaves external diagrams untouched
    src_off = tmp_path / "src_off"
    src_off.mkdir(parents=True, exist_ok=True)
    (src_off / "conf.py").write_text(
        """
extensions = [
    "doxtr_theme_core",
    "sphinxcontrib.plantuml",
    "sphinx.ext.graphviz",
]
html_theme = "doxtr_core"
doxtr_color_scheme = "auto"
doxtr_external_image_theming = False
plantuml_output_format = "svg"
graphviz_output_format = "svg"
""",
        encoding="utf-8",
    )
    (src_off / "index.rst").write_text(
        "Off\n===\n\n.. uml::\n\n   A -> B\n\n.. graphviz::\n\n   digraph G { X -> Y; }\n",
        encoding="utf-8",
    )
    out_off = tmp_path / "out_off"
    app_off = Sphinx(str(src_off), str(src_off), str(out_off), str(tmp_path / "dt_off"), "html")
    assert "doxtr_image_theme" not in app_off.extensions
    app_off.build(force_all=True)
    soup_off = BeautifulSoup((out_off / "index.html").read_text(encoding="utf-8"), "html.parser")
    assert len(soup_off.select(".doxtr-img-light")) == 0
    assert len(soup_off.select(".doxtr-img-dark")) == 0

    # 2. _dark sibling precedence for external PlantUML file
    src_sib = tmp_path / "src_sib"
    src_sib.mkdir(parents=True, exist_ok=True)
    (src_sib / "arch.puml").write_text("@startuml\nLightNode -> Target: Light\n@enduml\n", encoding="utf-8")
    (src_sib / "arch_dark.puml").write_text(
        "@startuml\nskinparam ArrowColor #00FF88\nCustomDarkSrc -> CustomDarkDst: Sibling\n@enduml\n",
        encoding="utf-8",
    )
    (src_sib / "conf.py").write_text(
        """
extensions = [
    "doxtr_theme_core",
    "sphinxcontrib.plantuml",
]
html_theme = "doxtr_core"
doxtr_color_scheme = "auto"
plantuml_output_format = "svg"
""",
        encoding="utf-8",
    )
    (src_sib / "index.rst").write_text("Sib\n===\n\n.. uml:: arch.puml\n", encoding="utf-8")
    out_sib = tmp_path / "out_sib"
    app_sib = Sphinx(str(src_sib), str(src_sib), str(out_sib), str(tmp_path / "dt_sib"), "html")
    app_sib.build(force_all=True)
    assert app_sib.statuscode == 0
    svg_contents = [p.read_text(encoding="utf-8") for p in (out_sib / "_images").glob("*.svg")]
    assert any("LightNode" in s for s in svg_contents)
    assert any("CustomDarkSrc" in s for s in svg_contents)
