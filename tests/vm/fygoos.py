"""Drive a real FygoOS in the test VM through its web page, as a user would.

  fygoos.py setup            first start: throwaway administrator, 30-day trial
  fygoos.py volume           create the storage volume
  fygoos.py minimum <manifest> <ui config> <new.fpk>
                             install the app on this older FygoOS, which must
                             be the os_min_version of the manifest
  fygoos.py update           update FygoOS to its latest version
  fygoos.py app <manifest> <ui config> <new.fpk> [previous.fpk]
                             install, upgrade, open, uninstall and check an app,
                             then uninstall it with its data deleted
  fygoos.py docker           run by minimum and app, see docker_look()

Reads the password of the VM from ./password. Every screen goes to shots/, the
README images to shots/readme/.
"""
import base64
import json
import os
import re
import secrets
import shlex
import signal
import subprocess
import sys
import time
from playwright.sync_api import TimeoutError, sync_playwright

URL = "http://127.0.0.1:5666/"
password = open("password").read().strip()
fails = []
csp = []
count = 0


def ssh(command):
    """Run a command as root in the VM and return its output."""
    r = subprocess.run(
        ["sshpass", "-f", "password", "ssh", "-p", "2222", "-o", "StrictHostKeyChecking=no",
         "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10",
         "tester@127.0.0.1", f"sudo -S -p '' bash -c {shlex.quote(command)}"],
        input=password + "\n", capture_output=True, text=True, timeout=300)
    return r.stdout.strip()


def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f" ({detail})" if detail else ""), flush=True)
    if not ok:
        fails.append(name)
    return ok


def shot(page, name):
    global count
    count += 1
    page.screenshot(path=f"shots/{count:03}-{name}.png")


def button(page, *names, inside="body"):
    """The first enabled button with one of these texts, or None. FygoOS gives
    its buttons other accessible names, so get_by_role does not find them."""
    for name in names:
        b = page.locator(inside).last.locator("button:not(.semi-button-loading):visible", has_text=re.compile(rf"^\s*{name}\s*$"))
        if b.count() and b.last.is_enabled():
            return name, b.last
    return None


def dialog(page):
    d = page.locator("[role=dialog]:visible")
    return " / ".join(d.last.inner_text().split("\n")) if d.count() else ""


def sign_in(page):
    page.goto(URL)
    page.wait_for_timeout(7000)
    if page.locator("input[type=password]:visible").count():
        page.locator("input[type=text], input:not([type])").first.fill("tester")
        page.locator("input[type=password]").first.fill(password)
        page.keyboard.press("Enter")
        page.wait_for_timeout(8000)


def desktop(page):
    """Load the desktop, signed in, with no window and no welcome panel."""
    sign_in(page)
    title = page.get_by_text("Welcome to FygoOS")
    if title.count():
        # The close button is the last icon on the line of the title.
        t = title.first.bounding_box()
        x = page.evaluate("""([x, y]) => Math.max(...[...document.querySelectorAll('*')].map(e => e.getBoundingClientRect())
            .filter(b => b.width >= 8 && b.width <= 40 && b.x > x && Math.abs(b.y + b.height / 2 - y) < 8)
            .map(b => b.x + b.width / 2))""", [t["x"] + t["width"], t["y"] + t["height"] / 2])
        page.mouse.click(x, t["y"] + t["height"] / 2)
        page.wait_for_timeout(1500)
        if page.get_by_text("Don't show again").count():
            page.get_by_text("Don't show again").last.click()
            button(page, "Confirm")[1].click()
            page.wait_for_timeout(1500)


def open_icon(page, name):
    page.get_by_text(name, exact=True).first.dblclick(timeout=8000)
    page.wait_for_timeout(5000)


def crop(page, name, size):
    """Save the window or dialog of about this size for the README, return its box."""
    boxes = page.evaluate("""([w, h]) => [...document.querySelectorAll('*')].map(e => e.getBoundingClientRect())
        .filter(b => Math.abs(b.width - w) < 25 && Math.abs(b.height - h) < 25 && b.x >= 0 && b.y >= 0)
        .map(b => ({x: b.x, y: b.y, width: b.width, height: b.height}))""", size)
    if boxes:
        page.screenshot(path=f"shots/readme/{name}.png", clip=boxes[-1])
        return boxes[-1]
    print(f"no {name} window of about {size} to save")


def setup(page):
    page.goto(URL)
    page.wait_for_timeout(5000)
    page.get_by_text("Start Your NAS Journey").click()
    page.wait_for_timeout(4000)
    page.locator("input[name=hostname], input[id=hostname]").first.fill("fygotest")
    page.locator("input[name=user], input[id=user]").first.fill("tester")
    for e in page.locator("input[type=password]:visible").all():
        e.fill(password)
    # The owner of these repositories accepts the terms for the test VM.
    page.locator("input[type=checkbox]").first.check(force=True)
    page.wait_for_timeout(1000)
    shot(page, "setup")
    page.get_by_text("Enter FygoOS").click()
    page.wait_for_timeout(8000)
    # A new VM has no license: FygoOS starts its 30-day trial (Fygo allows it
    # for testing these packages).
    page.get_by_text("Activate Now").click(timeout=30000)
    page.get_by_text("App Center", exact=True).first.wait_for(timeout=90000)
    shot(page, "activated")


def volume(page):
    sign_in(page)
    if not page.get_by_text("Create Volume").count():
        sys.exit("No Create Volume in the welcome panel")
    page.get_by_text("Create Volume").first.click()
    page.wait_for_timeout(5000)
    page.get_by_role("button", name="Next", exact=True).click()  # ext4
    page.wait_for_timeout(2000)
    page.get_by_text("FYGOTEST2").click()
    page.wait_for_timeout(1500)
    page.get_by_text("Basic", exact=True).click()
    page.wait_for_timeout(3000)
    for _ in range(8):
        for e in page.locator("input[type=password]:visible").all():
            e.fill(password)
            page.wait_for_timeout(1000)
        b = button(page, "Format", "Confirm", "OK", "Create", "Next")
        if not b:
            break
        print("click", b[0])
        b[1].click(timeout=5000)
        page.wait_for_timeout(5000)
    for _ in range(30):
        if ssh("mountpoint -q /vol1 && echo yes") == "yes":
            break
        time.sleep(5)
    shot(page, "volume")
    if ssh("mountpoint -q /vol1 && echo yes") != "yes":
        sys.exit("The volume was not created")


