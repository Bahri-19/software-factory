import json, os, subprocess, sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
FACTORY = os.path.join(os.path.dirname(os.path.dirname(HERE)), "factory")
sys.path.insert(0, FACTORY)

from hooks.protect import verdict  # noqa: E402
import item_manifest  # noqa: E402

ALLOWED = ["shop/**"]
PROTECTED = ["factory/**", ".gitlab-ci.yml", ".claude/**", "**/conftest.py", "conftest.py"]


def ev(path, cwd):
    return {"tool_name": "Edit", "tool_input": {"file_path": path}, "cwd": str(cwd)}


def test_hook_allows_inside_scope(tmp_path):
    assert verdict(ev("shop/app.py", tmp_path), ALLOWED, PROTECTED) is None


@pytest.mark.parametrize("path", ["tests/acceptance/9/test_r1.py", "billing/x.py", "../escape.py", "/etc/passwd"])
def test_hook_refuses_outside_scope(tmp_path, path):
    assert verdict(ev(path, tmp_path), ALLOWED, PROTECTED)


@pytest.mark.parametrize("path", ["factory/lib.py", ".gitlab-ci.yml", ".claude/settings.json", "shop/conftest.py"])
def test_hook_refuses_protected_even_inside_scope(tmp_path, path):
    assert verdict(ev(path, tmp_path), ALLOWED + ["**"], PROTECTED)


def test_hook_exit_code_two(tmp_path):
    env = {**os.environ, "FACTORY_ALLOWED_WRITES": "shop/**", "FACTORY_PROTECTED": "\n".join(PROTECTED)}
    r = subprocess.run([sys.executable, os.path.join(FACTORY, "hooks", "protect.py")],
                       input=json.dumps(ev("factory/lib.py", tmp_path)), capture_output=True, text=True, env=env)
    assert r.returncode == 2 and "protected" in r.stderr


def manifest(tmp_path, monkeypatch, d):
    (tmp_path / "adlc" / "7").mkdir(parents=True)
    (tmp_path / "adlc" / "7" / "manifest.json").write_text(json.dumps(d))
    monkeypatch.chdir(tmp_path)


def test_manifest_with_evidence(tmp_path, monkeypatch):
    manifest(tmp_path, monkeypatch, {"package": "shop", "app": "shop.app:app",
                                     "evidence": [{"goto": "/"}, {"screenshot": "R1"}]})
    assert item_manifest.load("7") == "shop"


@pytest.mark.parametrize("d", [{"package": "factory"}, {"package": "Shop"}, {"package": "shop", "app": "other.app:app"},
                               {"package": "shop", "evidence": [{"goto": "/"}]},
                               {"package": "shop", "app": "shop.app:app", "evidence": [{"rm": "-rf"}]}])
def test_manifest_rejects(tmp_path, monkeypatch, d):
    manifest(tmp_path, monkeypatch, d)
    with pytest.raises(ValueError):
        item_manifest.load("7")


import lib  # noqa: E402


@pytest.mark.parametrize("text,expected", [
    ("Done.\nFLAG_FOR_HUMAN: R2 and R4 contradict", "R2 and R4 contradict"),
    ("Done.\nFLAG_FOR_HUMAN: none", None),
    ("Built T1.\n**FLAG_FOR_HUMAN: n/a**", None),
    ("If blocked I would write FLAG_FOR_HUMAN: x\nAll tasks done.", None),
    ("All good.", None),
    ("Done.\nFLAG_FOR_HUMAN: none. The store takes its own lock", None),
    ("Done.\nFLAG_FOR_HUMAN: No blockers.", None),
    ("Done.\nFLAG_FOR_HUMAN: Notification rule R4 contradicts R2", "Notification rule R4 contradicts R2"),
])
def test_human_flag(text, expected):
    assert lib.human_flag(text) == expected
