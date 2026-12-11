#!/usr/bin/env python3
"""Regex-level symbol reference walker for a React Native repo (feasibility probe).
Usage: walk.py <repo> <platform|all> <mode:sym|file> <file[:sym,sym]> ...
Reads files only. No repo code is executed."""
import os, re, sys, time, collections, json

REPO = sys.argv[1]
SRC = os.path.join(REPO, 'src')
EXTS = ['.ts', '.tsx', '.js', '.jsx']
PLATFORMS = ['ios', 'android', 'web']
NAV = 'src/Navigation.tsx'

def is_test(p):
    return '__tests__' in p or '.test.' in p or '__mocks__' in p or '.e2e.' in p or p.endswith('.d.ts')

t0 = time.time()
files = {}
for root, dirs, fns in os.walk(SRC):
    for fn in fns:
        if os.path.splitext(fn)[1] in EXTS:
            p = os.path.relpath(os.path.join(root, fn), REPO)
            if not is_test(p):
                files[p] = None
for extra in ['index.ts', 'index.web.ts']:
    if os.path.exists(os.path.join(REPO, extra)):
        files[extra] = None
fileset = set(files)

def strip_comments(s):
    s = re.sub(r'/\*[\s\S]*?\*/', lambda m: '\n' * m.group(0).count('\n'), s)
    s = re.sub(r'(^|[^:\'"`\\])//[^\n]*', r'\1', s)
    return s

def resolve(spec, frm, platform):
    if spec.startswith('#/'):
        base = 'src/' + spec[2:]
    elif spec.startswith('.'):
        base = os.path.normpath(os.path.join(os.path.dirname(frm), spec))
    else:
        return None
    sufs = ['.' + platform] + (['.native'] if platform != 'web' else []) + ['']
    for b in (base, base + '/index'):
        for suf in sufs:
            for e in EXTS:
                c = b + suf + e
                if c in fileset:
                    return c
        if b in fileset:
            return b
    return None

def resolve_all(spec, frm):
    """-> {file: set(platforms)}"""
    out = collections.defaultdict(set)
    for p in PLATFORMS:
        r = resolve(spec, frm, p)
        if r:
            out[r].add(p)
    return out

IMPORT_RE = re.compile(r'^import\s+(type\s+)?([\w\s{},*$]+?)\s+from\s+[\'"]([^\'"]+)[\'"]', re.M)
REEXP_RE = re.compile(r'^export\s+(type\s+)?(\*(?:\s+as\s+\w+)?|\{[^}]*\})\s+from\s+[\'"]([^\'"]+)[\'"]', re.M)
LOCEXP_RE = re.compile(r'^export\s+(type\s+)?\{([^}]*)\}\s*;?\s*$', re.M)
DYN_RE = re.compile(r'(?:\bimport|\brequire)\(\s*[\'"]([^\'"]+)[\'"]\s*\)')
DECL_RE = re.compile(
    r'^(export\s+)?(default\s+)?(declare\s+)?(async\s+)?'
    r'(function\*?|const|let|var|class|type|interface|enum)\s+'
    r'(\{[^=]*\}|\[[^=]*\]|[\w$]+)', re.M)
EXPDEF_RE = re.compile(r'^export\s+default\s+(?!function|class|async)(.+)$', re.M)
TOKEN_RE = re.compile(r'(\.?)\s*\b([A-Za-z_$][\w$]*)\b(?:\s*\.\s*([A-Za-z_$][\w$]*))?')

