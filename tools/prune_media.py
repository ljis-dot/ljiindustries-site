#!/usr/bin/env python3
"""Take old web videos off the site so it stays under GitHub Pages' 1 GB limit.

Usage: python3 tools/prune_media.py [--keep-days 30] [--apply]
Without --apply it only lists what would go. With it, each old edition loses its video and its page
falls back to the audio player. Podcast MP3s are never touched. Removed files stay in git history.
Run build_briefed.py afterwards.
"""
import argparse, json, os, re
from datetime import date, timedelta


def plan(root, keep_days):
    folder = os.path.join(root, "editions")
    names = sorted(n for n in os.listdir(folder) if re.fullmatch(r"\d{4}-\d{2}-\d{2}(-night)?\.json", n))
    cutoff = (date.fromisoformat(names[-1][:10]) - timedelta(days=keep_days)).isoformat() if names else ""
    out = []
    for n in names:
        path = os.path.join(folder, n)
        with open(path, encoding="utf-8") as f:
            ed = json.load(f)
        # Without audio there would be nothing left to play.
        if n[:10] < cutoff and (ed.get("video") or {}).get("url") and (ed.get("audio") or {}).get("url"):
            out.append((path, ed, os.path.join(root, "briefed", "media", n[:-5])))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--keep-days", type=int, default=30)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    todo, total = plan(a.root, a.keep_days), 0
    for path, ed, media in todo:
        files = [os.path.join(media, n) for n in sorted(os.listdir(media)) if n.endswith(("-web.mp4", "-poster.jpg"))] if os.path.isdir(media) else []
        total += sum(os.path.getsize(f) for f in files)
        print(("removing " if a.apply else "would remove ") + os.path.basename(path)[:-5] + f" video ({len(files)} files)")
        if a.apply:
            del ed["video"]
            with open(path, "w", encoding="utf-8") as f:
                json.dump(ed, f, indent=1, ensure_ascii=False)
            for f in files:
                os.remove(f)
    print(f"{len(todo)} editions, {total / 1e6:.0f} MB" + ("" if a.apply else ". Nothing was changed. Add --apply to do it."))


if __name__ == "__main__":
    main()
