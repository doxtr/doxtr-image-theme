# doxtr-image-theme

Sidecar Sphinx extension providing transparent background defaults and
WCAG-compliant light/dark adaptive image theming for external Sphinx diagram
extensions (such as `sphinx-needs`, `sphinxcontrib-plantuml`,
`sphinx.ext.graphviz`, `sphinx-diagrams`, `sphinxcontrib-mermaid`, and
`sphinxcontrib-tikz`).

When installed alongside `doxtr-theme-core`, it is auto-loaded automatically.
It can be disabled globally (`doxtr_external_image_theming = False`) or per
extension (`doxtr_external_image_theming_exclude = ["plantuml"]`).
