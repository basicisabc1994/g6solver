"""Compare assert / pytest.raises nodes of each changed test file between two revisions, string constants masked."""
import ast, subprocess, sys
ROOT = sys.argv[1]
old, new = sys.argv[2], sys.argv[3]
files = subprocess.check_output(['git', 'diff', '--name-only', old, new, '--', 'tests'], cwd=ROOT, text=True).split()
files = [f for f in files if f.endswith('.py') and 'migration' not in f and '_review_certk_fu2' not in f]


class Mask(ast.NodeTransformer):
    def visit_Constant(self, node):
        if isinstance(node.value, (str, bytes)):
            return ast.copy_location(ast.Constant('S'), node)
        return node

    def visit_JoinedStr(self, node):
        return ast.copy_location(ast.Constant('S'), node)


def nodes(src):
    tree = Mask().visit(ast.parse(src.lstrip('\ufeff')))
    out = []
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef,)):
            for n in ast.walk(fn):
                if isinstance(n, ast.Assert):
                    out.append((fn.name, ast.unparse(n)))
                elif isinstance(n, ast.With) and any('raises' in ast.unparse(i.context_expr) for i in n.items):
                    out.append((fn.name, ast.unparse(n.items[0].context_expr)))
                elif isinstance(n, ast.Call) and 'xfail' in ast.unparse(n.func) or (isinstance(n, ast.Call) and 'skip' in ast.unparse(n.func)):
                    out.append((fn.name, ast.unparse(n)))
    return out


for f in files:
    try:
        a = subprocess.check_output(['git', 'show', f'{old}:{f}'], cwd=ROOT, text=True, encoding='utf-8')
    except subprocess.CalledProcessError:
        print('NEW FILE', f)
        continue
    b = subprocess.check_output(['git', 'show', f'{new}:{f}'], cwd=ROOT, text=True, encoding='utf-8')
    na, nb = nodes(a), nodes(b)
    if na == nb:
        print('SAME', f, len(na))
        continue
    print('DIFF', f)
    sa, sb = set(na), set(nb)
    for x in na:
        if x not in sb:
            print('   -', x[0], '|', x[1][:300])
    for x in nb:
        if x not in sa:
            print('   +', x[0], '|', x[1][:300])

