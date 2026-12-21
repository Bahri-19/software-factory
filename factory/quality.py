"""Quality gates for an item package: coverage, mutation score, SAST (bandit) and secret scan (gitleaks).
Every function returns a dict and never raises on a tool failure: {"ok": False, "error": ...}.

Mutation testing uses a small built-in AST mutator instead of mutmut 3: mutmut needs its own project layout
and working directory, while this needs nothing but pytest, runs on a throwaway copy, and is deterministic.
Mutants: comparison flips, +/- and *// swaps, and/or swap, numeric constant +1, Decimal("x") last digit +1,
`return x` -> `return None`. At most 40 mutants, spread evenly over the package.

CLI: python3 factory/quality.py <pkg> <tests_dir>  -> JSON summary on stdout."""
import ast, json, os, re, shutil, subprocess, sys, tempfile, time

PYTEST = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"]
MAX_MUTANTS = 40
_NUMSTR = re.compile(r"^-?\d+(\.\d+)?$")
_CMP_FLIP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
             ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
             ast.In: ast.NotIn, ast.NotIn: ast.In}
_BIN_FLIP = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult}


def _run(cmd, cwd=None, timeout=300, env=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})})


def coverage(pkg, tests_dir):
    try:
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "cov.json")
            r = _run(PYTEST[:-2] + ["-p", "no:cacheprovider", f"--cov={pkg}", f"--cov-report=json:{report}", tests_dir],
                     env={"COVERAGE_FILE": os.path.join(tmp, ".coverage")})
            if not os.path.exists(report):
                return {"ok": False, "error": (r.stdout + r.stderr).strip()[-300:]}
            data = json.load(open(report))
            pct = data["totals"]["percent_covered"]
            dead = sorted(f for f, v in data.get("files", {}).items()
                          if not f.endswith("__init__.py") and v["summary"]["num_statements"] > 0
                          and v["summary"]["covered_lines"] == 0)
            return {"ok": True, "percent": round(pct, 1), "tests_passed": r.returncode == 0, "dead_modules": dead}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _is_decimal_call(parent):
    f = getattr(parent, "func", None)
    return isinstance(parent, ast.Call) and ((isinstance(f, ast.Name) and f.id == "Decimal")
                                              or (isinstance(f, ast.Attribute) and f.attr == "Decimal"))


def _points(tree):
    """Yield (node, field_or_index, kind) for every mutable spot, in a stable order."""
    parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            for i, op in enumerate(node.ops):
                if type(op) in _CMP_FLIP:
                    out.append((node, i, f"compare {type(op).__name__}->{_CMP_FLIP[type(op)].__name__}"))
        elif isinstance(node, ast.BinOp) and type(node.op) in _BIN_FLIP:
            out.append((node, None, f"binop {type(node.op).__name__}->{_BIN_FLIP[type(node.op)].__name__}"))
        elif isinstance(node, ast.BoolOp):
            out.append((node, None, "boolop and<->or"))
        elif isinstance(node, ast.Constant) and type(node.value) in (int, float):
            out.append((node, None, f"constant {node.value!r}+1"))
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str) and _NUMSTR.match(node.value)
              and _is_decimal_call(parents.get(node))):
            out.append((node, None, f"decimal {node.value!r} last digit +1"))
        elif isinstance(node, ast.Return) and node.value is not None and not (
                isinstance(node.value, ast.Constant) and node.value.value is None):
            out.append((node, None, "return x->return None"))
    return sorted(out, key=lambda p: (getattr(p[0], "lineno", 0), getattr(p[0], "col_offset", 0), p[2]))


def _apply(node, idx, kind):
    if isinstance(node, ast.Compare):
        node.ops[idx] = _CMP_FLIP[type(node.ops[idx])]()
    elif isinstance(node, ast.BinOp):
        node.op = _BIN_FLIP[type(node.op)]()
    elif isinstance(node, ast.BoolOp):
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
    elif isinstance(node, ast.Constant) and kind.startswith("decimal"):
        s = node.value
        node.value = s[:-1] + str((int(s[-1]) + 1) % 10)
    elif isinstance(node, ast.Constant):
        node.value = node.value + 1
    elif isinstance(node, ast.Return):
        node.value = ast.Constant(None)


def _imported_top_packages(tests_dir):
    names = set()
    for root, _, files in os.walk(tests_dir):
        for f in files:
            if f.endswith(".py"):
                try:
                    tree = ast.parse(open(os.path.join(root, f), encoding="utf-8").read())
                except SyntaxError:
                    continue
                for n in ast.walk(tree):
                    if isinstance(n, ast.Import):
                        names.update(a.name.split(".")[0] for a in n.names)
                    elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                        names.add(n.module.split(".")[0])
    return {n for n in names if os.path.isdir(n) or os.path.isfile(n + ".py")}


