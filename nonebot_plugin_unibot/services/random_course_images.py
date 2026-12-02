"""Native Arcade selection and result panels for random class courses."""
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import arcade
from .image_components import (
    DIFFICULTY_COLORS, LEVELS, badge, brand, contain, label, measure, playerbar, png,
    rating_pair, score_digits, ui, wrap,
)
from .job_store import check_render_cancelled
from .random_course import score_label
from .song_images import chart_difficulty

WIDTH = 960
HEADER_HEIGHT = 173
TOP_GAP = 13
TRACK_HEIGHT = 200
TRACK_GAP = 10
CHART_X = 201
CHART_OFFSET = 88
PLAYER_BOX = (389, 10, 776, 163)

INK = "#192942"
MUTED = "#485c73"
PAPER = "#fffdf5"
STEEL = "#c9d7e3"
NAVY = "#192a42"
WHITE = "#ffffff"
GOLD = "#f5ca69"
RESULT_INKS = {
    "hope_high": "#136444", "hope_good": "#116974", "challenge": "#785208",
    "hard": "#932e39", "insufficient": "#506073",
}


def _bevel(draw, box, fill, *, edge=None, cut=14):
    x, y, right, bottom = box
    draw.polygon([(x + cut, y), (right, y), (right, bottom - cut),
                  (right - cut, bottom), (x, bottom), (x, y + cut)], fill=fill, outline=edge)


def _art(canvas, box, source, wash, amount, *, centering=(0.5, 0.48)):
    x, y, right, bottom = box
    size = (right - x, bottom - y)
    panel = Image.new("RGB", size, wash)
    if source is not None:
        crop = ImageOps.fit(source.convert("RGB"), size, Image.Resampling.LANCZOS, centering=centering)
        panel = Image.blend(crop, panel, amount)
    canvas.paste(panel, (x, y))


def _masthead(canvas, rule, version, version_name, source, player, assets, height):
    _art(canvas, (0, 0, WIDTH, height), source, "#f5f7fc", 0.32, centering=(0.5, 0.66))
    draw = ImageDraw.Draw(canvas)
    class_right = 373 if player is not None else 428
    _bevel(draw, (23, 22, class_right, height - 22), NAVY, edge="#718aab", cut=22)
    title_y = (height - 80) // 2
    medal = ui("course", f"medal-{rule.badge_slot}")
    if medal is not None:
        contain(canvas, medal, (35, 28, 125, height - 28), trim=True)
    else:
        mid = height // 2
        contain(canvas, ui("class", f"medal-{rule.badge_slot}"), (47, mid - 25, 113, mid + 25))
    label(canvas, (137, title_y, class_right - 15, title_y + 53), rule.name, 52, WHITE, fit=True)
    label(canvas, (140, title_y + 54, class_right - 11, title_y + 80),
          "RANDOM  /  随机段位", 23, GOLD, fit=True)
    if player is not None:
        contain(canvas, playerbar(player, assets or {}), PLAYER_BOX)
        logo, bot = (799, 27, 934, 100), (785, 105)
    else:
        logo, bot = (581, 22, 754, 114), (782, 45)
    if not contain(canvas, ui("version", str(version)), logo, trim=True):
        label(canvas, logo, version_name, 20, INK, "center", fit=True)
    brand(canvas, *bot, INK)
    draw.rectangle((0, height - 4, WIDTH, height - 1), fill=NAVY)
    draw.line((24, height - 5, 300, height - 5), fill=GOLD, width=2)


def _title(canvas, track, x, y, right, size, *, artist_right=None):
    attributes = track.choice.song.attributes
    title = " ".join((attributes.get("title") or "未知曲名").split())
    lines = wrap(title, size, right - x)[:3]
    if len(lines) == 2 and not any(character.isalnum() for character in lines[1]):
        if measure(title, size - 2) <= right - x:
            lines, size = [title], size - 2
    if len(lines) > 2:
        tail = lines[1]
        while tail and measure(tail + "…", size) > right - x:
            tail = tail[:-1]
        lines = [lines[0], tail + "…"]
    for index, line in enumerate(lines):
        top = y + index * (size + 1)
        label(canvas, (x, top, right, top + size + 5), line, size, INK, fit=True)
    top = y + len(lines) * (size + 1) + 3
    if artist_right is None or len(lines) == 1:
        artist_right = right
    label(canvas, (x, top, artist_right, top + 26), attributes.get("artist") or "—",
          22, MUTED, fit=True)


def _jacket(canvas, image, difficulty, x, y, side):
    if image is not None:
        canvas.paste(arcade.jacket_frame(image, difficulty, side), (x, y))
    else:
        arcade.panel(canvas, (x, y, x + side, y + side), 7, "#e0e9f4", STEEL)
        label(canvas, (x, y, x + side, y + side), "缺曲绘", 23, MUTED, "center")


