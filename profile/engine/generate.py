"""Builds every image of the GitHub profile, and the README, from profile/profile.yml.

All images are SVG with SMIL animation and outlined text: nothing external is loaded,
so they render the same for every visitor. Run by .github/workflows/profile.yml,
or locally:  pip install fonttools pyyaml  &&  python profile/engine/generate.py
"""
import io
import json
import math
import os
import random
import subprocess
import sys
import time
import urllib.error
import urllib.request

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import textpath as TP  # noqa: E402

ENGINE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.dirname(ENGINE)
ROOT = os.path.dirname(PROFILE)
IMAGES = os.path.join(PROFILE, "images")
CONF = yaml.safe_load(io.open(os.path.join(PROFILE, "profile.yml"), encoding="utf-8"))
USER = os.environ.get("PROFILE_USER") or CONF["user"]

# ── palette ──────────────────────────────────────────────────────────────────
BG, BAR, TXT, MUT, DIM = "#0A0F1C", "#111A2C", "#E6EDF3", "#8B97A8", "#3A4558"
ACC, ACC2 = "#2EE6A6", "#7C8CFF"
THEMES = {
    "dark": dict(text="#E6EDF3", muted="#8B97A8", line="#E6EDF3", card="#0D1424", stroke="#1F2A3D",
                 acc="#2EE6A6", acc2="#7C8CFF", empty="#161F31", chip="#111A2C"),
    "light": dict(text="#0B1220", muted="#57606A", line="#0B1220", card="#F6F8FA", stroke="#D0D7DE",
                  acc="#0E9F6E", acc2="#5B67E8", empty="#EBEEF2", chip="#FFFFFF"),
}


def n1(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def svg(w, h, body, label, defs="", rx=0, bg=None):
    clip = f'<clipPath id="frame"><rect width="{w}" height="{h}" rx="{rx}"/></clipPath>' if rx else ""
    fill = f'<rect width="{w}" height="{h}" fill="{bg}"/>' if bg else ""
    open_g, close_g = ('<g clip-path="url(#frame)">', "</g>") if rx else ("", "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {w} {h}" '
            f'width="{w}" height="{h}" role="img" aria-label="{esc(label)}"><title>{esc(label)}</title>'
            f'<defs>{clip}{defs}</defs>{open_g}{fill}{body}{close_g}</svg>\n')


def dots_pattern(color, op=0.07, step=22):
    return (f'<pattern id="dots" width="{step}" height="{step}" patternUnits="userSpaceOnUse">'
            f'<circle cx="2" cy="2" r="1.2" fill="{color}" fill-opacity="{op}"/></pattern>')


def glow(gid, color):
    return (f'<radialGradient id="{gid}"><stop offset="0" stop-color="{color}" stop-opacity=".18"/>'
            f'<stop offset="1" stop-color="{color}" stop-opacity="0"/></radialGradient>')


# ── GitHub data ──────────────────────────────────────────────────────────────
def token():
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"]
    try:
        return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=30).stdout.strip() or None
    except Exception:
        return None


def http(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "github-profile-generator", **(headers or {})})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404 or attempt == 3:
                raise
        except Exception:
            if attempt == 3:
                raise
        time.sleep(3)


QUERY = """query($login: String!) { user(login: $login) {
  followers { totalCount }
  contributionsCollection {
    totalCommitContributions
    contributionCalendar { totalContributions weeks { contributionDays { contributionCount date } } }
  }
  repositories(ownerAffiliations: OWNER, isFork: false, first: 100, privacy: PUBLIC) {
    totalCount
    nodes { stargazerCount languages(first: 10, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name } } } }
  }
} }"""


def github_stats():
    t = token()
    if not t:
        raise RuntimeError("no GitHub token")
    body = json.dumps({"query": QUERY, "variables": {"login": USER}}).encode()
    rep = json.loads(http("https://api.github.com/graphql", body,
                          {"Authorization": "Bearer " + t, "Content-Type": "application/json"}))
    if rep.get("errors") or not (rep.get("data") or {}).get("user"):
        raise RuntimeError(str(rep.get("errors"))[:300])
    u = rep["data"]["user"]
    cal = u["contributionsCollection"]["contributionCalendar"]
    days = [d["contributionCount"] for w in cal["weeks"] for d in w["contributionDays"]]
    longest = run = 0
    for c in days:
        run = run + 1 if c else 0
        longest = max(longest, run)
    excluded = set(CONF.get("exclude_languages") or [])
    size = {}
    for repo in u["repositories"]["nodes"]:
        for e in repo["languages"]["edges"]:
            if e["node"]["name"] not in excluded:
                size[e["node"]["name"]] = size.get(e["node"]["name"], 0) + e["size"]
    total = sum(size.values()) or 1
    langs = sorted(((k, v * 100 / total) for k, v in size.items()), key=lambda x: -x[1])
    rest = sum(p for _, p in langs[4:])
    langs = langs[:4] + ([("Other", rest)] if rest > 0.05 else [])
    return dict(contributions=cal["totalContributions"], commits=u["contributionsCollection"]["totalCommitContributions"],
                repos=u["repositories"]["totalCount"], stars=sum(r["stargazerCount"] for r in u["repositories"]["nodes"]),
                followers=u["followers"]["totalCount"], longest=longest, weeks=cal["weeks"], langs=langs)


def public_repo_count():
    try:
        return int(json.loads(http(f"https://api.github.com/users/{USER}"))["public_repos"])
    except Exception:
        return None


