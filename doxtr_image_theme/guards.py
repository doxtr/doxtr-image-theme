"""Safety guards, adapter base class, and deduplicated Sphinx warnings."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Sequence
from typing import Any, Optional, TypeVar

from sphinx.util import logging

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


def _warned_cache(app: Any) -> set[str]:
    """Return per-app set of already-emitted warning keys."""
    if app is None:
        return set()
    cache = getattr(app, "_doxtr_image_theme_warned", None)
    if cache is None:
        cache = set()
        try:
            setattr(app, "_doxtr_image_theme_warned", cache)
        except Exception:
            env = getattr(app, "env", None)
            if env is not None:
                cache = getattr(env, "_doxtr_image_theme_warned", None)
                if cache is None:
                    cache = set()
                    setattr(env, "_doxtr_image_theme_warned", cache)
    return cache


def warn_once(
    app: Any,
    key: str,
    adapter_name: str,
    message: str,
    *,
    location: Any = None,
) -> None:
    """Emit a deduplicated Sphinx warning that never aborts the build."""
    cache = _warned_cache(app)
    full_key = f"{adapter_name}:{key}"
    if full_key in cache:
        return
    cache.add(full_key)
    try:
        if location is not None:
            logger.warning(
                "[doxtr-image-theme:%s] %s",
                adapter_name,
                message,
                location=location,
            )
        else:
            logger.warning("[doxtr-image-theme:%s] %s", adapter_name, message)
    except Exception:
        # Fallback if a mock app or location fails Sphinx logging formatting.
        logger.warning("[doxtr-image-theme:%s] %s", adapter_name, message)


def safe_adapter_call(
    adapter_name: str,
    app: Any,
    fn: Callable[..., _T],
    *args: Any,
    fallback: _T = None,  # type: ignore[assignment]
    location: Any = None,
    **kwargs: Any,
) -> _T:
    """Run an external adapter hook safely, warning once on API mismatch."""
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        warn_once(
            app,
            f"exc:{type(exc).__name__}:{exc}",
            adapter_name,
            f"External image theming skipped due to incompatible API or error "
            f"({type(exc).__name__}: {exc}). Build continues unmodified.",
            location=location,
        )
        return fallback


def probe_attrs(
    obj: Any,
    required_attrs: Sequence[str],
    *,
    adapter_name: str,
    app: Any = None,
    location: Any = None,
) -> bool:
    """Verify expected attributes exist on an external object or warn once."""
    if obj is None:
        warn_once(
            app,
            "missing:None",
            adapter_name,
            "Target object is None; skipping theming for compatibility.",
            location=location,
        )
        return False
    missing = [attr for attr in required_attrs if not hasattr(obj, attr)]
    if missing:
        warn_once(
            app,
            f"missing_attrs:{','.join(sorted(missing))}",
            adapter_name,
            f"Missing expected attribute(s) {missing} on {type(obj).__name__}; "
            "skipping theming for compatibility.",
            location=location,
        )
        return False
    return True


def probe_callable_signature(
    fn: Any,
    expected_params: Sequence[str],
    *,
    adapter_name: str,
    app: Any = None,
) -> bool:
    """Verify callable accepts expected parameter names or **kwargs."""
    if not callable(fn):
        warn_once(
            app,
            f"not_callable:{fn!r}",
            adapter_name,
            f"Expected callable hook but got {type(fn).__name__}; skipping.",
        )
        return False
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError) as exc:
        warn_once(
            app,
            f"sig_err:{exc}",
            adapter_name,
            f"Could not inspect callable signature ({exc}); skipping.",
        )
        return False

    params = sig.parameters
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if has_var_kw:
        return True
    missing = [name for name in expected_params if name not in params]
    if missing:
        warn_once(
            app,
            f"sig_missing:{','.join(sorted(missing))}",
            adapter_name,
            f"Callable {getattr(fn, '__name__', repr(fn))} is missing expected "
            f"parameter(s) {missing}; skipping theming for compatibility.",
        )
        return False
    return True


class BaseAdapter:
    """Base interface for safe external Sphinx extension theming adapters."""

    name: str = ""
    extension_names: tuple[str, ...] = ()

    @classmethod
    def is_excluded(cls, app: Any) -> bool:
        """Return True when global or per-adapter exclusion is configured."""
        config = getattr(app, "config", None)
        if config is None:
            return False
        if not bool(getattr(config, "doxtr_external_image_theming", True)):
            return True
        if not bool(getattr(config, "doxtr_image_transparent", True)) and (
            str(getattr(config, "doxtr_image_theme_mode", "respect")).lower() == "off"
        ):
            return True
        excludes = {
            str(item).strip().lower()
            for item in (getattr(config, "doxtr_external_image_theming_exclude", ()) or ())
            if str(item).strip()
        }
        names = {cls.name.lower(), *(ext.lower() for ext in cls.extension_names)}
        return bool(excludes & names)

    @classmethod
    def is_extension_loaded(cls, app: Any) -> bool:
        """Return True if at least one target Sphinx extension is loaded."""
        extensions = getattr(app, "extensions", None)
        if not isinstance(extensions, dict):
            return False
        return any(ext in extensions for ext in cls.extension_names)

    @classmethod
    def is_active(cls, app: Any) -> bool:
        """Return True when the adapter should attach/run for this Sphinx app."""
        return cls.is_extension_loaded(app) and not cls.is_excluded(app)

    def attach(self, app: Any) -> bool:
        """Safely attach hooks to Sphinx app if active and compatible."""
        if not self.is_active(app):
            return False
        attached = getattr(app, "_doxtr_image_theme_attached", None)
        if attached is None:
            attached = set()
            setattr(app, "_doxtr_image_theme_attached", attached)
        if self.name in attached:
            return False
        ok = bool(safe_adapter_call(self.name, app, self._attach, app, fallback=False))
        if ok:
            attached.add(self.name)
        return ok

    def _attach(self, app: Any) -> bool:  # pragma: no cover - overridden by subclasses
        raise NotImplementedError
