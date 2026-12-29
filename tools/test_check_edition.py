#!/usr/bin/env python3
"""The pre-publish check, World labels, topic files, and media pruning."""
import contextlib, io, json, os, shutil, sys, tempfile, unittest
from unittest import mock

import build_briefed as b
import build_topics
import check_edition as c
import make_edition
import prune_media

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DAY = "2026-12-28"


def edition(day=DAY):
    with open(os.path.join(ROOT, "editions", day + ".json"), encoding="utf-8") as f:
        return json.load(f)


SUMMARY = """## 1. Storm hits coast [Sourced]

Officials said the storm hit.

**Quick facts**
- One fact.

**Not yet confirmed**
- One question.

**What happens next**
- One step.

**Sources**
- https://apnews.com/article/storm
- https://www.weather.gov/storm
"""


class Day:
    """A one-story day folder in the shape the box writes."""
    def __init__(self, tmp):
        self.tmp, self.base, self.pod = tmp, os.path.join(tmp, "audio", DAY), os.path.join(tmp, "pod", DAY)
        os.makedirs(os.path.join(self.base, "v2")); os.makedirs(self.pod)
        self.segments = [{"id": "00_cold", "text": "Let's get Briefed."},
                         {"id": "01_body", "storyId": "storm", "text": "A storm hit."},
                         {"id": "01_label", "text": ""}, {"id": "99_close_0", "text": "You've been briefed."}]
        self.chapters = {"durationSeconds": 60, "segmentOnsets": {"00_cold": 0.1, "01_body": 2, "99_close_0": 55}, "chapters": [
            {"kind": "story", "card": 1, "storyId": "storm", "startSeconds": 2, "endSeconds": 55},
            {"kind": "close", "startSeconds": 55, "endSeconds": 60}]}
        self.stories = {"stories": [{"card": 1, "headline": "Storm hits coast", "short": "Storm", "region": "us", "label": "sourced", "sources": []}]}
        self.summary = SUMMARY

    def check(self):
        def put(path, value):
            with open(path, "w", encoding="utf-8") as f:
                f.write(value if isinstance(value, str) else json.dumps(value))
        put(os.path.join(self.base, "full_segments_1228.json"), {"segments": self.segments})
        put(os.path.join(self.base, f"Briefed-{DAY}-full-twohost-chapters.json"), self.chapters)
        put(os.path.join(self.base, "v2", "stories.json"), self.stories)
        put(os.path.join(self.base, "web-summary.md"), self.summary)
        put(os.path.join(self.base, f"Briefed-{DAY}-full-twohost.mp3"), "mp3")
        put(os.path.join(self.pod, f"Briefed-{DAY}.mp3"), "mp3")
        env = {"BRIEFED_AUDIO_DIR": os.path.join(self.tmp, "audio"), "BRIEFED_PODCAST_DIR": os.path.join(self.tmp, "pod")}
        with mock.patch.dict(os.environ, env):
            return c.check_day(DAY)


class CheckEdition(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.tmp)
        self.day = Day(self.tmp)

    def fails(self):
        return " | ".join(self.day.check()[0])

    def test_good_day_passes(self):
        self.assertEqual(self.day.check(), ([], []))

    def test_dec_29_sign_off_missing_from_the_mix(self):
        self.day.segments[-1]["id"] = "99_close"
        del self.day.chapters["segmentOnsets"]["99_close_0"]
        self.assertIn("narration missing from the audio: 99_close", self.fails())

    def test_missing_lists_fail(self):
        self.day.summary = SUMMARY.replace("**Quick facts**\n- One fact.\n", "")
        self.assertIn("missing Quick facts", self.fails())

    def test_nested_headings_and_separators_are_read(self):
        self.day.summary = SUMMARY.replace("**Quick facts**", "- **Quick facts:**").replace("**What happens next**", "### What Happens Next") + "\n---\n"
        self.assertEqual(self.day.check()[0], [])

    def test_excluded_outlet_region_runtime_and_follow(self):
        self.day.summary = SUMMARY.replace("apnews.com/article", "www.newsmax.com")
        self.day.stories["stories"][0]["region"] = "global"
        self.day.chapters["durationSeconds"] = 170
        self.day.segments[1]["text"] += " Follow us for more."
        text = self.fails()
        for part in ("excluded outlet", "region is 'global'", "runtime is 170", "follow request"):
            self.assertIn(part, text)

    def test_missing_file_fails(self):
        self.day.check()
        os.remove(os.path.join(self.pod_file()))
        with mock.patch.dict(os.environ, {"BRIEFED_AUDIO_DIR": os.path.join(self.tmp, "audio"), "BRIEFED_PODCAST_DIR": os.path.join(self.tmp, "pod")}):
            self.assertIn("missing podcast MP3", " ".join(c.check_day(DAY)[0]))

    def pod_file(self):
        return os.path.join(self.day.pod, f"Briefed-{DAY}.mp3")

    def test_published_days(self):
        self.assertEqual(c.check_public(edition("2026-12-28"))[0], [])
        dec12 = " ".join(c.check_public(edition("2026-12-12"))[0])
        self.assertIn("missing Quick facts", dec12)
        self.assertIn("excluded outlet", dec12)


class Site(unittest.TestCase):
    def test_world_label(self):
        for region, want in (("world", "World"), ("foreign", "World"), ("us", "U.S.")):
            self.assertEqual(b.region_name({"region": region}), want)

    def test_topics(self):
        eds = [edition(f"2026-12-{d}") for d in range(20, 30)]
        topics = build_topics.group(build_topics.load_rules(), eds)
        rule, hits = next(t for t in topics if t[0]["slug"] == "cuba")
        text = build_topics.markdown(rule, hits, b.SITE, b.first_sentence)
        self.assertTrue(text.startswith("---\ntitle: "))
        self.assertIn("/briefed/2026-12-29/#story-cuba-cuts-ties", text)
        self.assertEqual(hits, sorted(hits, key=lambda h: h[0], reverse=True))

    def test_topics_leave_out_excluded_outlets(self):
        s = {"outlets": [{"name": "Newsmax", "url": "https://www.newsmax.com/x"}, {"name": "AP", "url": "https://apnews.com/x"}]}
        self.assertEqual(build_topics.sources(s), [("AP", "https://apnews.com/x")])

    def test_prune_lists_first_and_keeps_recent_days(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "editions"))
            for day in ("2026-11-20", "2026-12-28"):
                with open(os.path.join(tmp, "editions", day + ".json"), "w", encoding="utf-8") as f:
                    json.dump(edition(day), f)
                os.makedirs(os.path.join(tmp, "briefed", "media", day))
                with open(os.path.join(tmp, "briefed", "media", day, f"Briefed-{day}-web.mp4"), "w") as f:
                    f.write("x")
            old = os.path.join(tmp, "briefed", "media", "2026-11-20", "Briefed-2026-11-20-web.mp4")
            for flags, left in (([], True), (["--apply"], False)):
                with mock.patch.object(sys, "argv", ["prune_media.py", "--root", tmp] + flags), contextlib.redirect_stdout(io.StringIO()):
                    prune_media.main()
                self.assertEqual(os.path.exists(old), left)
            self.assertTrue(os.path.exists(old.replace("2026-11-20", "2026-12-28")))
            with open(os.path.join(tmp, "editions", "2026-11-20.json"), encoding="utf-8") as f:
                self.assertNotIn("video", json.load(f))


if __name__ == "__main__":
    unittest.main()
