#!/usr/bin/env python3
"""Mechanical 'who uses this' walk for the Ice Cubes SwiftUI repo. Regex + indentation only.
usage: ic_walk.py REPO [--types T1,T2] [--members m1,m2] [--max-depth N] [--verbose] [--loose] [--brief]
Reads files only. No repo code is executed.
"""
import os, re, sys, time, collections

REPO = sys.argv[1]
args = sys.argv[2:]
def opt(name, default=None):
    if name in args:
        return args[args.index(name) + 1]
    return default
VERBOSE = '--verbose' in args
BRIEF = '--brief' in args
STRICT = '--loose' not in args
MAXD = int(opt('--max-depth', '12'))

t0 = time.time()
MODS = r'(?:@\w+(?:\([^)]*\))?\s+)*(?:(?:public|private|fileprivate|internal|open|final|indirect|nonisolated|static|mutating|override)\s+)*'
DECL = re.compile(r'^(\s*)' + MODS + r'(struct|class|enum|actor|protocol|extension)\s+([\w.]+)')
FUNC = re.compile(r'^(\s*)' + MODS + r'(func|var|let)\s+(\w+)')
PRESENT = re.compile(r'\.(sheet|fullScreenCover|popover|navigationDestination|inspector)\(')
NAVLINK_DEST = re.compile(r'NavigationLink\(destination:\s*')
NAVLINK_BLOCK = re.compile(r'NavigationLink\s*\{\s*$')
WINDOWGROUP = re.compile(r'WindowGroup\(')

files = {}
for root, dirs, fs in os.walk(REPO):
    dirs[:] = [d for d in dirs if d not in ('.git', '.build', 'Tests') and not d.endswith('Tests')]
    for f in fs:
        if f.endswith('.swift'):
            p = os.path.join(root, f)
            try:
                files[os.path.relpath(p, REPO)] = open(p, encoding='utf-8', errors='replace').read().split('\n')
            except OSError:
                pass

def indent(s):
    return len(s) - len(s.lstrip(' '))

def block_end(lines, i):
    """end line index of block opened at line i (indent-based, swift-format style)"""
    ind = indent(lines[i])
    if not lines[i].rstrip().endswith('{'):
        for k in range(i + 1, min(i + 25, len(lines))):
            if indent(lines[k]) == ind and lines[k].rstrip().endswith('{'):
                i = k
                break
            if lines[k].strip() and indent(lines[k]) < ind:
                break
    for j in range(i + 1, len(lines)):
        s = lines[j]
        if s.strip() == '':
            continue
        if indent(s) <= ind and (s.lstrip().startswith('}') or s.lstrip().startswith(')')):
            return j
        if indent(s) < ind:
            return j - 1
    return len(lines) - 1

decls = collections.defaultdict(list)   # file -> [(start,end,kind,name,indent)]
declared = collections.defaultdict(list)
for path, lines in files.items():
    for i, s in enumerate(lines):
        m = DECL.match(s)
        if m and not s.lstrip().startswith('//'):
            ind, kind, name = len(m.group(1)), m.group(2), m.group(3)
            if not any('{' in lines[k] for k in range(i, min(i + 6, len(lines)))):
                continue
            decls[path].append((i, block_end(lines, i), kind, name, ind))
for path, ds in decls.items():
    for (st, en, kind, name, ind) in ds:
        if kind != 'extension':
            declared[name].append(path)
repo_types = set(declared)
VIEWISH = re.compile(r':[^{]*\b(View|ViewModifier|UIViewRepresentable|UIViewControllerRepresentable|NSViewRepresentable|App|Scene|ToolbarContent|ButtonStyle|LabelStyle|Commands|Widget|PreviewProvider)\b')
view_types = set()
for path, ds in decls.items():
    for (st, en, kind, name, ind) in ds:
        head = ' '.join(files[path][st:st + 3])
        if VIEWISH.search(head.split('{')[0]):
            view_types.add(name.split('.')[-1])

def enclosing(path, line):
    ds = [d for d in decls[path] if d[0] <= line <= d[1]]
    lines = files[path]
    if not ds:
        # top-level code: global func/let
        for i in range(line, -1, -1):
            m = FUNC.match(lines[i])
            if m and len(m.group(1)) == 0:
                return None, m.group(3)
        return None, None
    d = max(ds, key=lambda d: d[4])
    member = None
    for i in range(line, d[0], -1):
        m = FUNC.match(lines[i])
        if m and len(m.group(1)) == d[4] + 2:
            member = m.group(3)
            break
    return d, member

def returns_view(path, line, d):
    lines = files[path]
    for i in range(line, d[0], -1):
        m = FUNC.match(lines[i])
        if m and len(m.group(1)) == d[4] + 2:
            sig = ' '.join(lines[max(i - 2, 0):i + 8])
            return 'some View' in sig or '@ViewBuilder' in sig or 'some Scene' in sig or 'some ToolbarContent' in sig
    return False

