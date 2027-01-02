#!/usr/bin/env python3
"""Build static Briefed pages from editions/YYYY-MM-DD.json (public schema v1).

Optional night addenda: editions/YYYY-MM-DD-night.json, published at /briefed/YYYY-MM-DD-night/.
They are listed in the archive and linked from that morning's edition; they never replace
"today's edition" on the homepage.

Usage: python3 tools/build_briefed.py [--root .] [--preview EDITION.json]
--preview builds a local-only preview from one edition (it ignores the launch date and
does not touch the sitemap). Output always goes under <root>/briefed/.
Also writes /briefed/podcast.xml from any Briefed-<date>.mp3 found next to that day's
edition page (itunes:duration is read with ffprobe). Shared look: the CSS is copied
from index.html's <style> at build time.
"""
import argparse, html, json, os, re, shutil, subprocess, sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
LAUNCH = "2026-10-24"  # first published day
SITE = "https://ljiindustries.com"
FORBIDDEN = [re.compile(p, re.I) for p in [r"\$\s?\d+\s?(/mo|per month|a month)", r"\bpricing\b", r"\bsubscribe now\b"]]
MAX_FOREIGN = 2
# Owner-name guard stored as sha256 of the lowercased word, so the name itself is never in the repo.
import hashlib
NAME_HASHES = {"401c866f250a30540d403f4dd498cf7ace2222bb90eb68a5bff5823fb20dc643"}

e = html.escape


def safe_url(u):
    """Only allow http(s) links from edition data (blocks javascript:/data: hrefs)."""
    u = str(u or "").strip()
    return u if re.match(r"(?i)^https?://", u) else "#"

def ed_slug(ed):
    return ed.get("slug") or ed["date"]

def load_editions(d):
    out = []
    if not os.path.isdir(d): return out
    for n in sorted(os.listdir(d)):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", n):
            out.append(validate(json.load(open(os.path.join(d, n)))))
    return out

def load_addenda(d):
    out = []
    if not os.path.isdir(d): return out
    for n in sorted(os.listdir(d)):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}-night\.json", n):
            out.append(validate(json.load(open(os.path.join(d, n)))))
    return out

def validate(ed):
    assert ed.get("schemaVersion") == 1, "schemaVersion must be 1"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", ed["date"]), f"bad date: {ed.get('date')}"
    kind = ed.get("kind", "daily")
    assert kind in ("daily", "night"), f"{ed['date']}: unknown kind {kind}"
    if kind == "night":
        assert ed.get("slug") == ed["date"] + "-night", f"{ed['date']}: night slug must be {ed['date']}-night"
    foreign = [s for s in ed["stories"] if s.get("region") == "foreign"]
    assert len(foreign) <= MAX_FOREIGN, f"{ed['date']}: more than {MAX_FOREIGN} foreign stories"
    for s in foreign:
        assert s.get("whyItMattersToUS"), f"{ed['date']}: foreign story {s['id']} lacks whyItMattersToUS"
    for s in ed["stories"]:
        s.pop("quotes", None); s.pop("claims", None)  # verification quotes OFF
    blob = json.dumps(ed)
    for w in set(re.findall(r"[a-z]+", blob.lower())):
        assert hashlib.sha256(w.encode()).hexdigest() not in NAME_HASHES, f"{ed['date']}: owner name found"
    for p in FORBIDDEN:
        assert not p.search(blob), f"{ed['date']}: forbidden text matched {p.pattern}"
    return ed

def site_css(root):
    src = open(os.path.join(root, "index.html"), encoding="utf-8").read()
    m = re.search(r"<style>(.*?)</style>", src, re.S)
    return m.group(1).strip()

def header(root_rel="/"):
    return f'''<header class="nav">
  <div class="wrap">
    <a href="/" class="logo" aria-label="LJI Industries home">
      <img class="logo-lockup" src="/logo-lockup.svg?v=2" alt="LJI Industries" width="218" height="46">
    </a>
    <button class="menu-btn" aria-label="Open menu" aria-expanded="false" onclick="var n=document.getElementById('nav');n.classList.toggle('open');this.setAttribute('aria-expanded',n.classList.contains('open'))">&#9776;</button>
    <ul class="nav-links" id="nav">
      <li><a href="/#work">What we publish</a></li>
      <li><a href="/briefed/">Today's Briefed</a></li>
      <li><a href="/briefed/archive/">Archive</a></li>
      <li><a href="/briefed/about/">About Briefed</a></li>
      <li><a href="/notes/">Field notes</a></li>
    </ul>
  </div>
</header>'''

BRIEFED_ICONS = '''<link rel="icon" href="/briefed/icons/favicon.ico" sizes="any">
<link rel="icon" href="/briefed/icons/icon-192.png" type="image/png" sizes="192x192">
<link rel="apple-touch-icon" href="/briefed/icons/apple-touch-icon.png" sizes="180x180">
<link rel="manifest" href="/briefed/manifest.webmanifest">
<script>if(window.navigator.standalone===true||(window.matchMedia&&window.matchMedia('(display-mode: standalone)').matches)){document.documentElement.classList.add('b-standalone');}</script>'''
LJI_ICONS = '''<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="icon" href="/favicon-32.png" type="image/png" sizes="32x32">
<link rel="apple-touch-icon" href="/apple-touch-icon.png" sizes="180x180">'''

def app_header():
    return '''<header class="b-apphead"><div class="wrap"><a href="/briefed/" aria-label="Briefed home"><img src="/briefed/icons/icon-mark-only-256.png" alt="" width="28" height="28"><span><b>Briefed</b> by LJI Industries</span></a></div></header>'''

A2HS = r'''<div class="b-a2hs" id="b-a2hs" hidden><div class="wrap"><details><summary>&#9432; Add Briefed to your home screen</summary>
<div class="b-a2hs-steps" data-os="ios">On iPhone or iPad in Safari: tap the Share button <span aria-hidden="true">&#x2191;&#xFE0E;</span>, then <b>Add to Home Screen</b>, then <b>Add</b>.</div>
<div class="b-a2hs-steps" data-os="android"><span class="b-a2hs-manual">In Chrome: tap the menu <span aria-hidden="true">&#8942;</span>, then <b>Add to Home screen</b> or <b>Install app</b>.</span> <button type="button" class="b-a2hs-install" hidden>Install</button></div>
</details><button type="button" class="b-a2hs-x" aria-label="Dismiss">&times;</button></div></div>
<script>(function(){var K="briefed-a2hs-dismissed",el=document.getElementById("b-a2hs");if(!el)return;
var ua=navigator.userAgent||"",sa=navigator.standalone===true||(window.matchMedia&&matchMedia("(display-mode: standalone)").matches);
var ios=/iPhone|iPad|iPod/.test(ua)||(/Macintosh/.test(ua)&&navigator.maxTouchPoints>1),iosSafari=ios&&!/CriOS|FxiOS|EdgiOS|OPiOS|GSA\//.test(ua),and=/Android/.test(ua)&&/Chrome\//.test(ua)&&!/EdgA|OPR|SamsungBrowser|Firefox/.test(ua);
try{if(localStorage.getItem(K))return;}catch(e){}
if(sa||!(iosSafari||and))return;
el.querySelectorAll(".b-a2hs-steps").forEach(function(d){d.hidden=d.getAttribute("data-os")!==(iosSafari?"ios":"android");});
el.hidden=false;var dp=null,btn=el.querySelector(".b-a2hs-install");
window.addEventListener("beforeinstallprompt",function(ev){ev.preventDefault();dp=ev;btn.hidden=false;});
btn.addEventListener("click",function(){if(!dp)return;dp.prompt();dp.userChoice.then(function(){dp=null;btn.hidden=true;});});
window.addEventListener("appinstalled",function(){el.hidden=true;});
el.querySelector(".b-a2hs-x").addEventListener("click",function(){el.hidden=true;try{localStorage.setItem(K,"1");}catch(e){}});})();</script>'''

FOOTER = '''<footer>
  <div class="wrap">
    <div class="foot-grid">
      <div>
        <a href="/" class="logo"><img class="logo-icon" src="/favicon.svg" alt="" width="34" height="34"><span>LJI Industries</span></a>
        <p style="margin-top:12px;max-width:320px">A digital content studio. Publisher of Briefed.</p>
      </div>
      <div><h4>Briefed</h4><ul><li><a href="/briefed/">Today's edition</a></li><li><a href="/briefed/archive/">Archive</a></li><li><a href="/briefed/about/">About</a></li></ul></div>
      <div><h4>Company</h4><ul><li><a href="/#work">What we publish</a></li><li><a href="/notes/">Field notes</a></li><li><a href="/#faq">FAQ</a></li></ul></div>
      <div><h4>Contact</h4><ul><li><a href="mailto:info@ljiindustries.com">info@ljiindustries.com</a></li><li>ljiindustries.com</li></ul></div>
    </div>
    <div class="foot-bottom"><span>&copy; <span id="yr">2026</span> LJI Industries. All rights reserved.</span></div>
  </div>
</footer>
<!-- slot:subscribe (follow/subscribe is OFF for now; render here later) -->
<script>document.getElementById('yr').textContent=new Date().getFullYear();document.querySelectorAll('#nav a').forEach(function(a){a.addEventListener('click',function(){document.getElementById('nav').classList.remove('open');});});</script>'''

# Public Cloudflare Web Analytics beacon for ljiindustries.com. Not an API credential.
CF_BEACON_TOKEN = "72d001bbabb842c482d7888f61492a53"
CF_BEACON_SRC = "https://static.cloudflareinsights.com/beacon.min.js"
_CSP_REST = (
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: https://github.com https://*.githubusercontent.com; "
    "media-src 'self' https://github.com https://*.githubusercontent.com; "
    "font-src 'self'; "
)