# ── Simple Icons (CC0), cached in the repo so runs are stable ──────────────────
ICON_CACHE = os.path.join(ENGINE, "icons.json")


def icon_paths(slugs):
    cache = json.load(io.open(ICON_CACHE, encoding="utf-8")) if os.path.exists(ICON_CACHE) else {}
    changed = False
    for slug in slugs:
        if slug in cache:
            continue
        try:
            raw = http(f"https://cdn.jsdelivr.net/npm/simple-icons@latest/icons/{slug}.svg").decode()
            cache[slug] = raw.split(' d="', 1)[1].split('"', 1)[0]
        except Exception as e:
            print(f"  ! icon '{slug}' unavailable ({e}); using a badge")
            cache[slug] = None
        changed = True
    if changed:
        io.open(ICON_CACHE, "w", encoding="utf-8", newline="\n").write(json.dumps(cache, indent=1, sort_keys=True) + "\n")
    return cache


# ── animation helpers ────────────────────────────────────────────────────────
class Timeline:
    """Everything appears at its own time inside one loop of T seconds, then the loop restarts."""

    def __init__(self, T):
        self.T, self.defs, self.body, self.n = T, [], [], 0

    def k(self, t):
        return f"{min(max(t / self.T, 0), 1):.4f}"

    def show(self, el, t, until=None):
        until = self.T - 0.4 if until is None else until
        self.body.append(f'<g opacity="0"><animate attributeName="opacity" dur="{self.T}s" repeatCount="indefinite" '
                         f'calcMode="discrete" keyTimes="0;{self.k(t)};{self.k(until)}" values="0;1;0"/>{el}</g>')

    def type(self, prompt, cmd, x, y, size, t, cps=16):
        """Prompt appears, then the command is revealed letter by letter behind a moving cursor."""
        cw = TP.width("M", size, "mono", 400)
        self.show(TP.text(prompt, x, y, size, MUT, "mono", 400), t)
        x0 = x + len(prompt) * cw
        self.n += 1
        steps = [t + 0.3 + i / cps for i in range(1, len(cmd) + 1)]
        times = ["0"] + [self.k(s) for s in steps] + [self.k(self.T - 0.4), "1"]
        widths = ["0"] + [n1(i * cw + 1) for i in range(1, len(cmd) + 1)] + ["0", "0"]
        self.defs.append(f'<clipPath id="ty{self.n}"><rect x="{n1(x0 - 1)}" y="{n1(y - size)}" height="{n1(size * 1.5)}" width="0">'
                         f'<animate attributeName="width" dur="{self.T}s" repeatCount="indefinite" calcMode="discrete" '
                         f'keyTimes="{";".join(times)}" values="{";".join(widths)}"/></rect></clipPath>')
        self.body.append(f'<g clip-path="url(#ty{self.n})">{TP.text(cmd, x0, y, size, TXT, "mono", 400)}</g>')
        end = steps[-1]
        xs = [n1(x0 + i * cw) for i in range(len(cmd) + 1)]
        kt = ["0", self.k(t)] + [self.k(s) for s in steps] + [self.k(end + 0.3), "1"]
        kv = [xs[0], xs[0]] + xs[1:] + [xs[-1], xs[-1]]
        self.body.append(f'<rect y="{n1(y - size * .8)}" width="{n1(cw * .9)}" height="{n1(size)}" fill="{ACC}" opacity="0">'
                         f'<animate attributeName="x" dur="{self.T}s" repeatCount="indefinite" calcMode="discrete" '
                         f'keyTimes="{";".join(kt)}" values="{";".join(kv)}"/>'
                         f'<animate attributeName="opacity" dur="{self.T}s" repeatCount="indefinite" calcMode="discrete" '
                         f'keyTimes="0;{self.k(t)};{self.k(end + 0.3)}" values="0;1;0"/></rect>')
        return end

    def bar(self, x, y, w, h, t, dur, color):
        self.body.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" fill="{DIM}" fill-opacity=".55" opacity="0">'
                         f'<animate attributeName="opacity" dur="{self.T}s" repeatCount="indefinite" calcMode="discrete" '
                         f'keyTimes="0;{self.k(t)};{self.k(self.T - .4)}" values="0;1;0"/></rect>')
        self.body.append(f'<rect x="{x}" y="{y}" height="{h}" rx="{h / 2}" fill="{color}" width="0">'
                         f'<animate attributeName="width" dur="{self.T}s" repeatCount="indefinite" '
                         f'keyTimes="0;{self.k(t)};{self.k(t + dur)};{self.k(self.T - .4)};{self.k(self.T - .39)};1" '
                         f'values="0;0;{w};{w};0;0"/></rect>')


