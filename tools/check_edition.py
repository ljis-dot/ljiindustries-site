#!/usr/bin/env python3
"""Refuse a bad edition before anyone approves or publishes it.

Usage: python3 tools/check_edition.py YYYY-MM-DD
Reads the same day folder publish_day.sh does ($BRIEFED_AUDIO_DIR/<day>, $BRIEFED_PODCAST_DIR/<day>).
It writes nothing outside a temporary folder and never uploads. Exit 1 when anything FAILs.
"""
import json, os, re, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_briefed
from build_topics import banned

MAX_SECONDS = 165
LISTS = {"quickFacts": "Quick facts", "notYetConfirmed": "Not yet confirmed", "whatHappensNext": "What happens next"}
FOLLOW = re.compile(r"\b(follow (us|me|along|briefed|for (more|tomorrow))|subscribe)\b", re.I)


def check_public(ed):
    """Checks on the edition file the site would publish."""
    fails, warns = [], []
    if not ed.get("stories"):
        return ["the edition has no stories"], warns
    try:
        build_briefed.validate(json.loads(json.dumps(ed)))
    except AssertionError as err:
        fails.append(str(err))
    ids = [s["id"] for s in ed["stories"]]
    if len(ids) != len(set(ids)):
        fails.append("two stories share an id")
    for s in ed["stories"]:
        name = s["headline"][:60]
        missing = [label for key, label in LISTS.items() if not (s.get("briefing") or {}).get(key)]
        if missing:
            fails.append(f"{name}: missing {', '.join(missing)}")
        if s.get("region") not in ("us", "world", "foreign"):
            fails.append(f"{name}: region is {s.get('region')!r}, use us or world")
        linked = [o for o in s.get("outlets") or [] if o.get("url")]
        official = s.get("officialSources") or []
        if not linked and not official:
            fails.append(f"{name}: no linked source")
        for url in [o["url"] for o in linked] + official:
            if banned(url):
                fails.append(f"{name}: cites an excluded outlet, {url}")
        for o in s.get("outlets") or []:
            if o["name"].lower() in ("newsmax", "wall street journal", "wsj") and not o.get("url"):
                fails.append(f"{name}: names an excluded outlet, {o['name']}")
        if s.get("status") in ("sourced", "cleared") and not official:
            warns.append(f"{name}: labelled Sourced with no official source linked")
        if s.get("region") in ("world", "foreign") and not s.get("whyItMattersToUS"):
            warns.append(f"{name}: world story without a why-it-matters line")
    for c in (ed.get("audio") or {}).get("chapters") or []:
        if len(c.get("title") or "") > 100:
            warns.append(f"chapter title is a full sentence: {c['title'][:60]}...")
    return fails, warns


def check_audio(segments, chapters):
    """Every written line has to be in the mix. The Dec 29 sign-off was written, recorded, and never mixed."""
    fails = []
    onsets = chapters.get("segmentOnsets") or {}
    if not onsets:
        fails.append("the chapters file has no segmentOnsets, so missing narration cannot be ruled out")
    else:
        for seg in segments:
            if (seg.get("text") or "").strip() and seg["id"] not in onsets:
                fails.append(f"narration missing from the audio: {seg['id']} ({seg['text'].strip()[:50]})")
    if not any(seg["id"].startswith("99_close") and (seg.get("text") or "").strip() for seg in segments):
        fails.append("the script has no closing line")
    for seg in segments:
        if FOLLOW.search(seg.get("text") or ""):
            fails.append(f"follow request in {seg['id']}")
    seconds = chapters.get("durationSeconds") or 0
    if not 0 < seconds <= MAX_SECONDS:
        fails.append(f"runtime is {seconds} seconds, the limit is {MAX_SECONDS}")
    return fails


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def same(a, b):
    with open(a, "rb") as x, open(b, "rb") as y:
        return x.read() == y.read()


def check_day(day):
    base = os.path.join(os.environ.get("BRIEFED_AUDIO_DIR", "/workspace/briefed-audio"), day)
    pod = os.path.join(os.environ.get("BRIEFED_PODCAST_DIR", "/workspace/briefed-podcast"), day, f"Briefed-{day}.mp3")
    paths = {
        "script": os.path.join(base, f"full_segments_{day[5:7]}{day[8:10]}.json"),
        "chapters": os.path.join(base, f"Briefed-{day}-full-twohost-chapters.json"),
        "audio": os.path.join(base, f"Briefed-{day}-full-twohost.mp3"),
        "stories": os.path.join(base, "v2", "stories.json"),
        "web summary": os.path.join(base, "web-summary.md"),
        "podcast MP3": pod,
    }
    fails = [f"missing {name}: {p}" for name, p in paths.items() if not (os.path.isfile(p) and os.path.getsize(p))]
    if fails:
        return fails, []
    chapters = read(paths["chapters"])
    fails += check_audio(read(paths["script"])["segments"], chapters)
    if not same(paths["audio"], pod):
        fails.append("the podcast MP3 is not the same file as the edition audio")
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, f"{day}.json")
        run = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "make_edition.py"),
                              day, out, "--audio-url", "https://example.invalid/check.mp3"], capture_output=True, text=True)
        if run.returncode:
            return fails + ["make_edition.py failed: " + (run.stderr.strip().splitlines() or ["no message"])[-1]], []
        ed = read(out)
    more, warns = check_public(ed)
    spoken = {c.get("storyId") for c in chapters.get("chapters") or [] if c.get("kind") == "story"}
    if spoken != {s["id"] for s in ed["stories"]}:
        fails.append("the stories on the page and in the audio do not match")
    return fails + more, warns


def main():
    if len(sys.argv) != 2 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", sys.argv[1]):
        sys.exit("usage: check_edition.py YYYY-MM-DD")
    fails, warns = check_day(sys.argv[1])
    for w in warns:
        print("WARN:", w)
    for f in fails:
        print("FAIL:", f)
    print(f"{sys.argv[1]}: " + (f"{len(fails)} problems, do not publish" if fails else f"ready, {len(warns)} warnings"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
