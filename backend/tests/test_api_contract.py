"""docs/openapi.json is the frozen v0.4 contract. Changing a route without regenerating it fails here."""
import json
from pathlib import Path

FROZEN = Path(__file__).resolve().parents[2] / 'docs' / 'openapi.json'


def _routes(spec):
    return {f'{m.upper()} {p}' for p, ops in spec['paths'].items() for m in ops}


def test_routes_match_the_frozen_contract():
    from arzi.api import app
    live, frozen = app.openapi(), json.loads(FROZEN.read_text(encoding='utf-8'))
    added, removed = _routes(live) - _routes(frozen), _routes(frozen) - _routes(live)
    assert not removed, f'routes removed from the v0.4 contract: {sorted(removed)}'
    assert not added, f'new routes: run make api-spec and document them in docs/API.md: {sorted(added)}'


def test_request_fields_are_never_removed():
    from arzi.api import app
    live = app.openapi()['components']['schemas']
    frozen = json.loads(FROZEN.read_text(encoding='utf-8'))['components']['schemas']
    for name, schema in frozen.items():
        assert name in live, f'request model {name} disappeared'
        gone = set(schema.get('properties', {})) - set(live[name].get('properties', {}))
        assert not gone, f'{name} lost fields {sorted(gone)}'