def neural_net(x0, y0, w, h, layers, seed, edge_color, pulse_color, pulses=7, edge_op=0.10, node_r=4.5, dur=3.2):
    """A small feed-forward network: faint edges, nodes, and signals travelling input -> output."""
    rnd = random.Random(seed)
    cols = []
    for i, n in enumerate(layers):
        x = x0 + w * i / (len(layers) - 1)
        cols.append([(x, y0 + h * (j + 1) / (n + 1)) for j in range(n)])
    out = []
    for a, b in zip(cols, cols[1:]):
        for p in a:
            for q in b:
                out.append(f'<path d="M{n1(p[0])} {n1(p[1])} L{n1(q[0])} {n1(q[1])}" stroke="{edge_color}" stroke-opacity="{edge_op}"/>')
    for col in cols:
        for x, y in col:
            out.append(f'<circle cx="{n1(x)}" cy="{n1(y)}" r="{node_r}" fill="{BG}" stroke="{edge_color}" stroke-opacity=".45" stroke-width="1.5"/>')
    for i in range(pulses):
        pts = [rnd.choice(col) for col in cols]
        d = "M" + " L".join(f"{n1(x)} {n1(y)}" for x, y in pts)
        begin = n1(i * dur / pulses * 1.7)
        out.append(f'<circle r="3.2" fill="{pulse_color}" opacity="0">'
                   f'<animateMotion path="{d}" dur="{dur}s" begin="{begin}s" repeatCount="indefinite" calcMode="linear"/>'
                   f'<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.1;.85;1" dur="{dur}s" begin="{begin}s" repeatCount="indefinite"/></circle>')
        last = pts[-1]
        out.append(f'<circle cx="{n1(last[0])}" cy="{n1(last[1])}" r="{node_r}" fill="{pulse_color}" opacity="0">'
                   f'<animate attributeName="opacity" values="0;0;.9;0" keyTimes="0;.86;.92;1" dur="{dur}s" begin="{begin}s" repeatCount="indefinite"/></circle>')
    return "".join(out)


def check_mark(x, y, color, s=1.0):
    return (f'<path d="M{n1(x)} {n1(y)} l{n1(6 * s)} {n1(6 * s)} l{n1(13 * s)} {n1(-14 * s)}" stroke="{color}" stroke-width="3" '
            f'fill="none" stroke-linecap="round" stroke-linejoin="round"/>')


# ── hero: a training run ─────────────────────────────────────────────────────
def hero(repo_count):
    W, H, T = 1200, 556, 20
    tl = Timeline(T)
    x, fs = 48, 19
    cw = TP.width("M", fs, "mono")
    t = tl.type("~/lab $ ", "whoami", x, 112, fs, 0.4)
    name_d, name_w = TP.outline(CONF["name"], x, 186, 64, "display", 700, -0.02)
    tl.show(f'<path d="{name_d}" fill="{TXT}"/><rect x="{n1(x + name_w + 10)}" y="166" width="16" height="16" rx="3" fill="{ACC}"/>', t + 0.4)
    tl.show(TP.text(CONF["role"], x, 226, 17, MUT, "mono"), t + 0.8)
    cmd = "python train.py --model=" + CONF["name"].split()[0] + f" --epochs={len(CONF['epochs'])}"
    t = tl.type("~/lab $ ", cmd, x, 290, fs, t + 1.6, cps=20)

    # right panel: loss curve
    px, py, pw, ph = 800, 262, 352, 230
    panel = (f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="14" fill="{BAR}" stroke="{TXT}" stroke-opacity=".07"/>'
             + TP.text("train/loss", px + 18, py + 28, 13, MUT, "mono")
             + "".join(f'<path d="M{px + 46} {n1(py + 52 + i * 46)} H{px + pw - 18}" stroke="{TXT}" stroke-opacity=".06"/>'
                       + TP.text(f"{abs(1.2 - i * .4):.1f}", px + 18, py + 56 + i * 46, 11, DIM, "mono") for i in range(4)))
    cx0, cx1, cy_top, cy_bot = px + 50, px + pw - 22, py + 52, py + 52 + 3 * 46

    def ly(v):
        return cy_bot - min(v, 1.2) / 1.2 * (cy_bot - cy_top)

    rnd = random.Random(7)
    losses = [1.18] + [e["loss"] for e in CONF["epochs"]]
    n_ep, per = len(CONF["epochs"]), 14
    pts = []
    for e in range(n_ep):
        a, b = losses[e], losses[e + 1]
        for i in range(per + (1 if e == n_ep - 1 else 0)):
            f = i / per
            v = b + (a - b) * math.exp(-3.2 * f) - (a - b) * math.exp(-3.2) * f
            v += (rnd.random() - 0.5) * 0.06 * v if 0 < i < per else 0
            pts.append((cx0 + (cx1 - cx0) * (e + f) / n_ep, ly(v)))
    d = "M" + " L".join(f"{n1(a)} {n1(b)}" for a, b in pts)
    area = d + f" L{n1(cx1)} {cy_bot} L{cx0} {cy_bot} Z"

    # epochs
    y, ep_times = 332, []
    bar_x, bar_w = x + 11 * cw, 170
    for i, ep in enumerate(CONF["epochs"]):
        start, fill = t + 0.5 + i * 1.55, 1.25
        ep_times.append((start, start + fill))
        tl.show(TP.text(f"epoch {i + 1}/{n_ep}", x, y, 16, MUT, "mono"), start)
        tl.bar(n1(bar_x), y - 10, bar_w, 9, start, fill, ACC)
        tl.show(TP.text(f"loss {ep['loss']:.3f}", bar_x + bar_w + 18, y, 16, TXT, "mono"), start + fill)
        tl.show(TP.text(ep["skill"], bar_x + bar_w + 140, y, 16, ACC2, "mono"), start + fill)
        y += 36
    done = ep_times[-1][1] + 0.5

    # curve draws epoch by epoch
    keys, vals = ["0"], ["1"]
    for i, (s, e) in enumerate(ep_times):
        keys += [tl.k(s), tl.k(e)]
        vals += [n1(1 - i / n_ep), n1(1 - (i + 1) / n_ep)]
    keys.append("1")
    vals.append("0")
    tl.defs.append(f'<linearGradient id="area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{ACC}" stop-opacity=".22"/>'
                   f'<stop offset="1" stop-color="{ACC}" stop-opacity="0"/></linearGradient>'
                   f'<clipPath id="reveal"><rect x="{cx0}" y="{py}" height="{ph}" width="0"><animate attributeName="width" dur="{T}s" '
                   f'repeatCount="indefinite" keyTimes="{";".join(keys)}" values="{";".join(n1((1 - float(v)) * (cx1 - cx0) + 2) for v in vals)}"/></rect></clipPath>')
    curve = (f'<g clip-path="url(#reveal)"><path d="{area}" fill="url(#area)"/>'
             f'<path d="{d}" fill="none" stroke="{ACC}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/></g>')
    ex, ey = pts[-1]
    final = (f'<circle cx="{n1(ex)}" cy="{n1(ey)}" r="5" fill="{ACC}"/>'
             f'<circle cx="{n1(ex)}" cy="{n1(ey)}" r="5" fill="none" stroke="{ACC}" stroke-width="2">'
             f'<animate attributeName="r" values="5;16" dur="1.6s" repeatCount="indefinite"/>'
             f'<animate attributeName="stroke-opacity" values=".9;0" dur="1.6s" repeatCount="indefinite"/></circle>'
             + TP.text(f"{CONF['epochs'][-1]['loss']:.3f}", ex - 8, ey - 14, 13, ACC, "mono", 600, anchor="end"))
    tl.show(panel + curve, t + 0.3)
    tl.show(final, done - 0.4)

    status = CONF["status_line"]
    if repo_count:
        status += f"  ·  {repo_count} public repos"
    tl.show(check_mark(x + 2, y - 8, ACC) + TP.text(status, x + 30, y, 17, TXT, "mono"), done)
    cur_y = y + 48
    tl.show(TP.text("~/lab $ ", x, cur_y, fs, MUT, "mono")
            + f'<rect x="{n1(x + 8 * cw)}" y="{n1(cur_y - fs * .8)}" width="{n1(cw * .9)}" height="{fs}" fill="{ACC}">'
              f'<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;.5;.5;1" dur="1s" repeatCount="indefinite"/></rect>', done + 0.6)

    window = (f'<rect width="{W}" height="48" fill="{BAR}"/><path d="M0 48 H{W}" stroke="{TXT}" stroke-opacity=".08"/>'
              + "".join(f'<circle cx="{28 + i * 22}" cy="24" r="6.5" fill="{c}"/>' for i, c in enumerate((DIM, DIM, ACC)))
              + TP.text(f"{CONF['name'].split()[0]}@lab : ~/train", W / 2, 29, 14, MUT, "mono", anchor="middle"))
    net = neural_net(840, 70, 290, 170, [3, 5, 5, 2], 11, TXT, ACC)
    body = (f'<rect width="{W}" height="{H}" fill="url(#dots)"/><ellipse cx="1000" cy="160" rx="380" ry="260" fill="url(#g1)"/>'
            + window + net + "".join(tl.body))
    label = f"Terminal: whoami → {CONF['name']}, {CONF['role']}. A training run whose epochs are my skills: " \
            + ", ".join(e["skill"] for e in CONF["epochs"]) + f". {CONF['status_line']}."
    return svg(W, H, body, label, dots_pattern(TXT) + glow("g1", ACC) + "".join(tl.defs), rx=18, bg=BG)


