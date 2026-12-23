"""Drive a QEMU VM through its QMP socket: keys, clicks, screenshots.

  qmp.py <socket> <command>...
  key:alt-n   click:853,586 (pixels on a 1280x800 screen)   shot:name
  sleep:5   type:text   typefile:path   quit
"""
import json, socket, subprocess, sys, time

s = socket.socket(socket.AF_UNIX)
s.connect(sys.argv[1])
f = s.makefile("rw")
f.readline()


def cmd(name, **args):
    f.write(json.dumps({"execute": name, "arguments": args}) + "\n")
    f.flush()
    while True:
        r = json.loads(f.readline())
        if "return" in r:
            return r["return"]
        if "error" in r:
            raise SystemExit(f"{name}: {r['error']}")


def keys(combo):
    cmd("send-key", keys=[{"type": "qcode", "data": k} for k in combo.split("-")])
    time.sleep(0.15)


cmd("qmp_capabilities")
for step in sys.argv[2:]:
    op, _, arg = step.partition(":")
    if op == "key":
        keys(arg)
    elif op in ("type", "typefile"):
        for c in open(arg).read().strip() if op == "typefile" else arg:
            keys({".": "dot", " ": "spc", "-": "minus", "/": "slash"}.get(c, "shift-" + c.lower() if c.isupper() else c))
    elif op == "click":
        x, y = (int(v) for v in arg.split(","))
        cmd("input-send-event", events=[
            {"type": "abs", "data": {"axis": "x", "value": x * 32767 // 1280}},
            {"type": "abs", "data": {"axis": "y", "value": y * 32767 // 800}}])
        for down in (True, False):
            time.sleep(0.2)
            cmd("input-send-event", events=[{"type": "btn", "data": {"button": "left", "down": down}}])
    elif op == "shot":
        cmd("screendump", filename="/tmp/s.ppm")
        time.sleep(0.5)
        subprocess.run(["convert", "/tmp/s.ppm", f"shots/{arg}.png"], check=True)
    elif op == "sleep":
        time.sleep(float(arg))
    elif op == "quit":
        cmd("quit")
