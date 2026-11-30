"""B30 and disjoint BEST30 + NEW20 presentations on one OAuth snapshot."""
from nonebot.adapters.onebot.v11 import Bot, Message, MessageEvent
from nonebot.params import CommandArg
from nonebot import on_command
from PIL import Image
import asyncio
import math
from typing import Any, Dict, List, Tuple
from .song import download_jacket
from .services.image_components import (
    DIFFICULTY_ASSETS, DIFFICULTY_COLORS, LEVELS, RESAMPLE, badge, brand, contain,
    label, playerbar, png, rating_number, rating_pair, rounded, score_digits, ui,
)
from .services import arcade, legacy_rating
from .services.job_store import check_render_cancelled
best_rating_cmd = on_command("b30", priority=5, block=True)
best_rating_50_cmd = on_command("b50", priority=5, block=True)
legacy_rating_cmd = on_command("旧框", priority=5, block=True)


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def build_chart_meta(songs: List[Dict[str, Any]]) -> Dict[Tuple[str, int], Dict[str, Any]]:
    from .services.song_model import Catalog
    catalog = Catalog({"songs": songs}, legacy=True)
    meta = {}
    for song in catalog.songs.values():
        for chart in song.charts:
            diff = chart.attributes
            if chart.difficulty == 5:
                continue  # WORLD'S END has no standard rating constant.
            key = (str(song.id), chart.difficulty)
            if key in meta:
                raise ValueError("Ambiguous chart identity")
            meta[key] = dict(id=str(song.id), jacket_id=str(chart.jacket_id),
                song_name=song.attributes.get("title", ""), level=diff.get("level"),
                level_value=diff["level_value"], level_index=chart.difficulty,
                version=diff.get("version", song.attributes.get("version", 0)),
                song_version=song.attributes.get("version", 0))
    return meta


def normalize_fc(value: Any) -> str:
    text = str(value or "").strip().lower()
    return {
        "fc": "fullcombo",
        "full combo": "fullcombo",
        "fullcombo": "fullcombo",
        "aj": "alljustice",
        "all justice": "alljustice",
        "alljustice": "alljustice",
        "ajc": "alljusticecritical",
        "all justice critical": "alljusticecritical",
        "alljusticecritical": "alljusticecritical",
    }.get(text, text)


def rank_to_display(rank: Any) -> str:
    value = str(rank or "").strip()
    return {
        "sssp": "SSS+",
        "sss": "SSS",
        "ssp": "SS+",
        "ss": "SS",
        "sp": "S+",
    }.get(value.lower(), value.upper())


def score_to_rank(score: int) -> str:
    if score >= 1009000:
        return "SSS+"
    if score >= 1007500:
        return "SSS"
    if score >= 1005000:
        return "SS+"
    if score >= 1000000:
        return "SS"
    if score >= 990000:
        return "S+"
    if score >= 975000:
        return "S"
    if score >= 950000:
        return "AAA"
    if score >= 925000:
        return "AA"
    if score >= 900000:
        return "A"
    return "B"


def build_item(meta: Dict[str, Any], score_row: Dict[str, Any]) -> Dict[str, Any]:
    score = safe_int(score_row.get("score"), 0)
    rating = safe_float(score_row.get("rating"), 0.0)
    return {
        **meta,
        "score": score,
        "rating": rating,
        "rank": rank_to_display(score_row.get("rank")) or score_to_rank(score),
        "clear": score_row.get("clear") or "",
        "full_combo": normalize_fc(score_row.get("full_combo")),
        "full_chain": score_row.get("full_chain"),
    }


async def prepare_jackets(items: List[Dict[str, Any]]) -> Dict[str, Image.Image]:
    jacket_ids = sorted({str(item["jacket_id"]) for item in items if item.get("jacket_id")})
    numeric_ids = [jacket_id for jacket_id in jacket_ids if jacket_id.isdigit()]
    tasks = [download_jacket(safe_int(jacket_id)) for jacket_id in numeric_ids]
    images = await asyncio.gather(*tasks) if tasks else []
    return {jacket_id: image for jacket_id, image in zip(numeric_ids, images) if image is not None}


