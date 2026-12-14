from typing import Any

_EXPORTS = {
    "CEILINGS": (".config", "CEILINGS"),
    "DEFAULTS": (".config", "DEFAULTS"),
    "RunConfig": (".config", "RunConfig"),
    "clamp_config": (".config", "clamp_config"),
    "config_to_dict": (".config", "config_to_dict"),
    "Deps": (".graph", "Deps"),
    "build_graph": (".graph", "build_graph"),
    "build_hosted_graph": (".graph", "build_hosted_graph"),
    "default_deps": (".graph", "default_deps"),
    "initial_state": (".graph", "initial_state"),
    "run_config_for_graph": (".graph", "run_config_for_graph"),
    "run_research": (".graph", "run_research"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from importlib import import_module

    module_name, attribute = _EXPORTS[name]
    return getattr(import_module(module_name, __name__), attribute)