def _copy_tree(dst, pkg, tests_dir):
    ignore = shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc")
    for name in {pkg} | _imported_top_packages(tests_dir):
        if os.path.isdir(name):
            shutil.copytree(name, os.path.join(dst, name), ignore=ignore)
        else:
            shutil.copy2(name + ".py", dst)
    shutil.copytree(tests_dir, os.path.join(dst, tests_dir), ignore=ignore)
    for conf in ("conftest.py", "pytest.ini", "pyproject.toml", "setup.cfg", os.path.join("tests", "conftest.py")):
        if os.path.isfile(conf):
            os.makedirs(os.path.dirname(os.path.join(dst, conf)) or dst, exist_ok=True)
            shutil.copy2(conf, os.path.join(dst, conf))


def mutation(pkg, tests_dir, timeout_s=600):
    started = time.time()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            _copy_tree(tmp, pkg, tests_dir)
            base = _run(PYTEST + [tests_dir], cwd=tmp, timeout=300)
            if base.returncode != 0:
                return {"ok": False, "error": "baseline tests are not green, mutation score is meaningless"}
            candidates = []
            for root, _, files in sorted(os.walk(os.path.join(tmp, pkg))):
                for f in sorted(files):
                    if f.endswith(".py"):
                        path = os.path.join(root, f)
                        n = len(_points(ast.parse(open(path, encoding="utf-8").read())))
                        candidates += [(path, i) for i in range(n)]
            if not candidates:
                return {"ok": False, "error": f"no mutable code found in {pkg}"}
            step = max(1, len(candidates) / MAX_MUTANTS)
            chosen = [candidates[int(i * step)] for i in range(min(MAX_MUTANTS, len(candidates)))]
            killed = survived = timeouts = 0
            survivors, partial = [], False
            for path, i in chosen:
                if time.time() - started > timeout_s:
                    partial = True
                    break
                original = open(path, encoding="utf-8").read()
                tree = ast.parse(original)
                node, idx, kind = _points(tree)[i]
                _apply(node, idx, kind)
                try:
                    open(path, "w", encoding="utf-8").write(ast.unparse(tree))
                    try:
                        r = _run(PYTEST + [tests_dir], cwd=tmp, timeout=60)
                        if r.returncode == 0:
                            survived += 1
                            survivors.append(f"{os.path.relpath(path, tmp)}:{getattr(node, 'lineno', '?')} {kind}")
                        else:
                            killed += 1
                    except subprocess.TimeoutExpired:
                        killed += 1
                        timeouts += 1
                finally:
                    open(path, "w", encoding="utf-8").write(original)
            total = killed + survived
            return {"ok": True, "tool": "builtin-ast", "killed": killed, "survived": survived, "timeout": timeouts,
                    "score": round(killed / total, 3) if total else 0.0, "mutants_total": len(candidates),
                    "mutants_run": total, "partial": partial, "survivors": survivors[:20],
                    "seconds": round(time.time() - started, 1)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def bandit(pkg):
    try:
        r = _run(["bandit", "-r", pkg, "-f", "json", "-q"])
        data = json.loads(r.stdout or "{}")
        results = data.get("results", [])
        sev = lambda s: sum(1 for x in results if x.get("issue_severity") == s)
        return {"ok": True, "high": sev("HIGH"), "medium": sev("MEDIUM"), "low": sev("LOW"),
                "findings": [f"{x['filename']}:{x['line_number']} {x['test_id']} {x['issue_severity']} {x['issue_text']}"
                             for x in results if x.get("issue_severity") in ("HIGH", "MEDIUM")][:20]}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def gitleaks(path):
    try:
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "leaks.json")
            r = _run(["gitleaks", "dir", path, "--no-banner", "--redact", "--report-format", "json",
                      "--report-path", report, "--exit-code", "0"])
            if not os.path.exists(report):
                return {"ok": False, "error": (r.stdout + r.stderr).strip()[-300:]}
            leaks = json.load(open(report)) or []
            return {"ok": True, "leaks": len(leaks),
                    "findings": [f"{x.get('File')}:{x.get('StartLine')} {x.get('RuleID')}" for x in leaks][:20]}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: quality.py <pkg> <tests_dir>")
    pkg, tests_dir = sys.argv[1].rstrip("/"), sys.argv[2].rstrip("/")
    print(json.dumps({"package": pkg, "tests": tests_dir, "coverage": coverage(pkg, tests_dir),
                      "mutation": mutation(pkg, tests_dir), "bandit": bandit(pkg), "gitleaks": gitleaks(pkg)},
                     indent=2))


if __name__ == "__main__":
    main()
