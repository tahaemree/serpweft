"""Single writer scheduled watch. Persist only incident codes and the scope digest."""
import json
from pathlib import Path
import sys
from gsc_live import watch, notify_counts

if __name__ == "__main__":
    config, state = map(Path, sys.argv[1:])
    data = json.loads(config.read_text(encoding="utf8"))
    if state.exists():
        data["previous"] = json.loads(state.read_text(encoding="utf8"))
    report = watch(data)
    tmp = state.with_suffix(state.suffix + ".tmp")
    with tmp.open("x", encoding="utf8") as stream:
        json.dump(report, stream)
    try:
        notify_counts(report)
    except Exception:
        tmp.unlink(missing_ok=True)
        sys.exit("Notification failed. State unchanged.")
    tmp.replace(state)
    print(json.dumps(report))
    sys.exit(int(bool(report["new_alerts"])))