def content_security_policy(analytics=False):
    """Keep the existing policy. Briefed pages also allow the official beacon hosts."""
    script = "'self' 'unsafe-inline'"
    connect = "'self'"
    if analytics:
        script += " https://static.cloudflareinsights.com"
        connect += " https://cloudflareinsights.com"
    return (
        "default-src 'self'; "
        f"script-src {script}; "
        + _CSP_REST
        + f"connect-src {connect}; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; upgrade-insecure-requests"
    )


def analytics_snippet():
    """One deferred beacon before </body>. Default load is single, so no SPA double count."""
    payload = json.dumps({"token": CF_BEACON_TOKEN}, separators=(", ", ": "))
    return f"<script defer src=\"{CF_BEACON_SRC}\" data-cf-beacon='{payload}'></script>"


def page(title, desc, canonical, body, jsonld=None, extra_head="", og=None, og_url=None):
    is_b = canonical.startswith("/briefed")
    ogtags = og_meta(title, desc, og_url or canonical, og, is_b)
    icons = BRIEFED_ICONS if is_b else LJI_ICONS
    ld = f'<script type="application/ld+json">{json.dumps(jsonld)}</script>' if jsonld else ""
    beacon = "\n" + analytics_snippet() if is_b else ""
    rss_link = '\n<link rel="alternate" type="application/rss+xml" href="/briefed/podcast.xml" title="Briefed podcast">' if is_b else ""
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{content_security_policy(is_b)}"><meta name="referrer" content="strict-origin-when-cross-origin">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{SITE}{canonical}">
<meta name="robots" content="index, follow, max-image-preview:large">
{icons}
<meta name="theme-color" content="#1d4ed8">
<meta name="apple-mobile-web-app-title" content="Briefed">
{ogtags}
<link rel="stylesheet" href="/briefed/site.css">
<link rel="stylesheet" href="/briefed/briefed.css">
<link rel="alternate" type="application/json" href="/briefed/latest.json" title="Briefed latest edition (JSON)">{rss_link}
{ld}{extra_head}
</head>
<body>
{app_header() if is_b else ""}{header()}{A2HS if is_b else ""}
<main id="top">
{body}
</main>
{FOOTER}{beacon}
</body>
</html>
'''

OG_GENERIC = {"image": "/briefed/og/briefed.png", "alt": "Briefed by LJI Industries: the day's news, just the facts, with links to the sources."}

def og_meta(title, desc, url, og, is_b):
    if not is_b:
        return (f'<meta property="og:type" content="website"><meta property="og:site_name" content="LJI Industries">\n'
                f'<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}">\n'
                f'<meta property="og:url" content="{SITE}{url}"><meta property="og:image" content="{SITE}/og-image.png?v=2">')
    og = {**OG_GENERIC, "type": "website", "title": title, "desc": desc, **(og or {})}
    img = SITE + og["image"]
    return "\n".join([
        f'<meta property="og:type" content="{og["type"]}"><meta property="og:site_name" content="Briefed">',
        f'<meta property="og:title" content="{e(og["title"])}"><meta property="og:description" content="{e(og["desc"])}">',
        f'<meta property="og:url" content="{SITE}{url}">',
        f'<meta property="og:image" content="{img}"><meta property="og:image:secure_url" content="{img}"><meta property="og:image:type" content="image/png">',
        f'<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="{e(og["alt"])}">',
        f'<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{e(og["title"])}"><meta name="twitter:description" content="{e(og["desc"])}">',
        f'<meta name="twitter:image" content="{img}"><meta name="twitter:image:alt" content="{e(og["alt"])}">'])

ABBR = {"jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "u.s", "u.k", "mr", "mrs", "ms", "dr", "gov", "sen", "rep", "gen", "st", "jr", "sr", "no", "vs", "inc", "corp", "cir", "d.c", "a.m", "p.m", "lt", "col", "sgt", "dept", "ft"}

def first_sentence(t):
    t = t.strip()
    for m in re.finditer(r"[.!?][\"')\]]?\s+(?=[A-Z\"])", t):
        w = re.findall(r"([A-Za-z.]+)$", t[:m.start()])
        if w and (w[0].lower().rstrip(".") in ABBR or len(w[0]) == 1): continue
        return t[:m.end()].strip()
    return t

def inline_md(text):
    """Escape text, then apply a tiny subset: **bold**, *italic*, and [label](http(s)://...)."""
    text = str(text or "")
    pat = re.compile(r"\*\*(.+?)\*\*|\[([^\]]+)\]\((https?://[^)\s]+)\)|(?<!\*)\*([^*]+)\*(?!\*)")
    parts, pos = [], 0
    for m in pat.finditer(text):
        if m.start() > pos:
            parts.append(e(text[pos:m.start()]))
        if m.group(1) is not None:
            parts.append("<strong>%s</strong>" % e(m.group(1)))
        elif m.group(3) is not None:
            parts.append('<a href="%s" rel="noopener nofollow" target="_blank">%s</a>' % (e(safe_url(m.group(3)), quote=True), e(m.group(2))))
        else:
            parts.append("<em>%s</em>" % e(m.group(4)))
        pos = m.end()
    parts.append(e(text[pos:]))
    return "".join(parts)

def briefing_html(ed, briefing=None, compact=False):
    br = briefing if briefing is not None else (ed.get("briefing") or {} if ed else {})
    if not br: return ""
    def ul(items):
        return "<ul>" + "".join("<li>%s</li>" % inline_md(it) for it in items) + "</ul>"
    cls = "b-brief b-brief-in" if compact else "b-brief"
    blocks = []
    if br.get("quickFacts"):
        blocks.append('<section class="%s"><h3>Quick facts</h3>%s</section>' % (cls, ul(br["quickFacts"])))
    if br.get("notYetConfirmed"):
        blocks.append('<section class="%s b-brief-open"><h3>Not yet confirmed</h3>%s</section>' % (cls, ul(br["notYetConfirmed"])))
    if br.get("related"):
        blocks.append('<section class="%s"><h3>Related same-day development</h3>%s</section>' % (cls, ul(br["related"])))
    if br.get("whatHappensNext"):
        blocks.append('<section class="%s"><h3>What happens next</h3>%s</section>' % (cls, ul(br["whatHappensNext"])))
    return "".join(blocks)

def credits_html(ed):
    creds = ed.get("photoCredits") or []
    if not creds: return ""
    items = []
    for c in creds:
        line = "<strong>%s</strong>" % e(c.get("subject") or "Portrait")
        if c.get("credit"):
            line += " — %s" % e(c["credit"])
        if c.get("license"):
            line += " (%s)" % e(c["license"])
        if c.get("url"):
            label = e(c.get("source") or "Source")
            line += ' · <a href="%s" rel="noopener nofollow" target="_blank">%s</a>' % (e(safe_url(c["url"]), quote=True), label)
        items.append("<li>%s</li>" % line)
    return ('<section class="b-credits"><h3>Portrait credits</h3>'
            '<p class="b-credits-note">Portraits in the thumbnail are official public-domain U.S. government photos. No AI-generated faces.</p>'
            '<ul>%s</ul></section>' % "".join(items))

def addendum_banner(addendum):
    if not addendum: return ""
    slug = ed_slug(addendum)
    lead = (addendum.get("stories") or [{"headline": "Night update"}])[0]["headline"]
    return ('<aside class="b-night card"><span class="eyebrow">Night update</span> '
            '<a href="/briefed/%s/">%s</a></aside>' % (e(slug), e(lead)))

def og_edition(ed, root):
    st = ed["stories"]; lead = st[0] if st else {"headline": "Today's edition", "summary": ""}
    d = date.fromisoformat(ed["date"])
    slug = ed_slug(ed)
    night = ed.get("kind") == "night"
    lab = ("Night update, " + d.strftime("%b %-d")) if night else d.strftime("%a, %b %-d")
    summ = first_sentence(lead.get("summary") or "")
    if len(summ) > 160: summ = summ[:157].rsplit(" ", 1)[0] + "…"
    secs = (ed.get("video") or {}).get("durationSeconds") if (ed.get("video") or {}).get("url") else None
    secs = secs or (ed.get("audio") or {}).get("durationSeconds")
    tail = f"{len(st)} stories" + (f", about {max(1, round(secs / 60))} min" if secs else "")
    if night:
        tail = "Night update · " + tail
    desc = (summ + " " if summ else "") + tail + "."
    import og_card
    og_label = ("Night update, " + d.strftime("%a, %b %-d, %Y")) if night else d.strftime("%a, %b %-d, %Y")
    og_tail = tail if night else tail.replace("stories", "stories today")
    og_card.edition_card(os.path.join(root, "briefed", "og", slug + ".png"), og_label,
                         [x["headline"] for x in st[:5]], og_tail)
    alt = (("Briefed night update for " if night else "Briefed for ") +
           d.strftime("%A, %B %-d, %Y") + ". Top story: " + lead["headline"])
    return {"type": "article", "title": f"Briefed · {lab}: {lead['headline']}", "desc": desc,
            "image": f"/briefed/og/{slug}.png",
            "alt": alt}

def long_date(d):
    y, m, dd = map(int, d.split("-"))
    return date(y, m, dd).strftime("%A, %B %-d, %Y")

def fmt_t(s):
    s = int(s); return f"{s//60}:{s%60:02d}"

def chapter_map(ed):
    a = ed.get("audio") or {}
    return {c["storyId"]: c for c in a.get("chapters", []) if c.get("storyId")}

def first_hand(s):
    items = []
    for q in s.get("firstHand") or []:
        by = " · ".join(e(str(q[k]), quote=True) for k in ("who", "handle", "role") if q.get(k))
        if q.get("date"):
            d = e(str(q["date"]), quote=True)
            by += f' · <time datetime="{d}">{d}</time>'
        u = str(q.get("url") or "").strip()
        if re.match(r"(?i)^https?://", u):
            by += f' · <a href="{e(u, quote=True)}" rel="noopener noreferrer nofollow" target="_blank">Source</a>'
        items.append(f'<figure class="b-fh-item"><blockquote class="b-fh-q">{e(str(q.get("quote") or ""), quote=True)}</blockquote><figcaption class="b-fh-by">{by}</figcaption></figure>')
    return f'<div class="b-fh"><p class="b-fh-h">In their own words</p>{"".join(items)}</div>' if items else ""


def region_name(s):
    """Editions say "world"; the first few said "foreign". Both are World."""
    return "World" if s.get("region") in ("world", "foreign") else "U.S."


def story_card(s, n, chap, topics=()):
    badge = {"cleared": ("Cleared", "ok"), "sourced": ("Sourced", "ok"), "reported-only": ("Reported only", "warn"), "claimed": ("Claimed", "warn")}.get(s.get("status"), (s.get("statusLabel") or s.get("status", "").title(), "warn"))
    region = region_name(s)
    loc = f' · {e(s["location"])}' if s.get("location") else ""
    summ = f'<p class="b-sum">{inline_md(s["summary"])}</p>' if s.get("summary") else ""
    why = f'<p class="b-why"><strong>Why it matters to the US:</strong> {e(s["whyItMattersToUS"])}</p>' if s.get("whyItMattersToUS") else ""
    outs = "".join(
        (f'<a class="b-chip" href="{e(safe_url(o["url"]))}" rel="noopener nofollow" target="_blank">{e(o["name"])}</a>' if o.get("url") else f'<span class="b-chip">{e(o["name"])}</span>')
        for o in s.get("outlets", []))
    offs = "".join(f'<a href="{e(safe_url(u))}" rel="noopener nofollow" target="_blank">{e(re.sub(r"^https?://(www\\.)?", "", u).split("/")[0])}</a>' for u in s.get("officialSources", []))
    offs = f'<p class="b-off">Checked against: {offs}</p>' if offs else ""
    note = f'<p class="b-note">{e(s["statusNote"])}</p>' if s.get("statusNote") else ""
    fh = first_hand(s)
    brief = briefing_html(None, s.get("briefing") or {}, compact=True)
    listen = (f'<button class="b-listen" type="button" data-start="{chap["start"]:.3f}" data-story="{e(s["id"])}" aria-label="Listen to this story, starts at {fmt_t(chap["start"])}">&#9654; Listen <span>{fmt_t(chap["start"])}</span></button>') if chap else ""
    lead = " b-lead" if n == 0 else ""
    more = " · ".join(f'<a href="/briefed/topics/{slug}/">{e(title)}</a>' for slug, title in topics)
    more = f'<p class="b-off">Full timeline: {more}</p>' if more else ""
    return f'''<article class="b-story card{lead}" id="story-{e(s["id"])}" data-story="{e(s["id"])}">
  <div class="b-meta"><span class="eyebrow">{"Lead story · " if n == 0 else ""}{region}{loc}</span><span class="b-badge {badge[1]}">{e(badge[0])}</span></div>
  <h2 class="b-head">{e(s["headline"])}</h2>
  {summ}{why}{note}{fh}{brief}
  <div class="b-chips" aria-label="Original reporting">{outs}</div>
  {offs}{more}
  {listen}
  <div class="b-vote" data-story="{e(s["id"])}"><span class="b-vote-q">Was this useful?</span><button type="button" class="b-vote-b" data-vote="yes" aria-pressed="false">&#128077; Yes</button><button type="button" class="b-vote-b" data-vote="no" aria-pressed="false">&#128078; No</button><span class="b-vote-t" aria-live="polite"></span></div>
