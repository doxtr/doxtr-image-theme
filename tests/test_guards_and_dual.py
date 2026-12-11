"""Unit tests for safety guards, opt-outs, and dual/single docutils helpers."""

from __future__ import annotations

import logging
from types import SimpleNamespace

from docutils import nodes
from docutils.utils import new_document

from doxtr_image_theme.dual import (
    clone_node_for_dark,
    is_already_themed,
    mark_node_themed,
    replace_with_dual,
    wrap_single_no_dark,
)
from doxtr_image_theme.guards import (
    BaseAdapter,
    probe_attrs,
    probe_callable_signature,
    safe_adapter_call,
    warn_once,
)


class _DummyAdapter(BaseAdapter):
    name = "dummy_ext"
    extension_names = ("sphinxcontrib.dummy",)

    def _attach(self, app):
        return True


def test_warn_once_deduplicates_per_app(caplog):
    app = SimpleNamespace()
    with caplog.at_level(logging.WARNING):
        warn_once(app, "k1", "plantuml", "First warning")
        warn_once(app, "k1", "plantuml", "Duplicate warning")
        warn_once(app, "k2", "plantuml", "Second warning")

    msgs = [r.message for r in caplog.records if "doxtr-image-theme:plantuml" in r.message]
    assert len(msgs) == 2
    assert "First warning" in msgs[0]
    assert "Second warning" in msgs[1]


def test_safe_adapter_call_catches_errors_and_warns_once(caplog):
    app = SimpleNamespace()

    def _boom():
        raise AttributeError("upstream API removed attr")

    with caplog.at_level(logging.WARNING):
        res1 = safe_adapter_call("mermaid", app, _boom, fallback="safe")
        res2 = safe_adapter_call("mermaid", app, _boom, fallback="safe")

    assert res1 == "safe"
    assert res2 == "safe"
    warnings = [r for r in caplog.records if "AttributeError" in r.message]
    assert len(warnings) == 1


def test_probe_attrs_and_callable_signature(caplog):
    app = SimpleNamespace()
    obj = SimpleNamespace(uml="@startuml")
    assert probe_attrs(obj, ("uml",), adapter_name="plantuml", app=app) is True

    with caplog.at_level(logging.WARNING):
        assert probe_attrs(obj, ("missing_attr",), adapter_name="plantuml", app=app) is False
        assert probe_attrs(None, ("uml",), adapter_name="plantuml", app=app) is False

    def _good(app, doctree, docname):
        return None

    def _changed(app):
        return None

    assert probe_callable_signature(_good, ("app", "doctree", "docname"), adapter_name="t", app=app) is True
    assert probe_callable_signature(_changed, ("app", "doctree"), adapter_name="t", app=app) is False


def test_base_adapter_exclusion_and_attach_idempotent():
    app = SimpleNamespace(
        extensions={"sphinxcontrib.dummy": object()},
        config=SimpleNamespace(
            doxtr_external_image_theming=True,
            doxtr_image_transparent=True,
            doxtr_image_theme_mode="respect",
            doxtr_external_image_theming_exclude=[],
        ),
    )
    adapter = _DummyAdapter()
    assert adapter.is_active(app) is True
    assert adapter.attach(app) is True
    # Attaching a second time is idempotent
    assert adapter.attach(app) is False

    app.config.doxtr_external_image_theming = False
    assert adapter.is_active(app) is False

    app.config.doxtr_external_image_theming = True
    app.config.doxtr_external_image_theming_exclude = ["dummy_ext"]
    assert adapter.is_active(app) is False


def test_replace_with_dual_preserves_figure_caption_and_inline_wrapping():
    doc = new_document("")
    fig = nodes.figure()
    diag = nodes.container(ids=["fig-1"], names=["fig-1"])
    cap = nodes.caption("", "My Architecture")
    fig += [diag, cap]
    doc += fig

    dark_diag = clone_node_for_dark(diag, id_suffix="-doxtr-dark")
    assert dark_diag["ids"] == ["fig-1-doxtr-dark"]
    assert dark_diag["names"] == []

    light_w, dark_w = replace_with_dual(diag, diag, dark_diag)
    assert len(fig.children) == 3
    assert fig[0] is light_w and "doxtr-img-light" in light_w["classes"]
    assert fig[1] is dark_w and "doxtr-img-dark" in dark_w["classes"]
    assert fig[2] is cap
    assert light_w[0] is diag and diag.parent is light_w
    assert dark_w[0] is dark_diag and dark_diag.parent is dark_w
    assert is_already_themed(diag) is True

    # Inline node uses nodes.inline instead of div container
    para = nodes.paragraph()
    inl = nodes.inline()
    para += inl
    dark_inl = clone_node_for_dark(inl)
    li, di = replace_with_dual(inl, inl, dark_inl)
    assert isinstance(li, nodes.inline)
    assert isinstance(di, nodes.inline)


def test_wrap_single_no_dark():
    doc = new_document("")
    node = nodes.container()
    doc += node
    assert wrap_single_no_dark(node) is True
    assert "doxtr-no-dark" in doc[0]["classes"]
    assert doc[0][0] is node and node.parent is doc[0]
    mark_node_themed(node)
    assert wrap_single_no_dark(node) is False
