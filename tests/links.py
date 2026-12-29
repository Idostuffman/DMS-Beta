"""Looks whether the links of the help still work. It goes online, so run.py leaves it out: python tests/links.py"""
import concurrent.futures as cf, json, sys, time, urllib.error, urllib.request
from pathlib import Path
F = Path(__file__).resolve().parents[1] / "help" / "problems.json"
def look(url: str) -> tuple[str, str]:
    for wait in (0, 3):
        time.sleep(wait)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 link check"}), timeout=20) as r:
                return url, "" if r.status == 200 else str(r.status)
        except (urllib.error.URLError, OSError) as exc:
            why = str(exc)
    return url, why
def main() -> int:
    items = json.loads(F.read_text(encoding="utf-8"))
    urls = sorted({u for p in items for u in p["links"]})
    with cf.ThreadPoolExecutor(4) as pool:
        dead = [(u, why) for u, why in pool.map(look, urls) if why]
    for u, why in dead:
        print("DEAD", u, why, "in", [p["id"] for p in items if u in p["links"]])
    print(f"{len(urls)} links, {len(dead)} dead")
    return bool(dead)
if __name__ == "__main__":
    sys.exit(main())