class F: pass
info = {}
for p in files:
    try:
        raw = open(os.path.join(REPO, p), encoding='utf-8', errors='replace').read()
    except OSError:
        continue
    src = strip_comments(raw)
    f = F(); info[p] = f
    f.src = src
    f.imports = {}      # local -> (spec, importedName, typeOnly)
    f.stars = []        # export * from spec
    f.decls = {}        # name -> (start, end, isType)
    f.alias = {}        # exportedName -> localName
    f.reexp = {}        # exportedName -> (spec, importedName)
    f.side = []         # side-effect import specs
    for m in re.finditer(r'^import\s+[\'"]([^\'"]+)[\'"]', src, re.M):
        f.side.append(m.group(1))
    for m in IMPORT_RE.finditer(src):
        tonly, clause, spec = bool(m.group(1)), m.group(2), m.group(3)
        clause = clause.strip()
        named = re.search(r'\{([^}]*)\}', clause)
        rest = re.sub(r'\{[^}]*\}', '', clause).strip().strip(',').strip()
        if named:
            for part in named.group(1).split(','):
                part = part.strip()
                if not part: continue
                t = tonly
                if part.startswith('type '):
                    t = True; part = part[5:].strip()
                mm = re.match(r'([\w$]+)(?:\s+as\s+([\w$]+))?$', part)
                if mm:
                    f.imports[mm.group(2) or mm.group(1)] = (spec, mm.group(1), t)
        for part in [x.strip() for x in rest.split(',') if x.strip()]:
            mm = re.match(r'\*\s+as\s+([\w$]+)$', part)
            if mm:
                f.imports[mm.group(1)] = (spec, '*', tonly)
            elif re.match(r'[\w$]+$', part):
                f.imports[part] = (spec, 'default', tonly)
    for m in REEXP_RE.finditer(src):
        tonly, what, spec = bool(m.group(1)), m.group(2), m.group(3)
        if what.startswith('*'):
            mm = re.match(r'\*\s+as\s+(\w+)', what)
            if mm: f.reexp[mm.group(1)] = (spec, '*')
            else: f.stars.append(spec)
        else:
            for part in what.strip('{}').split(','):
                part = part.strip()
                if not part or part.startswith('type '): continue
                mm = re.match(r'([\w$]+)(?:\s+as\s+([\w$]+))?$', part)
                if mm: f.reexp[mm.group(2) or mm.group(1)] = (spec, mm.group(1))
    for m in LOCEXP_RE.finditer(src):
        if m.group(1): continue
        for part in m.group(2).split(','):
            part = part.strip()
            mm = re.match(r'([\w$]+)(?:\s+as\s+([\w$]+))?$', part)
            if mm: f.alias[mm.group(2) or mm.group(1)] = mm.group(1)
    starts = []
    for m in DECL_RE.finditer(src):
        kind, name = m.group(5), m.group(6)
        names = re.findall(r'[\w$]+', name) if name[0] in '{[' else [name]
        starts.append((m.start(), names, kind in ('type', 'interface'), bool(m.group(2))))
    for m in EXPDEF_RE.finditer(src):
        starts.append((m.start(), ['default'], False, False))
    starts.sort()
    for i, (st, names, isT, isDef) in enumerate(starts):
        en = starts[i + 1][0] if i + 1 < len(starts) else len(src)
        for n in names:
            if n in f.decls:  # overloads / redeclare: extend
                f.decls[n] = (f.decls[n][0], en, f.decls[n][2], f.decls[n][3] + [(st, en)])
            else:
                f.decls[n] = (st, en, isT, [(st, en)])
        if isDef and names[0] != 'default':
            f.alias['default'] = names[0]
    f.head_end = starts[0][0] if starts else len(src)

def find_def(file, name, depth=0):
    """Resolve an exported name in file to defining nodes [(file,name,platforms)] through aliases/re-exports."""
    f = info.get(file)
    if f is None or depth > 8: return [(file, name, set(PLATFORMS))]
    if name == '*': return [(file, '*', set(PLATFORMS))]
    if name in f.alias and f.alias[name] in f.decls: return [(file, f.alias[name], set(PLATFORMS))]
    if name in f.decls: return [(file, name, set(PLATFORMS))]
    if name in f.alias and f.alias[name] in f.imports:
        spec, imp, _ = f.imports[f.alias[name]]
        out = []
        for tf, pl in resolve_all(spec, file).items():
            out += [(a, b, c & pl) for a, b, c in find_def(tf, imp, depth + 1)]
        return out or [(file, name, set(PLATFORMS))]
    if name in f.reexp:
        spec, imp = f.reexp[name]
        out = []
        for tf, pl in resolve_all(spec, file).items():
            out += [(a, b, c & pl) for a, b, c in find_def(tf, imp, depth + 1)]
        return out or [(file, name, set(PLATFORMS))]
    out = []
    for spec in f.stars:
        for tf, pl in resolve_all(spec, file).items():
            tfi = info.get(tf)
            if tfi and (name in tfi.decls or name in tfi.alias or name in tfi.reexp or tfi.stars):
                r = find_def(tf, name, depth + 1)
                r = [(a, b, c & pl) for a, b, c in r if (b in info[a].decls or b == '*')] if True else r
                out += r
    return out or [(file, name, set(PLATFORMS))]

