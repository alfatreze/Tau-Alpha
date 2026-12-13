#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Generate docs/INDEX.md: every tracked Markdown document under docs/ (and the root documents), by folder, with its first heading.

  python3 tools/gen_doc_index.py            write docs/INDEX.md
  python3 tools/gen_doc_index.py --check    exit 1 if docs/INDEX.md is out of date (make test-host)

Folders (docs/DOC_MAP.md explains them): reference, guide, features/<area>, research, logs, archive (each archived file carries a STATUS tag),
plus the protected top-level documents named by CLAUDE.md. Stubs (one-line pointers kept for Tau Omega and tools) are listed apart.
"""
import os, re, subprocess, sys
ROOT = subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], text=True).strip()
SKIP = ('docs/INDEX.md', 'docs/interop/', 'docs/research/provenance-', 'docs/research/commit_maps/', 'docs/research/docs-reorg-')
files = [f for f in subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0')
         if f.endswith('.md') and (f.startswith('docs/') or '/' not in f) and not f.startswith(SKIP) and os.path.exists(os.path.join(ROOT, f))]
def info(f):
    t = open(os.path.join(ROOT, f), errors='replace').read()
    head = next((l.lstrip('# ').strip() for l in t.split('\n') if l.startswith('#')), os.path.basename(f))
    stub = len(t.strip().split('\n')) <= 3 and bool(re.match(r'>\s*(MOVED|ARCHIVED)', t.strip()))
    m = re.search(r'> STATUS: ([A-Z-]+)', t[:1200])
    return head[:110].replace('|', '/'), stub, (m.group(1) if m else '')
groups = {}
for f in sorted(files):
    d = os.path.dirname(f) or '(repository root)'
    groups.setdefault(d, []).append(f)
out = ['# Document index (generated: `python3 tools/gen_doc_index.py`; checked by `make test-host`)', '',
       'Every Markdown document of the repository outside `third_party/`, `docs/interop/` (the Tau Omega message ledger) and the provenance data folders. Read [DOC_MAP.md](DOC_MAP.md) first: it says which folder to open for which question.', '']
stubs = []
for d in sorted(groups, key=lambda x: (x != '(repository root)', x != 'docs', x)):
    rows = []
    for f in groups[d]:
        h, stub, st = info(f)
        if stub: stubs.append(f); continue
        link = os.path.relpath(f, 'docs')
        rows.append(f'| [{os.path.basename(f)}]({link}) | {h} | {st} |')
    if not rows: continue
    out += [f'## {d}', '', '| File | Title | Status |', '|---|---|---|'] + rows + ['']
out += ['## Stubs (one-line pointers kept so old links keep working)', ''] + [f'- [{f}]({os.path.relpath(f, "docs")})' for f in stubs] + ['']
text = '\n'.join(out)
dest = os.path.join(ROOT, 'docs/INDEX.md')
if '--check' in sys.argv:
    cur = open(dest).read() if os.path.exists(dest) else ''
    if cur != text:
        print('docs/INDEX.md is out of date: run python3 tools/gen_doc_index.py'); sys.exit(1)
    print('docs/INDEX.md is current'); sys.exit(0)
open(dest, 'w').write(text)
print(f'{len(files)} documents indexed')