# ── buttons ──────────────────────────────────────────────────────────────────
def btn_icon(kind, x, y, s, color):
    if kind == "linkedin":
        return (f'<rect x="{x}" y="{y}" width="{s}" height="{s}" rx="{s * .2}" fill="{color}"/>'
                + TP.text("in", x + s / 2, y + s * .76, s * .68, BAR, "display", 700, -0.02, "middle"))
    if kind == "email":
        return (f'<g fill="none" stroke="{color}" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round">'
                f'<rect x="{x}" y="{n1(y + s * .15)}" width="{s}" height="{n1(s * .7)}" rx="4"/>'
                f'<path d="M{x + 2} {n1(y + s * .2)} L{n1(x + s / 2)} {n1(y + s * .55)} L{x + s - 2} {n1(y + s * .2)}"/></g>')
    r = s / 2
    cx, cy = x + r, y + r
    return (f'<g fill="none" stroke="{color}" stroke-width="2.4"><circle cx="{cx}" cy="{cy}" r="{r - 1}"/>'
            f'<ellipse cx="{cx}" cy="{cy}" rx="{n1(r * .45)}" ry="{r - 1}"/><path d="M{x + 1} {cy} H{x + s - 1}"/></g>')


def button(kind, label, highlight=False):
    W, H = 400, 96
    tw = TP.width(label, 28, "display", 600)
    x = (W - (34 + 20 + tw)) / 2
    body = (f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="{H / 2 - 1}" fill="{BAR}" stroke="{TXT}" stroke-opacity=".12" stroke-width="2"/>'
            + btn_icon(kind, round(x, 1), H / 2 - 17, 34,ACC if highlight else TXT)
            + TP.text(label, x + 54, H / 2 + 10, 28, TXT, "display", 600))
    if highlight:
        body += (f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="{H / 2 - 1}" fill="none" stroke="{ACC}" stroke-width="2.5" '
                 f'pathLength="100" stroke-dasharray="18 82" stroke-linecap="round">'
                 f'<animate attributeName="stroke-dashoffset" values="0;-100" dur="4s" repeatCount="indefinite"/></rect>')
    return svg(W, H, body, label)


# ── section titles ───────────────────────────────────────────────────────────
TITLE_CYCLE = 10