def update(browser, page):
    version = "dpkg-query -W -f '${Version}' trim"
    boot = "cat /proc/sys/kernel/random/boot_id"
    before, old_boot = ssh(version), ssh(boot)
    desktop(page)
    open_icon(page, "System Settings")
    page.get_by_text("Update & Restore", exact=True).locator("visible=true").last.click()
    page.wait_for_timeout(8000)
    shot(page, "update")
    b = button(page, "Update Now")
    if not b:
        print(f"FygoOS {before} is up to date")
        return
    b[1].click()
    page.wait_for_timeout(2000)
    button(page, "Confirm")[1].click()
    # FygoOS downloads, installs, restarts, then finishes and restarts its web
    # page: ready once the desktop is there twice in a row without a dialog.
    # The new version is announced before the restart, with the old App Center
    # still running: wait for another boot.
    ready, end = 0, time.time() + 1500
    while ready < 2 and time.time() < end:
        time.sleep(20)
        p = None
        try:
            if ssh(version) == before or ssh(boot) in ("", old_boot):
                continue
            p = browser.new_page(viewport={"width": 1516, "height": 853}, locale="en-US")
            desktop(p)
            text = dialog(p)
            ok = p.get_by_text("App Center", exact=True).count() and not re.search("Updating|Connection lost", text)
            ready = ready + 1 if ok else 0
            shot(p, "updating")
        except Exception as e:
            print("not ready:", str(e).split("\n")[0][:120], flush=True)
            ready = 0
        finally:
            if p:
                p.close()
    print(f"FygoOS {before} -> {ssh(version)}")
    if ready < 2:
        sys.exit("FygoOS did not come back after its update")


def install(page, app, fpk, version, form=False):
    """App Center > Manual Install, answering the dialogs like a user."""
    desktop(page)
    open_icon(page, "App Center")
    page.get_by_text("Manual Install", exact=True).first.click()
    page.wait_for_timeout(2000)
    with page.expect_file_chooser(timeout=8000) as chooser:
        page.get_by_role("button", name="Upload from Computer").last.click()
    chooser.value.set_files(fpk)
    last, end = "", time.time() + 600
    while time.time() < end:
        page.wait_for_timeout(3000)
        text = dialog(page)
        if text[:60] != last:
            last = text[:60]
            print("dialog:", text[:250], flush=True)
            shot(page, "install")
        if not text:
            if ssh(f"sed -n 's/^version *= *//p' /var/apps/{app}/manifest 2>/dev/null") == version:
                return True
            continue
        if "failed" in text.lower():
            return False
        for e in page.locator("[role=dialog]:visible").last.locator("input[type=password]").all():
            if not e.input_value():
                e.fill(password)
        if form and "External access" in text:
            page.wait_for_timeout(1000)
            on = page.locator("#wizard_port_access")
            check("External access is shown off", on.count() and not on.is_checked())
            crop(page, "install", [650, 567])
            form = False
        b = button(page, "Agree", "Continue installation", "Update", "Upgrade", "Next", "Continue", "Confirm", "OK",
                   "Finish", "Done", "Install", inside="[role=dialog]:visible")
        if b:
            try:
                b[1].click(timeout=5000)
            except TimeoutError:  # the dialog closed or changed meanwhile
                pass
    return False


def answers(app, previous=False):
    """The app runs and its port answers (a 5xx means it is still starting).
    curl follows the redirects, so a final 3xx is a loop or a redirect that
    could not be followed: not an answer. -b '' keeps the cookies on the way, for
    a page that sets one and redirects to itself.
    False if it does not run: its logs are then printed already."""
    status, code, end = "", "", time.time() + 180
    while time.time() < end:
        status = ssh(f"appcenter-cli status {app}")
        port = ssh(f"sed -n 's/^port=//p' /var/apps/{app}/var/settings 2>/dev/null")
        code = ssh(f"curl -sL -b '' -m 5 -o /dev/null -w '%{{http_code}}' http://127.0.0.1:{port}/") if port else "no port"
        if status == "running" and (code == "no port" or re.fullmatch("[24]..", code)):
            break
        time.sleep(5)
    if previous:
        # Already published: the new version may be the one that repairs it.
        print(f"note the previous version is {status}, its port answers {code}", flush=True)
        return
    check("running", status == "running", status)
    check("port answers", code == "no port" or bool(re.fullmatch("[24]..", code)), code)
    if status != "running":
        logs(app)
    return status == "running"


def logs(app, out=True):
    """What a failed start left behind. *.out: what the app itself printed."""
    files = f"/var/apps/{app}/var/*.log" + (f" /var/apps/{app}/var/*.out" if out else "")
    text = read(f"ps -eo pid,etime,stat,wchan:20,args | grep -v ' \\[' | grep -E '{app}|cmd/' | grep -v grep | cut -c1-250; df -h / /vol1; free -m; "
                f"tail -v -n 40 {files}; "
                "tail -n 15 /var/log/trim_app_center/error.log /var/log/trim_app_center/info.log | cut -c1-400")
    fold(f"What the failure of {app} left", text or "nothing came back from the VM", width=None)


def read(command):
    """The output of a command that may not be clean UTF-8, as a log."""
    return base64.b64decode(ssh(f"{{ {command}\n}} | base64 -w 0")).decode("utf-8", "replace")


def say(text):
    """Print, whatever the text and the encoding of the output. Never raises."""
    try:
        encoding = sys.stdout.encoding or "utf-8"
        print(text.encode(encoding, "backslashreplace").decode(encoding), flush=True)
    except Exception:
        pass


def tidy(line):
    """Without what follows ? in a URL or a path, # in a URL, or either before a
    name=, encoded or not: it may be a key. Others stay, as in "step #3 failed"."""
    def cut(token):
        token = token[0]
        slash, url = token.find("/"), token.find("://")
        found = [re.compile(end, re.I).search(token, start) for end, start in (
            (r"\?|%3F", slash), ("#", url), (r"(\?|#|%3F|%23)(?=[\w.~\[\]%/&-]{1,80}(=|%3D))", 0)) if start >= 0]
        ends = [m.end() for m in found if m and m.end() < len(token)]
        return token[:min(ends)] + "..." if ends else token
    return re.sub(r'[^"\s]+', cut, line)


def fold(title, text, width=400):
    """Print a text in a folded group of the Actions log, tidy and with its long
    lines cut. Nothing in it can act as a workflow command: they are off until
    the token, which the text cannot know."""
    token = secrets.token_hex(16)
    lines = ["| " + tidy(line)[:width] for line in text.splitlines()]
    # One print: an error cannot leave the commands off.
    say("\n".join([f"::group::{title}", f"::stop-commands::{token}", *lines, f"::{token}::", "::endgroup::"]))


def app_logs(app):
    """The end of the logs of an app that runs. Not *.out: an app may write its
    first password there. Never stops the test."""
    try:
        text = read(f"""d=/var/apps/{app}/var; none=1
            [ -d "$d" ] || {{ echo "no folder $d"; exit; }}
            for f in "$d"/*.log; do
                [ -f "$f" ] || continue
                none=; echo "== $f"; tail -n 80 -- "$f" | cut -b 1-4000; echo
            done
            [ -z "$none" ] || echo "no *.log file in $d" """)
        fold(f"Logs of {app}", text or "nothing came back from the VM: the logs were not read")
    except Exception as e:
        say(f"note logs of the app not read: {e!r:.200}")


