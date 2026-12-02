"""Provider-owned jobs for the original query images and candidate cards."""
from __future__ import annotations

import asyncio
import hashlib
import json

from .results import outcome
from weakref import WeakValueDictionary

_submission_locks = WeakValueDictionary()

CAPABILITIES = {"player.b50", "player.best", "player.legacy_rating", "player.profile", "player.progress", "player.recommend",
                "player.song_scores", "song.search", "song.detail", "help.read", "game.random_course"}


async def submit(bot, event, capability, arguments, *, origin="agent"):
    from nonebot.adapters.onebot.v11 import PrivateMessageEvent, GroupMessageEvent
    if not isinstance(event, (PrivateMessageEvent, GroupMessageEvent)) or capability not in CAPABILITIES or str(bot.self_id) != str(event.self_id):
        return outcome("PERMISSION_DENIED", "任务身份或能力不匹配。", status="denied")
    if origin != "command" and ("history_query" in arguments or "jp_version" in arguments):
        return outcome("INVALID_ARGUMENTS", "日服历史查询请使用原生命令。", status="needs_input")
    key = f"{capability}:{event.message_id}:" + hashlib.sha256(
        json.dumps(arguments, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    from .presentation_store import scope
    identity = (scope(bot, event), key)
    lock = _submission_locks.get(identity)
    if lock is None:
        lock = asyncio.Lock()
        _submission_locks[identity] = lock
    async with lock:
        return await _submit(bot, event, capability, arguments, key, origin=origin)


async def _submit(bot, event, capability, arguments, key, *, origin):
    from . import group_policy
    from .sync import existing_source, submit_operation
    if capability == "game.random_course" and not group_policy.enabled(event, capability):
        return outcome("FEATURE_DISABLED", "本群对应功能已关闭。", status="denied")
    old = await existing_source(bot, event, capability, key)
    prepare_cn_song = capability == "song.search" and "history_query" not in arguments
    if old is not None:
        if prepare_cn_song:
            from .sync import _store
            return attach_candidates(old, (await _store.get(old["data"]["job_id"])).payload.get("prepared"))
        return old
    payload = {"arguments": arguments}
    from .player_data import PLAYER_CAPABILITIES, get_reader, failure
    from .oauth import OAuthError
    if not group_policy.enabled(event, capability):
        return outcome("FEATURE_DISABLED", "本群对应功能已关闭。", status="denied")
    if "jp_version" in arguments and capability in {"player.best", "player.b50"}:
        from . import jp_history, jp_rating
        from .job_store import async_call
        try:
            history = await async_call(jp_history.load)
        except jp_history.HISTORY_ERRORS:
            return outcome("JP_HISTORY_UNAVAILABLE", jp_history.UNAVAILABLE, status="unavailable")
        _, error = jp_rating.validate_request(history, arguments["jp_version"], b50=capability == "player.b50")
        if error:
            return outcome("INVALID_ARGUMENTS", error, status="needs_input")
    if capability in PLAYER_CAPABILITIES:
        try:
            _, payload["oauth_binding"] = await get_reader().oauth.credential_lease(bot.self_id, event.user_id)
        except OAuthError as error:
            return failure(error)
    elif capability == "game.random_course":
        try:
            binding = await get_reader().oauth.current_binding(bot.self_id, event.user_id, ensure_id=True)
            if binding:
                payload["oauth_binding"] = binding
            else:
                payload["score_status"] = "unauthorized"
        except OAuthError as error:
            code = str(error)
            payload["score_status"] = (
                "not_configured" if code == "NOT_CONFIGURED"
                else "unauthorized" if code in {"NOT_AUTHORIZED", "GRANT_INVALID"}
                else "unavailable"
            )
        except Exception:
            payload["score_status"] = "unavailable"
    if prepare_cn_song:
        from .song import prepare
        prepared = await prepare(arguments["query"])
        if not prepared["song"] and not prepared["ambiguous"]:
            return outcome("NOT_FOUND", "没有找到匹配的曲目。", status="needs_input")
        payload["prepared"] = prepared
    accepted = await submit_operation(bot, event, capability, key, payload, origin=origin)
    if prepare_cn_song and accepted.get("data", {}).get("job_id"):
        from .sync import _store
        return attach_candidates(accepted, (await _store.get(accepted["data"]["job_id"])).payload.get("prepared"))
    return accepted


def attach_candidates(output, prepared):
    if output["code"] in {"JOB_ACCEPTED", "JOB_EXISTS"} and prepared and prepared["ambiguous"]:
        output["code"] = "AMBIGUOUS_TARGET"
        from .song import page_hint
        output["public_hint"] = output["fallback_text"] = page_hint(prepared)
        output["data"].update(total=prepared.get("total", len(prepared["ambiguous"])), page=prepared.get("page", 1))
        output.setdefault("data", {})["candidates"] = [
            {"id": match["song"].get("id"), "title": match["song"].get("title")} for match in prepared["ambiguous"][:8]]
    return output


async def render(bot, event, job, checkpoint=None):
    args, capability = job.payload["arguments"], job.capability_id
    from . import player, song
    from .player_data import PLAYER_CAPABILITIES
    if capability == "game.random_course":
        return await _render_random_course(bot, event, job, checkpoint)
    if capability in PLAYER_CAPABILITIES:
        if not job.payload.get("oauth_binding"):
            return outcome("AUTHORIZATION_CHANGED", "历史任务没有本次 OAuth 授权，请重新查询。", status="denied")
        return await player.query(bot, event, capability, args, expected=job.payload["oauth_binding"], checkpoint=checkpoint)
    if capability == "song.search":
        if "history_query" in args:
            from . import jp_history
            from .job_store import async_call
            try:
                history = await async_call(jp_history.load)
                return await async_call(jp_history.lookup, history, args["history_query"])
            except jp_history.HISTORY_ERRORS:
                return outcome("JP_HISTORY_UNAVAILABLE", jp_history.UNAVAILABLE, status="unavailable")
        return await song.search(args["query"], prepared=job.payload["prepared"])
    if capability == "song.detail":
        return await song.detail(args["song_id"])
    from .help import read
    return await read()


async def _render_random_course(bot, event, job, checkpoint=None):
    import asyncio

    from . import random_course as rules
    from .image_components import player_images
    from .job_store import async_call, async_render
    from .oauth import OAuthError
    from .paths import SONGLIST_PATH
    from .player_data import PlayerError, get_reader
    from .random_course_images import draw_random_course
    from .results import image
    from .song_model import Catalog, read_catalog
    from ..song import download_jacket

    try:
        catalog = Catalog(await async_call(read_catalog, SONGLIST_PATH))
        catalog_version, available_rules = rules.active_rule_set(catalog)
        rule = next((item for item in available_rules if item.key == job.payload["arguments"]["course"]), None)
        if rule is None:
            return outcome("INVALID_ARGUMENTS", "未知随机段位。", status="needs_input")
        draw = rules.draw_course(catalog, rule)
    except rules.RuleVersionError:
        return outcome("RULESET_UNAVAILABLE", "当前国服版本尚未配置随机段位规则，未猜测选曲范围。",
                       status="unavailable")
    except rules.CoursePoolError as error:
        detail = "、".join(error.levels)
        return outcome("COURSE_POOL_EMPTY", f"随机段位曲池缺少 {detail} 等级谱面，请先更新国服曲库。",
                       status="unavailable")
    except (OSError, ValueError):
        return outcome("CATALOG_UNAVAILABLE", "当前国服曲库不可用，请管理员更新曲库后重试。",
                       status="unavailable")

    snapshot = None
    job.payload["personal_data_ready"] = False
    score_status = job.payload.get("score_status")
    if score_status is None:
        score_status = "ok" if job.payload.get("oauth_binding") else "unauthorized"
    if job.payload.get("oauth_binding"):
        try:
            snapshot = await get_reader().get(
                bot, event, "game.random_course", expected=job.payload["oauth_binding"], checkpoint=checkpoint)
            score_status = "ok"
            job.payload["personal_data_ready"] = True
        except (PlayerError, OAuthError) as error:
            code = str(error)
            score_status = (
                "no_scores" if code == "NO_SCORES"
                else "not_configured" if code == "NOT_CONFIGURED"
                else "unauthorized" if code in {"NOT_AUTHORIZED", "GRANT_INVALID", "UPSTREAM_UNAUTHORIZED"}
                else "rate_limited" if code == "RATE_LIMITED"
                else "timeout" if code == "UPSTREAM_TIMEOUT"
                else "unavailable"
            )
        except Exception:
            score_status = "unavailable"

    tracks, prediction = rules.assess_course(rule, catalog, draw, snapshot)
    jacket_ids = sorted({track.choice.chart.jacket_id for track in tracks})
    assets_task = player_images(snapshot.player) if snapshot is not None else asyncio.sleep(0, result=None)
    jacket_tasks = [download_jacket(jacket_id) for jacket_id in jacket_ids]
    assets, *jacket_images = await asyncio.gather(assets_task, *jacket_tasks)
    jackets = {identity: picture for identity, picture in zip(jacket_ids, jacket_images) if picture is not None}
    display_status = score_status
    if snapshot is None and job.payload.get("oauth_binding") and score_status != "no_scores":
        display_status = "unavailable"
    content = await async_render(
        lambda stopped: draw_random_course(
            rule, rule.version, rules.version_title(catalog, rule.version), tracks, prediction, jackets,
            player_assets=assets, player=snapshot.player if snapshot is not None else None,
            score_status=display_status, stopped=stopped,
        )
    )
    data = {
        "course": rule.key,
        "course_name": rule.name,
        "rule_version": rule.version,
        "catalog_version": catalog_version,
        "rule_source": list(rule.source),
        "pool_counts": dict(draw.pool_counts),
        "prediction": prediction.key,
        "prediction_label": prediction.label,
        "prediction_confidence": prediction.confidence,
        "score_status": score_status,
        "tracks": [
            {
                "song_id": track.choice.song.id,
                "level_index": track.choice.chart.difficulty,
                "level": track.choice.chart.attributes.get("level"),
                "constant": track.choice.chart.attributes.get("level_value"),
                "score": track.record.get("score") if track.record else None,
                "rating": track.record.get("rating") if track.record else None,
                "prediction_score_source": track.score_source,
            }
            for track in tracks
        ],
    }
    return outcome(data=data, artifacts=[image(content)])


async def execute(bot, event, job, store, presentations):
    from nonebot.adapters.onebot.v11 import MessageSegment
    from .image_components import RenderFontError
    from .presentation_store import scope
    from .player_data import job_authorized, PLAYER_CAPABILITIES, PlayerError, failure
    from . import group_policy
    started, sent, cached = False, 0, False
    if job.capability_id == "game.random_course":
        job.payload["personal_data_ready"] = False
    async def checkpoint():
        current = await store.get(job.job_id)
        if current is None or current.status in {"cancel_requested", "cancelled"}:
            raise PlayerError("JOB_CANCELLED")
        if not group_policy.enabled(event, job.capability_id):
            raise PlayerError("FEATURE_DISABLED")
        if not await job_authorized(job):
            raise PlayerError("AUTHORIZATION_CHANGED")
    async def admit():
        nonlocal started
        try:
            await checkpoint()
        except PlayerError:
            return False
        if not await store.start_effect(job.job_id, "sending_query_media"):
            return False
        # start_effect awaits a thread: check live authorization once more.
        try:
            await checkpoint()
        except PlayerError:
            return False
        started = True
        return True
    try:
        await checkpoint()
        await store.update(job.job_id, current_step="generating_query_media", side_effect_state="none")
        from .sync import _fetch_with_cancel
        output = await _fetch_with_cancel(render(bot, event, job, checkpoint), job, store)
        if output is None:
            raise PlayerError("JOB_CANCELLED")
        await checkpoint()
        # A resolved song can produce a dedicated no-records image.
        code = output.get("code")
        empty_song_image = code == "NO_SONG_SCORES" and bool(output.get("artifacts"))
        if output.get("status") != "ok" and code != "AMBIGUOUS_TARGET" and not empty_song_image:
            return output
        artifacts = output.pop("artifacts", [])
        contents = [MessageSegment.image(a["content"]) for a in artifacts if a["kind"] == "image"]
        if len(contents) != len(artifacts):
            return outcome("UNSUPPORTED_MEDIA_PLAN", "媒体类型尚不支持。", status="failed")
        text = output.get("public_hint") or output.get("fallback_text")
        if contents and text and job.capability_id == "player.b50" and "jp_version" in job.payload["arguments"]:
            contents[-1] += MessageSegment.text("\n" + text)
        # The single-song candidate prompt and text-mode progress can be sent as text.
        if not contents and job.capability_id in {"player.song_scores", "player.progress"} and text:
            contents.append(MessageSegment.text(text))
        if not contents:
            return output
        rows = []
        identity = scope(bot, event)
        for index, content in enumerate(contents):
            await checkpoint()
            rows.append(await presentations.stage(job.job_id, identity, f"{index:06}:main", content))
        cached = True
        for row in rows:
            attempt = await presentations.send(row, bot, event, before_send=admit)
            if attempt.get("denied"):
                return outcome("DELIVERY_STOPPED", "已停止后续发送，请核对授权、任务及群设置。", status="partial" if sent else "cancelled")
            sent += attempt["delivery"] == "sent"
            if attempt["delivery"] != "sent":
                output.update(status="partial" if sent else "unknown", code="MEDIA_DELIVERY_INCOMPLETE",
                              public_hint="投递未确认送达，可在本次授权有效时补发原任务。")
                break
        else:
            if output["code"] == "AMBIGUOUS_TARGET":
                output.update(status="ok", current_step="awaiting_choice")
                output.setdefault("data", {})["selection_status"] = "needs_input"
            elif empty_song_image:
                output["status"] = "ok"
            output["public_hint"] = "查询结果已发送。"
        output.setdefault("data", {}).update(media_cached=True, artifact_delivery="sent" if sent == len(rows) else "partial" if sent else "unknown" if started else "not_sent")
        output["side_effect_state"] = "committed" if sent == len(rows) else "unknown" if started else "none"
        return output
    except PlayerError as error:
        return failure(error)
    except asyncio.CancelledError:
        raise
    except RenderFontError:
        return outcome("RENDER_FAILED", "图片字体缺失或损坏，请管理员检查插件的 assets/fonts 目录。",
                       status="unavailable")
    except Exception:
        result = outcome("MEDIA_DELIVERY_UNKNOWN" if started else "QUERY_FAILED",
            "媒体投递结果需要核对。" if started else "查询或图片生成失败。",
            status="unknown" if started else "failed", data={"media_cached": cached})
        result["side_effect_state"] = "unknown" if started else "none"
        return result
