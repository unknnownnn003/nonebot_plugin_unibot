"""Random-class rules, scoring bounds, life simulation, policy and rendering."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class RandomCourseTests(unittest.TestCase):
    def test_rules_scores_life_policy_and_renderer(self):
        script = r'''
import asyncio, json, shutil, sys
from collections import defaultdict
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from PIL import Image
import nonebot
from nonebot.adapters.onebot.v11 import GroupMessageEvent, Message

root = Path.cwd()
shutil.copytree(SOURCE / "nonebot_plugin_unibot", root / "nonebot_plugin_unibot",
                ignore=shutil.ignore_patterns("data", "__pycache__"))
nonebot.init(driver="~none", localstore_data_dir=str(root / "data"),
             localstore_cache_dir=str(root / "cache"), localstore_config_dir=str(root / "config"))
assert nonebot.load_plugin("nonebot_plugin_unibot") is not None

from nonebot_plugin_unibot import llm_api
from nonebot_plugin_unibot.services import group_policy, random_course as rc
from nonebot_plugin_unibot.services import random_course_images as image
from nonebot_plugin_unibot.services import media_jobs, paths, player_data, sync
from nonebot_plugin_unibot.services.player_data import Snapshot
from nonebot_plugin_unibot.services.song_model import Catalog

assert [rule.key for rule in rc.RULES] == ["I", "II", "III", "IV", "V", "infinity"]
assert [rule.levels for rule in rc.RULES] == [
    ("10", "10+", "11"), ("11+", "12", "12+"), ("12+", "13", "13+"),
    ("13+", "14", "14+"), ("14", "14+", "15"), ("14+", "15", "15+"),
]
assert [(rule.initial_life, rule.recovery_life, rule.damage_condition) for rule in rc.RULES] == [
    (50, 10, rc.MISS), (50, 0, rc.MISS), (30, 0, rc.MISS),
    (500, 0, rc.JUSTICE_OR_BELOW), (300, 0, rc.JUSTICE_OR_BELOW),
    (200, 0, rc.JUSTICE_OR_BELOW),
]
assert all(rule.version == 24500 and rule.source for rule in rc.RULES)
assert rc.rules_for_version(24500) == rc.RULES
try:
    rc.rules_for_version(25000)
except rc.RuleVersionError:
    pass
else:
    raise AssertionError("unconfigured version guessed")

for text, key in [
    ("随机一段", "I"), ("/随机1段", "I"), ("！随机二段", "II"), ("随机2段", "II"),
    ("随机三段", "III"), ("随机3段", "III"), ("随机四段", "IV"), ("随机4段", "IV"),
    ("随机五段", "V"), ("随机5段", "V"), ("随机无限", "infinity"),
    ("随机无限段", "infinity"), ("/随机∞", "infinity"), ("随机 ∞", "infinity"),
]:
    assert rc.parse_command(text).key == key, text
assert rc.parse_command("随机六段") is None

def chart(index, level, constant, *, notes=1000, **extra):
    return dict(difficulty=index, level=level, level_value=constant,
                notes={"total": notes}, version=24500, **extra)

catalog = Catalog({
    "rating_version": 24500,
    "versions": [{"version": 24500, "title": "CHUNITHM X-VERSE-X"}],
    "songs": [
        dict(id=100, title="I chart", difficulties=[chart(2, "10", 10.0), chart(3, "10+", 10.5)]),
        dict(id=101, title="II chart", difficulties=[chart(2, "11+", 11.5), chart(3, "12", 12.0)]),
        dict(id=102, title="III chart", difficulties=[chart(2, "12+", 12.5), chart(3, "13", 13.0)]),
        dict(id=103, title="IV chart", difficulties=[chart(2, "13+", 13.5), chart(3, "14", 14.0)]),
        dict(id=104, title="V chart", difficulties=[chart(2, "14+", 14.5), chart(3, "15", 15.0)]),
        dict(id=105, title="Infinity chart", difficulties=[chart(3, "15+", 15.5)]),
        dict(id=106, title="Disabled song", disabled=True, difficulties=[chart(3, "14", 14.0)]),
        dict(id=107, title="Future song", release_date="2199-01-01", difficulties=[chart(3, "14", 14.0)]),
        dict(id=108, title="Disabled chart", difficulties=[chart(3, "14", 14.0, disabled=True)]),
        dict(id=109, title="WE", difficulties=[dict(difficulty=5, level="15", level_value=0,
            notes={"total": 100}, kanji="狂", star=5, origin_id=103)]),
        dict(id=110, title="Duplicate all tracks", difficulties=[
            chart(2, "14+", 14.5), chart(3, "15", 15.0), chart(4, "15+", 15.5)]),
    ],
})
now = datetime(2026, 12, 2, tzinfo=timezone(timedelta(hours=8)))
assert rc.active_rule_set(catalog) == (24500, rc.RULES)
current_catalog = Catalog(dict(catalog.as_dict(), rating_version=24000,
                               versions=[{"version": 24000, "title": "CHUNITHM X-VERSE"}]))
assert rc.active_rule_set(current_catalog) == (24000, rc.RULES)
assert rc.version_title(current_catalog, rc.RULE_SET_VERSION) == "CHUNITHM X-VERSE-X"
for unsupported in (None, 23500, 25000):
    try:
        rc.active_rule_set(Catalog(dict(catalog.as_dict(), rating_version=unsupported,
                                      versions=[{"version": unsupported}])))
    except rc.RuleVersionError:
        pass
    else:
        raise AssertionError(f"unsupported catalog version accepted: {unsupported}")
counts = {rule.key: rc.pool_counts(catalog, rule, now=now) for rule in rc.RULES}
assert counts["I"] == (("10", 1), ("10+", 1), ("11", 0)), counts["I"]
assert counts["II"][1:] == (("12", 1), ("12+", 1))
assert counts["III"][0] == ("12+", 1)
assert counts["IV"] == (("13+", 1), ("14", 1), ("14+", 2))
assert counts["V"] == (("14", 1), ("14+", 2), ("15", 2))
assert counts["infinity"] == (("14+", 2), ("15", 2), ("15+", 2))

class FixedRandom:
    def choice(self, sequence):
        return sequence[0]

class LastRandom:
    def choice(self, sequence):
        return sequence[-1]

ids = {rule.key: rc.draw_course(catalog, rule, rng=FixedRandom(), now=now).choices[0].chart.attributes["level"]
       for rule in rc.RULES if all(count for _, count in rc.pool_counts(catalog, rule, now=now))}
assert ids["infinity"] == "14+"
same = rc.draw_course(catalog, rc.RULES[-1], rng=LastRandom(), now=now)
assert all(choice.song.id == same.choices[0].song.id for choice in same.choices)
try:
    rc.draw_course(catalog, rc.RULES[0], now=now)
except rc.CoursePoolError as error:
    assert error.levels == ("11",)
else:
    raise AssertionError("empty track pool was accepted")

assert rc.score_from_judgements(3, 0, 0, 0) == 1_010_000
assert rc.score_from_judgements(0, 3, 0, 0) == 1_000_000
assert rc.score_from_judgements(0, 0, 3, 0) == 500_000
assert rc.score_from_judgements(0, 0, 0, 3) == 0
for total in range(1, 13):
    by_score = defaultdict(list)
    for critical in range(total + 1):
        for justice in range(total - critical + 1):
            for attack in range(total - critical - justice + 1):
                miss = total - critical - justice - attack
                score = rc.score_from_judgements(critical, justice, attack, miss)
                lost = justice + 51 * attack + 101 * miss
                by_score[score].append((lost, miss, attack, justice + attack + miss))
    for score, feasible in by_score.items():
        bounds = rc.judgement_bounds(score, total)
        assert bounds.consistent
        assert [(bounds.lost_min, bounds.lost_max), (bounds.miss_min, bounds.miss_max),
                (bounds.attack_min, bounds.attack_max), (bounds.noncritical_min, bounds.noncritical_max)] == [
                    (min(values), max(values)) for values in zip(*feasible)], (total, score, bounds, feasible)
        for neighbour in (score - 1, score + 1):
            if 0 <= neighbour <= 1_010_000 and neighbour not in by_score:
                assert not rc.judgement_bounds(neighbour, total).consistent
zero_bounds = rc.judgement_bounds(0, 3)
assert (zero_bounds.miss_min, zero_bounds.miss_max) == (3, 3)
assert not rc.judgement_bounds(1_009_999, 1000).consistent  # strict lower endpoint
assert rc.judgement_bounds(1_003_000, 1000).consistent
assert not rc.judgement_bounds(860_000, 5).consistent  # L=75 lies in a hole

counted = dict(id=110, level_index=3, score=rc.score_from_judgements(900, 50, 40, 10),
               judge_counts={"critical": 900, "justice": 50, "attack": 40, "miss": 10})
assert rc.exact_judgements(counted, 1000) == {"critical": 900, "justice": 50, "attack": 40, "miss": 10}
assert rc.exact_judgements(dict(counted, score=counted["score"] + 1), 1000) is None

draw = rc.draw_course(catalog, rc.RULES[3], rng=FixedRandom(), now=now)
record = dict(id=draw.choices[0].song.id, level_index=draw.choices[0].chart.difficulty,
              score=1_007_500, rating=16.15, over_power=70,
              rank="sss", clear="hard", full_combo="fullcombo")
snapshot = Snapshot({"name": "Preview", "level": 30, "rating": 15.5}, [record], "binding", 0)
tracks, prediction = rc.assess_course(rc.RULES[3], catalog, draw, snapshot)
assert tracks[0].record is record and tracks[0].score_source == "same"

assert rc.simulate(rc.RULES[0], [50, 0, 0]).passed is False
recovered = rc.simulate(rc.RULES[0], [26, 26, 10])
assert recovered.passed and recovered.final_life == 8
capped = rc.simulate(rc.RULES[0], [10, 10, 10])
assert capped.passed and capped.final_life == 40

def course_fixture(rule, released="2026-09-10", total=2000):
    songs = [dict(id=200 + i, title=f"Course song {i}", difficulties=[
        chart(3, level, constant, notes=total, release_date=released)])
        for i, (level, constant) in enumerate(zip(rule.levels, (12.1, 13.5, 15.7)))]
    songs.extend(dict(id=220 + i, title=f"Peer {i}", difficulties=[
        chart(3, rule.levels[2], 15.7 + i * 0.1, notes=2000, release_date=released)])
        for i in range(3))
    cat = Catalog({"songs": songs})
    picks = tuple(rc.ChartChoice(cat.songs[200 + i], cat.songs[200 + i].charts[0]) for i in range(3))
    return cat, rc.CourseDraw(rule, picks, ())

def records(justice, attack=0, miss=0, *, clear=None, combo=None, exact=False, total=2000):
    counts = total - justice - attack - miss, justice, attack, miss
    result = [dict(id=i, level_index=3, score=rc.score_from_judgements(*counts),
                   clear=clear, full_combo=combo) for i in (200, 201, 202)]
    if exact:
        for row in result:
            row["judge_counts"] = dict(zip(("critical", "justice", "attack", "miss"), counts))
    return result

def outlook(cat, selection, rows, rating=None):
    state = Snapshot({"rating": rating}, rows, "binding", 0)
    return rc.assess_course(selection.rule, cat, selection, state)

for rule in rc.RULES[:3]:
    cat, selection = course_fixture(rule)
    # A legal independent FC play (1500 J, 3 A) scores less than this best.
    rows = records(1449, 1, combo="fullcombo")
    fc_tracks, fc = outlook(cat, selection, rows)
    assert fc.key == "hope_high" and all(t.historical_upper == 0 for t in fc_tracks)
    assert all(next(e.upper for e in t.history if e.source == "score") > 0 for t in fc_tracks)

cat, selection = course_fixture(rc.RULES_BY_KEY["III"])
same_score = (records(1149, miss=1), records(1199, 1, combo="fullcombo"),
              records(1250, combo="alljustice"))
assert len({rows[0]["score"] for rows in same_score}) == 1
assert [outlook(cat, selection, rows)[1].key for rows in same_score] == [
    "challenge", "hope_high", "hope_high"]

infinity = rc.RULES_BY_KEY["infinity"]
cat, selection = course_fixture(infinity)
baseline, plain = outlook(cat, selection, records(130, combo="alljustice"))
assert plain.key == "challenge" and baseline[0].bounds.noncritical_max == 130
assert baseline[0].bounds.noncritical_max - baseline[0].bounds.noncritical_min >= 100
assert next(e.lower for e in baseline[0].history if e.source == "alljustice") == 130
assert outlook(cat, selection, records(130, clear="hard"))[1].key == "challenge"
hard_lamp = outlook(cat, selection, records(130, clear="hard"))[0][0]
assert next(e.upper for e in hard_lamp.history if e.source == "skill") is None
assert outlook(cat, selection, records(130, clear="unknown"))[1].key == "challenge"

# The best play has 129 ordinary J and 1 MISS. Independent ABSOLUTE and AJ
# plays can both score lower (12 J / 5 A / 1 M, and 235 J respectively).
poor = records(129, miss=1, exact=True)
assert rc.score_from_judgements(1982, 12, 5, 1) < poor[0]["score"]
assert rc.score_from_judgements(1765, 235, 0, 0) < poor[0]["score"]
exact_bad, hard = outlook(cat, selection, poor)
assert hard.key == "hard" and exact_bad[0].historical_upper == 130
lamp_tracks, lamp = outlook(cat, selection, [dict(row, clear="absolute", full_combo="alljustice") for row in poor])
assert lamp.key == "hope_good" and lamp.historical.final_life == 53
assert lamp_tracks[0].historical_upper == 49
assert [(item.source, item.upper) for item in lamp_tracks[0].history] == [
    ("score_judgements", 130), ("skill", 49), ("alljustice", None)]
assert outlook(cat, selection, records(0, combo="alljusticecritical"))[1].key == "hope_high"
assert outlook(cat, selection, records(130, clear="catastrophy"))[0][0].historical_upper == 9
assert outlook(cat, selection, records(130, combo="alljusticecritical"))[1].key == "challenge"
assert all(item.source != "alljusticecritical" for item in
           outlook(cat, selection, records(130, combo="alljusticecritical"))[0][0].history)

for release in ("2024-09-25", None, "invalid"):
    old, inherited = course_fixture(infinity, release)
    sources, old_result = outlook(old, inherited, records(170, clear="absolute"))
    assert old_result.key == "challenge" and sources[0].historical_upper == 149
    assert outlook(old, inherited, records(170, clear="absolute+"))[0][0].historical_upper == 49
assert outlook(cat, selection, records(170, clear="absolute+"))[1].key == "challenge"

_, physics_hard = outlook(cat, selection, records(120, 66, 120))
assert physics_hard.key == "hard"
partial = records(20)[:2]
rating_tracks, insufficient = outlook(cat, selection, partial, rating=17.85)
assert insufficient.key == "insufficient" and all(t.record is not None for t in rating_tracks[:2])
assert rating_tracks[2].score_source == "rating" and rating_tracks[2].confidence < 0.2
peers = [dict(records(10)[0], id=i) for i in (220, 221, 222)]
peer_tracks, inferred = outlook(cat, selection, partial + peers, rating=17.85)
assert peer_tracks[2].record is None and peer_tracks[2].similar_count == 3
assert peer_tracks[2].similar_upper == 10 and inferred.key == "hope_good" and inferred.historical is None
assert outlook(cat, selection, partial + peers, rating=11)[1].key == "challenge"
no_notes, unknown = course_fixture(infinity, total=None)
assert outlook(no_notes, unknown, records(130))[1].key == "insufficient"
assert outlook(no_notes, unknown, records(0, combo="alljusticecritical"))[1].key == "hope_high"

def selection(group, plugin, feature):
    row = fm.config_data.get(str(group), {})
    return row.get("_plugins", {}).get(plugin) is True and row.get("_unibot", {}).get(feature) is True

fm = NS(policy=NS(capability_feature=lambda name: "random_course" if name == "game.random_course" else "guess"),
        config_data={"_policy_version": 2, "9": {"_plugins": {"unibot": True}, "_unibot": {"guess": False, "random_course": True}}},
        is_plugin_feature_enabled=selection)
with patch.object(group_policy, "manager", return_value=fm):
    assert group_policy.enabled(NS(group_id=9), "game.random_course")
    assert not group_policy.enabled(NS(group_id=10), "game.random_course")
    del fm.config_data["9"]["_unibot"]["random_course"]
    fm.config_data["9"]["_unibot"]["guess"] = True
    assert not group_policy.enabled(NS(group_id=9), "game.random_course")
    fm.config_data["9"]["_unibot"]["random_course"] = True
    fm.config_data["9"]["_plugins"]["unibot"] = False
    assert not group_policy.enabled(NS(group_id=9), "game.random_course")
    fm.config_data["9"]["_plugins"]["unibot"] = True
    fm.config_data["9"]["_unibot"]["random_course"] = False
    assert not group_policy.enabled(NS(group_id=9), "game.random_course")
    group = GroupMessageEvent(time=0, self_id=1, post_type="message", sub_type="normal",
                              user_id=7, message_type="group", group_id=9, message_id=42,
                              message=[], raw_message="", font=0, sender={"user_id": 7})
    with patch.object(sync, "existing_source", AsyncMock(return_value=None)) as lookup, \
         patch.object(player_data, "get_reader") as oauth_reader, \
         patch.object(sync, "submit_operation", AsyncMock()) as enqueue:
        rejected = asyncio.run(media_jobs.submit(
            NS(self_id="1"), group, "game.random_course", {"course": "V"}, origin="command"))
    assert rejected["code"] == "FEATURE_DISABLED"
    lookup.assert_not_awaited()
    oauth_reader.assert_not_called()
    enqueue.assert_not_awaited()

specs = {row["id"]: row for row in llm_api.describe_capabilities()}
assert llm_api.CAPABILITY_VERSION == "4.7.0"
assert "game.random_course" in specs
native = specs["game.random_course"]["native_commands"][0]
assert native["registration"] == "on_regex" and "随机" in native["pattern"]
from nonebot_plugin_unibot.random_course import random_course_cmd
for phrase in ("随机一段", "随机二段", "随机三段", "随机四段", "随机五段", "随机无限段"):
    for prefix in ("", "/"):
        message = prefix + phrase
        request = group.model_copy(update={"message": Message(message), "raw_message": message})
        assert asyncio.run(random_course_cmd.check_rule(NS(self_id="1"), request, {}))
bad = group.model_copy(update={"message": Message("随机六段"), "raw_message": "随机六段"})
assert not asyncio.run(random_course_cmd.check_rule(NS(self_id="1"), bad, {}))

fm.config_data["9"]["_unibot"]["random_course"] = True
oauth = NS(current_binding=AsyncMock(return_value=None), credential_lease=AsyncMock())
with patch.object(group_policy, "manager", return_value=fm), \
     patch.object(sync, "existing_source", AsyncMock(return_value=None)), \
     patch.object(player_data, "get_reader", return_value=NS(oauth=oauth)), \
     patch.object(sync, "submit_operation", AsyncMock(return_value={"status": "running", "data": {}})) as enqueue:
    asyncio.run(media_jobs.submit(NS(self_id="1"), group, "game.random_course", {"course": "I"}, origin="command"))
assert enqueue.await_args.args[4] == {"arguments": {"course": "I"}, "score_status": "unauthorized"}
oauth.credential_lease.assert_not_awaited()
llm_api.CourseArgs.model_validate({"course": "infinity"})
try:
    llm_api.CourseArgs.model_validate({"course": "VI"})
except Exception:
    pass
else:
    raise AssertionError("unknown class accepted")

jacket = Image.new("RGB", (320, 320), "#7aa8b8")
from nonebot_plugin_unibot.services import image_components as components, song_images
player_assets = {"plate": components.png(Image.new("RGBA", (576, 228), "#596ba4"))}
player = {"name": "测试玩家" * 8, "level": 99, "rating": 16.25}
long_song = draw.choices[0].song
long_song.attributes["title"] = "Long title " * 40
badge_fixture = Image.new("RGBA", (250, 36), "#491572")
with patch.object(image, "playerbar", wraps=components.playerbar) as playerbar, \
     patch.object(image, "_difficulty_strip", return_value=badge_fixture), \
     patch.object(image, "chart_difficulty", wraps=song_images.chart_difficulty) as chart_plate:
    rendered = image.draw_random_course(
        rc.RULES[3], 24500, "CHUNITHM X-VERSE-X", tracks, prediction,
        {choice.chart.jacket_id: jacket for choice in draw.choices},
        player_assets=player_assets, player=player, score_status="ok",
    )
    playerbar.assert_called_once_with(player, player_assets)
    assert [call.args[3] for call in chart_plate.call_args_list] == [
        track.choice.chart.attributes for track in tracks]
    assert all(call.kwargs["difficulty_strip"] is badge_fixture for call in chart_plate.call_args_list)
with Image.open(BytesIO(rendered)) as generated:
    assert generated.format == "PNG"
    assert generated.width == 1000 and generated.height < 1000
    converted = generated.convert("RGB")
    assert converted.getbbox() is not None

unauthorized_tracks, unauthorized_prediction = rc.assess_course(
    rc.RULES[3], catalog, draw)
for status, notice in (("unauthorized", 0), ("timeout", 1)):
    with patch.object(image, "label", wraps=components.label) as paint, \
         patch.object(image, "playerbar") as playerbar, \
         patch.object(image, "score_digits") as paint_score:
        anonymous_result = image.draw_random_course(
            rc.RULES[3], 24500, "CHUNITHM X-VERSE-X", unauthorized_tracks, unauthorized_prediction,
            {}, player=player, player_assets=player_assets, score_status=status,
        )
        playerbar.assert_not_called()
        paint_score.assert_not_called()
        assert not any("未游玩" in item.args or "过段预测" in item.args for item in paint.call_args_list)
        assert sum("个人成绩暂不可用" in item.args for item in paint.call_args_list) == notice
    with Image.open(BytesIO(anonymous_result)) as generated:
        assert generated.height < 725

partial_tracks, partial_prediction = rc.assess_course(
    rc.RULES[3], catalog, draw, Snapshot(player, [record], "binding", 0))
with patch.object(image, "label", wraps=components.label) as paint, \
     patch.object(image, "score_digits", wraps=components.score_digits) as paint_score:
    partial = image.draw_random_course(
        rc.RULES[3], 24500, "CHUNITHM X-VERSE-X", partial_tracks, partial_prediction,
        {}, player_assets=player_assets, player=player, score_status="ok",
    )
    assert partial.startswith(b"\x89PNG")
    assert paint_score.call_count == 1
    assert sum("未游玩" in item.args for item in paint.call_args_list) == 2
    assert sum("过段预测" in item.args for item in paint.call_args_list) == 1

paths.SONGLIST_PATH.write_text(json.dumps(current_catalog.as_dict()), encoding="utf8")
class BrokenReader:
    async def get(self, *args, **kwargs):
        raise player_data.PlayerError("UPSTREAM_TIMEOUT")

class EmptyReader:
    async def get(self, *args, **kwargs):
        raise player_data.PlayerError("NO_SCORES")

job = NS(capability_id="game.random_course",
         payload={"arguments": {"course": "V"}, "oauth_binding": "binding"})
assert player_data.job_has_personal_data(job)
assert not player_data.job_has_personal_data(NS(
    capability_id="game.random_course", payload={"arguments": {"course": "V"}}))
import nonebot_plugin_unibot.song as song_module
with patch.object(player_data, "get_reader", return_value=BrokenReader()), \
     patch.object(song_module, "download_jacket", AsyncMock(return_value=jacket)):
    degraded = asyncio.run(media_jobs._render_random_course(
        NS(self_id="1"), NS(group_id=9, user_id=7), job))
assert degraded["status"] == "ok" and degraded["data"]["score_status"] == "timeout"
assert (degraded["data"]["catalog_version"], degraded["data"]["rule_version"]) == (24000, 24500)
assert degraded["data"]["prediction"] == "insufficient"
assert job.payload["personal_data_ready"] is False
assert asyncio.run(player_data.job_authorized(job)) is True
assert player_data.job_has_personal_data(NS(
    capability_id="game.random_course", payload=job.payload,
    result={"data": {"score_status": "timeout"}})) is False
with patch.object(player_data, "get_reader", return_value=EmptyReader()), \
     patch.object(song_module, "download_jacket", AsyncMock(return_value=jacket)):
    empty = asyncio.run(media_jobs._render_random_course(
        NS(self_id="1"), NS(group_id=9, user_id=7), job))
assert empty["status"] == "ok" and empty["data"]["score_status"] == "no_scores"
anonymous_job = NS(capability_id="game.random_course",
                   payload={"arguments": {"course": "V"}})
with patch.object(song_module, "download_jacket", AsyncMock(return_value=jacket)):
    anonymous = asyncio.run(media_jobs._render_random_course(
        NS(self_id="1"), NS(group_id=9, user_id=7), anonymous_job))
assert anonymous["status"] == "ok" and anonymous["data"]["score_status"] == "unauthorized"
assert not player_data.job_has_personal_data(anonymous_job)
updated_catalog = current_catalog.as_dict()
updated_catalog["songs"].append(dict(id=155, title="Updated pool chart", difficulties=[chart(3, "15", 15.0)]))
paths.SONGLIST_PATH.write_text(json.dumps(updated_catalog), encoding="utf8")
with patch.object(player_data, "get_reader") as oauth_reader, \
     patch.object(song_module, "download_jacket", AsyncMock(return_value=jacket)):
    updated_draw = asyncio.run(media_jobs._render_random_course(
        NS(self_id="1"), NS(group_id=9, user_id=7), anonymous_job))
oauth_reader.assert_not_called()
assert updated_draw["data"]["pool_counts"]["15"] == anonymous["data"]["pool_counts"]["15"] + 1
success_job = NS(capability_id="game.random_course", bot_id="1", actor_id="7",
                 context_type="group", context_id="9",
                 payload={"arguments": {"course": "V"}, "oauth_binding": "binding"},
                 result={"data": {"score_status": "ok"}})
with patch.object(player_data, "get_reader", return_value=NS(get=AsyncMock(return_value=snapshot))), \
     patch.object(components, "player_images", AsyncMock(return_value=player_assets)) as get_assets, \
     patch.object(song_module, "download_jacket", AsyncMock(return_value=jacket)):
    success = asyncio.run(media_jobs._render_random_course(
        NS(self_id="1"), NS(group_id=9, user_id=7), success_job))
assert success["status"] == "ok" and success_job.payload["personal_data_ready"]
get_assets.assert_awaited_once_with(snapshot.player)
reader = NS(oauth=NS(binding_matches=AsyncMock(return_value=False)))
with patch.object(player_data, "get_reader", return_value=reader):
    assert asyncio.run(player_data.job_authorized(success_job)) is False
assert player_data.job_has_personal_data(success_job)
print("RANDOM_COURSE_OK")
'''
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, PYTHONIOENCODING="utf8", PYTHONUTF8="1",
                       PYTHONDONTWRITEBYTECODE="1")
            try:
                result = subprocess.run(
                    [sys.executable, "-u", "-c",
                     "from pathlib import Path\nSOURCE=Path(" + repr(str(ROOT)) + ")\n" + script],
                    cwd=temp, env=env, capture_output=True, text=True,
                    encoding="utf8", timeout=65,
                )
            except subprocess.TimeoutExpired as error:
                self.fail(str(error.stdout) + str(error.stderr))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("RANDOM_COURSE_OK", result.stdout)
            self.assertNotIn("[ERROR]", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
