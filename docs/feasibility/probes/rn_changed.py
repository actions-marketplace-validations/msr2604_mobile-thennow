#!/usr/bin/env python3
"""changed.py <repo> <diff> [sha]  -> prints walk.py args: file:sym,sym  (top-level decl enclosing each changed line)"""
import re, subprocess, sys, os
repo, diff = sys.argv[1], sys.argv[2]
sha = sys.argv[3] if len(sys.argv) > 3 else ''
DECL_RE = re.compile(r'^(export\s+)?(default\s+)?(declare\s+)?(async\s+)?(function\*?|const|let|var|class|type|interface|enum)\s+(\{[^=]*\}|\[[^=]*\]|[\w$]+)')
def content(path):
    if sha:
        r = subprocess.run(['git', '-C', repo, 'show', f'{sha}:{path}'], capture_output=True, text=True)
        if r.returncode == 0: return r.stdout, 'pr-commit'
    p = os.path.join(repo, path)
    if os.path.exists(p): return open(p).read(), 'main(fallback)'
    return None, 'missing'
cur = None; lines = {}; ctxnames = {}
newln = 0
for l in open(diff):
    if l.startswith('+++ '):
        cur = l[6:].strip() if l.startswith('+++ b/') else None
        if cur: lines[cur] = set(); ctxnames[cur] = set()
    elif l.startswith('@@') and cur:
        m = re.match(r'@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)', l)
        newln = int(m.group(1)); hctx = m.group(2)
        mm = re.search(r'(?:function\*?|const|let|class)\s+([\w$]+)', hctx)
        pending_ctx = mm.group(1) if mm else None
    elif cur and l.startswith('+') and not l.startswith('+++'):
        lines[cur].add(newln); newln += 1
        if pending_ctx: ctxnames[cur].add(pending_ctx)
    elif cur and l.startswith('-') and not l.startswith('---'):
        lines[cur].add(newln)
        if pending_ctx: ctxnames[cur].add(pending_ctx)
    elif cur and l.startswith(' '):
        newln += 1
out = []
for path, lns in lines.items():
    if not re.search(r'\.(tsx?|jsx?)$', path):
        print(f'# non-code: {path}', file=sys.stderr); continue
    src, how = content(path)
    if src is None:
        print(f'# {path}: {how}', file=sys.stderr); out.append(path); continue
    if how != 'pr-commit':
        syms = sorted(ctxnames[path]) or ['*']
        print(f'# {path}: {how}; using hunk-header context {syms}', file=sys.stderr)
        out.append(path + ':' + ','.join(syms)); continue
    decl_at = []; curd = '<module>'
    nc = re.sub(r'/\*[\s\S]*?\*/', lambda m: '\n' * m.group(0).count('\n'), src)
    nc = re.sub(r'(^|[^:\'"`\\])//[^\n]*', r'\1', nc)
    code_line = [bool(x.strip()) for x in nc.split('\n')]
    lns = set(n for n in lns if n - 1 < len(code_line) and code_line[n - 1])
    for i, line in enumerate(src.split('\n'), 1):
        m = DECL_RE.match(line)
        if m:
            nm = m.group(6); curd = re.findall(r'[\w$]+', nm)[0] if nm[0] in '{[' else nm
            kind = m.group(5)
        decl_at.append(curd)
    syms = sorted(set(decl_at[min(n, len(decl_at)) - 1] for n in lns))
    if not syms:
        print(f'# {path}: comment/blank-only change, skipped', file=sys.stderr); continue
    # drop pure import-line changes when other symbols exist
    real = [s for s in syms if s != '<module>']
    print(f'# {path}: {how}; symbols {syms}', file=sys.stderr)
    out.append(path + ':' + ','.join(real if real else ['<module>']))
print(' '.join(out))