def check_install(page, name, app, fpk, version, form=False):
    """Install as a check. If it fails, print the logs before anything is removed."""
    ok = check(name, install(page, app, fpk, version, form))
    if not ok:
        try:
            logs(app, out=False)
        except Exception as e:
            say(f"note logs of the failed install not read: {e!r:.200}")
    return ok


def window(page, title, prefix):
    """The desktop icon opens the app in a FygoOS window. Returns its frame."""
    desktop(page)
    open_icon(page, title)
    ok, frame = False, None
    for _ in range(20):
        frame = next((f for f in page.frames if prefix in f.url), None)
        ok = frame is not None and frame.evaluate("document.body && document.body.querySelectorAll('*').length > 5")
        if ok:
            break
        page.wait_for_timeout(3000)
    page.wait_for_timeout(5000)
    shot(page, "window")
    # Accept as a browser does: cross-seed answers 404 to a page without it.
    status = page.request.get(URL.rstrip("/") + prefix + "/", headers={"Referer": URL, "Accept": "text/html"}).status
    check("opens in a FygoOS window", ok and status < 400, f"HTTP {status}")
    return frame


def listen_csp(page):
    """Collect what the Content-Security-Policy of any page or frame blocks."""
    page.on("console", lambda m: csp.append(m.text) if m.text.startswith("fygoos-csp ") else None)
    # First a line that says the page is listened to, then one for each block.
    # The page may replace console.debug: keep the browser's own.
    page.add_init_script("""(() => {
        const debug = console.debug.bind(console);
        const log = (...block) => debug('fygoos-csp ' + JSON.stringify([location.pathname, ...block]));
        log();
        addEventListener('securitypolicyviolation', e => log(
            e.effectiveDirective, e.blockedURI, e.sourceFile, e.lineNumber, e.disposition), true);
    })()""")


def csp_browser(prefix):
    """What the browser blocked in the pages of the app, not in those of FygoOS.
    None if no page of the app was listened to."""
    url = lambda u: re.split("[?#]", u or "")[0][:200]
    lines = [json.loads(line.split(" ", 1)[1]) for line in csp]
    lines = [x for x in lines if x[0] == prefix or x[0].startswith(prefix + "/")]
    if not lines:
        return None
    return [f'{directive} blocked "{url(blocked)}" on {path}' + (f" at {url(source)}:{number}" if source else "")
            + (" (report only)" if mode == "report" else "")
            for path, directive, blocked, source, number, mode in (x for x in lines if len(x) > 1)]


def csp_gateway(app, since):
    """The state of the gateway's log, and what it logged since this time. It
    sees blocks in workers, the browser listener does not, but logs at most 10
    reports a minute: it may miss some."""
    if not re.search(r"-csp\s+(enforce|report)", open("package/cmd/main", encoding="utf-8").read()):
        return "no CSP set by this package", []
    # 2026/12/24 10:20:30 csp enforce: "<directive>" blocked "<url>" on "<page>" ...
    *lines, state = ssh(f"""f=/var/apps/{app}/var/gateway.log; [ -e "$f" ] || {{ echo not present; exit; }}
        awk -v since={shlex.quote(since)} '($1 " " $2) >= since && $3 ~ /^csp:?$/' "$f" && echo read""").split("\n")
    if state == "not present":
        return state, []
    if state != "read" or not since:
        return "not read", []
    return f"{len(lines)} new line(s)", [re.sub(r'[?#][^"\s]*', "", line.split(" ", 2)[2])[:400] for line in lines]


def csp_note(app, prefix, since):
    """Print what was blocked in the app. The same block can be in both sources."""
    try:
        browser = csp_browser(prefix)
    except Exception as e:
        print("note CSP blocks in the browser:", repr(e)[:200])
        browser = None
    try:
        state, gateway = csp_gateway(app, since)
    except Exception as e:
        print("note CSP blocks in gateway.log:", repr(e)[:200])
        state, gateway = "not read", []
    for source, found in (("the browser", browser or []), ("gateway.log", gateway)):
        found = list(dict.fromkeys(found))
        for block in found[:20]:
            print(f"note CSP block in {source}: {block}")
        if len(found) > 20:
            print(f"note {len(found) - 20} more CSP blocks in {source}")
    seen = "CSP blocks in the browser: not read" if browser is None else "CSP blocks seen in the browser" if browser else "no CSP block seen in the browser"
    print(f"note {seen}; gateway.log: {state}")


def docker_state():
    """Print the Docker units, socket and programs. Nothing here wakes Docker up."""
    fold("Docker in the VM", read("""exec 2>&1; export LC_ALL=C; units='docker.service docker.socket dockermgr.service containerd.service'
        echo '== units'; timeout 20 systemctl list-units --all --plain --no-legend --no-pager | grep -iE 'docker|containerd'
        echo '== unit files'; timeout 20 systemctl list-unit-files --no-legend --no-pager | grep -iE 'docker|containerd'
        echo '== status'; timeout 20 systemctl status $units --no-pager --lines 5
        echo '== socket'; ls -lL /var/run/docker.sock; readlink -f /var/run/docker.sock
        echo '== programs'; which docker dockerd containerd""") or "nothing came back from the VM")


def docker_journal(what):
    fold(f"Journal of Docker: {what}", read(f"timeout 20 journalctl {what} --no-pager 2>&1") or "nothing came back from the VM")


def docker_units():
    """Their state in one line. Does not talk to Docker."""
    return " ".join(ssh("""for u in docker.socket docker.service dockermgr.service containerd.service; do echo "$u: $(timeout 20 systemctl is-active $u),"; done
        [ -S /var/run/docker.sock ] && echo "socket: $(readlink -f /var/run/docker.sock)" || echo 'no /var/run/docker.sock'""").split())


def docker_ping():
    """The answer of Docker, OK if all is well. With docker.socket, asking can start it."""
    return ssh("curl -s -m 5 --unix-socket /var/run/docker.sock http://docker/_ping")[:100]


def docker_first_ping(when):
    """The state of the units, then a ping, then the state again: tells whether
    the ping itself starts Docker."""
    say(f"note Docker {when}: {docker_units()}")
    answer = docker_ping()
    say(f"note Docker {when}: ping {answer or 'without answer'}; after it: {docker_units()}")


