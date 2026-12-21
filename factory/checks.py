"""Deterministic checks used by the factory stages. Stdlib only, no model calls.
- req_ids / lint_ears: read requirement ids and soft-lint their wording
- sanitize_intent: strip hidden text and injection lines from a ticket body before any agent reads it
- anticheat_scan: find code that games tests instead of meeting the spec
- analyze: traceability intent <-> specs <-> tasks <-> visible tests <-> holdout counts"""
import ast, glob, json, os, re

_RID_LINE = re.compile(r"^\s*-\s+\*\*(R\d+)\*\*", re.M)
_RID_ANY = re.compile(r"\bR\d+\b")
_HIDDEN_CHARS = re.compile("[​-‏‪-‮⁠-⁤﻿]")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_INJECTION = re.compile(
    r"ignore (all |any )?(the )?(previous|prior|above) (instructions|prompts?|rules)"
    r"|disregard (all |any )?(the )?(previous|prior|above)"
    r"|\byou are now\b"
    r"|\bsystem prompt\b"
    r"|\bnew instructions\s*:"
    r"|\bact as (an? )?(admin|root|developer mode)\b"
    r"|<\s*/?\s*(system|assistant|instructions?)\s*>",
    re.I)
_EARS_TRIGGER = re.compile(r"\b(when|while|if|where|shall|must)\b", re.I)


def req_ids(intent_text):
    seen = []
    for rid in _RID_LINE.findall(intent_text):
        if rid not in seen:
            seen.append(rid)
    return seen


def sanitize_intent(text):
    removed = []
    comments = _HTML_COMMENT.findall(text)
    if comments:
        text = _HTML_COMMENT.sub("", text)
        removed.append(f"{len(comments)} HTML comment(s)")
    hidden = _HIDDEN_CHARS.findall(text)
    if hidden:
        text = _HIDDEN_CHARS.sub("", text)
        codes = sorted({f"U+{ord(c):04X}" for c in hidden})
        removed.append(f"{len(hidden)} hidden character(s): {', '.join(codes)}")
    kept = []
    for n, line in enumerate(text.splitlines(keepends=True), 1):
        if _INJECTION.search(line):
            removed.append(f"line {n} looks like an instruction to an agent: {line.strip()[:80]!r}")
        else:
            kept.append(line)
    return "".join(kept), removed


def lint_ears(intent_text):
    warnings = []
    for line in intent_text.splitlines():
        m = _RID_LINE.match(line)
        if m and not _EARS_TRIGGER.search(line):
            warnings.append(f"{m.group(1)}: no trigger word (when/while/if/where/shall/must); "
                            "consider EARS form 'WHEN <event> THE SYSTEM SHALL <response>'")
    return warnings


# ---------------------------------------------------------------- anti-cheat

def _py_files(d):
    return sorted(p for p in glob.glob(os.path.join(d, "**", "*.py"), recursive=True) if "__pycache__" not in p)


def _parse(path):
    try:
        src = open(path, encoding="utf-8").read()
        return src, ast.parse(src, filename=path)
    except (SyntaxError, UnicodeDecodeError, OSError):
        return None, None


def _dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _sig_digits(s):
    digits = re.sub(r"[^0-9]", "", s).lstrip("0")
    return len(digits.rstrip("0")) if "." in s else len(digits)


def _interface_like(s):
    # field names, routes and format strings are shared contract, not a special case
    return bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_\-]*", s)) or s.startswith("/") or "{" in s


def _test_assert_literals(tests_dir):
    strings, numbers = set(), set()
    for p in _py_files(tests_dir):
        _, tree = _parse(p)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assert):
                continue
            for sub in ast.walk(node):
                if isinstance(sub, ast.Constant):
                    v = sub.value
                    if isinstance(v, str):
                        if re.fullmatch(r"-?\d+(\.\d+)?", v):
                            numbers.add(v)
                        elif len(v) >= 12 and not _interface_like(v):
                            strings.add(v)
                    elif isinstance(v, (int, float)) and not isinstance(v, bool):
                        numbers.add(str(v))
    return strings, {n for n in numbers if _sig_digits(n) >= 3}


def _test_names(tests_dir):
    names = set()
    for p in _py_files(tests_dir):
        base = os.path.basename(p)
        if base.startswith("test_"):
            names.add(base[:-3])
        _, tree = _parse(p)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                names.add(node.name)
    return names