# reverse graph: used node -> list of (user node, platforms, typeOnly)
rev = collections.defaultdict(list)
file_rev = collections.defaultdict(set)   # file-level reverse (value imports only)
unresolved = 0
MOD = '<module>'
for p, f in info.items():
    # file-level
    specs = set(s for s, _, t in f.imports.values() if not t) | set(f.side) | set(f.stars) | set(s for s, _ in f.reexp.values())
    specs |= set(DYN_RE.findall(f.src))
    for spec in specs:
        for tf, pl in resolve_all(spec, p).items():
            file_rev[tf].add((p, frozenset(pl)))
    # symbol-level
    regions = [(MOD, [(0, f.head_end)])] + [(n, d[3]) for n, d in f.decls.items()]
    covered = sorted(r for n, d in f.decls.items() for r in d[3])
    for name, spans in regions:
        user = (p, name)
        seen = set()
        for st, en in spans:
            body = f.src[st:en]
            for spec in DYN_RE.findall(body):
                for tf, pl in resolve_all(spec, p).items():
                    rev[(tf, '*')].append((user, frozenset(pl), False))
            if name == MOD:
                for spec in f.side:
                    for tf, pl in resolve_all(spec, p).items():
                        rev[(tf, MOD)].append((user, frozenset(pl), False))
                continue
            for m in TOKEN_RE.finditer(body):
                dot, tok, member = m.group(1), m.group(2), m.group(3)
                if dot: continue
                key = (tok, member)
                if key in seen: continue
                seen.add(key)
                if tok in f.imports:
                    spec, imp, tonly = f.imports[tok]
                    if imp == '*' and member: imp2 = member
                    else: imp2 = imp
                    for tf, pl in resolve_all(spec, p).items():
                        for df, dn, dpl in find_def(tf, imp2):
                            rev[(df, dn)].append((user, frozenset(pl & dpl), tonly))
                elif tok in f.decls and tok != name:
                    rev[(p, tok)].append((user, frozenset(PLATFORMS), False))
    # re-export / alias nodes depend on their targets
    for en_, (spec, imp) in f.reexp.items():
        for tf, pl in resolve_all(spec, p).items():
            for df, dn, dpl in find_def(tf, imp):
                rev[(df, dn)].append(((p, en_), frozenset(pl & dpl), False))
    for en_, ln in f.alias.items():
        if ln in f.decls and en_ != ln:
            rev[(p, ln)].append(((p, en_), frozenset(PLATFORMS), False))
    for spec in f.stars:
        for tf, pl in resolve_all(spec, p).items():
            rev[(tf, '*STAR*')].append(((p, '*STAR*'), frozenset(pl), False))
t_index = time.time() - t0

# screen registry
nav = info[NAV]
screens = collections.defaultdict(set)  # node -> set(screen names)
screen_auth = {}
for m in re.finditer(r'<(\w+)\.Screen\s+name="(\w+)"\s+(?:getComponent=\{\(\)\s*=>\s*(\w+)\}|component=\{(\w+)\})([\s\S]*?)/>', nav.src):
    nm, comp = m.group(2), m.group(3) or m.group(4)
    if 'requireAuth: true' in m.group(5): screen_auth[nm] = True
    else: screen_auth.setdefault(nm, False)
    if comp in nav.imports:
        spec, imp, _ = nav.imports[comp]
        for tf, pl in resolve_all(spec, NAV).items():
            for df, dn, dpl in find_def(tf, imp):
                screens[(df, dn)].add(nm)
ROOTS = {NAV: 'SHELL(Navigation.tsx)', 'src/App.tsx': 'APP_ROOT', 'src/App.web.tsx': 'APP_ROOT',
         'index.ts': 'APP_ROOT', 'index.web.ts': 'APP_ROOT'}

EXCL = set(filter(None, os.environ.get('EXCLUDE', '').split(',')))
def users_of(node, platform):
    for u in _users_of(node, platform):
        if u[0] not in EXCL: yield u
def _users_of(node, platform):
    f, n = node
    cands = list(rev.get(node, []))
    fi = info.get(f)
    if n != MOD and fi is not None:
        # anyone taking the whole module namespace
        cands += rev.get((f, '*'), [])
    for u, pl, tonly in cands:
        if tonly: continue
        if platform != 'all' and platform not in pl: continue
        if not pl: continue
        yield u

def walk_sym(starts, platform):
    q = collections.deque(); par = {}
    for s in starts:
        par[s] = None; q.append(s)
    hits = {}; roots = {}
    while q:
        n = q.popleft()
        if n in screens and n not in hits:
            hits[n] = True
        for u in users_of(n, platform):
            if u in par: continue
            if u[0] in ROOTS:
                if n in screens: continue           # normal screen registration edge
                roots.setdefault((ROOTS[u[0]], u), n) if not any(v == n for (l, _), v in roots.items() if l == ROOTS[u[0]]) else None
                continue                            # do not walk through the root
            par[u] = n; q.append(u)
    return hits, roots, par

