"""Docutils helpers for dual light/dark emission and single-mode protection."""

from __future__ import annotations

import copy
from collections.abc import Sequence
from typing import Any, Optional, TypeVar

from docutils import nodes

_NodeT = TypeVar("_NodeT", bound=nodes.Node)


def strip_duplicate_ids(node: nodes.Node) -> None:
    """Remove docutils ids/names/dupnames recursively from a cloned subtree."""
    if isinstance(node, nodes.Element):
        node["ids"] = []
        node["names"] = []
        node["dupnames"] = []
    for child in getattr(node, "children", ()):
        strip_duplicate_ids(child)


def clone_node_for_dark(
    node: _NodeT,
    *,
    id_suffix: Optional[str] = None,
) -> _NodeT:
    """Return an isolated deep copy of a docutils diagram node for dark mode."""
    cloned = node.deepcopy() if hasattr(node, "deepcopy") else copy.deepcopy(node)
    if isinstance(cloned, nodes.Node):
        cloned.parent = None
        cloned.document = getattr(node, "document", None)
    orig_ids = list(node.get("ids", ())) if isinstance(node, nodes.Element) else []
    strip_duplicate_ids(cloned)
    if id_suffix and isinstance(cloned, nodes.Element) and orig_ids:
        cloned["ids"] = [f"{orig_ids[0]}{id_suffix}"]
    return cloned


def is_already_themed(node: nodes.Node) -> bool:
    """Return True if a node or its immediate wrapper already carries theme markers."""
    if isinstance(node, nodes.Element):
        if node.get("_doxtr_image_themed"):
            return True
        classes = set(node.get("classes", ()))
        if classes & {"doxtr-img-light", "doxtr-img-dark", "doxtr-no-dark"}:
            return True
    parent = getattr(node, "parent", None)
    if isinstance(parent, nodes.Element):
        p_classes = set(parent.get("classes", ()))
        if p_classes & {"doxtr-img-light", "doxtr-img-dark", "doxtr-no-dark"}:
            return True
    return False


def mark_node_themed(node: nodes.Node) -> None:
    """Mark a docutils node as already processed by doxtr-image-theme."""
    if isinstance(node, nodes.Element):
        node["_doxtr_image_themed"] = True


def _make_empty_wrapper(node: nodes.Node, mode_class: str) -> nodes.Element:
    """Create an empty block container or inline wrapper matching the node type."""
    if isinstance(node, nodes.Inline):
        return nodes.inline("", classes=[mode_class])
    return nodes.container("", is_div=True, classes=[mode_class])


def wrap_single_no_dark(node: nodes.Element) -> bool:
    """Wrap a single-mode native-themed node in `.doxtr-no-dark` if needed."""
    if is_already_themed(node):
        return False
    parent = node.parent
    if parent is None:
        mark_node_themed(node)
        return False
    wrapper = _make_empty_wrapper(node, "doxtr-no-dark")
    mark_node_themed(node)
    parent.replace(node, wrapper)
    wrapper.append(node)
    return True


def replace_with_dual(
    orig_node: nodes.Element,
    light_node: nodes.Element,
    dark_node: nodes.Element,
) -> tuple[nodes.Element, nodes.Element]:
    """Replace `orig_node` in-place with `.doxtr-img-light` and `.doxtr-img-dark` wrappers.

    When `orig_node` is inside a `nodes.figure` (or paragraph for inline nodes),
    both light and dark wrappers are placed sequentially inside that parent so a
    single figure and caption are preserved.
    """
    parent = orig_node.parent
    mark_node_themed(light_node)
    mark_node_themed(dark_node)
    if parent is None:
        return light_node, dark_node

    light_wrap = _make_empty_wrapper(orig_node, "doxtr-img-light")
    dark_wrap = _make_empty_wrapper(orig_node, "doxtr-img-dark")
    parent.replace(orig_node, [light_wrap, dark_wrap])
    light_wrap.append(light_node)
    dark_wrap.append(dark_node)
    return light_wrap, dark_wrap


def get_parent_figure(node: nodes.Node) -> Optional[nodes.figure]:
    """Return enclosing `nodes.figure` if node is inside one."""
    cur = getattr(node, "parent", None)
    while cur is not None:
        if isinstance(cur, nodes.figure):
            return cur
        cur = getattr(cur, "parent", None)
    return None


def compute_node_classes(node: nodes.Node) -> Sequence[str]:
    """Collect classes from node and enclosing figure (for opt-out detection)."""
    classes: list[str] = []
    if isinstance(node, nodes.Element):
        classes.extend(str(c) for c in node.get("classes", ()))
    fig = get_parent_figure(node)
    if fig is not None:
        classes.extend(str(c) for c in fig.get("classes", ()))
    return classes
