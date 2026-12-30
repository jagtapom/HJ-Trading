import json
from datetime import datetime
from pathlib import Path

PATH = "logs/audit.jsonl"       # tests point this at a temporary folder


def log(event, path=None, **details):
    path = Path(path or PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"time": datetime.now().isoformat(), "event": event, **details}, default=str) + "\n")


def read(path=None, last=500):
    path = Path(path or PATH)
    if not path.exists(): return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines()[-last:]:
        try: rows.append(json.loads(line))
        except json.JSONDecodeError: rows.append({"event": "unreadable_line", "text": line[:200]})
    return rows