def docker_screen(page):
    """What the page and its frames show: lines of text, buttons and fields
    (their kind and label, never a value, but on or off for a switch), the
    frames that could not be read, and what of all this is in the Docker window."""
    text, controls, unread, window = [], [], [], []
    for frame in page.frames:
        try:
            lines, found = frame.evaluate("""() => {
                const shown = e => e.getClientRects().length > 0, s = x => String(x || '').trim();
                const toggle = e => /^(checkbox|radio)$/.test(e.type) || /^(switch|checkbox|radio)$/.test(e.getAttribute('role') || '');
                const label = e => {
                    const field = /^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName) || e.getAttribute('role') === 'combobox';
                    const own = field ? s(e.getAttribute('aria-label')) || [...(e.labels || [])].map(l => s(l.innerText)).join(' ')
                        || s(e.getAttribute('placeholder')) || s(e.getAttribute('name')) : s(e.innerText) || s(e.getAttribute('aria-label'));
                    // A switch without a label: the text around it.
                    let up = e;
                    for (let i = 0; i < 5 && up && toggle(e) && !own && !s(up.innerText); i++) up = up.parentElement;
                    return own || (toggle(e) && up ? s(up.innerText).replace(/\\s+/g, ' ') : '');
                };
                const body = document.body;
                return [s(body && body.innerText).split('\\n').map(s).filter(l => l),
                    [...document.querySelectorAll('button, input, select, textarea, [role=button], [role=radio], [role=checkbox], [role=switch], [role=combobox]')]
                        .filter(shown).map(e => { const b = e.getBoundingClientRect(); return [
                            e.tagName.toLowerCase(), s(e.getAttribute('type')), s(e.getAttribute('role')), JSON.stringify(label(e).slice(0, 80)),
                            toggle(e) ? (e.checked === true || e.getAttribute('aria-checked') === 'true' ? 'on' : 'off') : '',
                            e.disabled ? 'disabled' : '', `at ${Math.round(b.x)},${Math.round(b.y)}`].filter(x => x).join(' '); })];
            }""")
        except Exception as e:
            unread.append(f"{tidy(frame.url)[:200]}: {str(e).splitlines()[0] if str(e) else 'no reason'}"[:400])
            continue
        if frame != page.main_frame:
            text.append(f"frame {frame.url}")
        text += lines
        controls += found
        if frame == docker_frame(page):
            window += lines + found
    return text, controls, unread, window


# The only thing the look clicks: Confirm on the notice seen on FygoOS 1.2.1010
# and 1.2.1202, word for word. Everything is checked in the same moment as the
# click. Also gives what the frame asks: its dialog, or where the path is.
DOCKER_ASKS = r"""mode => {
    const s = x => String(x || '').trim(), flat = e => s(e.innerText).replace(/\s+/g, ' ');
    const shown = e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
    const all = (root, q) => [...root.querySelectorAll(q)].filter(shown);
    const on = e => !e.disabled && e.getAttribute('aria-disabled') !== 'true';
    const name = e => s(e.innerText) || s(e.value) || s(e.getAttribute('aria-label')) || '(no text)';
    const climb = (e, ok) => { while (e && e !== document.body && !ok(e)) e = e.parentElement; return e === document.body ? null : e; };

    // Its structure, without the values that may be someone's data.
    const draw = roots => {
        const lines = [], keep = /^(class|role|type|id|tabindex|disabled|aria-(modal|checked|selected|disabled|expanded|haspopup|hidden))$/;
        const add = (e, depth) => {
            const tag = e.tagName.toLowerCase(), inside = !/^(script|style|textarea)$/.test(tag);
            const own = inside ? [...e.childNodes].filter(n => n.nodeType === 3).map(n => s(n.data)).filter(x => x).join(' ') : '';
            lines.push(' '.repeat(depth) + '<' + [tag, ...[...e.attributes].filter(a => a.name !== 'style').map(a =>
                keep.test(a.name) ? `${a.name}="${a.value.slice(0, 100)}"` : a.name)].join(' ') + '>' + own.slice(0, 80));
            if (inside && tag !== 'svg') for (const c of e.children) add(c, depth + 1);
        };
        roots.forEach(e => add(e, 0));
        return lines.join('\n').slice(0, 3000);
    };

    let found = all(document, '[role=dialog], [role=alertdialog], [aria-modal=true], [class*=modal-content], [class*=sidesheet-inner]');
    found = found.filter(e => !found.some(o => o !== e && o.contains(e)));
    let panel = found.length === 1 ? found[0] : null;
    if (!found.length) {  // a notice that is not marked as a dialog
        const line = all(document, '*').find(e => !e.children.length && s(e.innerText).startsWith('Please set Docker path'));
        panel = line ? climb(line, e => all(e, 'button, [role=button]').length > 0) : null;
    }
    const row = all(document, '*').find(e => !e.children.length && s(e.innerText) === 'Storage Location');
    const near = row && climb(row, e => s(e.innerText) !== 'Storage Location');
    const buttons = panel ? all(panel, 'button, [role=button], [role=switch], input[type=button], input[type=submit]').filter(on) : [];
    const button = buttons[0];
    const result = {
        dialogs: found.length, text: panel ? flat(panel) : '', enabled: buttons.map(name), why: '', clicked: false, at: null,
        html: draw(found.length ? found : panel ? [panel] : near ? [climb(near.parentElement, () => true) || near] : []),
    };
    if (found.length > 1) result.why = 'more than one dialog is shown';
    else if (!panel) result.why = 'no dialog is shown';
    else if (all(document, 'input[type=password]').length) result.why = 'a password is asked';
    else if (!/^(Notice )?Please set Docker path to ensure Docker can run\. Confirm$/.test(result.text)) result.why = 'this is not the known notice about the Docker path';
    else if (buttons.length !== 1 || name(button) !== 'Confirm') result.why = 'Confirm is not its only enabled button';
    else if (button.closest('[role=switch]') || button.querySelector('[role=switch], input')) result.why = 'its button is a switch';
    else if (mode === 'click') {
        result.clicked = true;
        button.click();
    } else if (mode === 'point') {
        const b = button.getBoundingClientRect(), x = b.x + b.width / 2, y = b.y + b.height / 2;
        const top = document.elementFromPoint(x, y);
        if (top && button.contains(top)) result.at = [x, y];
        else result.why = 'its button is covered or out of view';
    }
    return result;
}"""


def docker_frame(page):
    return next((f for f in page.frames if re.match(r"[^?#]*/apps/docker(/|$)", f.url)), None)


def docker_asks(frame, mode="read"):
    """See DOCKER_ASKS. None without this frame, or if it changes at that moment."""
    try:
        return frame and frame.evaluate(DOCKER_ASKS, mode)
    except Exception as e:
        say(f"note Docker window: not read, {e!r:.200}")
        return None


def docker_mouse(page):
    """Click Confirm of the notice with the mouse. Returns why it did not."""
    frame = docker_frame(page)
    asks = docker_asks(frame, "point")
    if not asks or not asks["at"]:
        return asks["why"] if asks else "the page of the Docker window is not there"
    if frame.parent_frame != page.main_frame:
        return "its frame is not directly in the desktop"
    # The same point in the desktop, where the window must be on top.
    at = frame.frame_element().evaluate("""(e, [x, y]) => {
        const b = e.getBoundingClientRect(), at = [b.x + e.clientLeft + x, b.y + e.clientTop + y];
        return Math.abs(b.width - e.offsetWidth) < 1 && document.elementFromPoint(...at) === e ? at : null;
    }""", asks["at"])
    if not at:
        return "the window is covered or out of view at its button"
    page.mouse.click(*at)
    return ""


