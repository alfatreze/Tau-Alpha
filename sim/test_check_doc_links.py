#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/check_doc_links.py: a broken Markdown link fails, a good one passes, a new missing backticked path fails against a baseline."""
import json, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / 'tools' / 'check_doc_links.py'
fails = 0
def check(name, ok):
    global fails
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok: fails += 1
def run(*a):
    r = subprocess.run([sys.executable, str(TOOL), *a], capture_output=True, text=True)
    return r.returncode, r.stdout
with tempfile.TemporaryDirectory() as t:
    r = Path(t); (r / 'docs').mkdir(); (r / 'tools').mkdir()
    (r / 'tools' / 'x.py').write_text('#\n')
    (r / 'docs' / 'a.md').write_text('# a\n[ok](b.md) [tool](../tools/x.py) [url](https://example.com) [anchor](#h) `tools/x.py`\n```\n[fenced](nope.md)\n```\n')
    (r / 'docs' / 'b.md').write_text('# b\n')
    rc, out = run('--root', str(r)); check('clean tree passes', rc == 0 and '0 broken' in out)
    (r / 'docs' / 'a.md').write_text((r / 'docs' / 'a.md').read_text() + '[dead](gone.md)\n')
    rc, out = run('--root', str(r)); check('a dead Markdown link fails (red)', rc == 1 and 'gone.md' in out)
    (r / 'docs' / 'a.md').write_text('# a\n[ok](b.md)\n')
    base = r / 'base.json'; rc, _ = run('--root', str(r), '--save', str(base)); check('baseline saved', rc == 0 and json.loads(base.read_text()) == {'hard': [], 'soft': []})
    (r / 'docs' / 'a.md').write_text('# a\n[ok](b.md) `docs/missing.md`\n')
    rc, out = run('--root', str(r), '--baseline', str(base)); check('a new missing backticked path fails against the baseline', rc == 1 and 'NEW MISSING PATH' in out)
    (r / 'docs' / 'a.md').write_text('# a\n[ok](b.md)\n')
    rc, out = run('--root', str(r), '--baseline', str(base)); check('no change passes against the baseline', rc == 0)
with tempfile.TemporaryDirectory() as t2:
    r = Path(t2); (r / 'tools').mkdir(); (r / 'a.md').write_text('see `tools/old.py` and [x](tools/old.py)\n')
    rc, out = run('--root', str(r)); check('a link to a file that is not there fails (the legacy-harpmudd/ mirror is gone)', rc != 0)
with tempfile.TemporaryDirectory() as t3:                                  # --code: docs/ paths cited in fw/, fw2/ and tools/
    r = Path(t3)
    for d in ('docs/specs', 'docs/old', 'docs/drop/a1', 'fw2', 'fw', 'tools', 'sim'): (r / d).mkdir(parents=True)
    (r / 'docs/specs/SPEC.md').write_text('# spec\n'); (r / 'docs/drop/a1/x.json').write_text('{}\n'); (r / 'docs/old/pic.png').write_bytes(b'png')
    (r / 'docs/old/SPEC.md').write_text('> MOVED 2026-12-12: this document is now at [docs/specs/SPEC.md](../specs/SPEC.md). This stub keeps old links working.\n')
    good = ('/* spec: docs/specs/SPEC.md. */\n# out: docs/drop/<label>/ and docs/old/*.png; SKIP = ("docs/drop/",)\n'
            '// https://example.com/developer/docs/host-target-commands is a URL, not a repository path\n')
    (r / 'fw2/a.c').write_text(good); (r / 'tools/t.py').write_text('"""docs/specs/SPEC.md"""\n')
    (r / 'sim/s.py').write_text('# docs/gone.md: sim/ is not scanned\n')
    rc, out = run('--root', str(r), '--code'); check('--code: existing paths, globs, placeholders and URLs pass (green)', rc == 0 and ' 0 cited' in out)
    for f, line, want in (('fw2/b.h', '/* see docs/features/GONE_SPEC.md */', 'GONE_SPEC'), ('fw/c.h', '// docs/old/SPEC.md section 2', 'MOVED stub: cite docs/specs/SPEC.md'),
                          ('tools/d.py', '"""docs/old/*.svg"""', 'glob matches nothing'), ('tools/e.sh', '# docs/nowhere/<x>/y', 'placeholder')):
        (r / f).write_text(line + '\n')
        rc, out = run('--root', str(r), '--code'); check('--code: red: %s fails (%s)' % (line, want), rc == 1 and want in out and f in out)
        (r / f).unlink()
print('FAILED' if fails else 'check_doc_links test: all passed')
sys.exit(1 if fails else 0)
