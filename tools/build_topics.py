#!/usr/bin/env python3
"""Topic pages: one running timeline per subject, built from the published editions.

build_briefed.py calls write_topics() on every build. For each rule in tools/topics.json with at
least TOPIC_MINIMUM stories it writes:
  briefed/topics/<slug>.md           the markdown file
  briefed/topics/<slug>/index.html   the page people and search engines read
plus briefed/topics/ as the list. Every sentence is copied from an edition; nothing is written here.
A rule matches the headline only: "match" and "skip" are case-sensitive regular expressions.
"""
import json, os, re, shutil
from datetime import date
from urllib.parse import urlparse

TOPIC_MINIMUM = 3
# Outlets Briefed does not cite. check_edition.py refuses them; topic pages leave out old links to them.
BANNED_HOSTS = ("newsmax.com", "wsj.com")


def host(url):
    h = (urlparse(str(url or "")).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def banned(url):
    h = host(url)
    return any(h == b or h.endswith("." + b) for b in BANNED_HOSTS)


def nice(day, year=True):
    d = date.fromisoformat(day)
    return f"{d:%B} {d.day}" + (f", {d.year}" if year else "")


def load_rules(path=None):
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "topics.json")
    with open(path, encoding="utf-8") as f:
        rules = json.load(f)
    slugs = [r["slug"] for r in rules]
    assert len(slugs) == len(set(slugs)), "topics.json: duplicate slug"
    for r in rules:
        assert re.fullmatch(r"[a-z0-9-]+", r["slug"]), f"topics.json: bad slug {r['slug']}"
        r["_match"], r["_skip"] = re.compile(r["match"]), re.compile(r["skip"]) if r.get("skip") else None
    return rules


def group(rules, editions):
    """[(rule, [(day, story), ...newest first]), ...], most recently updated topic first."""
    days = sorted(editions, key=lambda ed: ed["date"], reverse=True)
    out = []
    for r in rules:
        hits = [(ed["date"], s) for ed in days for s in ed["stories"]
                if r["_match"].search(s["headline"]) and not (r["_skip"] and r["_skip"].search(s["headline"]))]
        if len(hits) >= TOPIC_MINIMUM:
            out.append((r, hits))
    out.sort(key=lambda t: (t[1][0][0], len(t[1])), reverse=True)
    return out


def by_story(topics):
    """(day, story id) -> [(slug, title)], for the links on each daily story."""
    out = {}
    for r, hits in topics:
        for day, s in hits:
            out.setdefault((day, s["id"]), []).append((r["slug"], r["title"]))
    return out


def sources(s):
    seen, out = set(), []
    pairs = [(host(u) + " (official)", u) for u in s.get("officialSources") or []]
    pairs += [(o["name"], o.get("url")) for o in s.get("outlets") or []]
    for name, url in pairs:
        if url and re.match(r"https?://[^\s<>]+$", url) and url not in seen and not banned(url):
            seen.add(url)
            out.append((name, url))
    return out


def md(text):
    # Summaries already use **bold** and [label](url), so only characters that would start HTML are escaped.
    return re.sub(r"\s+", " ", str(text)).strip().replace("<", "\\<")


def md_sources(s):
    links = ", ".join(f"[{n}](<{u}>)" for n, u in sources(s))
    return ["Sources: " + links, ""] if links else []


def markdown(rule, hits, site, first_sentence):
    (day, latest), first = hits[0], hits[-1][0]
    title = f"{rule['title']}: latest news and timeline"
    brief = latest.get("briefing") or {}
    out = ["---", f"title: {json.dumps(title, ensure_ascii=False)}", f"slug: {rule['slug']}",
           f"updated: {day}", f"first: {first}", f"stories: {len(hits)}",
           f"url: {site}/briefed/topics/{rule['slug']}/", "---", "", f"# {title}", "",
           f"Last updated {nice(day)}. {len(hits)} stories since {nice(first)}, each linked to its reporting.", "",
           f"## Latest: {md(latest['headline'])}", ""]
    if latest.get("summary"):
        out += [md(latest["summary"]), ""]
    out += md_sources(latest)
    for key, head in (("notYetConfirmed", "Not yet confirmed"), ("whatHappensNext", "What happens next")):
        if brief.get(key):
            out += [f"### {head}, as of {nice(day, False)}", ""] + [f"- {md(x)}" for x in brief[key]] + [""]
    out += ["## Timeline", ""]
    for i, (d, s) in enumerate(hits):
        out += [f"### {nice(d)}", "", f"**[{md(s['headline'])}](<{site}/briefed/{d}/#story-{s['id']}>)**", ""]
        if i and s.get("summary"):  # the newest story is printed in full above
            out += [md(first_sentence(s["summary"])), ""]
        if i:
            out += md_sources(s)
    return "\n".join(out).rstrip() + "\n"