def docker_confirm(page, asks, outside, state):
    """Click Confirm of the notice, once. If nothing changes in 10 s, try once
    more with the mouse: the page may ignore a click made by a script. Returns
    True after a click."""
    seen = [asks and [asks[k] for k in ("dialogs", "text", "enabled")], outside and outside["text"]]
    if state["step"] == "done":
        return False
    if state["step"] == "wait":
        way = "mouse click" if state["mouse"] else "click"
        if seen != state["seen"]:
            say(f"note Docker window: the {way} on Confirm changed the screen")
            state["step"] = "done"
            return False
        if time.time() - state["at"] < 10:
            return False
        say(f"note Docker window: the {way} on Confirm changed nothing")
        state["step"] = "done"
        if state["mouse"]:
            return False
        why = docker_mouse(page)
        if why:
            say(f"note Docker window: no mouse click, {why}")
            return False
        say("note Docker window: Confirm clicked with the mouse")
        state.update(step="wait", mouse=True, at=time.time())
        return True
    why = "a dialog is shown outside the Docker window" if outside else asks["why"] if asks else "the page of the Docker window is not there"
    if not why:
        after = docker_asks(docker_frame(page), "click")
        # Without an answer, the click may be what changed the page: it counts.
        if not after or after["clicked"]:
            say("note Docker window: Confirm clicked on the notice about the Docker path")
            state.update(step="wait", at=time.time(), seen=seen)
            return True
        why = after["why"]
    if why != state["why"]:
        state["why"] = why
        say(f"note Docker window: no click, {why}")
    return False


def docker_same(lines):
    """The desktop without its figures that move, to tell if it changed. A line
    of figures or of their unit comes and goes with them: left out."""
    return "\n".join(re.sub(r"\d+([.,]\d+)*", "0", line) for line in lines
                     if not re.fullmatch(r"[\d.,:%\s-]*([KMGTP]?i?B(/s)?|[AP]M|%)?", line, re.I))


def docker_wait(limit, page=None, before=((), ())):
    """Wait this long at most for Docker to answer, from the last click. With a
    page, print each screen it shows, and confirm the notice about its path."""
    begin = start = time.time()
    last, last_units, last_unread, screens = None, None, None, 0
    state = {"step": "", "mouse": False, "at": 0, "seen": None, "why": None}
    clicked = False
    while True:
        # Before the ping: it could start Docker, and hide that the window did.
        units = docker_units()
        if units != last_units:
            last_units = units
            say(f"note Docker after {time.time() - begin:.0f} s: {units}")
        answer = docker_ping()
        over = answer == "OK" or time.time() - start > limit or time.time() - begin > limit + 60
        if page:
            text, controls, unread, window = docker_screen(page)
            new = [line for line in text if line not in before[0]]
            controls = [c for c in controls if c not in before[1]]
            if unread != last_unread:
                last_unread = unread
                for frame in unread:
                    say(f"note Docker window: a frame could not be read, {frame!r}")
            asks = docker_asks(docker_frame(page))
            outside = docker_asks(page.main_frame) if page.locator("[role=dialog]:visible").count() else None
            # Any change in the Docker window counts, of the desktop not its figures.
            now = [window, docker_same([line for line in [*new, *controls] if line not in window])]
            if clicked or (now != last and (screens < 12 or over)):
                last, screens = now, screens + 1
                fold(f"Docker window, screen {screens}", "\n".join([
                    "== new text", *new, "== buttons, fields and switches", *controls,
                    "== structure of the dialog, or of the storage location", *(a["html"] for a in (asks, outside) if a)]))
                shot(page, "docker")
            clicked = not over and not unread and docker_confirm(page, asks, outside, state)
            if clicked:
                start = time.time()
        if over:
            say(f"note Docker {'answers OK' if answer == 'OK' else 'does not answer'} after {time.time() - begin:.0f} s")
            return answer
        time.sleep(3 if clicked else 5)


def docker_window(page):
    """See what FygoOS shows when Docker is opened, and whether it then answers.
    Runs on its own, see docker_look()."""
    page.set_default_timeout(10000)
    page.set_default_navigation_timeout(30000)
    try:
        docker_state()
        docker_journal("-u docker -u dockermgr -n 40")
        docker_first_ping("at the start")
        answer = ""
        if os.path.exists("docker-answered"):
            answer = docker_wait(60)
            if answer != "OK":
                say("note Docker answered on the older FygoOS and does not any more: open its window again")
        if answer != "OK":
            desktop(page)
            before = docker_screen(page)[:2]
            docker_first_ping("just before its window")
            open_icon(page, "Docker")
            answer = docker_wait(180, page, before)
        docker_state()
        if answer == "OK":
            open("docker-answered", "w").close()
            say(f"note Docker at the end: {docker_units()}")
        else:
            docker_journal("-u docker -n 20")
            say("::warning::Docker does not answer in the VM. See the look at Docker and the screens named docker.")
    except Exception as e:
        say(f"note look at Docker: stopped, {e!r:.300}")
        say("::warning::The look at Docker stopped before its end. See the note above.")
        try:
            shot(page, "docker-error")
        except Exception:  # the page is gone
            pass


def stop_tree(child):
    """Kill a program and all it started: its process group, and what is in
    another one, as Chrome started by Playwright and ssh started by sshpass."""
    tries = [child.kill]
    if os.name == "posix":
        tries.append(lambda: os.killpg(child.pid, signal.SIGKILL))
        try:
            children, pids = {}, [child.pid]
            for line in subprocess.run(["ps", "-eo", "pid=,ppid="], capture_output=True, text=True, timeout=10).stdout.splitlines():
                pid, parent = map(int, line.split())
                children.setdefault(parent, []).append(pid)
            for pid in pids:  # grows with the children of each
                pids += children.get(pid, [])
            tries += [lambda pid=pid: os.kill(pid, signal.SIGKILL) for pid in pids[1:]]
        except Exception as e:
            say(f"note processes of the look at Docker not listed: {e!r:.200}")
    for kill in [*tries, lambda: child.wait(10)]:
        try:
            kill()
        except ProcessLookupError:  # already gone
            pass
        except Exception as e:
            say(f"note look at Docker not fully stopped: {e!r:.200}")


def docker_look(app):
    """Only for Game Server Manager, which needs Docker. A look, not a check: it
    never stops the test. In a program and a browser of its own: a page that
    hangs blocks Playwright for good, only stopping the program ends that. The
    page of the test is not touched."""
    if app != "gameservermanager":
        return
    say("##### look at Docker")
    child = None
    try:
        child = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), "docker"], start_new_session=os.name == "posix")
        code = child.wait(420)
        if code:
            say(f"note look at Docker: ended with code {code}")
            say("::warning::The look at Docker failed. See the lines above.")
    except Exception as e:
        say(f"note look at Docker: stopped, {e!r:.300}")
        say("::warning::The look at Docker was stopped. See the note above.")
    finally:
        if child and child.poll() is None:
            stop_tree(child)


