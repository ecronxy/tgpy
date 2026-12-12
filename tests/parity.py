"""Run trusted examples under real libraries, with the network boundary mocked."""

import asyncio
import json
from pathlib import Path
import runpy
import sys
import os
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.analyze import analyze
from cli.main import scenarios, materialize, replay
from tempfile import TemporaryDirectory

os.environ["BOT_TOKEN"] = "123456:" + ("A" * 35)


async def aiogram_actions(entry, events):
    from aiogram import Bot, Dispatcher
    from aiogram.types import Update, Message

    results = []

    async def api(self, method, **kwargs):
        data = method.model_dump(exclude_none=True)
        actions.append({"method": method.__api_method__, **data})
        if method.__api_method__ == "answerCallbackQuery":
            return True
        return Message.model_validate(
            dict(
                message_id=101,
                date=1700000000,
                chat={"id": data["chat_id"], "type": "private"},
                text=data.get("text"),
            )
        )

    async def polling(self, bot):
        nonlocal dp, real
        dp, real = self, bot

    import aiohttp
    import httpx
    from unittest.mock import AsyncMock
    from urllib.parse import urlencode

    async def aio_request(session, method, url, **kw):
        assert (
            method == "GET"
            and url + "?" + urlencode(kw["params"])
            == "https://example.org/items?q=green+tea"
        )
        response = AsyncMock()
        response.raise_for_status = lambda: None
        response.json.return_value = {"name": "Green tea"}
        response.__aenter__.return_value = response
        return response

    async def httpx_send(client, request, **kw):
        if request.url.path == "/missing":
            return httpx.Response(404, text="not found", request=request)
        assert request.method == "POST" and json.loads(request.content) == {"id": 7}
        return httpx.Response(200, json={"price": 9}, request=request)

    dp = real = None
    with (
        patch.object(Dispatcher, "start_polling", polling),
        patch.object(Bot, "__call__", api),
        patch.object(aiohttp.ClientSession, "_request", aio_request),
        patch.object(httpx.AsyncClient, "send", httpx_send),
    ):
        ns = runpy.run_path(str(entry), run_name="fixture")
        await ns["main"]()
        for i, event in enumerate(events):
            actions = []
            update = Update.model_validate(
                {"update_id": i, event["kind"]: event["event"]}
            )
            await dp.feed_update(real, update)
            results.append(actions)
        await real.session.close()
    return results


def telebot_actions(entry, events):
    from telebot import TeleBot, types

    results = []

    def api(self, chat_id, text):
        actions.append(dict(method="sendMessage", chat_id=chat_id, text=text))

    with (
        patch.object(TeleBot, "infinity_polling"),
        patch.object(TeleBot, "send_message", api),
    ):
        bot = runpy.run_path(str(entry), run_name="__main__")["bot"]
        bot.threaded = False
        for e in events:
            actions = []
            bot.process_new_messages([types.Message.de_json(e["event"])])
            results.append(actions)
    return results


for name in ["aiogram", "telebot", "concurrency", "http"]:
    entry = ROOT / "examples" / name / "bot.py"
    sys.path.insert(0, str(entry.parent))
    events, expected = scenarios(entry.with_name("cases.json"))
    report, files = analyze(entry)
    with TemporaryDirectory() as tmp:
        materialize(Path(tmp), report, files, "test_bot")
        observed = replay(Path(tmp), events)
    native = (
        asyncio.run(aiogram_actions(entry, events))
        if name != "telebot"
        else telebot_actions(entry, events)
    )
    for i, (real, cloud) in enumerate(zip(native, observed, strict=True), 1):
        assert len(real) == len(cloud), (i, real, cloud)
        for a, b in zip(real, cloud):
            for key in set(b) | {
                "method",
                "chat_id",
                "text",
                "callback_query_id",
                "message_id",
                "reply_markup",
            }:
                assert a.get(key) == b.get(key), (i, key, a, b)
    print(f"{name}: {len(events)} CPython / MicroPython scenarios matched")
    sys.path.pop(0)