def section_title(index, label, theme, delay=0.0):
    th = THEMES[theme]
    W, H = 1200, 96
    num = f"{index:02d}"
    body = TP.text(num, 2, 66, 22, th["acc"], "mono", 600)
    d, w = TP.outline(label, 50, 70, 50, "display", 700, -0.02)
    body += f'<path d="{d}" fill="{th["text"]}"/>'
    lx = 50 + w + 28
    lw = W - lx - 22
    kt = lambda s: f"{min(max((delay + s) / TITLE_CYCLE, 0), 1):.4f}"
    body += (f'<rect x="{n1(lx)}" y="51" height="2" fill="{th["line"]}" fill-opacity=".18" width="0">'
             f'<animate attributeName="width" dur="{TITLE_CYCLE}s" repeatCount="indefinite" calcMode="spline" '
             f'keyTimes="0;{kt(.2)};{kt(1.4)};1" values="0;0;{n1(lw)};{n1(lw)}" keySplines="0 0 1 1;.3 .7 .2 1;0 0 1 1"/></rect>'
             f'<rect y="45" width="14" height="14" rx="3" fill="{th["acc"]}" x="{n1(lx)}">'
             f'<animate attributeName="x" dur="{TITLE_CYCLE}s" repeatCount="indefinite" calcMode="spline" '
             f'keyTimes="0;{kt(.2)};{kt(1.4)};1" values="{n1(lx)};{n1(lx)};{n1(lx + lw)};{n1(lx + lw)}" keySplines="0 0 1 1;.3 .7 .2 1;0 0 1 1"/></rect>')
    return svg(W, H, body, label)


# ── STAR case cards ──────────────────────────────────────────────────────────
CARD_W, PAD, LBL_W = 600, 30, 104
STAR_ROWS = (("situation", "SITUATION"), ("action", "ACTION"), ("result", "RESULT"))


def card_layout(c):
    title = TP.wrap(c["title"], 25, CARD_W - 2 * PAD, "display", 700, max_lines=2)
    rows = [(lab, TP.wrap(c[key], 15, CARD_W - 2 * PAD - LBL_W, "display", 400, max_lines=2)) for key, lab in STAR_ROWS]
    return title, rows


def card_height(c):
    title, rows = card_layout(c)
    return 64 + len(title) * 32 + 14 + sum(len(r) * 21 + 16 for _, r in rows) + 82


def case_card(i, c, theme, H):
    th = THEMES[theme]
    title, rows = card_layout(c)
    cyc = 12
    body = [f'<rect x="1" y="1" width="{CARD_W - 2}" height="{H - 2}" rx="16" fill="{th["card"]}" stroke="{th["stroke"]}" stroke-width="1.5"/>']
    # accent line that sweeps along the top edge
    body.append(f'<rect x="{PAD}" y="1" height="3" rx="1.5" fill="{th["acc"]}" width="0">'
                f'<animate attributeName="width" dur="{cyc}s" begin="{i * .35:.2f}s" repeatCount="indefinite" calcMode="spline" '
                f'keyTimes="0;.12;1" values="0;{CARD_W - 2 * PAD};{CARD_W - 2 * PAD}" keySplines=".3 .7 .2 1;0 0 1 1"/></rect>')
    case_id = f"case_{i + 1:02d}"
    _, iw = TP.outline(case_id, PAD, 46, 13, "mono", 600)
    body.append(TP.text(case_id, PAD, 46, 13, th["acc"], "mono", 600)
                + TP.text("  ·  " + c["tag"], PAD + iw, 46, 13, th["muted"], "mono"))
    y = 64 + 22
    for line in title:
        body.append(TP.text(line, PAD, y, 25, th["text"], "display", 700, -0.01))
        y += 32
    y += 6
    for k, (lab, lines) in enumerate(rows):
        row = [f'<rect x="{PAD}" y="{y - 14}" width="{LBL_W - 16}" height="22" rx="5" fill="{th["chip"]}" stroke="{th["stroke"]}"/>',
               TP.text(lab, PAD + (LBL_W - 16) / 2, y + 1, 10.5, th["acc"] if k == 2 else th["muted"], "mono", 700, 0.06, "middle")]
        for j, line in enumerate(lines):
            row.append(TP.text(line, PAD + LBL_W, y + 2 + j * 21, 15, th["text"], "display", 400, opacity=None if k == 2 else 0.86))
        t0 = 0.5 + k * 0.3 + (i % 2) * 0.15
        body.append(f'<g><animate attributeName="opacity" dur="{t0 + .6:.2f}s" fill="freeze" values="0;0;1" '
                    f'keyTimes="0;{t0 / (t0 + .6):.4f};1"/>{"".join(row)}</g>')
        y += len(lines) * 21 + 16
    # metric strip
    sy = H - 66
    body.append(f'<path d="M{PAD} {sy} H{CARD_W - PAD}" stroke="{th["line"]}" stroke-opacity=".10"/>')
    _, mw = TP.outline(c["metric"], PAD, sy + 46, 30, "display", 700, -0.02)
    body.append(TP.text(c["metric"], PAD, sy + 46, 30, th["acc"], "display", 700, -0.02))
    body.append(TP.text(c["metric_label"], PAD + mw + 16, sy + 41, 14, th["muted"], "display", 500))
    if c.get("repo"):
        body.append(TP.text("view repo →", CARD_W - PAD, sy + 41, 13, th["muted"], "mono", 500, anchor="end"))
    label = f"Case study: {c['title']}. Situation: {c['situation']} Action: {c['action']} Result: {c['result']} ({c['metric']} {c['metric_label']})"
    return svg(CARD_W, H, "".join(body), label)