@lru_cache(maxsize=5)
def _difficulty_strip(difficulty):
    asset = ui("course", "difficulty-strip")
    if asset is None:
        return None
    # Crop the body, excluding isolated near-transparent pixels from the source.
    bounds = asset.getchannel("A").point(lambda alpha: 255 if alpha >= 64 else 0).getbbox()
    if bounds is None:
        return None
    frame = ImageOps.contain(asset.crop(bounds), (254, 52), Image.Resampling.LANCZOS)
    original = frame.convert("RGB")
    # Tint the graphite interior, retaining the silver and prismatic inlays.
    tint = Image.new("RGB", frame.size, DIFFICULTY_COLORS[difficulty])
    shaded = Image.blend(original, tint, 0.52)
    interior = ImageOps.grayscale(original).point(lambda luminance: max(0, min(255, (125 - luminance) * 3)))
    strip = Image.composite(shaded, original, interior)
    strip.putalpha(frame.getchannel("A"))
    letters = Image.new("L", strip.size)
    label(letters, (34, 0, strip.width - 34, strip.height), LEVELS[difficulty], 26, 255, "center")
    strip.paste("#fbfcff", (0, 0, *strip.size), letters.filter(ImageFilter.MaxFilter(3)))
    return strip


def _selection_row(canvas, y, height, number, track, jacket, personal):
    chart = track.choice.chart
    draw = ImageDraw.Draw(canvas)
    right = 594 if personal else 935
    _bevel(draw, (25, y, right, y + height), "#f9faff", edge=STEEL, cut=12)
    _bevel(draw, (31, y + 5, 173, y + 32), DIFFICULTY_COLORS[chart.difficulty], cut=8)
    label(canvas, (38, y + 5, 164, y + 32), f"TRACK  {number:02}", 19, WHITE, "center")
    _jacket(canvas, jacket, chart.difficulty, 36, y + 37, height - 47)
    strip = _difficulty_strip(chart.difficulty)
    if personal:
        _title(canvas, track, CHART_X, y + 8, right - 13, 31, artist_right=CHART_X + 252)
        chart_difficulty(canvas, CHART_X, y + CHART_OFFSET, chart.attributes, difficulty_strip=strip)
    else:
        _title(canvas, track, 185, y + 8, 533, 30)
        chart_difficulty(canvas, 553, y + 18, chart.attributes, difficulty_strip=strip)


def _score_panel(canvas, y, track):
    draw = ImageDraw.Draw(canvas)
    _bevel(draw, (603, y, 935, y + TRACK_HEIGHT), "#edf3fa", edge="#a8bdce")
    _bevel(draw, (604, y, 935, y + 35), NAVY, cut=12)
    label(canvas, (625, y, 911, y + 35), "最高分", 22, WHITE)
    record = track.record
    if record is None:
        label(canvas, (619, y + 39, 922, y + TRACK_HEIGHT - 8), "未游玩", 28, MUTED, "center")
        return
    score_digits(canvas, (625, y + 46, 915, y + 106), record["score"])
    badge(canvas, (626, y + 110, 739, y + 158), "rank", record.get("rank") or score_label(record["score"]))
    if record.get("rating") is not None:
        rating_pair(canvas, (752, y + 112, 915, y + 151), record["rating"], 2,
                    gap=6, group="chart-rating", centered=True)
    if record.get("clear"):
        badge(canvas, (626, y + 165, 765, y + 194), "clear", record["clear"])
    if record.get("full_combo"):
        x = 774 if record.get("clear") else 626
        badge(canvas, (x, y + 165, x + 139, y + 194), "combo", record["full_combo"])


def _result(canvas, y, prediction):
    draw = ImageDraw.Draw(canvas)
    _bevel(draw, (25, y, 935, y + 116), "#f8fbff", edge=STEEL, cut=18)
    _bevel(draw, (301, y + 8, 924, y + 106), RESULT_INKS[prediction.key], cut=19)
    label(canvas, (47, y + 8, 286, y + 54), "过段预测", 34, INK)
    label(canvas, (48, y + 57, 290, y + 99), "非实际段位成绩", 24, MUTED)
    label(canvas, (319, y + 10, 905, y + 104), prediction.label, 55, WHITE, "center", fit=True)


def draw_random_course(rule, version, version_name, tracks, prediction, jackets,
                       player_assets=None, player=None, score_status="ok", stopped=None):
    personal = player is not None and score_status == "ok"
    notice = {"no_scores": "暂无个人成绩记录", "ok": None, "unauthorized": None,
              "not_configured": None}.get(score_status, "个人成绩暂不可用")
    header = HEADER_HEIGHT if personal else 136
    row = TRACK_HEIGHT if personal else 146
    start = header + TOP_GAP
    end = start + (row + TRACK_GAP) * len(tracks) - TRACK_GAP
    footer_space = 128 if personal else 52 if notice else 0
    canvas = Image.new("RGB", (WIDTH, end + footer_space + 14))
    backdrop = ui("course", str(version))
    _art(canvas, (0, header, WIDTH, canvas.height), backdrop, "#e8effb", 0.67)
    _masthead(canvas, rule, version, version_name, backdrop, player if personal else None, player_assets, header)
    for index, track in enumerate(tracks):
        check_render_cancelled(stopped)
        y = start + index * (row + TRACK_GAP)
        _selection_row(canvas, y, row, index + 1, track, jackets.get(track.choice.chart.jacket_id), personal)
        if personal:
            _score_panel(canvas, y, track)
    if personal:
        _result(canvas, end + 12, prediction)
    elif notice:
        _bevel(ImageDraw.Draw(canvas), (25, end + 10, 935, end + 50), PAPER, edge=STEEL, cut=10)
        label(canvas, (42, end + 10, 920, end + 50), notice, 25, INK, "center")
    check_render_cancelled(stopped)
    return png(arcade.border(canvas))
