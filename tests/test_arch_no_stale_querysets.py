"""Regression guard for a real bug found 2026-11-15: a DRF generic view's
`queryset = Model.objects.all()` *class attribute* is evaluated exactly
once, at import time — before any request (and therefore before
`apps.core.tenant`'s contextvar scope) exists. `TenantManager.get_queryset()`
only adds the `business_id` filter if a scope is already set at the moment
`.all()` runs, so a class-attribute queryset is permanently unfiltered:
every tenant's rows, forever, regardless of who's asking.

The fix is always the same: compute the queryset inside a `get_queryset()`
*method* instead, so it's built fresh on every request. This test statically
scans every `apps/*/views.py` module for the broken pattern (a `queryset =`
class attribute referencing a TenantModel's manager) so the mistake can't
silently come back in a new view.
"""

import ast
import pathlib

import pytest

APPS_DIR = pathlib.Path(__file__).resolve().parent.parent / "apps"


def _view_files():
    return sorted(APPS_DIR.glob("*/views.py"))


def _find_bad_class_attrs(path: pathlib.Path) -> list[str]:
    """Returns class names that assign `queryset = <expr>.objects....` as a
    class body statement (not inside a method -> that's the broken case).
    """
    tree = ast.parse(path.read_text(), filename=str(path))
    offenders = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for stmt in node.body:  # only direct class-body statements, not methods
            if not isinstance(stmt, ast.Assign):
                continue
            targets = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
            if "queryset" not in targets:
                continue
            # Does the RHS reference `<Something>.objects` anywhere?
            for sub in ast.walk(stmt.value):
                if isinstance(sub, ast.Attribute) and sub.attr == "objects":
                    offenders.append(node.name)
                    break
    return offenders


@pytest.mark.parametrize("path", _view_files(), ids=lambda p: str(p.relative_to(APPS_DIR.parent)))
def test_no_view_bakes_in_an_unfiltered_queryset_at_import_time(path):
    offenders = _find_bad_class_attrs(path)
    assert not offenders, (
        f"{path}: class(es) {offenders} set `queryset = Model.objects...` as a class "
        "attribute. That expression runs once at import time, before any tenant scope "
        "exists, so TenantManager never gets a chance to filter it — every business's "
        "rows leak forever. Move it into a `get_queryset(self)` method instead."
    )