markers = collections.defaultdict(list)
def add_case_regions(path, funcname, prefix):
    lines = files.get(path)
    if not lines:
        return
    for i, s in enumerate(lines):
        if re.search(r'func\s+' + funcname + r'\b', s):
            end = block_end(lines, i)
            cur = False
            for j in range(i, end + 1):
                m = re.match(r'\s*case\s+(?:let\s+)?\.(\w+)', lines[j])
                if m:
                    cur = True
                    markers[path].append([j, j, prefix + ':' + m.group(1)])
                elif cur:
                    markers[path][-1][1] = j
ROUTER = 'IceCubesApp/App/Router/AppRegistry.swift'
add_case_regions(ROUTER, 'withAppRouter', 'route')
add_case_regions(ROUTER, 'withSheetDestinations', 'sheet')
add_case_regions('IceCubesApp/App/Tabs/Tabs.swift', 'makeContentView', 'tab')
for path, lines in files.items():
    for i, s in enumerate(lines):
        if s.lstrip().startswith('//'):
            continue
        m = PRESENT.search(s)
        if m and path != ROUTER:
            r = s.rstrip()
            multi = r.endswith('{') or r.endswith('in') or r.endswith('(') or r.endswith(',')
            markers[path].append([i, block_end(lines, i) if multi else i, 'local-' + m.group(1)])
        if NAVLINK_DEST.search(s):
            markers[path].append([i, i, 'local-navlink'])
        if NAVLINK_BLOCK.search(s):
            markers[path].append([i, block_end(lines, i), 'local-navlink'])
        if WINDOWGROUP.search(s):
            markers[path].append([i, block_end(lines, i), 'window'])

def marker_at(path, line):
    best = None
    for st, en, label in markers.get(path, []):
        if st <= line <= en:
            if best is None or (en - st) < (best[1] - best[0]):
                best = (st, en, label)
    return best[2] if best else None

def find_refs(sym, kind):
    short = sym.split('.')[-1]
    pat = re.compile(r'\b' + re.escape(short) + r'\b')
    for path, lines in files.items():
        for i, s in enumerate(lines):
            st = s.lstrip()
            if st.startswith('//') or st.startswith('import '):
                continue
            if pat.search(s):
                yield path, i

skipped = set()
def walk(start_syms):
    seen = set()
    queue = collections.deque((s, k, 0, [s]) for s, k in start_syms)
    screens = {}
    ambiguous = set()
    fan = {}
    while queue:
        sym, kind, depth, chain = queue.popleft()
        if (sym, kind) in seen:
            continue
        seen.add((sym, kind))
        short = sym.split('.')[-1]
        if kind == 'type' and len(declared.get(short, [])) > 1:
            ambiguous.add(short)
        n = 0
        for path, line in find_refs(sym, kind):
            d, member = enclosing(path, line)
            if kind == 'type' and d and d[3].split('.')[-1] == short:
                continue
            if kind == 'member':
                fm = FUNC.match(files[path][line])
                if fm and fm.group(3) == sym:
                    continue  # the declaration itself
            n += 1
            mk = marker_at(path, line)
            if mk:
                if mk.startswith('local-'):
                    label = f'{mk}:{short} (presented from {d[3] if d else path})'
                else:
                    label = mk
                if label not in screens or len(chain) < len(screens[label]) - 1:
                    screens[label] = chain + [label]
                continue
            if depth >= MAXD:
                continue
            if d is None:
                if member:
                    queue.append((member, 'member', depth + 1, chain + [f'global {member}']))
                continue
            name = d[3]
            ext_external = d[2] == 'extension' and name.split('.')[-1] not in repo_types
            sview = kind == 'type' and short in view_types
            uview = name.split('.')[-1] in view_types
            if STRICT and sview and not uview and not ext_external and not returns_view(path, line, d):
                skipped.add((sym, name))
                continue
            if ext_external:
                if member:
                    queue.append((member, 'member', depth + 1, chain + [f'{name}.{member}()']))
            else:
                queue.append((name, 'type', depth + 1, chain + [name]))
        fan[(sym, kind)] = n
    return screens, seen, ambiguous, fan

start = []
if opt('--types'):
    start += [(t, 'type') for t in opt('--types').split(',')]
if opt('--members'):
    start += [(m, 'member') for m in opt('--members').split(',')]
t1 = time.time()
screens, seen, amb, fan = walk(start)
t2 = time.time()
print(f'# index {t1-t0:.2f}s, walk {t2-t1:.2f}s, files {len(files)}, view types {len(view_types)}, symbols visited {len(seen)}')
print(f'# start: {start}')
if amb:
    print('# ambiguous short names (declared >1x):', sorted(amb))
cats = collections.Counter(k.split(':')[0] for k in screens)
print('# screens:', len(screens), dict(cats))
if BRIEF:
    print('  ' + ', '.join(sorted(k.split(' (')[0] for k in screens)))
else:
    for k in sorted(screens, key=lambda k: (len(screens[k]), k)):
        print(f'  [{len(screens[k])-1} hops] {k}  <=  ' + ' -> '.join(screens[k][:-1]))
if skipped:
    print('# view->non-view refs not followed:', sorted(skipped)[:20])
if VERBOSE:
    print('# visited:', sorted(seen))
    print('# fan-in:', sorted(fan.items(), key=lambda x: -x[1])[:15])