def arr_login(app, api):
    """Radarr, Sonarr and Prowlarr ask for a login first: set it with their API."""
    port = ssh(f"sed -n 's/^port=//p' /var/apps/{app}/var/settings")
    key = ssh(f"sed -n 's:.*<ApiKey>\\(.*\\)</ApiKey>.*:\\1:p' {shlex.quote(share_path(app) + '/config.xml')}")
    url = f"http://127.0.0.1:{port}/app/{app}/api/{api}/config/host"
    host = json.loads(ssh(f"curl -s -m 10 -H 'X-Api-Key: {key}' {url}"))
    host.update(authenticationMethod="forms", authenticationRequired="enabled",
                username="tester", password=password, passwordConfirmation=password)
    code = ssh(f"curl -s -m 10 -o /dev/null -w '%{{http_code}}' -X PUT -H 'X-Api-Key: {key}' "
               f"-H 'Content-Type: application/json' --data-raw {shlex.quote(json.dumps(host))} {url}/{host['id']}")
    print("login set:", code)
    ssh(f"appcenter-cli stop {app}; sleep 3; appcenter-cli start {app}")
    answers(app)


def fill_forms(page, app, prefix):
    """Create the first account of an app, or sign in, until no form is left."""
    for step in range(12):
        page.wait_for_timeout(4000)
        frame = next((f for f in page.frames if prefix in f.url), None)
        login = frame.locator("input[type=password]:visible").count()  # else a search box
        for e in frame.locator("input[type=text]:visible, input:not([type]):visible, input[name=username]:visible").all():
            if login and not e.input_value():
                e.fill("tester")
        for e in frame.locator("input[type=password]:visible").all():
            e.fill(password)
        page.wait_for_timeout(1000)
        for name in ("Create account", "Sign up", "Log ?in", "Sign ?in", "Skip for now", "Skip", "Continue.*", "Get started", "Next", "Complete.*", "Finish.*", "Go to .*", "Done"):
            b = frame.locator("button:visible, a[role=button]:visible, input[type=submit]:visible").filter(
                has_text=re.compile(rf"^\s*{name}\s*$", re.I))
            if b.count() and b.first.is_enabled():
                print("form: click", b.first.inner_text().strip())
                b.first.click(timeout=5000)
                break
        else:
            if frame.locator("input[type=password]:visible").count():
                frame.locator("input[type=password]:visible").last.press("Enter")
                print("form: press Enter")
                continue
            return
        shot(page, "form")
    else:
        print(f"::warning::A form of {app} is still shown after 12 steps. The README images show what the window showed.")


def collage(page, window):
    """hero: the app window on the desktop of a new FygoOS (background)."""
    image = lambda name: "data:image/png;base64," + base64.b64encode(open(f"shots/readme/{name}.png", "rb").read()).decode()
    p = page.context.browser.new_page(viewport={"width": 1516, "height": 853})
    p.set_content(f"""<body style="margin:0;background:url({image("background")}) 0 0/1516px 853px">
        <img src="{image(window)}" style="position:absolute;left:366px;top:106px;width:1100px;border-radius:10px;
        box-shadow:0 18px 50px rgba(0,0,0,.45)"></body>""")
    p.wait_for_timeout(1500)
    p.screenshot(path="shots/readme/hero.png")
    p.close()


def taller(page, prefix, box):
    """If the app's page overflows its frame, drag the bottom edge of its window
    down, as far as the hero allows. Returns the new size, None if unchanged."""
    frame = next((f for f in page.frames if prefix in f.url), None)
    over = frame.evaluate("""() => { const e = document.scrollingElement || document.documentElement;
        return e.scrollHeight - e.clientHeight; }""") if frame else 0
    x, bottom = box["x"] + box["width"] / 2, box["y"] + box["height"]
    grow = min(over, 90, page.viewport_size["height"] - 10 - bottom)
    if grow < 1:
        return None
    # Only press where the pointer shows a resize edge, never in the app.
    for dy in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5):
        page.mouse.move(x, bottom + dy)
        page.wait_for_timeout(100)
        cursor = page.evaluate("([x, y]) => { const e = document.elementFromPoint(x, y); return e ? getComputedStyle(e).cursor : ''; }",
                               [x, bottom + dy])
        if cursor in ("ns-resize", "s-resize", "row-resize"):
            break
    else:
        print("note the page overflows, but the window has no bottom edge to drag")
        return None
    page.mouse.down()
    try:
        page.mouse.move(x, bottom + dy + grow, steps=15)
    finally:
        page.mouse.up()
    page.mouse.move(5, 5)
    page.wait_for_timeout(2000)
    sizes = page.evaluate("""([o, grow]) => [...document.querySelectorAll('*')].map(e => e.getBoundingClientRect())
        .filter(b => Math.abs(b.x - o.x) < 3 && Math.abs(b.y - o.y) < 3 && Math.abs(b.width - o.width) < 3
            && b.height > o.height && b.height < o.height + grow + 10)
        .map(b => [b.width, b.height])""", [box, grow])
    print(f"note the page overflows by {over} px, window made taller: {sizes[-1] if sizes else 'no'}")
    return sizes[-1] if sizes else None


def app_images(page, app, title, prefix):
    """The app itself, past its first login: window and hero."""
    arr = {"radarr": "v3", "sonarr": "v3", "prowlarr": "v1"}
    if app in arr:
        arr_login(app, arr[app])
    window(page, title, prefix)
    if app in (*arr, "qui", "cleanuparr", "cross-seed"):
        # Without its form filled, the images show what the window shows: cross-seed
        # disables its first form 5 minutes after its start.
        try:
            fill_forms(page, app, prefix)
        except Exception as e:
            error = str(e).split("\n")[0][:200].rstrip(".")
            print(f"::warning::The first form of {app} could not be filled: {error}. The README images show what the window showed.")
            shot(page, "form-error")
        page.wait_for_timeout(5000)
    page.mouse.move(5, 5)
    box = crop(page, "window", [1100, 640])
    if app == "openspeedtest" and box:
        crop(page, "window-idle", [1100, 640])
        page.mouse.click(box["x"] + 301, box["y"] + 582)  # Start
        page.wait_for_timeout(50000)
        page.mouse.move(5, 5)
        crop(page, "window-results", [1100, 640])
    elif box:
        # The image above stays if anything goes wrong here.
        try:
            size = taller(page, prefix, box)
            if size:
                crop(page, "window", size)
        except Exception as e:
            print("note window not made taller:", str(e)[:200])
    collage(page, "window-results" if app == "openspeedtest" else "window")


def external_access(page, app, title):
    """Turn External access on in the app settings of FygoOS."""
    app_settings(page, title, "Settings")
    page.get_by_text("Edit", exact=True).locator("visible=true").last.click()
    page.wait_for_timeout(3000)
    on = page.locator("#wizard_port_access")
    check("settings show External access off", not on.is_checked())
    page.locator(".semi-switch:visible", has=on).click()
    button(page, "Save and Restart", "Save")[1].click()
    page.wait_for_timeout(15000)
    check("External access turned on", "port_access=true" in ssh(f"cat /var/apps/{app}/var/settings"))
    answers(app)


