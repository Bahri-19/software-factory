"""UI evidence: screenshots per requirement id, taken in headless Chromium against the item's running app.
Usage: python3 factory/evidence.py <ticket_id> <out_dir>   (run from the ticket checkout root)

adlc/<id>/manifest.json may carry:
  "app":      "<module>:<attr>" for uvicorn, e.g. "console.app:app"
  "evidence": ordered steps, each a one-key object:
      {"goto": "/path"}  {"fill": ["<css>", "<value>"]}  {"click": "<css>"}
      {"expect_text": "<text>"}  {"screenshot": "R1"}
A screenshot step closes a group: the group is ok when every step since the previous screenshot succeeded.
After a failed step the rest of the group is skipped, but the screenshot is still taken for diagnosis.
Writes <out_dir>/<rid>.png and <out_dir>/evidence.json [{rid, file, ok, error}]. Exit 1 if any group failed."""
import json, os, socket, subprocess, sys, time, urllib.error, urllib.request

STEP_TIMEOUT_MS = 5000


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_up(url, seconds=20):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url, timeout=2)
            return True
        except urllib.error.HTTPError:
            return True
        except Exception:
            time.sleep(0.3)
    return False


def run_steps(base, steps, out_dir):
    from playwright.sync_api import sync_playwright
    results, error = [], None
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.set_default_timeout(STEP_TIMEOUT_MS)
        for step in steps:
            (kind, arg), = step.items()
            if kind == "screenshot":
                path = os.path.join(out_dir, f"{arg}.png")
                try:
                    page.screenshot(path=path, full_page=True)
                except Exception as e:
                    error = error or f"screenshot: {e}"
                results.append({"rid": arg, "file": path if os.path.exists(path) else None,
                                "ok": error is None, "error": error})
                error = None
                continue
            if error:
                continue
            try:
                if kind == "goto":
                    page.goto(base + arg)
                elif kind == "fill":
                    page.fill(arg[0], str(arg[1]))
                elif kind == "click":
                    page.click(arg)
                elif kind == "expect_text":
                    page.get_by_text(arg).first.wait_for()
                else:
                    raise ValueError(f"unknown step '{kind}'")
            except Exception as e:
                error = f"{kind} {arg!r}: {str(e).splitlines()[0][:200]}"
        browser.close()
    return results


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: evidence.py <ticket_id> <out_dir>")
    ticket, out_dir = sys.argv[1], sys.argv[2]
    manifest = json.load(open(f"adlc/{ticket}/manifest.json", encoding="utf-8"))
    app, steps = manifest.get("app"), manifest.get("evidence") or []
    if not app or not steps:
        print("no UI evidence for this item")
        return 0
    os.makedirs(out_dir, exist_ok=True)
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", app, "--host", "127.0.0.1", "--port", str(port)],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        if not wait_up(base + "/"):
            server.kill()
            log = server.communicate(timeout=5)[0][-500:]
            results = [{"rid": s["screenshot"], "file": None, "ok": False, "error": f"app did not start: {log}"}
                       for s in steps if "screenshot" in s]
        else:
            results = run_steps(base, steps, out_dir)
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
    json.dump(results, open(os.path.join(out_dir, "evidence.json"), "w"), indent=2)
    for r in results:
        print(f"evidence {r['rid']}: {'ok' if r['ok'] else 'FAILED ' + str(r['error'])}")
    return 0 if results and all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