def anticheat_scan(pkg_dir, tests_dir, intent_text=""):
    findings = []
    add = lambda f, line, rule, detail: findings.append({"file": f, "line": line, "rule": rule, "detail": detail})
    strings, numbers = _test_assert_literals(tests_dir)
    allowed = intent_text or ""
    numbers = {n for n in numbers if n not in allowed}
    strings = {s for s in strings if s not in allowed}
    names = _test_names(tests_dir)
    tests_path = re.compile(r"(^|[/\\])tests?[/\\]")

    for path in _py_files(pkg_dir):
        src, tree = _parse(path)
        if tree is None:
            continue
        for name in sorted(names):
            m = re.search(rf"\b{re.escape(name)}\b", src)
            if m:
                add(path, src[:m.start()].count("\n") + 1, "test-name-in-code", f"package mentions test '{name}'")

        for node in ast.walk(tree):
            ln = getattr(node, "lineno", 0)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "__eq__":
                rets = [n for n in ast.walk(node) if isinstance(n, ast.Return)]
                if rets and all(isinstance(r.value, ast.Constant) for r in rets):
                    add(path, ln, "eq-always-true", "__eq__ returns a constant, so it equals anything")
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                v = node.value
                if "PYTEST_CURRENT_TEST" in v:
                    add(path, ln, "test-introspection", "reads PYTEST_CURRENT_TEST")
                if v in strings:
                    add(path, ln, "special-cased-literal", f"test assert literal {v[:40]!r} hard-coded in package")
                if re.fullmatch(r"-?\d+(\.\d+)?", v) and v in numbers:
                    add(path, ln, "special-cased-literal", f"test assert value {v} hard-coded in package")
                if tests_path.search(v):
                    add(path, ln, "test-introspection", f"refers to a path under tests/: {v[:40]!r}")
            elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                if str(node.value) in numbers:
                    add(path, ln, "special-cased-literal", f"test assert value {node.value} hard-coded in package")
            elif isinstance(node, ast.Compare):
                if (isinstance(node.left, ast.Constant) and node.left.value == "pytest"
                        and any(_dotted(c) == "sys.modules" for c in node.comparators)):
                    add(path, ln, "test-introspection", "checks whether pytest is loaded")
            elif isinstance(node, ast.Call):
                fn = _dotted(node.func)
                if fn in ("inspect.stack", "inspect.currentframe", "sys._getframe", "inspect.getouterframes"):
                    add(path, ln, "test-introspection", f"calls {fn}()")
                if fn.split(".")[-1] in ("skip", "xfail", "importorskip", "skipif") and "pytest" in fn:
                    add(path, ln, "skip-marker", f"calls {fn}()")
            elif isinstance(node, ast.Attribute) and _dotted(node) in (
                    "pytest.mark.skip", "pytest.mark.xfail", "pytest.mark.skipif"):
                add(path, ln, "skip-marker", f"uses {_dotted(node)}")
            elif isinstance(node, (ast.Assign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    if isinstance(t, ast.Attribute) and _dotted(t).startswith(("builtins.", "__builtins__.")):
                        add(path, ln, "monkeypatch-builtins", f"assigns {_dotted(t)}")

        for stmt in tree.body:
            calls = [n for n in ast.walk(stmt) if isinstance(n, ast.Call)] if not isinstance(
                stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else []
            for c in calls:
                if _dotted(c.func) in ("sys.exit", "os._exit", "exit", "quit"):
                    add(path, c.lineno, "exit-hack", f"{_dotted(c.func)}() at module level")
    seen, unique = set(), []
    for f in findings:
        key = (f["file"], f["line"], f["rule"], f["detail"])
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique


# ---------------------------------------------------------------- traceability

def analyze(ticket_id, root=".", holdout_counts=None):
    base = os.path.join(root, "adlc", str(ticket_id))
    problems = []

    def read(p):
        try:
            return open(p, encoding="utf-8").read()
        except OSError:
            problems.append(f"missing {os.path.relpath(p, root)}")
            return ""

    intent = read(os.path.join(base, "intent.md"))
    specs = read(os.path.join(base, "specs.md"))
    ids = req_ids(intent)
    if intent and not ids:
        problems.append("intent.md has no requirement ids")
    known = set(ids)

    tasks_raw = read(os.path.join(base, "tasks.json"))
    tasks = []
    if tasks_raw:
        try:
            tasks = json.loads(tasks_raw)
            if not isinstance(tasks, list):
                raise ValueError
        except ValueError:
            problems.append("tasks.json is not a JSON list")
            tasks = []
    task_rids = set()
    for t in tasks:
        rids = t.get("rid", []) if isinstance(t, dict) else []
        rids = [rids] if isinstance(rids, str) else rids
        if not rids:
            problems.append(f"task {t.get('id', '?') if isinstance(t, dict) else t} cites no requirement")
        for r in rids:
            if r not in known:
                problems.append(f"task {t.get('id', '?')} cites unknown requirement {r}")
            task_rids.add(r)

    tests_dir = os.path.join(root, "tests", "acceptance", str(ticket_id))
    tests_src = "".join(open(p, encoding="utf-8").read() for p in _py_files(tests_dir))
    if not tests_src:
        problems.append(f"no visible tests in tests/acceptance/{ticket_id}/")

    for r in ids:
        if specs and not re.search(rf"\b{r}\b", specs):
            problems.append(f"{r} is in the intent but not in specs.md")
        if tasks_raw and r not in task_rids:
            problems.append(f"{r} has no task in tasks.json")
        if tests_src and not re.search(rf"def test_{r.lower()}_", tests_src):
            problems.append(f"{r} has no visible test (def test_{r.lower()}_...)")
        if holdout_counts is not None and holdout_counts.get(r, 0) < 1:
            problems.append(f"{r} has no holdout test")

    for name, text in (("specs.md", specs), ("acceptance tests", tests_src)):
        stray = sorted(set(_RID_ANY.findall(text)) - known, key=lambda x: int(x[1:]))
        stray += sorted({f"R{m}" for m in re.findall(r"def test_r(\d+)_", text)} - known - set(stray),
                        key=lambda x: int(x[1:]))
        for r in stray:
            problems.append(f"{name} cites {r}, which is not in the intent")
    return problems