def app_settings(page, title, tab=None):
    desktop(page)
    open_icon(page, "System Settings")
    page.get_by_text("Apps", exact=True).first.click()
    page.wait_for_timeout(4000)
    page.get_by_text(title, exact=True).locator("visible=true").last.click()
    page.wait_for_timeout(4000)
    if tab:
        page.locator("[role=dialog]:visible").last.get_by_text(tab, exact=True).locator("visible=true").last.click()
        page.wait_for_timeout(3000)


def app_page(page, title):
    """App Center > Installed > the app."""
    desktop(page)
    open_icon(page, "App Center")
    page.get_by_text("Installed", exact=True).first.click()
    page.wait_for_timeout(3000)
    page.get_by_text(title, exact=True).locator("visible=true").last.click()
    page.wait_for_timeout(4000)


def images(page, title):
    app_page(page, title)
    crop(page, "app-center", [1100, 640])
    app_settings(page, title)
    crop(page, "settings-general", [1100, 640])
    if os.path.exists("package/wizard/config"):
        app_settings(page, title, "Settings")
        crop(page, "settings", [1100, 640])


def read_app(manifest, ui):
    m = dict(line.split("=", 1) for line in open(manifest, encoding="utf-8").read().splitlines() if "=" in line)
    entry = next(iter(json.load(open(ui, encoding="utf-8"))[".url"].values()))
    return m["appname"].strip(), m["display_name"].strip(), m["version"].strip(), entry, m.get("os_min_version", "").strip()


def delete_option():
    """The option of the uninstall form that deletes the data: its label, its
    position and the number of options. None if the form has no such field."""
    for step in json.load(open("package/wizard/uninstall", encoding="utf-8")):
        for item in step.get("items", []):
            if item.get("field") == "wizard_delete_data":
                values = [str(o["value"]).lower() for o in item["options"]]
                if "true" in values:
                    i = values.index("true")
                    return item["options"][i]["label"], i, len(values)
    return None


def choose(page, label, position, total):
    """Click an option of the dialog. Returns "yes" once it is selected,
    "unknown" if the dialog does not tell, "" if it is not (or not there yet)."""
    form = page.locator("[role=dialog]:visible").last
    try:
        if not form.get_by_text(label, exact=True).count():
            return ""
        form.get_by_text(label, exact=True).last.click(timeout=5000)
        page.wait_for_timeout(1000)
        return form.evaluate("""(form, [position, total]) => {
            let radios = form.querySelectorAll('input[type=radio]');
            if (!radios.length) radios = form.querySelectorAll('[role=radio]');
            if (radios.length !== total) return 'unknown';
            const r = radios[position];
            return r.checked || r.getAttribute('aria-checked') === 'true' ? 'yes' : '';
        }""", [position, total], timeout=5000)
    except TimeoutError:  # the dialog closed or changed meanwhile
        return ""


def uninstall(page, app, title, delete=False):
    """App Center > the app > arrow next to Open > Uninstall, keeping the data
    unless delete is set. Returns the status of the app, and whether the
    option that deletes the data was selected: "yes", "no" or "unknown"."""
    option, chosen = delete_option() if delete else None, ""
    app_page(page, title)
    box = button(page, "Open")[1].bounding_box()
    page.mouse.click(box["x"] + box["width"] + 14, box["y"] + box["height"] / 2)
    page.wait_for_timeout(1500)
    shot(page, "uninstall")
    page.get_by_text("Uninstall", exact=True).locator("visible=true").last.click()
    status, last, end = "", "", time.time() + 180
    while time.time() < end:
        page.wait_for_timeout(3000)
        text = dialog(page)
        if text[:60] != last:
            last = text[:60]
            print("dialog:", text[:250], flush=True)
            shot(page, "uninstall")
        if option and text and not chosen:
            chosen = choose(page, *option)
            if chosen:
                print(f"uninstall form: click {option[0]} (selected: {chosen})")
                shot(page, "uninstall")
        b = text and button(page, "Uninstall", "Next", "Continue", "Confirm", "OK", "Finish", "Done", inside="[role=dialog]:visible")
        if b and b[0] == "Uninstall" and option and not chosen and time.time() < end - 120:
            continue  # the form just opened: select the option first
        if b:
            try:
                b[1].click(timeout=5000)
            except TimeoutError:  # the dialog closed or changed meanwhile
                pass
        status = ssh(f"appcenter-cli status {app}")
        if status == "noinstall":
            break
    if not delete:
        check("uninstall", status == "noinstall", status)
    return status, chosen or "no"


def files_in(folder):
    """How many files and links a folder holds, without the marker of the test.
    "gone" without the folder, "" if it cannot be read: ssh() hides errors."""
    d = shlex.quote(folder)
    return ssh(f"mountpoint -q /vol1 || exit; [ -e {d} ] || {{ echo gone; exit; }}; cd {d} || exit; "
               "n=$(find . ! -type d ! -path ./fygoos-test -printf .) && echo ${#n}")


def delete_data(page, app, title):
    """Uninstall with the data deleted: no file of the app should be left in its
    share, and nothing else touched. The share itself may stay or go, and a file
    added by the user too: this depends on the package."""
    # Notes only: they become checks once every package has had a clean run.
    note = "note uninstall with data deleted:"
    data = ssh(f'd="$(readlink -f /var/apps/{app}/var)"; [ -d "$d" ] && echo "$d"')
    share = share_path(app)
    d, other = shlex.quote(share), shlex.quote(os.path.dirname(share) + "/fygoos-test-other")
    if share:
        files = files_in(share)
        if app == "speedtest" and files == "0":
            # It writes its first file with the first test or saved setting.
            print(note, "the share holds no file of the app, their deletion is not tested")
        elif not files.isdigit() or files == "0":
            print(note, f"not done, files of the app in the share before it: {files or 'not read'}")
            return
        if ssh(f"mkdir -p {other} && echo keep > {other}/keep && echo keep > {d}/fygoos-test && echo yes") != "yes":
            print(note, "not done, the test files cannot be written")
            return
    elif share_name():
        print(note, "not done, the share is not found")
        return

    status, chosen = uninstall(page, app, title, delete=True)
    print(note, f"option selected: {chosen}, status of the app: {status or 'not read'}")
    if status != "noinstall":
        return
    # The app can be gone from the list before its uninstall script has ended.
    folders = {name: path for name, path in (("share", share), ("var folder", data)) if path}
    end = time.time() + 30
    while True:
        left = {name: files_in(path) for name, path in folders.items()}
        if all(n in ("0", "gone") for n in left.values()) or time.time() > end:
            break
        time.sleep(3)
    result = [f"{name}: " + {"": "not read", "gone": "gone"}.get(n, f"{n} file(s) left") for name, n in left.items()]
    if not data:
        result.append("var folder: not found before")
    if share:
        result.append("control file next to the share: " + (
            ssh(f'[ "$(cat {other}/keep)" = keep ] && echo untouched || echo CHANGED OR DELETED') or "not read"))
        result.append("file added to the share: " + (ssh(f"[ -e {d}/fygoos-test ] && echo kept || echo deleted") or "not read"))
    print(note, ", ".join(result))
    for name, n in left.items():
        if n not in ("", "0", "gone"):
            print(f"left in the {name}:", ssh(f"cd {shlex.quote(folders[name])} && find . ! -type d ! -path ./fygoos-test | head -n 20"))