# ── stack ────────────────────────────────────────────────────────────────────
def stack(theme, icons):
    th = THEMES[theme]
    W, X0, ROW, CH, GAP, FS = 1200, 230, 58, 42, 12, 17
    body, y, rank = [], 4, 0
    cats = CONF["stack"]
    for ci, cat in enumerate(cats):
        x, lines, cur = X0, [], []
        for tool in cat["tools"]:
            w = 14 + 22 + 10 + TP.width(tool["name"], FS, "display", 500) + 16
            if cur and x + w > W:
                lines.append(cur)
                cur, x = [], X0
            cur.append((tool, x, w))
            x += w + GAP
        if cur:
            lines.append(cur)
        body.append(TP.text(cat["name"].upper(), 2, y + ROW / 2 + 5, 13, th["muted"], "mono", 600, 0.08))
        for line in lines:
            cy = y + ROW / 2
            for tool, tx, w in line:
                p = icons.get(tool.get("icon")) if tool.get("icon") else None
                if p:
                    ic = f'<path transform="translate({n1(tx + 14)} {n1(cy - 11)}) scale({22 / 24:.4f})" d="{p}" fill="{th["text"]}"/>'
                else:
                    ic = (f'<rect x="{n1(tx + 14)}" y="{n1(cy - 11)}" width="22" height="22" rx="6" fill="{th["acc"]}" fill-opacity=".16"/>'
                          + TP.text(tool["name"][0].upper(), tx + 25, cy + 5, 13, th["acc"], "mono", 700, anchor="middle"))
                chip = (f'<rect x="{n1(tx)}" y="{n1(cy - CH / 2)}" width="{n1(w)}" height="{CH}" rx="{CH / 2}" fill="{th["chip"]}" stroke="{th["stroke"]}"/>'
                        + ic + TP.text(tool["name"], tx + 46, cy + 6, FS, th["text"], "display", 500))
                a = (0.3 + rank * 0.06) / 14
                body.append(f'<g><animate attributeName="opacity" dur="14s" repeatCount="indefinite" values="0;0;1;1;0" '
                            f'keyTimes="0;{a:.4f};{a + .04:.4f};.97;1"/>'
                            f'<animateTransform attributeName="transform" type="translate" dur="14s" repeatCount="indefinite" calcMode="spline" '
                            f'values="0 8;0 8;0 0;0 0" keyTimes="0;{a:.4f};{a + .04:.4f};1" keySplines="0 0 1 1;.2 .8 .3 1;0 0 1 1"/>{chip}</g>')
                rank += 1
            y += ROW
        if ci < len(cats) - 1:
            body.append(f'<path d="M0 {n1(y + 4)} H{W}" stroke="{th["line"]}" stroke-opacity=".08"/>')
            y += 10
    label = "Stack. " + " ".join(f"{c['name']}: {', '.join(t['name'] for t in c['tools'])}." for c in cats)
    return svg(W, math.ceil(y + 6), "".join(body), label)


# ── numbers ──────────────────────────────────────────────────────────────────
CYCLE, ROLL = 14, 1.6


def rolling_number(s, x, y, size, color, uid, delay, defs):
    """Each digit spins like a mechanical counter, then lands on its value."""
    step = size * 1.15
    out, cx = [], x
    for i, ch in enumerate(s):
        w = TP.width(ch, size, "display", 700)
        if ch.isdigit():
            target = 10 + int(ch)
            defs.append(f'<clipPath id="c{uid}{i}"><rect x="{n1(cx - 2)}" y="{n1(y - size * .78)}" width="{n1(w + 4)}" height="{n1(size * .9)}"/></clipPath>')
            stack_ = "".join(f'<use href="#d{j % 10}" xlink:href="#d{j % 10}" y="{n1(j * step)}"/>' for j in range(target + 1))
            out.append(f'<g clip-path="url(#c{uid}{i})"><g transform="translate({n1(cx)} {n1(y)})"><g>'
                       f'<animateTransform attributeName="transform" type="translate" dur="{CYCLE}s" begin="{delay + i * .07:.2f}s" '
                       f'repeatCount="indefinite" calcMode="spline" values="0 0;0 {n1(-target * step)};0 {n1(-target * step)}" '
                       f'keyTimes="0;{ROLL / CYCLE:.3f};1" keySplines=".2 .8 .2 1;0 0 1 1"/>{stack_}</g></g></g>')
        else:
            out.append(TP.text(ch, cx, y, size, color, "display", 700))
        cx += w
    return "".join(out), cx - x


