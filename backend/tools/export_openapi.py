"""Write the API contract to docs/openapi.json (run after changing a route: make api-spec)."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ.setdefault('OPENAI_API_KEY', '')

from arzi.api import app  # noqa: E402

out = ROOT / 'docs' / 'openapi.json'
out.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
print(f'wrote {out.relative_to(ROOT)} ({len(app.openapi()["paths"])} paths, version {app.version})')