def write_topics(root, editions, b):
    """b is the build_briefed module, passed in to avoid a circular import."""
    topics = group(load_rules(), editions)
    out = os.path.join(root, "briefed", "topics")
    if os.path.isdir(out):
        shutil.rmtree(out)  # everything here is generated
    if not topics:
        return topics
    e = b.e

    def chips(s):
        links = "".join(f'<a class="b-chip" href="{e(b.safe_url(u))}" rel="noopener nofollow" target="_blank">{e(n)}</a>' for n, u in sources(s))
        return f'<div class="b-chips" aria-label="Sources">{links}</div>' if links else ""

    for r, hits in topics:
        slug, (day, latest), first = r["slug"], hits[0], hits[-1][0]
        text = markdown(r, hits, b.SITE, b.first_sentence)
        b.assert_public_text(text, f"topic {slug}")
        b.write(os.path.join(out, slug + ".md"), text)
        brief = {k: v for k, v in (latest.get("briefing") or {}).items() if k in ("notYetConfirmed", "whatHappensNext")}
        rows = "".join(
            f'<li><time datetime="{d}">{e(nice(d))}</time><h3><a href="/briefed/{d}/#story-{e(s["id"])}">{e(s["headline"])}</a></h3>'
            + (f'<p>{b.inline_md(b.first_sentence(s["summary"]))}</p>' if i and s.get("summary") else "")
            + (chips(s) if i else "") + "</li>" for i, (d, s) in enumerate(hits))
        body = (
            '<section class="b-hero"><div class="wrap b-narrow">'
            f'<span class="eyebrow"><a href="/briefed/topics/">Briefed · Topics</a></span><h1>{e(r["title"])}</h1>'
            f'<p class="b-sub">Updated <time datetime="{day}">{e(nice(day))}</time> · {len(hits)} stories since {e(nice(first))}</p></div></section>'
            '<section class="b-main"><div class="wrap b-narrow">'
            f'<article class="b-story card b-lead"><div class="b-meta"><span class="eyebrow">Latest · {e(nice(day))}</span></div>'
            f'<h2 class="b-head"><a href="/briefed/{day}/#story-{e(latest["id"])}">{e(latest["headline"])}</a></h2>'
            + (f'<p class="b-sum">{b.inline_md(latest["summary"])}</p>' if latest.get("summary") else "")
            + b.briefing_html(None, brief, compact=True) + chips(latest) + "</article>"
            f'<h2 class="b-topic-h">Timeline</h2><ol class="b-timeline">{rows}</ol>'
            f'<p class="b-sub"><a href="/briefed/">Today\'s edition</a> · <a href="/briefed/topics/">All topics</a> · <a href="/briefed/topics/{slug}.md">Markdown</a></p>'
            "</div></section>")
        url = f"/briefed/topics/{slug}/"
        ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": f"{r['title']}: latest news and timeline",
              "url": b.SITE + url, "dateModified": day, "publisher": {"@type": "Organization", "name": "LJI Industries", "url": b.SITE},
              "mainEntity": {"@type": "ItemList", "itemListElement": [
                  {"@type": "ListItem", "position": i + 1, "url": f"{b.SITE}/briefed/{d}/#story-{s['id']}", "name": s["headline"]}
                  for i, (d, s) in enumerate(hits)]}}
        b.write(os.path.join(out, slug, "index.html"), b.page(
            f"{r['title']}: latest news and timeline | Briefed",
            f"{latest['headline']}. {len(hits)} stories since {nice(first)}, each linked to its sources."[:300], url, body, ld,
            extra_head=f'\n<link rel="alternate" type="text/markdown" href="/briefed/topics/{slug}.md">'))
    items = "".join(
        f'<li><time datetime="{h[0][0]}">Updated {e(nice(h[0][0], False))} · {len(h)} stories</time>'
        f'<h3><a href="/briefed/topics/{r["slug"]}/">{e(r["title"])}</a></h3><p>{e(h[0][1]["headline"])}</p></li>' for r, h in topics)
    b.write(os.path.join(out, "index.html"), b.page(
        "News topics and timelines | Briefed", "Running stories from Briefed, each with a dated, sourced timeline.", "/briefed/topics/",
        '<section class="b-hero"><div class="wrap b-narrow"><span class="eyebrow">Briefed · Topics</span><h1>Running stories</h1>'
        '<p class="b-sub">Each topic has the latest story and a timeline with sources.</p></div></section>'
        f'<section class="b-main"><div class="wrap b-narrow"><ol class="b-timeline">{items}</ol></div></section>'))
    return topics
