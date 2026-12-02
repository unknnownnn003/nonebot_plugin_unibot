"""Native random-class commands."""
from nonebot import on_regex
from nonebot.adapters.onebot.v11 import Bot, MessageEvent

from .services.random_course import parse_command

async def _matches_course(event: MessageEvent):
    return parse_command(event.get_plaintext()) is not None


random_course_cmd = on_regex(r"^\s*[/!.／！．]?\s*随机", rule=_matches_course, priority=5, block=True)


@random_course_cmd.handle()
async def _(bot: Bot, event: MessageEvent):
    from .services.media_jobs import submit
    from .services.results import send_command_result
    rule = parse_command(event.get_plaintext())
    if rule is None:
        await random_course_cmd.finish("用法：/随机一段、/随机1段 … /随机五段、/随机无限段 或 /随机∞。")
    result = await submit(bot, event, "game.random_course", {"course": rule.key}, origin="command")
    await send_command_result(random_course_cmd, result, finish=True)
