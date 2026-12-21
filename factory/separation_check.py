"""The factory is reusable only if it never names an item. Fails when any factory file mentions a package that an
item manifest declares."""
import glob, json, os, re, sys

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.dirname(here)
items = set()
for m in glob.glob(os.path.join(root, "adlc", "*", "manifest.json")) + \
        glob.glob(os.path.join(root, "examples", "**", "adlc", "*", "manifest.json"), recursive=True):
    try:
        items.add(json.load(open(m))["package"])
    except (OSError, ValueError, KeyError):
        pass
hits = []
for f in glob.glob(os.path.join(here, "**", "*"), recursive=True) + [os.path.join(root, ".gitlab-ci.yml")]:
    if os.path.isfile(f) and not f.endswith((".png", ".pyc")):
        text = open(f, encoding="utf-8", errors="ignore").read()
        hits += [f"{os.path.relpath(f, root)} names item package '{p}'" for p in items
                 if re.search(rf"\b{re.escape(p)}\b", text)]
print("\n".join(hits) or f"factory is item-agnostic ({len(items)} item package(s) checked)")
sys.exit(1 if hits else 0)