def walk_file(start_files, platform):
    q = collections.deque(start_files); par = {s: None for s in start_files}
    hits = {}; roots = {}
    screen_files = collections.defaultdict(set)
    for (f, n), names in screens.items(): screen_files[f] |= names
    while q:
        n = q.popleft()
        if n in screen_files: hits[n] = True
        for u, pl in file_rev.get(n, ()):
            if platform != 'all' and platform not in pl: continue
            if u in ROOTS:
                if n not in screen_files: roots[(ROOTS[u], u, n)] = n
                continue
            if u in par: continue
            par[u] = n
            q.append(u)
    return hits, roots, par, screen_files

def chain(par, n):
    out = []
    while n is not None:
        out.append(n); n = par[n]
    return out[::-1]

def fmt(n):
    return n if isinstance(n, str) else f'{n[0][4:] if n[0].startswith("src/") else n[0]}::{n[1]}'

if __name__ == '__main__':
    platform, mode = sys.argv[2], sys.argv[3]
    if mode == 'stats':
        print(json.dumps({'files': len(info), 'index_s': round(t_index, 2), 'screen_nodes': len(screens),
                          'screen_names': sorted(set(x for v in screens.values() for x in v)),
                          'auth': screen_auth}, indent=0))
        sys.exit()
    t1 = time.time()
    if mode == 'file':
        starts = [a.split(':')[0] for a in sys.argv[4:]]
        hits, roots, par, sf = walk_file(starts, platform)
        names = sorted(set(x for h in hits for x in sf[h]))
        print(f'[file-level/{platform}] reached files={len(par)} screens={len(names)} roots={sorted(set(r[0] for r in roots))}')
        print('  screens:', ', '.join(names))
    else:
        starts = []
        for a in sys.argv[4:]:
            fpath, _, syms = a.partition(':')
            fi = info.get(fpath)
            if fi is None:
                print('  (not in index:', fpath, ')'); continue
            if syms:
                for s in syms.split(','):
                    if s == MOD or s == '*':
                        starts += [(fpath, d) for d in fi.decls] + [(fpath, MOD)]
                    else:
                        if s not in fi.decls: print('  (symbol not found at main:', fpath, s, ')')
                        elif fi.decls[s][2]:
                            print('  (type-only decl skipped:', fpath, s, ')'); continue
                        starts.append((fpath, s))
            else:
                starts += [(fpath, d) for d in fi.decls] + [(fpath, MOD)]
        if platform == 'all':
            per = {}
            for pf in PLATFORMS:
                h, r, pa = walk_sym(starts, pf)
                per[pf] = (sorted(set(x for hh in h for x in screens[hh])), sorted(set(fmt(n) for n in r.values())))
            allnames = sorted(set(x for v in per.values() for x in v[0]))
            print(f'[symbol-level/union-of-platforms] screen-names={len(allnames)}: ' + ', '.join(allnames))
            for pf in PLATFORMS:
                extra = [x for x in allnames if x not in per[pf][0]]
                print(f'   {pf}: {len(per[pf][0])} screens; missing vs union: {extra}; non-screen entries: {per[pf][1]}')
            platform = 'ios'
        hits, roots, par = walk_sym(starts, platform)
        names = sorted(set(x for h in hits for x in screens[h]))
        print(f'[symbol-level/{platform}] reached nodes={len(par)} screen-nodes={len(hits)} screen-names={len(names)}')
        full = os.environ.get('FULL')
        hh = sorted(hits, key=lambda h: len(chain(par, h)))
        print('  screens(hops):', ', '.join(f'{"/".join(sorted(screens[h]))}({len(chain(par,h))-1})' for h in hh))
        for h in (hh if full else hh[:3]):
            c = chain(par, h)
            print(f'  CHAIN {"/".join(sorted(screens[h]))} hops={len(c)-1}: ' + ' <- '.join(fmt(x) for x in c[::-1]))
        seenr = set(); ents = []
        for (label, u), n in sorted(roots.items(), key=lambda kv: len(chain(par, kv[1]))):
            if (label, n) in seenr: continue
            seenr.add((label, n)); ents.append((label, u, n))
        print(f'  NON-SCREEN entries ({len(ents)}):', '; '.join(f'{fmt(n)}[{label[:5]}<-{u[1]}]({len(chain(par,n))})' for label, u, n in ents))
        for label, u, n in (ents if full else ents[:2]):
            c = chain(par, n)
            print(f'  NSCHAIN {label} used-by {u[1]}: ' + ' <- '.join(fmt(x) for x in c[::-1]))
    print(f'  index {t_index:.2f}s, walk {time.time()-t1:.3f}s')
