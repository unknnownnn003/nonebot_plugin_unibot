"""Render the selected random-class layout and compare its shared components."""
from __future__ import annotations

import argparse
from dataclasses import replace
from io import BytesIO
import json
import os
from pathlib import Path
from random import Random
import shutil
import sys
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CATALOG = ROOT / ".tools" / "lxns-public-songlist.json"
DEFAULT_JACKETS = ROOT / ".tools" / "phase4b-4" / "windows" / "isolated" / "data" / "nonebot_plugin_unibot" / "jacket"
DEFAULT_OUTPUT = ROOT / ".tools" / "random-course-round3"
PLAYER = {
    "name": "青空列车", "level": 99, "rating": 16.25, "rating_possession": "rainbow",
    "reborn_count": 2, "class_emblem": {"base": 5, "medal": 5},
    "trophy": {"name": "青空巡游", "color": "gold"},
}


def sample_draw(catalog, rule, jackets, rng, rc):
    # Keep the same public sample across every comparison and restrict the
    # Infinity fixture to charts whose CN introduction rules out old lamps.
    choose = []
    for index in range(3):
        pool = rc.eligible_pool(catalog, rule, index)
        candidates = [item for item in pool if item.note_count and item.chart.jacket_id in jackets
                      and (rule.key != "infinity" or
                           set(rc._skill_sources(item, "absolute")) == {(rc.JUSTICE_OR_BELOW, 50)})]
        if not candidates:
            raise RuntimeError(f"Missing preview charts for {rule.key} track {index + 1}")
        choose.append(rng.choice(candidates))
    return rc.CourseDraw(rule, tuple(choose), rc.pool_counts(catalog, rule))


def history(draw, scenario, rc, chart_rating):
    rows = []
    for index, choice in enumerate(draw.choices):
        if scenario == "partial" and index == 2:
            continue
        clear, combo = "clear", None
        if scenario in {"strong", "partial"}:
            justice, attack, miss = ((29, 0, 0), (0, 0, 0), (17, 0, 1))[index]
            clear, combo = (("absolute", "alljustice"), ("catastrophy", "alljusticecritical"),
                            ("absolute", None))[index]
            # The last track's older lamp may be inherited, but its actual
            # recorded play still satisfies the stricter 49-judgement limit.
        elif scenario == "good":
            justice, attack, miss = ((65, 0, 0), (21, 1, 0), (79, 0, 0))[index]
            clear, combo = "brave", "fullcombo" if attack else "alljustice"
        elif scenario == "infinity_skill":
            justice, attack, miss = ((90, 0, 0), (112, 0, 0), (138, 0, 0))[index]
            clear, combo = "absolute", "alljustice"
            # An earlier clear of 15 J / 5 A / 1 M has 21 noncritical
            # judgements and loses 371 units, so it can predate this best.
            assert 15 + 5 + 1 <= 49 and 15 + 51 * 5 + 101 > justice
        elif scenario == "challenge":
            justice, attack, miss = 142 + index * 19, 0, 0
            combo = "alljustice"
        elif scenario == "hard":
            justice, attack, miss = 180 + index * 10, 65 + index * 3, 112 + index * 8
        else:
            raise ValueError(f"Unknown preview scenario: {scenario}")
        counts = (choice.note_count - justice - attack - miss, justice, attack, miss)
        score = rc.score_from_judgements(*counts)
        if combo == "alljusticecritical":
            assert score == 1_010_000
        elif combo == "alljustice":
            assert not attack and not miss and 1_000_000 <= score < 1_010_000
        elif combo == "fullcombo":
            assert attack and not miss
        rows.append(dict(id=choice.song.id, level_index=choice.chart.difficulty, score=score,
                         rating=float(chart_rating(choice.chart.attributes["level_value"], score)),
                         rank=rc.score_label(score), clear=clear, full_combo=combo))
    return rows