def minimum(page, manifest, ui, new):
    app, title, version, entry, os_min = read_app(manifest, ui)
    here = ssh("dpkg-query -W -f '${Version}' trim")
    print(f"##### FygoOS {here}")
    check("this is the os_min_version of the manifest", here == os_min, os_min)
    docker_look(app)
    if check_install(page, f"install {version}", app, new, version):
        if answers(app):
            app_logs(app)
        window(page, entry["title"], entry["gatewayPrefix"])
        uninstall(page, app, title)
    if fails:
        sys.exit(f"{len(fails)} check(s) failed: " + ", ".join(fails))


def test_app(page, manifest, ui, new, previous=None):
    app, title, version, entry, _ = read_app(manifest, ui)

    desktop(page)
    page.mouse.move(700, 600)
    page.wait_for_timeout(1000)
    # The bar about FygoOS updates is not part of the desktop.
    page.evaluate("""() => { for (const e of document.querySelectorAll('div')) {
        const r = e.getBoundingClientRect();
        if (r.height > 10 && r.height < 90 && r.width < 800 && /updates available/.test(e.textContent)) { e.style.visibility = 'hidden'; e.querySelectorAll('*').forEach(x => x.style.visibility = 'hidden'); }
    } }""")
    page.screenshot(path="shots/readme/background.png")  # before any app: the desktop as it comes
    docker_look(app)

    if previous:
        old = previous.rsplit("/", 1)[-1].removesuffix(".fpk")
        print(f"##### upgrade from {old} to {version}")
        old_version = old.removesuffix("-PREVIEW")
        if check_install(page, f"install {old}", app, previous, old_version):
            answers(app, previous=True)
            settings = ssh(f"cat /var/apps/{app}/var/settings")
            share = share_path(app)
            marker = shlex.quote(share + "/fygoos-test")
            if share:
                ssh(f"echo keep > {marker}")
            if check_install(page, f"upgrade to {version}", app, new, version):
                if answers(app):
                    app_logs(app)
                check("settings kept", ssh(f"cat /var/apps/{app}/var/settings") == settings)
                if share_name():
                    check("data kept", ssh(f"cat {marker}") == "keep")
            uninstall(page, app, title)
            if share_name():
                time.sleep(10)  # the uninstall script may still be running
                # A note like those of delete_data(), a check later.
                kept = ssh(f'[ "$(cat {marker})" = keep ] && echo yes || echo no')
                print("note data kept by the uninstall:", kept or "not read")

    print(f"##### new install of {version}")
    listen_csp(page)
    since = ssh("date '+%Y/%m/%d %H:%M:%S'")
    if check_install(page, f"install {version}", app, new, version, form=True):
        if answers(app):
            app_logs(app)
        window(page, entry["title"], entry["gatewayPrefix"])
        try:
            images(page, title)
            app_images(page, app, entry["title"], entry["gatewayPrefix"])
        except Exception as e:
            shot(page, "images-error")
            print("README images:", str(e)[:600])
        csp_note(app, entry["gatewayPrefix"], since)
        wanted = set(re.findall(r"docs/screenshots/([a-z-]*[a-z])(?:-\d[^\"/]*)?\.png", open("README.md", encoding="utf-8").read()))
        missing = sorted(w for w in wanted | {"background"} if not os.path.exists(f"shots/readme/{w}.png"))
        check("every image of the README", not missing, " ".join(missing) or f"{len(wanted)} images")
        if os.path.exists("package/wizard/config"):
            external_access(page, app, title)
    print(ssh("appcenter-cli list"))
    if fails:
        try:  # the list of the failed checks comes after, in any case
            fold("Errors of the App Center", read("grep level=error /var/log/trim_app_center/error.log | tail -n 5 | cut -c1-300"), width=None)
            fold(f"End of the logs of {app}", read(f"tail -n 30 /var/apps/{app}/var/*.log /var/apps/{app}/var/*.out"), width=None)
        except Exception as e:
            say(f"note logs after the failure not read: {e!r:.200}")
        sys.exit(f"{len(fails)} check(s) failed: " + ", ".join(fails))
    # Last, and only if all is well: this deletes the logs printed above.
    if os.path.exists("package/wizard/uninstall"):
        print("##### uninstall with the data deleted")
        try:
            delete_data(page, app, title)
        except Exception as e:
            print("note uninstall with data deleted: stopped,", repr(e)[:300])
            try:
                shot(page, "delete-error")
            except Exception:  # the page itself is gone
                pass
    print("All checks passed.")


def share_name():
    shares = json.load(open("package/config/resource", encoding="utf-8")).get("data-share", {}).get("shares", [])
    return shares[0]["name"] if shares else ""


def share_path(app):
    """The real folder of the app's share, "" without one. FygoOS links to it
    from the folder of the app while it is installed. Else look for its name,
    but not in the folders of the apps themselves (qui has a share named qui)."""
    name = share_name()
    if not name:
        return ""
    found = ssh(f"""name={shlex.quote(name)}
        for from in "/var/apps/{app}/shares/$name" "/var/apps/{app}/share/$name" find; do
          d="$from"
          [ "$from" != find ] || d="$(find /vol1 -maxdepth 3 -type d -name "$name" ! -path '/vol1/@app[!s]*' 2>/dev/null | head -n 1)"
          d="$(readlink -f -- "$d")"
          case "$d" in /vol*/?*) [ -d "$d" ] && echo "$from" && echo "$d" && break ;; esac
        done""").split("\n")
    print(f"note the share is {found[-1] or 'not found'}" + (f", from {found[0]}" if found[-1] else ""))
    return found[-1]


with sync_playwright() as p:
    os.makedirs("shots/readme", exist_ok=True)
    count = int(time.time()) % 100000 if len(os.listdir("shots")) > 1 else 0
    browser = p.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1516, "height": 853}, locale="en-US")
    try:
        if sys.argv[1] == "update":
            update(browser, page)
        elif sys.argv[1] in ("app", "minimum"):
            {"app": test_app, "minimum": minimum}[sys.argv[1]](page, *sys.argv[2:])
        else:
            {"setup": setup, "volume": volume, "docker": docker_window}[sys.argv[1]](page)
    except Exception:
        shot(page, "error")
        print(page.evaluate("document.body.innerText")[-1500:])
        raise
    browser.close()
