"""The page and the API must agree on every path.

The page calls the API by literal path, so a renamed route would only show up as a broken
button in the browser. This reads every api("METHOD", "/path" ...) call in app.js and
checks the OpenAPI schema has an operation with that method and path.
"""

import re

from app.api.ui import UI_DIR
from app.main import app

CALL = re.compile(r'api\(\s*"(GET|POST|PUT|PATCH|DELETE)",\s*"(/[^"]*)"')


def _matches(literal: str, route: str) -> bool:
    pattern = re.sub(r"\{[^}]+\}", "[^/]+", route)
    if re.fullmatch(pattern, literal):
        return True
    # "/obstacles/" + id: the literal stops where a path parameter starts.
    return literal.endswith("/") and route.startswith(literal + "{")


def test_every_path_the_page_calls_exists():
    calls = set(CALL.findall((UI_DIR / "app.js").read_text()))
    assert len(calls) >= 20, "the call pattern no longer matches app.js"
    routes = [
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    ]
    assert routes, "the OpenAPI schema lists no paths"
    missing = [
        (method, path)
        for method, path in sorted(calls)
        if not any(m == method and _matches(path, r) for m, r in routes)
    ]
    assert not missing, missing