</article>'''

def short_date(d):
    y, m, dd = map(int, d.split("-"))
    return date(y, m, dd).strftime("%a, %b %-d, %Y")

def media_chapters(ed):
    v = ed.get("video") or {}
    if v.get("url") and v.get("chapters"): return v["chapters"]
    return (ed.get("audio") or {}).get("chapters", [])

AI_TITLE = "Narrated by AI-generated voices from Briefed's written edition."

def player(ed):
    """Compact media block. Video (if present) on top with a synced story panel; else a one-line audio player."""
    v, a = ed.get("video") or {}, ed.get("audio") or {}
    has_video = bool(v.get("url"))
    if not has_video and not a.get("url"): return "", ""
    chaps = media_chapters(ed)
    items = "".join('<li><button type="button" data-start="%.3f" data-end="%.3f" data-story="%s"><span class="t">%s</span> %s</button></li>'
                    % (c["start"], c.get("end") or 0, e(c.get("storyId") or ""), fmt_t(c["start"]), e(c["title"])) for c in chaps)
    dur = (v if has_video else a).get("durationSeconds") or 0
    toggle = ('<details class="b-chap"><summary>Chapters (%d)</summary><ol class="b-chapters">%s</ol></details>' % (len(chaps), items)) if chaps else ""
    ai = ""  # No "AI-voiced" badge on the site (owner decision, Nov 16)
    if has_video:
        poster = ' poster="%s"' % e(v["poster"]) if v.get("poster") else ""
        media = ('<div class="b-grid"><div class="b-video-wrap"><video id="b-media" class="b-video" controls playsinline preload="metadata"%s src="%s"></video></div></div>\n'
                 '<div class="b-mbar">%s<span class="b-mlabel">Video edition &middot; %s</span>%s</div>') % (poster, e(v["url"]), ai, fmt_t(dur), toggle)
    else:
        media = ('<audio id="b-media" preload="metadata" src="%s"></audio>\n'
                 '<noscript><audio controls preload="none" src="%s"></audio></noscript>\n'
                 '<div class="b-mbar"><button type="button" class="b-play" id="b-play" aria-label="Play">&#9654;</button>'
                 '<input type="range" id="b-seek" class="b-seek" min="0" max="%.1f" step="0.1" value="0" aria-label="Seek">'
                 '<span class="b-time" id="b-time">0:00 / %s</span>%s%s</div>') % (e(a["url"]), e(a["url"]), dur, fmt_t(dur), ai, toggle)
    html_ = '<section class="b-player card%s" aria-label="Listen to or watch the edition">\n%s\n</section>' % (" b-has-video" if has_video else "", media)
    return html_, "<script>" + open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "briefed_player.js")).read() + "</script>"

BADGES = {"cleared": ("Cleared", "ok"), "sourced": ("Sourced", "ok"), "reported-only": ("Reported only", "warn"), "claimed": ("Claimed", "warn")}

def panel_data(ed):
    out = {}
    for i, s in enumerate(ed["stories"]):
        bd = BADGES.get(s.get("status"), (s.get("status", "").title(), "warn"))
        kick = ("Lead story · " if i == 0 else "") + (region_name(s)) + ((" · " + s["location"]) if s.get("location") else "")
        out[s["id"]] = {"headline": s["headline"], "summary": s.get("summary"), "why": s.get("whyItMattersToUS"), "statusNote": s.get("statusNote"),
                        "badge": bd[0], "badgeClass": bd[1], "kicker": kick, "outlets": s.get("outlets", []), "officialSources": s.get("officialSources", []), "firstHand": s.get("firstHand", [])}
    return json.dumps({"stories": out}).replace("</", "<\\/")

def daynav(prev_day, next_day):
    if not prev_day and not next_day: return ""  # only one edition: hide the row
    pv = ('<a class="b-pn" href="/briefed/%s/" rel="prev">&larr; Previous day</a>' % prev_day) if prev_day else '<span class="b-pn off" aria-disabled="true">&larr; Previous day</span>'
    nx = ('<a class="b-pn" href="/briefed/%s/" rel="next">Next day &rarr;</a>' % next_day) if next_day else '<span class="b-pn off" aria-disabled="true">Next day &rarr;</span>'
    return '<nav class="b-daynav" aria-label="Edition by day">%s%s</nav>' % (pv, nx)

def daynav_inline(prev_day, next_day):
    pv = ('<a class="b-pi" href="/briefed/%s/" rel="prev" title="Previous day">&larr; Prev</a>' % prev_day) if prev_day else '<span class="b-pi off" aria-disabled="true" title="No earlier edition">&larr; Prev</span>'
    nx = ('<a class="b-pi" href="/briefed/%s/" rel="next" title="Next day">Next &rarr;</a>' % next_day) if next_day else '<span class="b-pi off" aria-disabled="true" title="This is the latest edition">Next &rarr;</span>'
    return pv + nx

def streak_line(ed, all_eds):
    """'Edition #N - published every morning since <start>' from the actual edition files.
    N = position of this edition among all published editions (oldest = #1);
    start = first day of the unbroken daily run that ends at this edition."""
    days = sorted({x["date"] for x in all_eds})
    if ed["date"] not in days: return ""
    i = days.index(ed["date"]); j = i
    while j > 0 and date.fromisoformat(days[j - 1]) == date.fromisoformat(days[j]) - timedelta(days=1): j -= 1
    start = date.fromisoformat(days[j]).strftime("%b %-d, %Y")
    run = "published every morning since %s" % start if i > j else "first published %s" % start
    return '<p class="b-streak"><strong>Edition #%d</strong> &middot; %s</p>' % (i + 1, run)

VOTE_JS = r"""<script>(function(){
/* Static site: votes are stored only in this browser (localStorage). No personal data is sent anywhere.
   To collect votes later, set ENDPOINT to a form/worker URL (and allow it in the CSP connect-src). */
var ENDPOINT='';var KEY='briefed-votes-v1';var ed=(document.querySelector('[data-edition]')||{}).getAttribute?document.querySelector('[data-edition]').getAttribute('data-edition'):'';
function load(){try{return JSON.parse(localStorage.getItem(KEY))||{};}catch(e){return {};}}
function save(v){try{localStorage.setItem(KEY,JSON.stringify(v));}catch(e){}}
function send(id,vote){if(!ENDPOINT)return;try{var b=JSON.stringify({edition:ed,story:id,vote:vote});if(navigator.sendBeacon){navigator.sendBeacon(ENDPOINT,new Blob([b],{type:'application/json'}));}else{fetch(ENDPOINT,{method:'POST',headers:{'Content-Type':'application/json'},body:b,keepalive:true});}}catch(e){}}
function paint(box,vote){box.querySelectorAll('.b-vote-b').forEach(function(b){var on=b.dataset.vote===vote;b.classList.toggle('on',on);b.setAttribute('aria-pressed',on?'true':'false');});var t=box.querySelector('.b-vote-t');if(t)t.textContent=vote?'Thanks for the feedback.':'';}
var votes=load();
document.querySelectorAll('.b-vote').forEach(function(box){var id=ed+'/'+box.dataset.story;paint(box,votes[id]);
 box.querySelectorAll('.b-vote-b').forEach(function(b){b.addEventListener('click',function(){var v=load();if(v[id]===b.dataset.vote)return;v[id]=b.dataset.vote;save(v);paint(box,b.dataset.vote);send(box.dataset.story,b.dataset.vote);});});});
})();</script>"""

def edition_body(ed, is_latest, prev_day=None, next_day=None, all_eds=(), addendum=None, topics=None):
    chaps = {c["storyId"]: c for c in media_chapters(ed) if c.get("storyId")}
    pl, js = player(ed)
    cards = "\n".join(story_card(s, i, chaps.get(s["id"]), (topics or {}).get((ed["date"], s["id"]), ())) for i, s in enumerate(ed["stories"]))
    d = ed["date"]
    slug = ed_slug(ed)
    night = ed.get("kind") == "night"
    if night:
        cards = cards + briefing_html(ed) + credits_html(ed)
    nav = daynav(prev_day, next_day)
    extra_links = ('<a href="/briefed/%s/">Morning edition</a>' % d) if night else ""
    time_label = e(short_date(d) + (" · Night" if night else ""))
    eyebrow = "Night update" if night else ("Today" if is_latest else "Edition")
    streak = ('<p class="b-streak"><strong>Night update</strong> &middot; added to the <a href="/briefed/%s/">%s morning edition</a></p>' % (d, e(long_date(d)))) if night else streak_line(ed, all_eds)
    banner = addendum_banner(addendum)
    return ('<div class="b-stick" id="b-stick"><div class="wrap b-narrow">\n'
      '<div class="b-topline"><h1 class="b-h1"><span class="eyebrow">Briefed &middot; %s</span> <time datetime="%s">%s</time></h1>'
      '<span class="b-links">%s%s<a href="/briefed/topics/">Topics</a><a href="/briefed/archive/">Archive</a><a href="/briefed/about/">About</a></span></div>\n'
      '%s\n</div></div>\n'
      '<section class="b-main"><div class="wrap b-narrow">\n%s%s<p class="b-tag" data-edition="%s">Just the facts, with sources. <a href="/briefed/%s.json">JSON</a></p>\n%s%s\n%s\n'
      '<p class="b-fine">Headlines and summaries are written by Briefed. Each story links to the original reporting; we do not republish article text.</p>\n'
      '</div></section>\n<script type="application/json" id="b-data">%s</script>\n%s%s') % (
      eyebrow, d, time_label, daynav_inline(prev_day, next_day), extra_links, pl, streak, FOLLOW_HTML, slug, slug, banner, cards, nav, panel_data(ed), js, VOTE_JS)


def jsonld_ed(ed, url):
    return {"@context": "https://schema.org", "@type": "ItemList", "name": f"Briefed: {long_date(ed['date'])}",
            "datePublished": ed.get("generatedAt", ed["date"]), "url": SITE + url,
            "publisher": {"@type": "Organization", "name": "LJI Industries", "url": SITE},
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "item": {"@type": "NewsArticle", "headline": s["headline"],
                "citation": [o["url"] for o in s.get("outlets", []) if o.get("url")] + s.get("officialSources", [])}} for i, s in enumerate(ed["stories"])]}

FOLLOW_HTML = (
    '<p class="b-follow">Follow us on: '
    '<a class="b-follow-link" href="https://www.tiktok.com/@briefedtoday3" rel="noopener" target="_blank" aria-label="TikTok">'
    '<svg class="b-follow-icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">'
    '<path fill="currentColor" d="M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z"/>'
    '</svg><span>TikTok</span></a>'
    ', '
    '<a class="b-follow-link" href="https://x.com/briefedtoday" rel="noopener" target="_blank" aria-label="X">'
    '<svg class="b-follow-icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">'
    '<path fill="currentColor" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-4.714-6.231-5.401 6.231H2.744l7.727-8.835L1.254 2.25H8.08l4.253 5.622L18.244 2.25zm-1.161 17.52h1.833L7.084 4.126H5.117z"/>'
    '</svg><span>X</span></a>'
    ', and '
    '<a class="b-follow-link" href="/briefed/podcast.xml" aria-label="Podcast">'
    '<svg class="b-follow-icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">'
    '<path fill="currentColor" d="M6.18 17.82a2.18 2.18 0 1 1-3.08 3.08 2.18 2.18 0 0 1 3.08-3.08zM1.5 3.75A18.75 18.75 0 0 1 20.25 22.5h-3.5A15.25 15.25 0 0 0 1.5 7.25V3.75zM1.5 10.6A11.9 11.9 0 0 1 13.4 22.5h-3.5A8.4 8.4 0 0 0 1.5 14.1v-3.5z"/>'
    '</svg><span>Podcast</span></a>.</p>'
)


EMPTY = '''<section class="b-hero"><div class="wrap b-narrow">
  <span class="eyebrow">Briefed · Daily edition</span>
  <h1>First edition arrives tomorrow morning</h1>
  <p class="lead">Briefed's first US-focused daily edition publishes here on Sunday, October 25, 2026, around 4:45 AM ET: the facts on the day's stories, with links to the original reporting and the official sources, plus an audio edition.</p>
  <p class="b-sub"><a href="/briefed/about/">About Briefed</a></p>