def sheet(output, name, groups, *, phone=False):
    """A QQ phone thumbnail proxy in a 414-pixel-wide conversation canvas."""
    from nonebot_plugin_unibot.services.image_components import label

    width, height = (414, 355) if phone else (330, 356)
    canvas = Image.new("RGB", (len(groups[0]) * width, len(groups) * height), "#eef2f6")
    for row, entries in enumerate(groups):
        for column, (caption, stem) in enumerate(entries):
            x, y = column * width, row * height
            label(canvas, (x + 8, y + 5, x + width - 8, y + 37), caption, 18, "#20324c", "center", fit=True)
            with Image.open(output / f"{stem}.png") as source:
                thumb = source.convert("RGB")
                thumb.thumbnail((234, 282) if phone else (308, 299), Image.Resampling.LANCZOS)
            if phone:
                draw = ImageDraw.Draw(canvas)
                draw.ellipse((x + 19, y + 48, x + 53, y + 82), fill="#d8e5ef")
                label(canvas, (x + 62, y + 43, x + 332, y + 61), "UniBot", 13, "#617187")
                draw.rounded_rectangle((x + 61, y + 64, x + 71 + thumb.width, y + 74 + thumb.height),
                                       radius=6, fill="white")
                canvas.paste(thumb, (x + 66, y + 69))
            else:
                canvas.paste(thumb, (x + (width - thumb.width) // 2, y + 41))
    canvas.save(output / f"{name}.png")


def demo_assets(jacket_dir, plate_path):
    """Use the existing public cache or an explicitly supplied official plate."""
    cache = jacket_dir.parent
    plate_path = plate_path or cache / "plate" / "1.png"
    if not plate_path.is_file():
        raise FileNotFoundError("Provide an official nameplate via --plate")
    with Image.open(plate_path) as plate, BytesIO() as buffer:
        plate.convert("RGBA").save(buffer, format="PNG")
        assets = {"plate": buffer.getvalue()}
    avatar = cache / "character" / "16620.png"
    if avatar.is_file():
        assets["character"] = avatar.read_bytes()
    return assets


def _crop(content, box, margin):
    x, y, right, bottom = box
    with Image.open(BytesIO(content)) as source:
        return source.crop((x + margin, y + margin, right + margin, bottom + margin)).convert("RGB")


def _check_opaque_pixels(actual, reference):
    opaque = reference.getchannel("A").point(lambda alpha: 255 if alpha == 255 else 0)
    assert opaque.getbbox() is not None
    difference = ImageChops.difference(actual, reference.convert("RGB"))
    assert not Image.composite(difference, Image.new("RGB", actual.size), opaque).getbbox()


def compare_components(output, sample, jackets, assets):
    from nonebot_plugin_unibot.services import arcade, image_components, progress_images, song_images
    from nonebot_plugin_unibot.services import random_course_images as course

    result = (output / "V.png").read_bytes()
    label = image_components.label
    page = Image.new("RGB", (822, 529), "#edf3fa")
    label(page, (22, 8, 403, 50), "是什么歌 · 原生难度条", 26, "#20324c", "center")
    label(page, (418, 8, 799, 50), "随机五段 · 高清难度条", 26, "#20324c", "center")
    for index, choice in enumerate(sample.choices):
        chart = choice.chart
        song = dict(choice.song.as_dict(), difficulties=[chart.as_dict()], aliases=[])
        jacket = jackets[chart.jacket_id]
        detail_y = song_images._header(song, jacket, "曲目信息").height + 5
        detail = song_images.render_song_image(song, jacket)
        y = course.HEADER_HEIGHT + course.TOP_GAP + index * (course.TRACK_HEIGHT + course.TRACK_GAP)
        y += course.CHART_OFFSET
        left = _crop(detail, (32, detail_y, 401, detail_y + 110), arcade.MARGIN)
        right = _crop(result, (course.CHART_X, y, course.CHART_X + 369, y + 110), arcade.MARGIN)
        native = Image.new("RGBA", (369, 110))
        themed = Image.new("RGBA", (369, 110))
        strip = course._difficulty_strip(chart.difficulty)
        if strip is None:
            raise FileNotFoundError("Missing private UI asset course/difficulty-strip.png")
        song_images.chart_difficulty(native, 0, 0, chart.attributes)
        song_images.chart_difficulty(themed, 0, 0, chart.attributes, difficulty_strip=strip)
        _check_opaque_pixels(left, native)
        _check_opaque_pixels(right, themed)
        level_box = (264, 0, 369, 110)
        _check_opaque_pixels(right.crop(level_box), native.crop(level_box))
        top = 54 + index * 157
        label(page, (22, top, 800, top + 31), song["title"], 21, "#20324c", "center", fit=True)
        for crop, component, x in ((left, native, 24), (right, themed, 429)):
            visible = component.getchannel("A").point(lambda alpha: 255 if alpha else 0)
            page.paste(crop, (x, top + 32), visible)
    page.save(output / "compare-level.png")

    info = dict.fromkeys(("total_op", "theoretical_op", "op_percent", "chart_count",
                          "played", "fc", "aj", "ajc", "clear", "sss", "sss_plus"), 0)
    progress = progress_images.draw_chulist_image(PLAYER, assets, "名片预览", info, [], 1, 1, set())
    page = Image.new("RGB", (1119, 304), "#edf3fa")
    for content, box, left, caption in (
        (progress, (16, 4, 664, 233), 22, "chulist 谱面进度"),
        (result, course.PLAYER_BOX, 694, "随机五段"),
    ):
        shown = _crop(content, box, arcade.MARGIN)
        reference = Image.new("RGBA", shown.size)
        image_components.contain(reference, image_components.playerbar(PLAYER, assets), (0, 0, *shown.size))
        _check_opaque_pixels(shown, reference)
        label(page, (left, 9, left + shown.width, 52), caption, 28, "#20324c", "center")
        page.paste(shown, (left, 57 + (229 - shown.height) // 2))
    page.save(output / "compare-playerbar.png")


def render(catalog_path, jacket_dir, plate_path, output):
    from nonebot_plugin_unibot.services import random_course as rc
    from nonebot_plugin_unibot.services import random_course_images as ui
    from nonebot_plugin_unibot.services.player_data import Snapshot
    from nonebot_plugin_unibot.services.rating import chart_rating
    from nonebot_plugin_unibot.services.song_model import Catalog

    output.mkdir(parents=True, exist_ok=True)
    raw = json.loads(catalog_path.read_text(encoding="utf-8-sig"))
    catalog = Catalog(raw)
    version, version_name = rc.RULE_SET_VERSION, rc.version_title(catalog, rc.RULE_SET_VERSION)
    jacket_files = {int(p.stem): p for p in jacket_dir.glob("*.png") if p.stem.isdigit()}
    rng = Random(2729)
    five = sample_draw(catalog, rc.RULES_BY_KEY["V"], jacket_files, rng, rc)
    infinity = sample_draw(catalog, rc.RULES_BY_KEY["infinity"], jacket_files, rng, rc)
    assets = demo_assets(jacket_dir, plate_path)
    report = {}

    def save(name, draw, scenario, *, status="ok"):
        records = history(draw, scenario, rc, chart_rating) if scenario else []
        snapshot = Snapshot(PLAYER, records, "preview", 0) if status == "ok" else None
        tracks, prediction = rc.assess_course(draw.rule, catalog, draw, snapshot)
        pictures = {}
        for identity in {t.choice.chart.jacket_id for t in tracks}:
            with Image.open(jacket_files[identity]) as source:
                pictures[identity] = source.convert("RGB")
        content = ui.draw_random_course(
            draw.rule, version, version_name, tracks, prediction, pictures, score_status=status,
            player=snapshot.player if snapshot else None, player_assets=assets if snapshot else None,
        )
        (output / f"{name}.png").write_bytes(content)
        with Image.open(BytesIO(content)) as im:
            report[name] = dict(size=im.size, prediction=prediction.key if snapshot else None, records=records,
                                charts=[t.choice.key for t in tracks])
        return prediction.key, pictures

    classes = []
    for rule, caption in zip(rc.RULES[:4], ("一段", "二段", "三段", "四段")):
        selection = sample_draw(catalog, rule, jacket_files, rng, rc)
        save(rule.key, selection, "strong")
        classes.append((caption, rule.key))
    assert save("Infinity", infinity, "infinity_skill")[0] == "hope_good"
    classes.extend((("五段", "V"), ("无限段", "Infinity")))
    top_band, sample_jackets = save("V", five, "strong")
    assert top_band == "hope_high"
    save("V-unbound", five, None, status="unauthorized")
    cases = {"good": "hope_good", "challenge": "challenge", "hard": "hard", "partial": "insufficient"}
    for scenario, expected in cases.items():
        assert save(f"V-{scenario}", five, scenario)[0] == expected, report[f"V-{scenario}"]
    save("V-unavailable", five, None, status="timeout")
    first = five.choices[0]
    long_song = replace(first.song, attributes=dict(first.song.attributes,
                        title=("星を追いかけて ～ 夜航列车 / Beyond the Horizon × Ω ～ " * 6).strip()))
    long_draw = replace(five, choices=(rc.ChartChoice(long_song, first.chart), *five.choices[1:]))
    save("V-long-title", long_draw, "strong")
    states = [("未绑定", "V-unbound"), ("部分未游玩", "V-partial"),
              ("长曲名", "V-long-title"), ("接口异常", "V-unavailable")]
    runs = classes + states
    sheet(output, "overview", [runs[i:i + 3] for i in range(0, len(runs), 3)])
    five_bands = [("过段希望很大", "V")] + [(rc.PREDICTION_LABELS[expected], f"V-{case}")
                                             for case, expected in cases.items()]
    sheet(output, "prediction-bands", [five_bands])
    phone = runs + five_bands[1:-1]
    sheet(output, "qq-414", [phone[i:i + 3] for i in range(0, len(phone), 3)], phone=True)
    compare_components(output, five, sample_jackets, assets)
    (output / "predictions.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--jackets", type=Path, default=DEFAULT_JACKETS)
    parser.add_argument("--plate", type=Path, help="Official nameplate PNG or DDS for the synthetic player")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    catalog, jackets, output = args.catalog.resolve(), args.jackets.resolve(), args.output.resolve()
    plate = args.plate.resolve() if args.plate else None
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        shutil.copytree(ROOT / "nonebot_plugin_unibot", Path(temp) / "nonebot_plugin_unibot",
                        ignore=shutil.ignore_patterns("data", "__pycache__"))
        sys.path.insert(0, temp)
        old_cwd = Path.cwd()
        os.chdir(temp)
        try:
            import nonebot

            nonebot.init(driver="~none", localstore_data_dir=temp + "/data",
                         localstore_cache_dir=temp + "/cache", localstore_config_dir=temp + "/config")
            if nonebot.load_plugin("nonebot_plugin_unibot") is None:
                raise RuntimeError("UniBot failed to load")
            render(catalog, jackets, plate, output)
        finally:
            os.chdir(old_cwd)


if __name__ == "__main__":
    main()
