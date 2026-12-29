#!/usr/bin/env python3
"""Persistent tutorial-completion state for the Strinova local server.

The state is a small JSON file shared by every dirsrv instance and by the
on-device Lua shim (via a SaveGame-adjacent marker file).  The same module is
both a library used by ``dirsrv.py`` and a CLI:

    python3 tools/tutorial_state.py status
    python3 tools/tutorial_state.py done        # save completion + release gate
    python3 tools/tutorial_state.py play        # release gate without saving
    python3 tools/tutorial_state.py reset       # forget completion

Environment overrides
---------------------
TUTORIAL_STATE    path of the JSON state file
TUTORIAL_CONFIRM  path of the one-shot confirmation file

The confirmation file is a tiny mailbox: dirsrv polls it, consumes it, and
then deletes it.  Writing it by hand is supported too::

    echo done > work/tmp/tutorial_confirm
    echo play > work/tmp/tutorial_confirm
"""
import json
import os
import tempfile
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_DIR = os.path.normpath(os.path.join(_HERE, "..", "work", "tmp"))

DONE_WORDS = {"done", "confirm", "confirmed", "complete", "completed",
              "yes", "y", "ok", "1", "save"}
PLAY_WORDS = {"play", "continue", "go", "allow", "skip-now", "not-yet",
              "retry"}

_lock = threading.RLock()


def state_path():
    return os.environ.get("TUTORIAL_STATE") or os.path.join(
        _DEFAULT_DIR, "tutorial_state.json")


def confirm_path():
    return os.environ.get("TUTORIAL_CONFIRM") or os.path.join(
        _DEFAULT_DIR, "tutorial_confirm")


def _empty():
    return {
        "completed": False,
        "completed_at": None,
        "completed_source": None,
        "gate": None,
        "history": [],
    }


def _read():
    path = state_path()
    try:
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return _empty()
    base = _empty()
    if isinstance(data, dict):
        for key in list(base):
            if key in data:
                base[key] = data[key]
    if not isinstance(base.get("history"), list):
        base["history"] = []
    return base


def _write(data):
    path = state_path()
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tutorial_state.", dir=folder)
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def load():
    with _lock:
        return _read()


def is_completed():
    with _lock:
        return bool(_read().get("completed"))


def mark_completed(source="manual"):
    with _lock:
        data = _read()
        now = time.time()
        already = bool(data.get("completed"))
        data["completed"] = True
        if not already or not data.get("completed_at"):
            data["completed_at"] = now
        data["completed_source"] = source
        data["gate"] = None
        history = data.setdefault("history", [])
        history.append({"event": "completed", "source": source, "at": now})
        del history[:-50]
        _write(data)
        return data


def reset(source="manual"):
    with _lock:
        data = _empty()
        data["history"] = [{"event": "reset", "source": source,
                            "at": time.time()}]
        _write(data)
        return data


def set_gate(kind, **info):
    with _lock:
        data = _read()
        gate = dict(info)
        gate["kind"] = kind
        gate["at"] = time.time()
        data["gate"] = gate
        _write(data)
        return gate


def clear_gate():
    with _lock:
        data = _read()
        if data.get("gate") is not None:
            data["gate"] = None
            _write(data)


def write_confirm(token):
    """Publish a one-shot answer for the server gate."""
    token = (token or "").strip().lower()
    path = confirm_path()
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tutorial_confirm.", dir=folder)
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(token + "\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return path


def take_confirm():
    """Consume the one-shot answer, if any.  Returns lower-case text."""
    path = confirm_path()
    try:
        with open(path) as fh:
            token = fh.read().strip().lower()
    except OSError:
        return None
    try:
        os.unlink(path)
    except OSError:
        pass
    return token or None


def _status_text():
    data = load()
    if data.get("completed"):
        when = data.get("completed_at")
        if when:
            when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(when))
        text = "TUTORIAL: COMPLETE"
        if when:
            text += " (saved %s, source=%s)" % (
                when, data.get("completed_source"))
    else:
        text = "TUTORIAL: not completed"
    gate = data.get("gate")
    if gate:
        text += "\n  pending gate: %s" % gate.get("kind", "?")
    text += "\n  state file : %s" % state_path()
    text += "\n  confirm    : %s" % confirm_path()
    return text


def main(argv=None):
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = (argv[0] if argv else "status").lower()

    if cmd in ("status", "show"):
        print(_status_text())
        return 0

    if cmd in ("done", "confirm", "complete"):
        source = argv[1] if len(argv) > 1 else "cli"
        data = mark_completed("cli:%s" % source)
        write_confirm("done")
        print("TUTORIAL: marked COMPLETE (source=%s)" % data["completed_source"])
        print("  released any pending tutorial gate")
        print("  state file: %s" % state_path())
        return 0

    if cmd in ("play", "continue", "release"):
        write_confirm("play")
        print("TUTORIAL: gate released without saving completion")
        return 0

    if cmd in ("reset", "clear", "forget"):
        reset("cli")
        # also drop a stale answer so it cannot fire unexpectedly
        try:
            os.unlink(confirm_path())
        except OSError:
            pass
        print("TUTORIAL: completion cleared")
        return 0

    if cmd in ("wait", "watch"):
        print("waiting for a gate... (Ctrl-C to stop)")
        while True:
            data = load()
            if data.get("gate"):
                print("gate: %s" % data["gate"].get("kind"))
                while load().get("gate"):
                    time.sleep(0.5)
                print("gate released; completed=%s" % is_completed())
            time.sleep(0.5)

    print("usage: tutorial_state.py [status|done|play|reset|wait]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