</div></section>'''

ABOUT = '''<section class="b-hero"><div class="wrap b-narrow">
  <span class="eyebrow">About Briefed</span>
  <h1>Why Briefed exists</h1>
  <p class="lead">I got tired of partisan news: slanted headlines, endless opinion, and spin on top of every story, when all I wanted was the facts.</p>
''' + FOLLOW_HTML + '''
</div></section>
<section class="b-main"><div class="wrap b-narrow"><div class="card b-about">
  <p>Briefed strips out the extra opinion and gives you the facts on things that really happened.</p>
  <p>Every story links to the original reporting, and to official sources when there are any, so you can check it yourself.</p>
  <h2 class="b-about-h">What changed recently</h2>
  <ul class="b-changes">
    <li><strong>Dec 29, 2026:</strong> Briefed stays focused on U.S. news, but the day's most critical world stories now make the edition too, and one can lead when it clearly matters most. This updates the October rule that the lead was always domestic.</li>
    <li><strong>Dec 29, 2026:</strong> Running stories now have <a href="/briefed/topics/">topic pages</a>, each with a dated timeline and its sources. I also fixed a mistake that labelled many world stories "U.S."</li>
    <li><strong>Oct 25, 2026:</strong> I switched Briefed to a U.S.-focused edition. Most stories are domestic, and world news makes the cut when it's among the day's most critical stories, with a line on why it matters here.</li>
    <li><strong>Oct 25, 2026:</strong> I added "In their own words": firsthand quotes from the people involved, each linked to its source.</li>
    <li><strong>Oct 25, 2026:</strong> I tightened the top of each edition. The date, the player and the story being read now stay pinned while you scroll, on phone and desktop.</li>
    <li><strong>Oct 25, 2026:</strong> Each edition now shows its edition number, and every story has a one-tap "Was this useful?" button so I can learn what to keep doing.</li>
  </ul>
  <p class="b-sub"><a href="/briefed/">Read today's edition</a> · <a href="/briefed/archive/">Past editions</a></p>