def numbers(theme, D):
    th = THEMES[theme]
    W = 1200
    defs = ["".join(f'<path id="d{n}" d="{TP.outline(str(n), 0, 0, 56, "display", 700)[0]}" fill="{th["text"]}"/>' for n in range(10))]
    body = []
    blocks = [(f"{D['contributions']:,}", "contributions", "last 12 months"), (f"{D['commits']:,}", "commits", "public, last 12 months"),
              (f"{D['repos']:,}", "repositories", "public, not forks"), (f"{D['longest']:,}", "day streak", "longest, last 12 months")]
    col = W / 4
    for i, (v, l1, l2) in enumerate(blocks):
        x = i * col + (0 if i == 0 else 26)
        if i:
            body.append(f'<path d="M{n1(i * col)} 12 V118" stroke="{th["line"]}" stroke-opacity=".10"/>')
        num, w = rolling_number(v, x, 66, 56, th["text"], i, .3 + i * .15, defs)
        body.append(num + f'<rect x="{n1(x + w + 8)}" y="50" width="11" height="11" rx="2.5" fill="{th["acc"]}"/>')
        body.append(TP.text(l1.upper(), x + 2, 98, 12.5, th["muted"], "mono", 600, 0.08))
        body.append(TP.text(l2, x + 2, 118, 13, th["muted"], "display", 400))

    # contribution heatmap, redrawn in the profile colours with a wave running across it
    y0, cell, gap = 158, 17, 5
    weeks = D["weeks"][-53:]
    mx = max([d["contributionCount"] for w in weeks for d in w["contributionDays"]] + [1])
    for wi, w in enumerate(weeks):
        for d in w["contributionDays"]:
            wd = time.strptime(d["date"], "%Y-%m-%d").tm_wday  # Monday=0
            row = (wd + 1) % 7  # GitHub rows start on Sunday
            c = d["contributionCount"]
            x, y = 2 + wi * (cell + gap), y0 + row * (cell + gap)
            if not c:
                body.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="4" fill="{th["empty"]}"/>')
                continue
            op = (0.35, 0.55, 0.78, 1)[min(3, int(4 * c / (mx + 1)))]
            a = (0.2 + wi * 0.035) / CYCLE
            body.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="4" fill="{th["acc"]}" fill-opacity="{op}">'
                        f'<animate attributeName="fill-opacity" dur="{CYCLE}s" repeatCount="indefinite" '
                        f'values="{op};{op};1;{op};{op}" keyTimes="0;{a:.4f};{a + .03:.4f};{a + .08:.4f};1"/></rect>')
    y = y0 + 7 * (cell + gap) + 36

    # languages
    body.append(TP.text("LANGUAGES", 2, y, 12.5, th["muted"], "mono", 600, 0.08))
    bx, bw = 150, W - 152
    palette = [th["acc"], th["acc2"], th["text"], th["muted"], th["stroke"]]
    a0, a1 = .3 / CYCLE, (.3 + ROLL + .4) / CYCLE
    body.append(f'<clipPath id="langbar"><rect x="{bx}" y="{y - 11}" height="8" rx="4" width="0"><animate attributeName="width" dur="{CYCLE}s" '
                f'repeatCount="indefinite" calcMode="spline" values="0;0;{bw};{bw}" keyTimes="0;{a0:.4f};{a1:.4f};1" '
                f'keySplines="0 0 1 1;.25 .8 .25 1;0 0 1 1"/></rect></clipPath><g clip-path="url(#langbar)">')
    x = bx
    for i, (k, p) in enumerate(D["langs"]):
        w = bw * p / 100
        body.append(f'<rect x="{n1(x)}" y="{y - 11}" width="{n1(w + .5)}" height="8" fill="{palette[i % 5]}"/>')
        x += w
    body.append("</g>")
    x = bx
    for i, (k, p) in enumerate(D["langs"]):
        s = f"{k} {p:.1f}%" if p >= 1 else f"{k} <1%"
        body.append(f'<circle cx="{x + 5}" cy="{y + 24}" r="5" fill="{palette[i % 5]}"/>' + TP.text(s, x + 16, y + 30, 15, th["text"], "display", 500))
        x += 16 + TP.width(s, 15, "display", 500) + 28
    y += 70
    body.append(f'<circle cx="7" cy="{y - 5}" r="4.5" fill="{th["acc"]}"><animate attributeName="opacity" values="1;.2;1" dur="2.4s" repeatCount="indefinite"/></circle>'
                + TP.text("live from the GitHub API · refreshed every 6 hours", 22, y, 13, th["muted"], "mono"))
    label = (f"In numbers: {D['contributions']} contributions and {D['commits']} public commits in the last 12 months, "
             f"{D['repos']} public repositories, longest streak {D['longest']} days. Languages: "
             + ", ".join(f"{k} {p:.1f}%" for k, p in D["langs"]) + ".")
    return svg(W, y + 14, "".join(body), label, "".join(defs))


# ── footer ───────────────────────────────────────────────────────────────────
def footer():
    W, H = 1200, 420
    net = neural_net(40, 20, W - 80, H - 40, [4, 6, 7, 6, 4], 3, TXT, ACC, pulses=12, edge_op=.05, node_r=3.5, dur=4)
    d1, w1 = TP.outline("got data? ", 0, 0, 84, "display", 700, -0.03)
    d2, w2 = TP.outline("let's talk.", 0, 0, 84, "display", 700, -0.03)
    x0 = (W - w1 - w2) / 2
    title = TP.text("got data? ", x0, 170, 84, TXT, "display", 700, -0.03) + TP.text("let's talk.", x0 + w1, 170, 84, ACC, "display", 700, -0.03)
    sub = TP.text("Computer vision, NLP, GenAI and RAG · freelance missions or a full-time role.", W / 2, 222, 22, MUT, "display", 400, anchor="middle")
    bw, bh = 280, 60
    bx, by = (W - bw) / 2, 266
    btn = (f'<rect x="{n1(bx)}" y="{by}" width="{bw}" height="{bh}" rx="{bh / 2}" fill="{ACC}"/>'
           f'<rect x="{n1(bx)}" y="{by}" width="{bw}" height="{bh}" rx="{bh / 2}" fill="none" stroke="{ACC}" stroke-width="2">'
           f'<animate attributeName="stroke-opacity" values=".8;0" dur="2s" repeatCount="indefinite"/>'
           f'<animate attributeName="stroke-width" values="2;14" dur="2s" repeatCount="indefinite"/></rect>'
           + TP.text("send a message  →", W / 2, by + 38, 21, BG, "display", 700, anchor="middle"))
    body = f'<rect width="{W}" height="{H}" fill="url(#dots)"/><ellipse cx="600" cy="200" rx="560" ry="240" fill="url(#g2)"/>' + net \
        + '<ellipse cx="600" cy="215" rx="520" ry="190" fill="url(#veil)"/>' + title + sub + btn
    return svg(W, H, body, "Got data? Let's talk. Computer vision, NLP, GenAI and RAG: freelance missions or a full-time role.",
               dots_pattern(TXT, .05) + glow("g2", ACC)
               + f'<radialGradient id="veil"><stop offset=".55" stop-color="{BG}" stop-opacity=".92"/><stop offset="1" stop-color="{BG}" stop-opacity="0"/></radialGradient>',
               rx=18, bg=BG)


