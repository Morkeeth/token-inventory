"""Build the static public demo: the real dashboard files, fed a saved inventory of invented records.

    python3 scripts/build_demo.py [OUT]      default OUT: docs/  (GitHub Pages can serve that folder)

Never reads real logs: HOME points at an empty temporary folder that holds only tests/synth.py records.
The page treats the build date as today, so the 7-day and 30-day windows stay full however old the build is.
"""
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WEB = REPO / 'wheretokens' / 'web'
INSTALL = 'uvx --from git+https://github.com/Morkeeth/token-inventory tokens serve --open'
PAGES = ('index.html', 'details.html', 'methodology.html', 'guide.html')
COPY = PAGES + ('app.js', 'md.js', 'style.css', 'METHODOLOGY.md', 'GUIDE.md')
TOP = 'Runs on this machine. Nothing is uploaded.'
TOP_DEMO = 'Demo. Every number here is invented.'
LOCAL = re.compile(r'<p class="local">.*?</p>', re.S)
LOCAL_DEMO = ('<p class="local">To see your own, run <code>' + INSTALL + '</code>. '
              'It reads the logs on your machine and sends nothing anywhere.</p>')


def inventory():
    """Scan a year of invented records in an empty HOME. Returns the inventory with no machine paths in it."""
    tmp = tempfile.mkdtemp(prefix='tokens-demo-')
    saved = {k: os.environ.pop(k, None) for k in ('HOME', 'XDG_DATA_HOME', 'XDG_CONFIG_HOME', 'TOKENS_DATA', 'TOKENS_CONFIG',
                                                 'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'TOKENS_CLAUDE_DIRS', 'TOKENS_CODEX_DIRS')}
    os.environ['HOME'] = tmp
    try:
        sys.path[:0] = [str(REPO), str(REPO / 'tests')]
        import synth
        from wheretokens import cli, scan
        cli.main(['import-cursor', synth.month(tmp, days=365)])
        inv, _ = scan.run()
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)
    inv['scanned_at'] = inv['scanned_at'][:16]  # minutes only: no build machine time zone in the public file
    raw = json.dumps(inv)
    assert tmp not in raw and os.path.realpath(tmp) not in raw, 'a temporary path reached the demo data'
    return inv


def build(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for name in COPY:
        shutil.copy(WEB / name, out / name)
    today = date.today().isoformat()
    (out / 'inventory.json').write_text(json.dumps(inventory()), encoding='utf-8')
    (out / 'demo.js').write_text("'use strict';\n// Set by scripts/build_demo.py: read the saved invented inventory, and treat the build date as today.\n"
                                 'window.TOKENS_DEMO = %s;\n' % json.dumps({'src': 'inventory.json', 'today': today}), encoding='utf-8')
    (out / '.nojekyll').write_text('', encoding='utf-8')
    for name in PAGES:
        p = out / name
        html = p.read_text(encoding='utf-8')
        assert TOP in html, name
        html = html.replace(TOP, TOP_DEMO).replace('<script src="app.js">', '<script src="demo.js"></script>\n<script src="app.js">')
        html = LOCAL.sub(LOCAL_DEMO, html)
        p.write_text(html, encoding='utf-8')
    print('Demo built in %s, dated %s. Open %s/index.html through any static server.' % (out, today, out))


if __name__ == '__main__':
    build(sys.argv[1] if len(sys.argv) > 1 else REPO / 'docs')
