"""Secondary renderer: full calendar, steady ayah, word-led reflection."""
from __future__ import annotations

import calendar
import math
import random
import subprocess
import tempfile
import wave
from array import array
from collections import defaultdict
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont, features

PILOT_DATE = "2026-12-13"
STYLE = "calendar_motion_no_outro_v1"
COVER_MS = 8000
LEGACY_COVER_MS = 1000
SIZE = (1080, 1920)
FPS, DURATION = 30, 22
GOLD = (249, 219, 147)
IVORY = (245, 239, 220)
MUTED = (171, 209, 207)
MONTHS = ("كانون الثاني", "شباط", "آذار", "نيسان", "أيار", "حزيران",
          "تموز", "آب", "أيلول", "تشرين الأول", "تشرين الثاني", "كانون الأول")
DAYS = ("السبت", "الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة")
ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def pilot_slot(day: str, slot: int, count: int) -> bool:
    return day == PILOT_DATE and slot == 1 and count == 2


def pilot_row(row: dict) -> bool:
    return str(row.get("date", "")) == PILOT_DATE and str(row.get("post_index")) in ("1", "2")


def thumbnail_offset(row: dict) -> int | None:
    if not pilot_row(row):
        return None
    return COVER_MS if row.get("visual_style") == STYLE else LEGACY_COVER_MS


def calendar_status(today: date, planned_rows: list[dict], daily_rows: list[dict]):
    """Check a day only when all planned slots have distinct live media IDs."""
    counts = {}
    published = defaultdict(dict)
    for row in planned_rows:
        try:
            day = date.fromisoformat(str(row["date"]))
            count = int(row["post_count"])
        except (ValueError, TypeError, KeyError):
            continue
        if (day.year, day.month) == (today.year, today.month) and count in (1, 2):
            counts[day.day] = count
    for row in daily_rows:
        if row.get("status") not in ("published", "cleaned") or not row.get("media_id"):
            continue
        try:
            assigned_day = date.fromisoformat(str(row["date"]))
            stamped = datetime.fromisoformat(str(row["published_at"]).replace("Z", "+00:00"))
            stamped = stamped.replace(tzinfo=stamped.tzinfo or timezone.utc)
            actual_day = stamped.astimezone(ZoneInfo("Asia/Baghdad")).date()
            slot = int(row["post_index"])
        except (ValueError, TypeError, KeyError):
            continue
        if assigned_day == actual_day and (actual_day.year, actual_day.month) == (today.year, today.month):
            published[actual_day.day][slot] = str(row["media_id"])
    done = {day for day, count in counts.items() if len({
        published[day].get(slot) for slot in range(1, count + 1)
        if published[day].get(slot)
    }) == count}
    return done, {day for day, count in counts.items() if count == 2}


@lru_cache(maxsize=128)
def font(kind, size):
    name = {"text": "NotoSansArabic-Bold", "verse": "NotoNaskhArabic-Regular"}[kind]
    return ImageFont.truetype(f"/usr/share/fonts/truetype/noto/{name}.ttf", size)


def ease(x):
    x = max(0., min(1., x))
    return x*x*(3-2*x)


def label(draw, xy, value, size, color, kind="text"):
    draw.text(xy, value, font=font(kind, size), fill=color, anchor="mm", direction="rtl", language="ar")


def fit_lines(value, kind, largest, smallest, max_lines, width=820):
    for size in range(largest, smallest-1, -2):
        f = font(kind, size)
        def length(s):
            return f.getlength(s, direction="rtl", language="ar")
        lines, line = [], ""
        for word in value.split():
            candidate = f"{line} {word}".strip()
            if line and length(candidate) > width:
                lines.append(line)
                line = word
            else:
                line = candidate
        if line:
            lines.append(line)
        if lines and len(lines) <= max_lines and all(length(x) <= width for x in lines):
            return lines, size
    raise ValueError("Text does not fit calendar-motion safe area")


def calendar_art(day, complete, double):
    im = Image.new("RGB", SIZE, "#c0d7c4")
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((83, 490, 997, 1438), 42, fill="#172820", outline="#4c6656", width=3)
    label(d, (540, 582), "آية وطمأنينة اليوم", 49, IVORY)
    month = f"{MONTHS[day.month-1]} {day.year}".translate(ARABIC_DIGITS)
    label(d, (540, 674), month, 33, "#e0edaa")
    for j, name in enumerate(DAYS):
        label(d, (885-j*115, 745), name, 23, "#b8d0bc")
    point = None
    for i, week in enumerate(calendar.Calendar(5).monthdayscalendar(day.year, day.month)):
        for j, n in enumerate(week):
            if not n:
                continue
            x, y = 885-j*115, 810+i*96
            d.rounded_rectangle((x-49, y-41, x+49, y+41), 14,
                                fill="#dde98a" if n == day.day else "#263930", outline="#4c6656")
            label(d, (x, y), str(n).translate(ARABIC_DIGITS), 39,
                  "#23392f" if n == day.day else "#ecf3e7")
            if n in complete:
                d.ellipse((x+22, y-34, x+44, y-12), fill="#a6e9bf")
                d.line(((x+26, y-24), (x+31, y-19), (x+40, y-29)), fill="#174e2b", width=3)
            if n in double:
                for a in (-5, 5):
                    d.ellipse((x+a-2, y+29, x+a+2, y+33), fill="#8ba765")
            if n == day.day:
                point = x, y
    return im, point