</div></div></section>'''

BRIEFED_CSS = '''/* Briefed pages: built only on the site's tokens (see site.css :root). Mobile-first. */
.b-narrow{max-width:780px}
.b-hero{padding:40px 0 8px}
.b-hero h1{font-size:clamp(1.7rem,6vw,2.6rem)}
.b-hero .lead{margin-top:10px}
.b-sub{margin-top:12px;color:var(--muted);font-size:.95rem}
.b-main{padding:20px 0 64px}
.card{background:#fff;border:1px solid var(--line);border-radius:var(--radius);box-shadow:var(--shadow);padding:20px}
.b-story{margin-top:16px;transition:border-color .2s,box-shadow .2s}
.b-story.b-lead{border-top:4px solid var(--brand)}
.b-story.playing{border-color:var(--brand);box-shadow:0 0 0 3px rgba(29,78,216,.15),var(--shadow)}
/* Phones: the row fits four links. About is also in the menu. */
@media(max-width:480px){.b-links a[href="/briefed/about/"]{display:none}}
.b-topic-h{margin:32px 0 0;font-size:1.25rem}
.b-timeline{list-style:none;margin:16px 0 0;padding:0 0 0 18px;border-left:2px solid var(--line)}
.b-timeline li{padding:0 0 22px}
.b-timeline time{color:var(--muted);font-size:.85rem}
.b-timeline h3{margin:2px 0 6px;font-size:1.05rem;line-height:1.35}
.b-timeline p{margin:0 0 8px}
.b-head a,.b-timeline h3 a{color:inherit}
.b-meta{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
.b-meta .eyebrow{margin-bottom:0}
.b-head{font-size:1.22rem;margin:8px 0 6px;font-weight:800}
.b-lead .b-head{font-size:1.45rem}
.b-sum{color:var(--ink2)}
.b-why{margin-top:8px;padding:10px 12px;background:var(--soft);border-left:3px solid var(--brand2);border-radius:8px;color:var(--ink2);font-size:.96rem}
.b-note{margin-top:6px;color:var(--muted);font-size:.9rem}
.b-fh{margin-top:10px}
.b-fh-h{font-size:.78rem;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin:0 0 6px}
.b-fh-item{margin:0 0 8px;padding:8px 12px;border-left:3px solid var(--brand);background:var(--soft);border-radius:8px}
.b-fh-q{margin:0;color:var(--ink);font-style:italic}
.b-fh-by{margin-top:4px;font-size:.84rem;color:var(--muted)}
.b-badge{font-size:.75rem;font-weight:700;padding:3px 10px;border-radius:999px;white-space:nowrap}
.b-badge.ok{background:rgba(29,78,216,.1);color:var(--brand2)}
.b-badge.warn{background:rgba(245,158,11,.15);color:#92400e}
.b-chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}
.b-chip{font-size:.82rem;padding:4px 10px;border:1px solid var(--line);border-radius:999px;color:var(--ink2);background:var(--soft)}
a.b-chip:hover{border-color:var(--brand);text-decoration:none;color:var(--brand)}
.b-off{margin-top:8px;font-size:.88rem;color:var(--muted)}
.b-off a{margin-left:6px}
.b-listen{margin-top:14px;min-height:44px;padding:10px 16px;border-radius:10px;border:2px solid var(--brand);background:#fff;color:var(--brand);font-weight:700;font-size:.95rem;cursor:pointer}
.b-listen span{color:var(--muted);font-weight:600;margin-left:4px}
.b-listen:hover,.b-story.playing .b-listen{background:var(--brand);color:#fff}
.b-story.playing .b-listen span{color:#dbeafe}
.b-player{position:sticky;top:76px;z-index:20;margin-top:4px;padding:10px 12px}
.b-player-top{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.b-ai{display:inline-block;font-size:.72rem;font-weight:800;letter-spacing:.08em;text-transform:uppercase;padding:2px 8px;border-radius:6px;background:var(--brand);color:#fff}
.b-dur{color:var(--muted);font-size:.9rem;margin-left:auto}
.b-player audio{width:100%;margin-top:10px}
.b-disclose{font-size:.82rem;color:var(--muted);margin-top:4px}
.b-chapters{list-style:none;margin-top:10px;display:grid;gap:4px;max-height:220px;overflow:auto}
.b-chapters button{width:100%;text-align:left;min-height:40px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--soft);color:var(--ink);font:inherit;font-size:.92rem;cursor:pointer}
.b-chapters button .t{color:var(--muted);font-variant-numeric:tabular-nums;margin-right:6px}
.b-chapters button.on{border-color:var(--brand);background:rgba(29,78,216,.08);color:var(--brand2);font-weight:700}
.b-fine{margin-top:24px;font-size:.85rem;color:var(--muted)}
.b-arch h2{font-size:1.1rem;margin:22px 0 8px;color:var(--ink2)}
.b-arch ul{list-style:none;display:grid;gap:8px}
.b-arch li a{display:block;padding:14px 16px;border:1px solid var(--line);border-radius:12px;background:#fff;color:var(--ink)}
.b-arch li a:hover{border-color:var(--brand);text-decoration:none}
.b-arch .d{display:block;font-weight:700;color:var(--brand)}
.b-follow{margin-top:14px;color:var(--ink2);font-size:.95rem;line-height:1.4}
.b-follow-link{display:inline-flex;align-items:center;gap:.35em;font-weight:700;vertical-align:middle;padding:4px 2px;min-height:32px;color:inherit}
.b-follow-link:hover{color:var(--brand);text-decoration:none}
.b-follow-icon{width:18px;height:18px;flex:none;display:block}
.b-arch-month{padding:0}
.b-arch-month:first-child h2{margin-top:16px}
.b-arch-filters{display:grid;grid-template-columns:1fr 1fr auto;gap:10px 12px;align-items:end;margin:0 0 4px;padding:14px 16px;background:#fff;border:1px solid var(--line);border-radius:12px}
.b-arch-q,.b-arch-status{grid-column:1/-1}
.b-arch-filters label{display:block;font-size:.75rem;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);margin-bottom:4px}
.b-arch-filters input{width:100%;min-height:44px;padding:8px 10px;border:1px solid var(--line);border-radius:10px;font:inherit;background:var(--soft);color:var(--ink)}
.b-arch-filters input:focus{outline:2px solid var(--brand);outline-offset:1px;border-color:var(--brand);background:#fff}
.b-arch-clear{min-height:44px;padding:8px 14px;border:1px solid var(--line);border-radius:10px;background:#fff;color:var(--ink2);font:inherit;font-weight:700;cursor:pointer}
.b-arch-clear:hover{border-color:var(--brand);color:var(--brand)}
.b-arch-status{margin:8px 0 0;font-size:.9rem;color:var(--muted)}
.b-arch-heads{display:grid;gap:2px;margin-top:6px;color:var(--ink2);font-size:.95rem}
.b-arch-noscript{margin:0 0 12px;color:var(--ink2)}
.b-arch-empty{margin-top:16px;color:var(--ink2)}
@media (max-width:640px){.b-arch-filters{grid-template-columns:1fr 1fr}.b-arch-clear{grid-column:1/-1}}
.b-about p{margin-top:10px;color:var(--ink2);font-size:1.05rem}
.b-top{padding:14px 0 4px}
.b-topline{display:flex;align-items:baseline;justify-content:space-between;gap:6px 14px;flex-wrap:wrap}
.b-h1{font-size:1.05rem;font-weight:800;letter-spacing:-.01em;margin:0;display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.b-h1 .eyebrow{margin:0;font-size:.72rem}
.b-links{display:flex;gap:12px;font-size:.85rem}
.b-tag{color:var(--muted);font-size:.88rem;margin-top:2px}
.b-daynav{display:flex;justify-content:space-between;gap:8px;margin-top:8px;font-size:.88rem}
.b-main .b-daynav{margin-top:20px}
.b-pn{padding:6px 12px;border:1px solid var(--line);border-radius:999px;background:#fff;font-weight:600;min-height:36px;display:inline-flex;align-items:center}
a.b-pn:hover{border-color:var(--brand);text-decoration:none}
.b-pn.off{color:var(--muted);opacity:.45}
.b-main{padding:8px 0 48px}
.b-mbar{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.b-play{width:40px;height:40px;flex:0 0 40px;border-radius:50%;border:0;background:var(--brand);color:#fff;font-size:.95rem;cursor:pointer;line-height:1}
.b-play:hover{background:var(--brand2)}
.b-seek{flex:1 1 120px;min-width:90px;accent-color:var(--brand);height:28px}
.b-time{font-size:.82rem;color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap}
.b-mlabel{font-size:.85rem;color:var(--muted)}
.b-chap{font-size:.85rem;border:0!important;padding:0!important;margin:0!important;background:none!important;box-shadow:none!important}
.b-chap summary{cursor:pointer;color:var(--brand);font-weight:700;list-style:none;padding:5px 10px;border:1px solid var(--line);border-radius:999px}
.b-chap summary::-webkit-details-marker{display:none}
.b-chap summary::after{content:" ▾";transform:none!important;position:static!important;font-size:inherit;color:inherit;margin:0!important}
.b-chap[open] summary::after{content:" ▴"}
.b-chap[open]{flex-basis:100%}
.b-player.b-has-video{position:static}
.b-video-wrap{margin-bottom:8px;border-radius:10px;overflow:hidden;background:#000}
.b-video{display:block;width:100%;max-height:60vh;aspect-ratio:16/9;background:#000}
.b-panel{margin-top:10px;padding:12px 14px;border:1px solid var(--line);border-left:4px solid var(--brand);border-radius:10px;background:var(--soft)}
.b-panel .b-head{font-size:1.1rem}
@media (max-width:640px){.b-player{top:68px;padding:8px 10px}.b-links{gap:10px;font-size:.82rem}.b-chapters{max-height:140px}.card{padding:16px}}
@media (max-width:640px){.b-hero{padding:28px 0 4px}}
/* ---- sticky top block (date line + media + current-story panel) ---- */
.b-stick{position:sticky;top:68px;z-index:40;background:rgba(255,255,255,.97);backdrop-filter:saturate(180%) blur(8px);border-bottom:1px solid var(--line);padding:8px 0 10px;box-shadow:0 6px 16px rgba(15,23,42,.05)}
.b-stick .b-topline{margin-bottom:6px}
.b-stick{max-height:calc(100vh - 80px);overflow-y:auto;overscroll-behavior:contain}
.b-stick .b-player{position:static;margin:0;padding:8px 10px;box-shadow:none}
.b-stick .b-links a.b-pi,.b-stick .b-links span.b-pi{font-weight:700}
.b-pi{font-weight:700}
.b-pi.off{color:var(--muted);opacity:.45}
.b-main .b-tag{margin:10px 0 0}
.b-has-video .b-grid{display:block}
.b-has-video .b-video-wrap{margin:0}
.b-has-video .b-video{max-height:34vh}
.b-has-video .b-panel{margin:0;max-height:34vh;overflow:auto}
.b-panel .b-sum{display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden;font-size:.93rem}
.b-panel .b-why{font-size:.88rem;padding:6px 10px}
.b-panel .b-chips{margin-top:8px}
.b-panel-empty{color:var(--muted);font-size:.92rem}
.b-stick .b-mbar{margin-top:8px}
.b-stick .b-chapters{max-height:26vh}
@media (max-width:899px){
  .b-has-video .b-grid{grid-template-columns:1fr;gap:6px}
}
@media (max-width:640px){
  .b-stick{max-height:40vh;overflow-y:auto;padding:6px 0 8px}
  .b-stick .b-player{padding:6px 8px}
  .b-has-video .b-video{max-height:19vh;width:auto;margin:0 auto}
  .b-mlabel{display:none}
  .b-panel-empty{font-size:.8rem}
  .b-has-video .b-video-wrap{display:flex;justify-content:center}
  .b-panel{padding:6px 10px}
  .b-panel .b-sum,.b-panel .b-why,.b-panel .b-chips,.b-panel .b-off,.b-panel .b-note{display:none}
  .b-panel .b-head{font-size:.95rem;margin:2px 0 0;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
  .b-stick .b-mbar{margin-top:4px;gap:8px}
  .b-stick.mini .b-has-video .b-video{max-height:14vh}
  .b-stick.mini .b-topline .b-links a:not(.b-pi){display:none}
  .b-stick .b-chapters{max-height:18vh}
  .b-stick .b-topline{flex-wrap:nowrap;margin-bottom:4px}
  .b-stick .b-h1{font-size:.95rem;white-space:nowrap}
  .b-stick .b-links{gap:8px;font-size:.8rem;white-space:nowrap}
  .b-stick.mini .b-h1 .eyebrow,.b-stick.mini .b-mlabel,.b-stick.mini .b-panel .b-meta{display:none}
  .b-stick.mini .b-panel .b-head{font-size:.9rem}
}
@media (min-width:641px){
  .b-stick.mini .b-has-video .b-video,.b-stick.mini .b-has-video .b-panel{max-height:24vh}
  .b-stick.mini .b-panel .b-sum{-webkit-line-clamp:3}
}

@media (min-width:900px){.b-player{top:84px}}
/* streak line, feedback buttons, about changes, field notes */
.b-streak{margin-top:10px;font-size:.88rem;color:var(--ink2)}
.b-streak strong{color:var(--brand)}
.b-vote{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:12px;padding-top:10px;border-top:1px solid var(--line);font-size:.86rem}
.b-vote-q{color:var(--muted);font-weight:600}
.b-vote-b{min-height:36px;padding:6px 12px;border:1px solid var(--line);border-radius:999px;background:#fff;color:var(--ink2);font:inherit;font-weight:600;cursor:pointer}
.b-vote-b:hover{border-color:var(--brand);color:var(--brand)}
.b-vote-b.on{background:var(--brand);border-color:var(--brand);color:#fff}
.b-vote-t{color:var(--muted)}
.b-panel .b-vote{display:none}
.b-about-h{font-size:1.2rem;margin-top:22px}
.b-changes{margin:8px 0 0 20px;display:grid;gap:8px;color:var(--ink2)}
.n-list{list-style:none;display:grid;gap:14px}
.n-list time{display:block;font-size:.8rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--brand)}
.n-list h2{font-size:1.15rem;margin:4px 0 6px}
.n-list p{color:var(--ink2)}
/* ---- home-screen app (standalone) header ---- */
.b-apphead{display:none;position:sticky;top:0;z-index:50;background:rgba(255,255,255,.95);backdrop-filter:saturate(180%) blur(10px);border-bottom:1px solid var(--line);padding-top:env(safe-area-inset-top)}
.b-apphead .wrap{display:flex;align-items:center;height:48px}
.b-apphead a{display:flex;align-items:center;gap:8px;color:var(--ink);text-decoration:none;font-size:1rem}
.b-apphead img{width:28px;height:28px;border-radius:6px;display:block}
@media (display-mode: standalone){.nav{display:none}.b-apphead{display:block}.b-stick,.b-player{top:calc(48px + env(safe-area-inset-top))!important}}
html.b-standalone .nav{display:none}
html.b-standalone .b-apphead{display:block}
html.b-standalone .b-stick,html.b-standalone .b-player{top:calc(48px + env(safe-area-inset-top))!important}
/* ---- add-to-home-screen tag (collapsed; steps on tap) ---- */
.b-a2hs[hidden]{display:none}
.b-a2hs .wrap{display:flex;align-items:flex-start;gap:6px;padding-top:8px;padding-bottom:2px}
.b-a2hs details{flex:1;min-width:0;background:none;border:0;border-radius:0;margin:0;padding:0}
.b-a2hs summary::after{content:none}
.b-a2hs summary{display:inline-flex;gap:4px;align-items:center;list-style:none;cursor:pointer;font-size:.82rem;font-weight:600;color:var(--brand);background:var(--soft);border:1px solid var(--line);border-radius:999px;padding:4px 10px}
.b-a2hs summary::-webkit-details-marker{display:none}
.b-a2hs-steps{margin-top:6px;font-size:.86rem;color:var(--ink2);background:var(--soft);border:1px solid var(--line);border-radius:10px;padding:8px 10px}
.b-a2hs-install{margin-left:6px;min-height:32px;padding:4px 12px;border-radius:8px;border:0;background:var(--brand);color:#fff;font-weight:700;cursor:pointer}
.b-a2hs-x{border:0;background:none;color:var(--muted);font-size:1.2rem;line-height:1;padding:4px 6px;cursor:pointer}
@media (display-mode: standalone){.b-a2hs{display:none!important}}
html.b-standalone .b-a2hs{display:none!important}
/* ---- night addendum ---- */
.b-night{margin-top:16px;padding:14px 16px;border-left:4px solid var(--brand)}
.b-night .eyebrow{display:block;margin-bottom:4px}
.b-night a{font-weight:700}
.b-brief,.b-credits{margin-top:16px;padding:16px 18px;background:#fff;border:1px solid var(--line);border-radius:var(--radius);box-shadow:var(--shadow)}
.b-brief h3,.b-credits h3{font-size:.95rem;margin:0 0 8px;letter-spacing:.04em;text-transform:uppercase;color:var(--brand2)}
.b-brief ul,.b-credits ul{margin:0 0 0 18px;display:grid;gap:8px;color:var(--ink2)}
.b-brief-open{border-left:4px solid #d97706}
.b-story .b-brief-in{margin-top:12px;padding:12px 14px;box-shadow:none}
.b-story .b-brief-in:first-of-type{margin-top:14px}
.b-credits-note{margin:0 0 8px;color:var(--muted);font-size:.9rem}
.b-arch li.b-arch-sub a{padding:12px 16px 12px 28px;background:var(--soft)}
'''

NOTES = [
    ("2026-10-25", "A narrower focus made a clearer product",
     "Briefed's first US-focused edition went out this morning. Choosing one audience made every edition easier to read and easier to judge: a story either matters to an American reader or it waits."),
    ("2026-10-25", "Lead with what's closest to home",
     "We made one rule non-negotiable: the lead story is always domestic. Readers open the edition to the news that affects them first, and world stories earn their spot with a clear reason."),
    ("2026-10-25", "Let people speak for themselves, and keep the controls in reach",
     "Stories now carry firsthand quotes from the people involved, linked to the source, so readers can see what was actually said. We also tightened the top of the page: the player stays pinned while you scroll, on phone and desktop."),
]

def notes_body():
    items = "".join('<li class="card"><time datetime="%s">%s</time><h2>%s</h2><p>%s</p></li>' % (d, e(long_date(d)), e(t), e(b)) for d, t, b in NOTES)
    return ('<section class="b-hero"><div class="wrap b-narrow"><span class="eyebrow">Field notes</span><h1>What we are learning</h1>'
            '<p class="lead">Short, dated notes from shipping every day: what changed and what it did for readers.</p></div></section>'
            '<section class="b-main"><div class="wrap b-narrow"><ol class="n-list">%s</ol>'
            '<p class="b-sub">Questions or ideas? <a href="mailto:info@ljiindustries.com">info@ljiindustries.com</a></p></div></section>') % items

def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write(text)

def public_json(ed):
    keep = ["schemaVersion", "date", "generatedAt", "stories", "audio", "video"]
    if ed.get("kind") and ed.get("kind") != "daily":
        keep = ["schemaVersion", "kind", "date", "slug", "generatedAt", "stories", "audio", "video", "briefing", "photoCredits"]
    return {k: ed[k] for k in keep if k in ed}

def add_southern_tier_link(body):
    """Add the Southern Tier NY link to the main Briefed page only."""
    link = '<p class="b-tag b-local">Local news: <a href="/briefed/southern-tier-ny/">Briefed Southern Tier NY</a> &rarr;</p>'
    tag = re.search(r'<p class="b-tag" data-edition="[^"]+">.*?</p>', body)
    if tag:
        return body[:tag.end()] + link + body[tag.end():]
    return body.replace('<p class="b-fine">', link + '\n<p class="b-fine">', 1)

def build(root, editions, preview=False, addenda=None):
    addenda = list(addenda or [])
    out = os.path.join(root, "briefed")
    for sub in os.listdir(out) if os.path.isdir(out) else []:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}(-night)?(\.json)?", sub):
            path = os.path.join(out, sub)
            if os.path.isdir(path):
                # Keep episode MP3s served at /briefed/<date>/Briefed-<date>.mp3; drop everything else.
                for name in os.listdir(path):
                    if re.fullmatch(r"Briefed-\d{4}-\d{2}-\d{2}(-night)?\.mp3", name):
                        continue
                    fp = os.path.join(path, name)
                    shutil.rmtree(fp) if os.path.isdir(fp) else os.remove(fp)
            else:
                os.remove(path)
    write(os.path.join(out, "site.css"), "/* generated from /index.html <style>; do not edit */\n" + site_css(root) + "\n")
    write(os.path.join(out, "briefed.css"), BRIEFED_CSS)
    import og_card
    og_card.generic_card(os.path.join(out, "og", "briefed.png"))
    write(os.path.join(out, "manifest.webmanifest"), json.dumps({
        "name": "Briefed", "short_name": "Briefed", "description": "The facts on the day's stories, with links to the original reporting.",
        "start_url": "/briefed/", "scope": "/briefed/", "display": "standalone", "theme_color": "#1d4ed8", "background_color": "#ffffff",
        "icons": [{"src": "/briefed/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                  {"src": "/briefed/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                  {"src": "/briefed/icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]}, indent=2))
    if not preview:
        editions = [x for x in editions if x["date"] >= LAUNCH]
        addenda = [x for x in addenda if x["date"] >= LAUNCH]
    editions.sort(key=lambda x: x["date"], reverse=True)
    addenda.sort(key=lambda x: (x["date"], ed_slug(x)), reverse=True)
    addenda_by_day = {}
    for a in addenda:
        addenda_by_day.setdefault(a["date"], []).append(a)
    import build_topics
    topics = build_topics.write_topics(root, editions, sys.modules[__name__])
    links = build_topics.by_story(topics)
    def neighbors(i):
        return (editions[i + 1]["date"] if i + 1 < len(editions) else None,
                editions[i - 1]["date"] if i > 0 else None)
    for i, ed in enumerate(editions):
        url = f"/briefed/{ed['date']}/"
        desc = f"Briefed for {long_date(ed['date'])}: " + "; ".join(s["headline"] for s in ed["stories"][:3])
        prev_day, next_day = neighbors(i)
        night = (addenda_by_day.get(ed["date"]) or [None])[0]
        write(os.path.join(out, ed["date"], "index.html"), page(f"Briefed: {long_date(ed['date'])}", desc[:300], url, edition_body(ed, i == 0, prev_day, next_day, editions, addendum=night, topics=links), jsonld_ed(ed, url), og=og_edition(ed, root)))
        write(os.path.join(out, f"{ed['date']}.json"), json.dumps(public_json(ed), indent=1))
    for ad in addenda:
        slug = ed_slug(ad)
        url = f"/briefed/{slug}/"
        desc = f"Briefed night update for {long_date(ad['date'])}: " + "; ".join(s["headline"] for s in ad["stories"][:3])
        i = next((n for n, x in enumerate(editions) if x["date"] == ad["date"]), None)
        prev_day, next_day = neighbors(i) if i is not None else (None, None)
        write(os.path.join(out, slug, "index.html"), page(f"Briefed night update: {long_date(ad['date'])}", desc[:300], url, edition_body(ad, False, prev_day, next_day, editions), jsonld_ed(ad, url), og=og_edition(ad, root)))
        write(os.path.join(out, f"{slug}.json"), json.dumps(public_json(ad), indent=1))
    if editions:
        latest = editions[0]
        night = (addenda_by_day.get(latest["date"]) or [None])[0]
        write(os.path.join(out, "index.html"), page("Briefed: today's edition | LJI Industries", f"Briefed for {long_date(latest['date'])}: the facts on the day's stories, with links to the original reporting and official sources.", f"/briefed/{latest['date']}/", add_southern_tier_link(edition_body(latest, True, editions[1]["date"] if len(editions) > 1 else None, None, editions, addendum=night, topics=links)), jsonld_ed(latest, "/briefed/"), og=og_edition(latest, root), og_url="/briefed/"))
        write(os.path.join(out, "latest.json"), json.dumps(public_json(latest), indent=1))
    else:
        write(os.path.join(out, "index.html"), page("Briefed: daily edition | LJI Industries", "Briefed's first US-focused daily edition arrives Sunday, October 25, 2026.", "/briefed/", EMPTY))
        write(os.path.join(out, "latest.json"), json.dumps({"schemaVersion": 1, "date": None, "message": "First edition arrives soon."}))
    idx = [{"date": x["date"], "lead": x["stories"][0]["headline"] if x["stories"] else None, "url": f"/briefed/{x['date']}/", "json": f"/briefed/{x['date']}.json", "hasAudio": bool(x.get("audio"))} for x in editions]
    addenda_idx = [{"date": x["date"], "slug": ed_slug(x), "kind": "night", "lead": x["stories"][0]["headline"] if x["stories"] else None, "url": f"/briefed/{ed_slug(x)}/", "json": f"/briefed/{ed_slug(x)}.json", "hasAudio": bool(x.get("audio")), "hasVideo": bool((x.get("video") or {}).get("url"))} for x in addenda]
    index_doc = {"schemaVersion": 1, "editions": idx}
    if addenda_idx:
        index_doc["addenda"] = addenda_idx
    write(os.path.join(out, "index.json"), json.dumps(index_doc, indent=1))
    # archive
    body = archive_body(editions, addenda)
    write(os.path.join(out, "archive", "index.html"), page("Briefed archive: past editions | LJI Industries", "Every Briefed daily edition, with headlines and a search for topics and dates.", "/briefed/archive/", body))
    write(os.path.join(out, "about", "index.html"), page("About Briefed | LJI Industries", "Why Briefed exists: the facts on things that really happened, with links to the original reporting and official sources.", "/briefed/about/", ABOUT))
    write(os.path.join(root, "notes", "index.html"), page("Field notes | LJI Industries", "Short, dated lessons from shipping every day at LJI Industries.", "/notes/", notes_body()))
    write_podcast_feed(root, editions)
    if not preview:
        sitemap(root, editions, addenda, topics)
    return editions

def archive_search_text(ed):
    """Headlines, summaries, locations and briefing lines — the client-side topic search haystack."""
    parts = []
    for s in ed.get("stories") or []:
        parts.extend([s.get("headline") or "", s.get("summary") or "", s.get("location") or "", s.get("id") or ""])
        br = s.get("briefing") or {}
        for k in ("quickFacts", "notYetConfirmed", "whatHappensNext", "related"):
            parts.extend(br.get(k) or [])
    br = ed.get("briefing") or {}
    for k in ("quickFacts", "notYetConfirmed", "whatHappensNext", "related"):
        parts.extend(br.get(k) or [])
    return " ".join(str(x) for x in parts if x)

def archive_item_html(ed, night=False):
    slug = ed_slug(ed)
    url = f"/briefed/{slug}/"
    has_audio = bool((ed.get("audio") or {}).get("url"))
    heads = "".join(f'<span>{e(s["headline"])}</span>' for s in ed.get("stories") or [] if s.get("headline"))
    label = e(long_date(ed["date"])) + (" · Night update" if night else "") + (" · 🎧" if has_audio else "")
    cls = ' class="b-arch-sub"' if night else ""
    search = e(archive_search_text(ed), quote=True)
    return (f'<li{cls} data-date="{e(ed["date"])}" data-search="{search}">'
            f'<a href="{url}"><span class="d"><time datetime="{e(ed["date"])}">{label}</time></span>'
            f'<span class="b-arch-heads">{heads}</span></a></li>')

ARCHIVE_JS = r"""<script>(function(){
var form=document.getElementById("b-arch-filters");if(!form)return;
var q=document.getElementById("b-arch-q"), from=document.getElementById("b-arch-from"), to=document.getElementById("b-arch-to");
var status=document.getElementById("b-arch-status"), empty=document.getElementById("b-arch-empty");
var items=[].slice.call(document.querySelectorAll("#b-arch-list li[data-date]"));
var months=[].slice.call(document.querySelectorAll("#b-arch-list .b-arch-month"));
function tokens(s){return (s||"").toLowerCase().trim().split(/\s+/).filter(Boolean);}
function apply(push){
  var words=tokens(q&&q.value), a=from&&from.value||"", b=to&&to.value||"", shown=0;
  items.forEach(function(li){
    var d=li.getAttribute("data-date")||"", hay=(li.getAttribute("data-search")||"").toLowerCase();
    var ok=words.every(function(w){return hay.indexOf(w)!==-1;});
    if(a&&d<a)ok=false; if(b&&d>b)ok=false;
    li.hidden=!ok; if(ok)shown++;
  });
  months.forEach(function(sec){
    sec.hidden=!sec.querySelector("li[data-date]:not([hidden])");
  });
  if(empty) empty.hidden=shown!==0;
  if(status){
    var total=items.length, filtering=words.length||a||b;
    status.textContent=filtering?(shown?"Showing "+shown+" of "+total+" editions.":"No editions match those filters."):total+" editions.";
  }
  if(push!==false && history.replaceState){
    var u=new URL(location.href);
    function set(k,v){ if(v)u.searchParams.set(k,v); else u.searchParams.delete(k); }
    set("q", q&&q.value.trim()); set("from", a); set("to", b);
    history.replaceState(null,"",u.pathname+u.search+u.hash);
  }
}
var params=new URLSearchParams(location.search);
if(q&&params.get("q"))q.value=params.get("q");
if(from&&params.get("from"))from.value=params.get("from");
if(to&&params.get("to"))to.value=params.get("to");
["input","change"].forEach(function(ev){ form.addEventListener(ev,apply); });
form.addEventListener("submit",function(ev){ev.preventDefault();apply();});
form.addEventListener("reset",function(){ setTimeout(function(){apply();},0); });
apply(false);
})();</script>"""

def archive_body(editions, addenda=None):
    hero = ('<section class="b-hero"><div class="wrap b-narrow">'
            '<span class="eyebrow">Briefed · Archive</span><h1>Past editions</h1>'
            + FOLLOW_HTML + '</div></section>')
    if not editions:
        return hero + '<section class="b-main"><div class="wrap b-narrow b-arch"><p class="lead">No editions yet. The first edition arrives Sunday, October 25, 2026.</p></div></section>'
    nights = {}
    for ad in addenda or []:
        nights.setdefault(ad["date"], []).append(ad)
    groups, cur = [], None
    for ed in editions:
        m = date.fromisoformat(ed["date"]).strftime("%B %Y")
        if m != cur:
            groups.append((m, []))
            cur = m
        groups[-1][1].append(ed)
    months_html = []
    n_items = 0
    for month, items in groups:
        bits = []
        for ed in items:
            bits.append(archive_item_html(ed, night=False))
            n_items += 1
            for ad in nights.get(ed["date"], []):
                bits.append(archive_item_html(ad, night=True))
                n_items += 1
        months_html.append(f'<section class="b-arch-month"><h2>{e(month)}</h2><ul>{"".join(bits)}</ul></section>')
    first, last = editions[-1]["date"], editions[0]["date"]
    filters = (
        '<form class="b-arch-filters" id="b-arch-filters" role="search" method="get" action="/briefed/archive/">'
        '<div class="b-arch-q"><label for="b-arch-q">Search topics</label>'
        '<input type="search" id="b-arch-q" name="q" placeholder="Headlines, topics, or summaries" autocomplete="off" enterkeyhint="search"></div>'
        f'<div><label for="b-arch-from">From</label><input type="date" id="b-arch-from" name="from" min="{e(first)}" max="{e(last)}"></div>'
        f'<div><label for="b-arch-to">To</label><input type="date" id="b-arch-to" name="to" min="{e(first)}" max="{e(last)}"></div>'
        '<button type="reset" class="b-arch-clear" id="b-arch-clear">Clear</button>'
        f'<p class="b-arch-status" id="b-arch-status" aria-live="polite">{n_items} editions.</p>'
        '</form>'
        '<noscript><p class="b-arch-noscript">The full archive is listed below. Search and date filters need JavaScript.</p></noscript>'
    )
    lists = f'<div id="b-arch-list">{"".join(months_html)}</div><p class="b-arch-empty" id="b-arch-empty" hidden>No editions match those filters.</p>'
    return hero + f'<section class="b-main"><div class="wrap b-narrow b-arch">{filters}{lists}</div></section>' + ARCHIVE_JS



def episode_mp3_path(root, day):
    return os.path.join(root, "briefed", day, f"Briefed-{day}.mp3")

def episode_mp3_duration(path):
    """itunes:duration from ffprobe, rounded to the nearest second."""
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            text=True, stderr=subprocess.STDOUT)
    except FileNotFoundError as err:
        raise SystemExit("ffprobe is required to write itunes:duration in podcast.xml") from err
    except subprocess.CalledProcessError as err:
        raise SystemExit(f"ffprobe failed on {path}: {err.output}") from err
    raw = out.strip()
    try:
        secs = int(round(float(raw)))
    except ValueError as err:
        raise SystemExit(f"ffprobe returned a non-numeric duration for {path}: {raw!r}") from err
    if secs < 0:
        raise SystemExit(f"ffprobe returned a negative duration for {path}: {raw!r}")
    return secs

def format_itunes_duration(secs):
    h, rem = divmod(int(secs), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"

def episode_pubdate(day):
    """7:00 AM America/New_York on the edition date, RFC 2822."""
    y, mo, d = map(int, day.split("-"))
    dt = datetime(y, mo, d, 7, 0, 0, tzinfo=ZoneInfo("America/New_York"))
    return dt.strftime("%a, %d %b %Y %H:%M:%S %z")

def episode_title_date(day):
    y, mo, d = map(int, day.split("-"))
    return date(y, mo, d).strftime("%a, %b %-d")

def assert_public_text(blob, label):
    for w in set(re.findall(r"[a-z]+", blob.lower())):
        assert hashlib.sha256(w.encode()).hexdigest() not in NAME_HASHES, f"{label}: owner name found"
    for p in FORBIDDEN:
        assert not p.search(blob), f"{label}: forbidden text matched {p.pattern}"

def load_podcast_overrides(root):
    """Optional per-day title/description overrides in editions/podcast-overrides.json."""
    path = os.path.join(root, "editions", "podcast-overrides.json")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}

def write_podcast_feed(root, editions):
    """Write Apple/Spotify-compatible RSS at briefed/podcast.xml for days that have an MP3."""
    cover = f"{SITE}/briefed/podcast-cover.jpg"
    feed_url = f"{SITE}/briefed/podcast.xml"
    chan_desc = ("The day's top US news in about two minutes, facts only, every story checked "
                 "against at least two outlets. Full edition and sources at ljiindustries.com/briefed.")
    overrides = load_podcast_overrides(root)
    items = []
    for ed in editions:
        day = ed["date"]
        mp3 = episode_mp3_path(root, day)
        if not os.path.isfile(mp3):
            continue
        length = os.path.getsize(mp3)
        duration = episode_mp3_duration(mp3)
        headlines = [s["headline"] for s in ed.get("stories") or [] if s.get("headline")]
        top = headlines[0] if headlines else "Today's edition"
        over = overrides.get(day) or {}
        title = over.get("title") or f"Briefed · {episode_title_date(day)}: {top}"
        ed_url = f"{SITE}/briefed/{day}/"
        mp3_url = f"{SITE}/briefed/{day}/Briefed-{day}.mp3"
        desc_lines = headlines + ["", f"Read this edition: {ed_url}"]
        desc = over.get("description") or "\n".join(desc_lines)
        items.append({
            "day": day,
            "title": title,
            "desc": desc,
            "ed_url": ed_url,
            "mp3_url": mp3_url,
            "length": length,
            "duration": format_itunes_duration(duration),
            "pubDate": episode_pubdate(day),
            "guid": f"briefed-{day}",
        })
    # Newest first (editions is already newest-first, but be explicit)
    items.sort(key=lambda x: x["day"], reverse=True)
    last_build = items[0]["pubDate"] if items else datetime.now(ZoneInfo("America/New_York")).strftime("%a, %d %b %Y %H:%M:%S %z")

    def C(text):
        return e(text, quote=False)

    def QA(text):
        return e(text, quote=True)

    item_xml = []
    for it in items:
        item_xml.append(
            "    <item>\n"
            f"      <title>{C(it['title'])}</title>\n"
            f"      <description>{C(it['desc'])}</description>\n"
            f"      <link>{QA(it['ed_url'])}</link>\n"
            f"      <guid isPermaLink=\"false\">{C(it['guid'])}</guid>\n"
            f"      <pubDate>{C(it['pubDate'])}</pubDate>\n"
            f"      <enclosure url=\"{QA(it['mp3_url'])}\" length=\"{it['length']}\" type=\"audio/mpeg\"/>\n"
            f"      <itunes:title>{C(it['title'])}</itunes:title>\n"
            "      <itunes:author>Briefed News</itunes:author>\n"
            f"      <itunes:duration>{C(it['duration'])}</itunes:duration>\n"
            "      <itunes:explicit>false</itunes:explicit>\n"
            "    </item>"
        )
    items_block = "\n".join(item_xml)
    xml = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        "<rss version=\"2.0\" xmlns:itunes=\"http://www.itunes.com/dtds/podcast-1.0.dtd\" xmlns:atom=\"http://www.w3.org/2005/Atom\">\n"
        "  <channel>\n"
        "    <title>Briefed</title>\n"
        f"    <link>{SITE}/briefed/</link>\n"
        "    <language>en-us</language>\n"
        "    <copyright>Briefed News</copyright>\n"
        f"    <description>{C(chan_desc)}</description>\n"
        f"    <lastBuildDate>{C(last_build)}</lastBuildDate>\n"
        f"    <atom:link href=\"{feed_url}\" rel=\"self\" type=\"application/rss+xml\"/>\n"
        "    <image>\n"
        f"      <url>{cover}</url>\n"
        "      <title>Briefed</title>\n"
        f"      <link>{SITE}/briefed/</link>\n"
        "    </image>\n"
        "    <itunes:author>Briefed News</itunes:author>\n"
        f"    <itunes:summary>{C(chan_desc)}</itunes:summary>\n"
        "    <itunes:owner>\n"
        "      <itunes:name>Briefed News</itunes:name>\n"
        "      <itunes:email>info@ljiindustries.com</itunes:email>\n"
        "    </itunes:owner>\n"
        f"    <itunes:image href=\"{cover}\"/>\n"
        "    <itunes:category text=\"News\">\n"
        "      <itunes:category text=\"Daily News\"/>\n"
        "    </itunes:category>\n"
        "    <itunes:explicit>false</itunes:explicit>\n"
        "    <itunes:type>episodic</itunes:type>\n"
        f"{items_block}\n"
        "  </channel>\n"
        "</rss>\n"
    )
    assert_public_text(xml, "podcast.xml")
    emails = set(re.findall(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", xml, re.I))
    assert emails <= {"info@ljiindustries.com"}, f"podcast.xml: unexpected email {emails}"
    write(os.path.join(root, "briefed", "podcast.xml"), xml)
    return items

def sitemap(root, editions, addenda=None, topics=()):
    p = os.path.join(root, "sitemap.xml")
    s = open(p).read()
    s = re.sub(r"\s*<url><loc>https://ljiindustries.com/(?:briefed|notes)/[^<]*</loc>.*?</url>", "", s)
    today = editions[0]["date"] if editions else "2026-10-24"
    urls = [("/briefed/", today), ("/briefed/archive/", today), ("/briefed/about/", today), ("/briefed/podcast.xml", today), ("/notes/", "2026-10-25")] + [(f"/briefed/{x['date']}/", x["date"]) for x in editions]
    if topics:
        urls.append(("/briefed/topics/", topics[0][1][0][0]))
    urls += [(f"/briefed/topics/{r['slug']}/", hits[0][0]) for r, hits in topics]
    for a in addenda or []:
        urls.append((f"/briefed/{ed_slug(a)}/", a["date"]))
    # Standalone Briefed stories (e.g. Q&A pages) under briefed/stories/<slug>/: keep them listed on rebuilds.
    sdir = os.path.join(root, "briefed", "stories")
    for n in sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []:
        sp = os.path.join(sdir, n, "index.html")
        if os.path.isfile(sp):
            m = re.search(r'<time datetime="(\d{4}-\d{2}-\d{2})"', open(sp, encoding="utf-8").read())
            urls.append((f"/briefed/stories/{n}/", m.group(1) if m else today))
    if os.path.isfile(os.path.join(root, "briefed", "southern-tier-ny", "index.html")):
        urls.append(("/briefed/southern-tier-ny/", "2027-01-02"))
    add = "".join(f"\n  <url><loc>{SITE}{u}</loc><lastmod>{d}</lastmod></url>" for u, d in urls)
    s = s.replace("\n</urlset>", add + "\n</urlset>")
    open(p, "w").write(s)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--preview", help="local-only: build from this one edition file, ignore launch date, skip sitemap")
    a = ap.parse_args()
    if a.preview:
        ed = validate(json.load(open(a.preview)))
        if ed.get("kind") == "night":
            got = build(a.root, [], preview=True, addenda=[ed])
            print(f"built preview addendum: {ed_slug(ed)}")
        else:
            got = build(a.root, [ed], preview=True)
            print(f"built {len(got)} edition(s): {[x['date'] for x in got]}")
    else:
        eds = load_editions(os.path.join(a.root, "editions"))
        addenda = load_addenda(os.path.join(a.root, "editions"))
        got = build(a.root, eds, addenda=addenda)
        extra = f" + {[ed_slug(x) for x in addenda]}" if addenda else ""
        print(f"built {len(got)} edition(s): {[x['date'] for x in got]}{extra}")
