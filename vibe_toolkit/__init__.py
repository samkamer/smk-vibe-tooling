"""Vibe Toolkit Python package."""

# Architecture layers: L0 shared libraries, L1 capabilities, L2 composers.
LAYER_OF: dict[str, int] = {
    "version": 0,
    "config_io": 0,
    "fsutil": 0,
    "catalogs": 0,
    "sessions": 0,
    "wiki": 0,
    "guard": 1,
    "models": 1,
    "commands": 1,
    "handoff": 1,
    "model_choices": 1,
    "search": 1,
    "wiki_checks": 1,
    "setup": 2,
    "cli": 2,
}