@lru_cache(maxsize=2)
def sky(dawn):
    small = Image.new("RGB", (108, 192))
    colors = []
    for j in range(192):
        y = j/191
        for i in range(108):
            x = i/107
            glow = math.exp(-3*(((x-.5)*1.7)**2+((y-.88)*3.15)**2)) if dawn else 0
            shade = 1-((x-.5)*1.18)**2*.43
            colors.append(tuple(round((base+s*y+warm*glow)*shade)
                                for base, s, warm in ((8, 17, 69), (17, 27, 48), (32, 24, 13))))
    small.putdata(colors)
    return small.resize(SIZE, Image.Resampling.BICUBIC)


def _words(draw, lines, size, first_y, t, at, color):
    f = font("text", size)
    for j, line in enumerate(lines):
        parts = line.split()
        widths = [f.getlength(w, direction="rtl", language="ar") for w in parts]
        gap = size*.23
        right = 540+(sum(widths)+gap*(len(parts)-1))/2
        for i, (word, width) in enumerate(zip(parts, widths)):
            v = ease((t-at-j*.45-i*.115)/.34)
            if v:
                label(draw, (round(right-width/2+(1-v)*23), first_y+j*92+round((1-v)*12)),
                      word, size, (*color, round(255*v)))
            right -= width+gap


class Motion:
    def __init__(self, day, completed, double, verse, reference, hook, reflection):
        if not features.check_feature("raqm"):
            raise RuntimeError("Arabic rendering requires Pillow with RAQM")
        self.calendar, self.point = calendar_art(day, completed, double)
        self.hook = fit_lines(hook, "text", 67, 48, 3)
        self.reflection = fit_lines(reflection, "text", 69, 46, 4)
        verse_lines, verse_size = fit_lines(verse, "verse", 98, 58, 4)
        self.verse = sky(False).copy()
        d = ImageDraw.Draw(self.verse)
        d.rounded_rectangle((92, 590, 988, 1290), 38, fill="#10222a", outline="#8e8c6b", width=2)
        label(d, (540, 687), reference.translate(ARABIC_DIGITS), 42, MUTED, "verse")
        d.line((402, 756, 678, 756), fill="#8e8c6b", width=2)
        for idx, line in enumerate(verse_lines):
            label(d, (540, 975+(idx-(len(verse_lines)-1)/2)*105), line, verse_size, GOLD, "verse")
        d.line((443, 1202, 637, 1202), fill="#8e8c6b", width=2)

    def frame(self, t):
        night = sky(False)
        scene = Image.blend(night, sky(True), ease((t-11)/8)) if t > 11 else night.copy()
        if t < 3.45:
            im = self.calendar.copy()
            x, y = self.point
            circle = ease((t-.93)/.72)
            if circle:
                ImageDraw.Draw(im).arc((x-61, y-55, x+61, y+55), -90, -90+359.9*circle,
                                         fill="#f2fac1", width=5)
            zoom = ease((t-2.45)/1)
            if zoom:
                sc = 1+8*zoom
                xp, yp = x+(540-x)*zoom, y+(960-y)*zoom
                im = im.transform(SIZE, Image.Transform.AFFINE, (1/sc,0,x-xp/sc,0,1/sc,y-yp/sc),
                                  Image.Resampling.BICUBIC)
            iris = ease((t-2.94)/.51)
            if iris:
                mask = Image.new("L", SIZE)
                radius = 1120*iris
                ImageDraw.Draw(mask).ellipse((540-radius, 960-radius, 540+radius, 960+radius), fill=255)
                im.paste(night, (0, 0), mask)
            return im
        show_verse = ease((t-5.93)/.62)*(1-ease((t-11.03)/.50))
        if show_verse:
            scene = Image.blend(scene, self.verse, show_verse)
        d = ImageDraw.Draw(scene,"RGBA")
        if 3.45 <= t < 6.13:
            lines, size = self.hook
            _words(d, lines, size, 900-(len(lines)-1)*46, t, 3.49, GOLD)
        if t >= 11.45:
            lines, size = self.reflection
            split = max(1, len(lines)//2)
            top = 930-(len(lines)-1)*46
            _words(d, lines[:split], size, top, t, 11.6, IVORY)
            _words(d, lines[split:], size, top+split*92, t, 15.4, GOLD)
        fade = ease((t-21.58)/.42)
        return Image.blend(scene, Image.new("RGB", SIZE), fade) if fade else scene


def _movement_sounds(path):
    rate = 48000
    samples = array("h", [0])*(rate*DURATION)
    rng = random.Random(93)
    for at, duration, gain in ((.97,.71,3500),(2.62,.72,2700),(3.52,.08,3700),(11.62,.08,3700),(15.42,.08,3700)):
        previous = 0
        start, size = round(at*rate), round(duration*rate)
        for i in range(size):
            n = rng.uniform(-1,1)
            samples[start+i] = round(gain*(n-previous)*math.sin(math.pi*i/size)**2)
            previous = n
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", ""))
        audio.writeframes(samples.tobytes())


def render_motion(output, *, day, completed, double, verse, reference, hook, reflection):
    """Render local MP4; no remote assets, speech, music, API model, or branding at end."""
    render = Motion(day, completed, double, verse, reference, hook, reflection)
    with tempfile.TemporaryDirectory() as tmp:
        audio = Path(tmp)/"movement.wav"
        _movement_sounds(audio)
        with subprocess.Popen([
            "ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-video_size", "1080x1920", "-framerate", str(FPS), "-i", "-", "-i", str(audio),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(output),
        ], stdin=subprocess.PIPE) as process:
            try:
                for i in range(DURATION*FPS):
                    process.stdin.write(render.frame(i/FPS).tobytes())
            finally:
                process.stdin.close()
            if process.wait():
                raise RuntimeError("Calendar-motion video encode failed")
    return str(output)
