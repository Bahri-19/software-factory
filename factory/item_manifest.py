"""The item manifest says where one ticket's code lives. The specs stage writes adlc/<id>/manifest.json,
and this module validates it, so no stage script ever hard-codes a package name.
{"package": "<name>"} plus, for items with a web page, "app": "<package>.<module>:<attr>" and "evidence": [steps]."""
import json, re

RESERVED = {"factory", "tests", "test", "adlc", "src", "lib", "build", "dist", "holdout", "evidence"}
STEP_KEYS = {"goto", "fill", "click", "expect_text", "screenshot"}


def data(ticket_id):
    path = f"adlc/{ticket_id}/manifest.json"
    try:
        d = json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"{path} is missing") from None
    except json.JSONDecodeError:
        raise ValueError(f"{path} is not valid JSON") from None
    if not isinstance(d, dict):
        raise ValueError(f"{path} must be a JSON object")
    pkg = d.get("package")
    if not isinstance(pkg, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,29}", pkg):
        raise ValueError(f"{path}: 'package' must be 2 to 30 characters of a-z, 0-9 and _, starting with a letter")
    if pkg in RESERVED:
        raise ValueError(f"{path}: package name '{pkg}' is reserved")
    if "app" in d and not re.fullmatch(rf"{pkg}(\.[a-z_][a-z0-9_]*)*:[A-Za-z_]\w*", str(d["app"])):
        raise ValueError(f"{path}: 'app' must look like '{pkg}.module:app' and live inside the package")
    steps = d.get("evidence", [])
    if not isinstance(steps, list) or any(not isinstance(s, dict) or len(s) != 1 or set(s) - STEP_KEYS for s in steps):
        raise ValueError(f"{path}: 'evidence' must be a list of one-key steps: {', '.join(sorted(STEP_KEYS))}")
    if steps and "app" not in d:
        raise ValueError(f"{path}: 'evidence' needs 'app'")
    return d


def load(ticket_id):
    return data(ticket_id)["package"]
