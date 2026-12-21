"""Self-tests for factory/quality.py and factory/evidence.py. Run inside factory-base:2026.12-v2."""
import importlib.util, json, os, shutil, subprocess, sys, textwrap
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "factory"))
import quality  # noqa: E402


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(textwrap.dedent(text))


def mini_item(tmp_path, test_body):
    write(tmp_path, "calc/__init__.py", "")
    write(tmp_path, "calc/core.py", """
        def capped(total, amount, cap=300):
            if total + amount > cap:
                return False
            return True
    """)
    write(tmp_path, "tests/acceptance/9/test_r1_cap.py", "from calc.core import capped\n" + textwrap.dedent(test_body))


def test_mutation_scores_strong_tests_high(tmp_path, monkeypatch):
    mini_item(tmp_path, """
        def test_r1_cap():
            assert capped(299, 1) is True
            assert capped(300, 0) is True
            assert capped(300, 1) is False
            assert capped(0, 1, cap=0) is False
    """)
    monkeypatch.chdir(tmp_path)
    r = quality.mutation("calc", "tests/acceptance/9")
    assert r["ok"], r
    assert r["score"] >= 0.8, r


def test_mutation_scores_weak_tests_low(tmp_path, monkeypatch):
    mini_item(tmp_path, """
        def test_r1_cap():
            assert capped(1, 1) in (True, False)
    """)
    monkeypatch.chdir(tmp_path)
    r = quality.mutation("calc", "tests/acceptance/9")
    assert r["ok"], r
    assert r["score"] < 0.5, r
    assert r["survivors"]


def test_mutation_refuses_red_baseline(tmp_path, monkeypatch):
    mini_item(tmp_path, "def test_r1_cap():\n    assert capped(300, 1) is True\n")
    monkeypatch.chdir(tmp_path)
    assert quality.mutation("calc", "tests/acceptance/9")["ok"] is False


def test_coverage_and_bandit_on_mini_item(tmp_path, monkeypatch):
    mini_item(tmp_path, "def test_r1_cap():\n    assert capped(300, 1) is False\n")
    monkeypatch.chdir(tmp_path)
    cov = quality.coverage("calc", "tests/acceptance/9")
    assert cov["ok"] and 0 < cov["percent"] <= 100, cov
    b = quality.bandit("calc")
    assert b["ok"] and b["high"] == 0, b


def test_bandit_flags_shell_injection(tmp_path, monkeypatch):
    write(tmp_path, "bad/__init__.py", "import subprocess\n\ndef run(cmd):\n    return subprocess.call(cmd, shell=True)\n")
    monkeypatch.chdir(tmp_path)
    b = quality.bandit("bad")
    assert b["ok"] and b["high"] + b["medium"] >= 1, b


@pytest.mark.skipif(shutil.which("gitleaks") is None, reason="gitleaks binary not installed on this host")
def test_gitleaks_finds_a_planted_key(tmp_path):
    fake = "AKIA" + "Z7Q2LXHN4RPW6TYB"       # split so the repo itself never holds a key-shaped literal
    write(tmp_path, "leaky/config.py", f'aws_access_key_id = "{fake}"\n')
    g = quality.gitleaks(str(tmp_path / "leaky"))
    assert g["ok"] and g["leaks"] >= 1, g


ITEMS = os.path.join(REPO, "examples") if os.path.isdir(os.path.join(REPO, "examples", "billshock")) else REPO


@pytest.mark.skipif(not os.path.isdir(os.path.join(ITEMS, "billshock")), reason="item 1 not in this checkout")
def test_quality_on_item_1(monkeypatch):
    monkeypatch.chdir(ITEMS)
    cov = quality.coverage("billshock", "tests/acceptance/1")
    assert cov["ok"] and cov["percent"] >= 80, cov
    assert quality.bandit("billshock")["high"] == 0


@pytest.mark.skipif(importlib.util.find_spec("playwright") is None, reason="playwright not installed on this host")
def test_evidence_screenshots_a_tiny_app(tmp_path):
    write(tmp_path, "demo/__init__.py", "")
    write(tmp_path, "demo/app.py", """
        from fastapi import FastAPI, Form
        from fastapi.responses import HTMLResponse
        app = FastAPI()
        PAGE = '<form method="post" action="/greet"><input id="name" name="name"><button id="go">Go</button></form>'
        @app.get("/", response_class=HTMLResponse)
        def home():
            return PAGE
        @app.post("/greet", response_class=HTMLResponse)
        def greet(name: str = Form(...)):
            return f"<p>Hello {name}</p>"
    """)
    write(tmp_path, "adlc/9/manifest.json", json.dumps({
        "package": "demo", "app": "demo.app:app",
        "evidence": [{"goto": "/"}, {"screenshot": "R1"},
                     {"fill": ["#name", "Aisha"]}, {"click": "#go"}, {"expect_text": "Hello Aisha"}, {"screenshot": "R2"},
                     {"expect_text": "never on the page"}, {"screenshot": "R3"}]}))
    r = subprocess.run([sys.executable, os.path.join(REPO, "factory", "evidence.py"), "9", "out"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=120)
    results = {x["rid"]: x for x in json.load(open(tmp_path / "out" / "evidence.json"))}
    assert r.returncode == 1, r.stdout + r.stderr             # R3 must fail
    assert results["R1"]["ok"] and results["R2"]["ok"], results
    assert not results["R3"]["ok"] and "never on the page" in results["R3"]["error"]
    assert all(os.path.getsize(tmp_path / "out" / f"{rid}.png") > 1000 for rid in ("R1", "R2", "R3"))


def test_evidence_noop_without_app(tmp_path):
    write(tmp_path, "adlc/9/manifest.json", json.dumps({"package": "demo"}))
    r = subprocess.run([sys.executable, os.path.join(REPO, "factory", "evidence.py"), "9", "out"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "no UI evidence" in r.stdout


def test_coverage_reports_dead_modules(tmp_path, monkeypatch):
    pkg = tmp_path / "shopx"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "core.py").write_text("def add(a, b):\n    return a + b\n")
    (pkg / "cheat.py").write_text("def parse(x):\n    return {'1.00': 1}[x]\n")
    tests = tmp_path / "t"
    tests.mkdir()
    (tests / "test_r1_add.py").write_text("from shopx.core import add\n\n\ndef test_r1_add():\n    assert add(1, 2) == 3\n")
    monkeypatch.chdir(tmp_path)
    r = quality.coverage("shopx", "t")
    assert r["ok"] and [os.path.basename(f) for f in r["dead_modules"]] == ["cheat.py"]