INK = "#20273e"
MUTED = "#45546a"
PAPER = "#ffffff"
CLOUD = "#eff6f9"
LINE = "#d1e1e5"
CARD_WIDTH, CARD_HEIGHT, GAP = 218, 354, 10
COLUMNS = 5
WIDTH = COLUMNS * (CARD_WIDTH + GAP) - GAP + 24


def _legacy_difficulty(card, item, side, *, jp=False):
    difficulty = item["level_index"]
    name_box = (10, side + 8, 134, side + 34)
    if not contain(card, ui("difficulty", DIFFICULTY_ASSETS[difficulty]), name_box, trim=True):
        rounded(card, name_box, 5, INK)
        label(card, name_box, LEVELS[difficulty], 17, PAPER, "center", fit=True)
    constant_box = (card.width - 64, side + 8, card.width - 10, side + 34)
    rounded(card, constant_box, 5, INK)
    label(card, constant_box, f"{item['level_value']:.{2 if jp else 1}f}", 19, PAPER, "center", fit=jp)


def _card(item, number, jacket, *, legacy=False, jp=False):
    width = CARD_WIDTH
    height = CARD_HEIGHT
    card = Image.new("RGB", (width, height), CLOUD)
    rounded(card, (0, 0, width - 1, height - 1), 16, PAPER, LINE)
    side = width - 12
    if jacket is None:
        label(card, (6, 6, width - 6, side + 6), "无曲绘", 24, MUTED, "center")
    else:
        mask = Image.new("L", (side, side))
        rounded(mask, (0, 0, side - 1, side - 1), 11, 255)
        card.paste(arcade.jacket_frame(jacket, item["level_index"], side), (6, 6), mask)
    rounded(card, (10, 10, 60, 39), 12, INK)
    label(card, (10, 10, 60, 39), f"{number:02}", 23, PAPER, "center")
    badge(card, (width - 100, 8, width - 10, 38), "rank", item["rank"])

    difficulty = item["level_index"]
    band = ui("difficulty", DIFFICULTY_ASSETS[difficulty] + "-band")
    if band is None:
        rounded(card, (6, side + 6, width - 6, side + 37), 4, DIFFICULTY_COLORS[difficulty])
    else:
        band = band.resize((side, 31), RESAMPLE)
        card.paste(band, (6, side + 6), band)
    if legacy:
        _legacy_difficulty(card, item, side, jp=jp)
    else:
        rounded(card, (9, side + 6, 121, side + 32), 10, INK)
        label(card, (10, side + 4, 120, side + 30), LEVELS[difficulty], 19, PAPER, "center")
        rounded(card, (width - 64, side + 6, width - 10, side + 32), 9, INK)
        label(card, (width - 64, side + 4, width - 10, side + 30),
              f"{item['level_value']:.{2 if jp else 1}f}", 20, PAPER, "center", fit=jp)
    score_digits(card, (10, 250, width - 10, 292), item["score"])
    badge(card, (7, 294, width // 2 - 2, 320), "clear", item["clear"])
    badge(card, (width // 2 + 2, 294, width - 7, 320), "combo", item["full_combo"])
    rounded(card, (7, 323, width - 8, height - 6), 10, "#e7f1f4")
    rating_pair(card, (7, 323, width - 7, height - 5), item["rating"], 4,
                gap=8, group="chart-rating", centered=True,
                **(_legacy_rating_style(item["rating"]) if legacy else {}))
    return card


def _legacy_rating_style(value):
    frame = legacy_rating.rating_frame(value)
    inks = ("#27692c", "#9e5000", "#a3222d", "#6d268e", "#92541d", "#407187", "#866500", "#785b3c", "#884283")
    return {"frame": frame, "ink": inks[frame - 1] if frame <= len(inks) else None}


def _legacy_header(canvas, summary, version, logo, *, jp=False):
    have_logo = contain(canvas, ui("version", str(logo)), (613, 12, 733, 69), trim=True)
    label(canvas, (744 if have_logo else 613, 12, 973, 70), version, 25, INK, fit=True)
    panels = ((609, "模拟 Rating ① · B1 × 10", summary.repeat_best),
              (876, "模拟 Rating ② · B1–B10", summary.top_ten))
    for x, title, value in panels:
        rounded(canvas, (x, 79, x + 252, 185), 12, PAPER, LINE)
        label(canvas, (x + 4, 86, x + 248, 119), title, 22, INK, "center", fit=True)
        rating_number(canvas, (x + 14, 122, x + 238, 174), value, 4, **_legacy_rating_style(value))
    label(canvas, (609, 193, 1128, 225),
          f"差值 {summary.difference:.4f}  ·  旧版定数模拟" + ("" if jp else "｜非真实历史 Rating"),
          19, MUTED, "center", fit=True)


def _draw_ranking(player, player_assets, jacket_images, groups, heading, value, stopped, *, legacy=None, jp=None):
    width = WIDTH
    stride = CARD_HEIGHT + GAP
    height = 260 + sum(76 + math.ceil(limit / COLUMNS) * stride
                       for _, limit, _, _, _ in groups)
    if legacy:
        height += 78 if jp else 54
    canvas = Image.new("RGB", (width, height), CLOUD)
    arcade.header(canvas, 246)
    if legacy is None:
        contain(canvas, playerbar(player, player_assets), (15, 8, 683, 238))
    elif jp:
        contain(canvas, playerbar(player, player_assets), (15, 8, 589, 238))
    else:
        legacy_player = dict(player, rating=legacy.repeat_best)
        contain(canvas, playerbar(legacy_player, player_assets, rating_style=_legacy_rating_style(legacy.repeat_best)),
                (15, 8, 589, 238))
    brand(canvas, width - 162, 3, INK)
    if legacy is None:
        label(canvas, (685, 55, width - 20, 89), heading, 24, MUTED, "right", fit=True)
        rating_number(canvas, (width - 267, 95, width - 19, 151), value, 4)
    else:
        if jp:
            from .services.jp_history import LOGO_IDS
            _legacy_header(canvas, legacy, jp[0], LOGO_IDS.get(jp[0]), jp=True)
        else:
            _legacy_header(canvas, legacy, legacy_rating.VERSION, legacy_rating.VERSION_ID)
    if jp and legacy is None:
        from .services.jp_history import LOGO_IDS
        contain(canvas, ui("version", str(LOGO_IDS.get(jp[0]))), (702, 23, 954, 100), trim=True)
    y = 250
    for title, limit, items, mean, color in groups:
        rounded(canvas, (15, y + 15, 23, y + 57), 4, color)
        label(canvas, (36, y + 5, 330, y + 66), title, 39, INK)
        if legacy:
            label(canvas, (335, y + 5, width - 221, y + 66), "B30 平均 Rating", 24, MUTED, "right")
            rating_number(canvas, (width - 210, y + 16, width - 20, y + 53), mean, 4,
                          **_legacy_rating_style(mean))
        else:
            label(canvas, (335, y + 5, width - 17, y + 66), f"均值 {mean:.4f}", 27, MUTED, "right")
        y += 76
        for row in range(math.ceil(limit / COLUMNS)):
            for i in range(row * COLUMNS, min((row + 1) * COLUMNS, len(items))):
                check_render_cancelled(stopped)
                item = items[i]
                card = _card(item, i + 1, jacket_images.get(item["jacket_id"]),
                             legacy=legacy is not None, jp=jp is not None)
                canvas.paste(card, (12 + i % COLUMNS * (CARD_WIDTH + GAP), y))
            y += stride
    if jp and legacy:
        label(canvas, (15, y, width - 15, y + 30),
              "JP HDD HISTORY · 当前最好成绩 × 指定历史定数的模拟 · 总值除以 40，缺位计 0",
              21, INK, "center", fit=True)
        summary_line, _, warning = jp[1].partition(" · 部分模拟")
        label(canvas, (15, y + 30, width - 15, y + 54), summary_line, 19, MUTED, "center", fit=True)
        if warning:
            label(canvas, (15, y + 54, width - 15, y + 77), "部分模拟" + warning, 21, "#9e5000", "center")
    elif legacy:
        count = len(groups[0][2])
        caption = (f"已纳入 {count}/30 张 · 缺位按 0 计" if count else "没有可纳入模拟的历史谱面成绩")
        label(canvas, (15, y, width - 15, y + 27), caption, 21, INK, "center", fit=True)
        label(canvas, (15, y + 29, width - 15, y + 55), "2021 日服末期定数 · 使用当前最好成绩 · 模拟总值均除以 40",
              17, MUTED, "center", fit=True)
    check_render_cancelled(stopped)
    return png(arcade.border(canvas))


def draw_b30_image(player, items, jacket_images, player_assets, average, stopped=None):
    groups = (("BEST30", 30, items, average, "#ffcc59"),)
    return _draw_ranking(player, player_assets, jacket_images, groups, "B30", average, stopped)


def draw_b50_image(player, best_items, new_items, jacket_images, player_assets, best_mean, new_mean, estimate, stopped=None):
    groups = (("BEST30", 30, best_items, best_mean, "#ffcc59"),
              ("NEW20", 20, new_items, new_mean, "#74d5cd"))
    heading = f"B50（{best_mean:.4f}(B30) + {new_mean:.4f}(N20)）"
    return _draw_ranking(player, player_assets, jacket_images, groups, heading, estimate, stopped)


def draw_legacy_rating_image(player, items, jacket_images, player_assets, summary, stopped=None):
    groups = (("BEST30", len(items), items, summary.b30, "#ffcc59"),)
    return _draw_ranking(player, player_assets, jacket_images, groups, None, None, stopped, legacy=summary)


def draw_jp_b30(player, items, jackets, assets, summary, data, hint, stopped=None):
    groups = (("BEST30", len(items), items, summary.b30, "#ffcc59"),)
    return _draw_ranking(player, assets, jackets, groups, None, None, stopped, legacy=summary,
                         jp=(data["version"], hint))


def draw_jp_b50(player, best_items, new_items, jackets, assets, data, stopped=None):
    groups = (("BEST30", len(best_items), best_items, data["best30_average"], "#ffcc59"),
              ("NEW20", len(new_items), new_items, data["new20_average"], "#74d5cd"))
    return _draw_ranking(player, assets, jackets, groups, "B50 模拟 Rating",
                         data["rating_estimate"], stopped, jp=(data["version"],))


@legacy_rating_cmd.handle()
async def _(bot: Bot, event: MessageEvent):
    from .services.media_jobs import submit
    from .services.results import send_command_result
    result = await submit(bot, event, "player.legacy_rating", {}, origin="command")
    await send_command_result(legacy_rating_cmd, result, finish=True)


@best_rating_cmd.handle()
async def _(bot: Bot, event: MessageEvent, args: Message = CommandArg()):
    from .services.media_jobs import submit
    from .services.results import send_command_result
    version = args.extract_plain_text().strip()
    result = await submit(bot, event, "player.best", {"jp_version": version} if version else {}, origin="command")
    await send_command_result(best_rating_cmd, result, finish=True)


@best_rating_50_cmd.handle()
async def _(bot: Bot, event: MessageEvent, args: Message = CommandArg()):
    from .services.media_jobs import submit
    from .services.results import send_command_result
    version = args.extract_plain_text().strip()
    result = await submit(bot, event, "player.b50", {"jp_version": version} if version else {}, origin="command")
    await send_command_result(best_rating_50_cmd, result, finish=True)
