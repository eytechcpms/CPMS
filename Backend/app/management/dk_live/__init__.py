"""Live data for the DK pages (Frontend/src/dk/modules/pages), read from this database only.

Each DK page asks for one named answer (`/api/v1/dk/<name>`, e.g. `scoreboard/month`, `plan/95-2026-12`), in the
same shape Genus_dk's API gave (the old sample files in Frontend/public/dk-data show the shapes). A builder for a
name lives in one of the modules below and registers itself with @route(regex). Builders read only real tables
(installations, targets, KPI results, employees, locations, tasks, check-ins) and only for the signed-in person's
areas (see ctx.py). A name with no builder answers 404 NOT_CONNECTED: the page then says it has no data in the
system yet, and never shows sample figures.
"""
import importlib
import re

ROUTES: list[tuple[re.Pattern, object]] = []
MODULES = ('plan', 'performance', 'team', 'hindrances', 'tech')  # app/management/dk_live/<module>.py
_loaded = False


def route(pattern: str):
    """Register a builder: async fn(ctx, **named groups of the pattern) -> dict."""
    rx = re.compile(f'^{pattern}$')

    def deco(fn):
        ROUTES.append((rx, fn))
        return fn
    return deco


def load_modules() -> None:
    global _loaded
    if _loaded:
        return
    for m in MODULES:
        try:
            importlib.import_module(f'{__name__}.{m}')
        except ModuleNotFoundError as e:
            if e.name != f'{__name__}.{m}':
                raise
    _loaded = True


def find(name: str):
    load_modules()
    for rx, fn in ROUTES:
        m = rx.match(name)
        if m:
            return fn, m.groupdict()
    return None, None