# ── README ───────────────────────────────────────────────────────────────────
def themed(name, alt, width="100%"):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="profile/images/{name}-dark.svg">'
            f'<img src="profile/images/{name}-light.svg" alt="{esc(alt)}" width="{width}"></picture>')


def readme(has_numbers):
    L = CONF["links"]
    mail = f"mailto:{L['email']}"
    parts = [
        f'<p align="center"><img src="profile/images/hero.svg" alt="{esc(CONF["name"])}: {esc(CONF["role"])}" width="100%"></p>',
        '<p align="center">'
        f'<a href="{L["linkedin"]}"><img src="profile/images/btn-linkedin.svg" alt="LinkedIn" height="44"></a>&nbsp;'
        f'<a href="{mail}"><img src="profile/images/btn-email.svg" alt="Email me" height="44"></a>&nbsp;'
        f'<a href="{L["website"]}"><img src="profile/images/btn-website.svg" alt="Portfolio" height="44"></a></p>',
        "<br>", themed("title-about", "about"), "", CONF["about"].strip(), "", "<br>",
        themed("title-cases", "case studies"), "",
        "<sub>Each card follows the STAR method: Situation, Action, Result. Click a card to open its repository.</sub>", "",
    ]
    cards = []
    for i, c in enumerate(CONF["cases"]):
        img = themed(f"case-{i + 1}", c["title"], "49%")
        cards.append(f'<a href="https://github.com/{USER}/{c["repo"]}">{img}</a>' if c.get("repo") else img)
    for i in range(0, len(cards), 2):
        parts.append('<p align="center">' + " ".join(cards[i:i + 2]) + "</p>")
    parts += ["<br>", themed("title-stack", "stack"), themed("stack", "stack"), "<br>"]
    if has_numbers:
        parts += [themed("title-numbers", "in numbers"), themed("numbers", "GitHub numbers"), "<br>"]
    parts += [f'<p align="center"><a href="{mail}"><img src="profile/images/footer.svg" alt="Got data? Let\'s talk." width="100%"></a></p>',
              f'<p align="center"><sub>Images generated from <a href="profile/profile.yml">profile.yml</a> by a GitHub Action.</sub></p>']
    return "\n".join(parts) + "\n"


# ── write ────────────────────────────────────────────────────────────────────
def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    old = io.open(path, encoding="utf-8").read() if os.path.exists(path) else None
    if old != content:
        io.open(path, "w", encoding="utf-8", newline="\n").write(content)
        return True
    return False


def main():
    images = {"hero.svg": hero(public_repo_count()), "footer.svg": footer(),
              "btn-linkedin.svg": button("linkedin", "LinkedIn"), "btn-email.svg": button("email", "Email me", True),
              "btn-website.svg": button("website", "Portfolio")}
    titles = [("about", "about"), ("cases", "case studies"), ("stack", "stack"), ("numbers", "in numbers")]
    icons = icon_paths([t["icon"] for c in CONF["stack"] for t in c["tools"] if t.get("icon")])
    H = max(card_height(c) for c in CONF["cases"])
    for theme in THEMES:
        for k, (key, label) in enumerate(titles):
            images[f"title-{key}-{theme}.svg"] = section_title(k + 1, label, theme, k * .4)
        for i, c in enumerate(CONF["cases"]):
            images[f"case-{i + 1}-{theme}.svg"] = case_card(i, c, theme, H)
        images[f"stack-{theme}.svg"] = stack(theme, icons)
    keep = set()
    try:
        D = github_stats()
        for theme in THEMES:
            images[f"numbers-{theme}.svg"] = numbers(theme, D)
    except Exception as e:
        print(f"  ! GitHub stats unavailable, keeping the previous images: {e}")
        keep = {f"numbers-{t}.svg" for t in THEMES}
    has_numbers = "numbers-dark.svg" in images or os.path.exists(os.path.join(IMAGES, "numbers-dark.svg"))
    changed = [n for n, c in images.items() if write(os.path.join(IMAGES, n), c)]
    for f in os.listdir(IMAGES):
        if f.endswith(".svg") and f not in images and f not in keep:
            os.remove(os.path.join(IMAGES, f))
            changed.append(f + " (removed)")
    if write(os.path.join(ROOT, "README.md"), readme(has_numbers)):
        changed.append("README.md")
    print("changed: " + (", ".join(changed) if changed else "nothing"))


if __name__ == "__main__":
    main()
