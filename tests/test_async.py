from pathlib import Path
import tempfile
import unittest
import textwrap

from cli.analyze import analyze
from cli.main import ROOT, invoke, materialize, replay, scenarios


class AsyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "out"
        self.entry = self.root / "bot.py"

    def bot(self, body, extra="", vendor=None):
        self.entry.write_text(
            """import asyncio
from aiogram import Bot, Dispatcher
import os
dp=Dispatcher()
"""
            + extra
            + """
@dp.message()
async def handler(m):
"""
            + textwrap.indent(textwrap.dedent(body), "    ")
            + """
dp.run_polling(Bot(token=os.getenv('BOT_TOKEN')))
"""
        )
        report, files = analyze(self.entry, vendor)
        self.assertEqual(report["errors"], [])
        materialize(self.out, report, files, "test_bot")
        return report

    def run_bot(self):
        return replay(
            self.out,
            [dict(kind="message", event={"chat": {"id": 123}, "text": "test"})],
        )[0]

    def test_interleaving_and_network_errors(self):
        self.bot(
            """
            async with aiohttp.ClientSession() as session:
                async with httpx.AsyncClient() as client:
                    async def first():
                        try:
                            await session.get("https://example.org/1")
                        except aiohttp.ClientError as error:
                            return str(error)
                    a,b=await asyncio.gather(first(),client.post("https://example.org/2"))
                    await m.answer(a+'/'+b.text)
        """,
            "import aiohttp, httpx",
        )
        invoke(
            [
                "node",
                str(ROOT / "tests/concurrent.mjs"),
                str(self.out / "tgcloud/lib/engine.js"),
            ],
            self.out,
        )

    def test_deadlock(self):
        self.bot("await asyncio.Event().wait()")
        with self.assertRaisesRegex(ValueError, "deadlock"):
            self.run_bot()

    def test_pending_background(self):
        self.bot("asyncio.create_task(asyncio.sleep(0))")
        with self.assertRaisesRegex(ValueError, "pending background"):
            self.run_bot()

    def test_no_fake_delays(self):
        self.bot("delay=2\nawait asyncio.sleep(delay)")
        with self.assertRaisesRegex(ValueError, "timers"):
            self.run_bot()
        self.entry.write_text("import asyncio, aiogram\nasyncio.sleep(2)")
        self.assertIn("timers", str(analyze(self.entry)[0]["errors"]))

    def test_waiter_cancel_releases_lock(self):
        self.bot("""
            lock=asyncio.Lock()
            await lock.acquire()
            task=asyncio.create_task(lock.acquire())
            await asyncio.sleep(0)
            task.cancel()
            lock.release()
            try:
                await task
            except asyncio.CancelledError:
                pass
            async with lock:
                await m.answer("done")
        """)
        self.assertEqual(self.run_bot()[0]["text"], "done")

    def test_vendor_uses_only_imports(self):
        vendor = self.root / "vendor"
        vendor.mkdir()
        (vendor / "unused.py").write_text("import sqlite3")
        (vendor / "formatters").mkdir()
        (vendor / "formatters/__init__.py").write_text("from .label import render")
        (vendor / "formatters/label.py").write_text("def render(x):return x.upper()")
        report = self.bot(
            "await m.answer(render(m.text))", "from formatters import render", vendor
        )
        self.assertEqual(
            report["vendor"], ["formatters/__init__.py", "formatters/label.py"]
        )
        self.assertEqual(self.run_bot()[0]["text"], "TEST")

    def test_http_no_accidental_live_traffic(self):
        self.bot(
            """
            async with httpx.AsyncClient() as client:
                try:
                    await client.get('https://example.org/')
                except httpx.HTTPError:
                    pass
        """,
            "import httpx",
        )
        with self.assertRaisesRegex(ValueError, "fixture mismatch"):
            self.run_bot()

    def test_builtin_modules(self):
        self.bot(
            'await m.answer(base64.b64encode(b"tgpy").decode())',
            "import base64, logging, datetime, hmac, copy, gzip, html, collections, itertools, functools",
        )
        self.assertEqual(self.run_bot()[0]["text"], "dGdweQ==")

    def test_group_and_condition(self):
        self.bot("""
            flag = asyncio.Condition()
            values = []
            async def consumer():
                async with flag:
                    await flag.wait_for(lambda: len(values)>0)
                return values.pop()
            async with asyncio.TaskGroup() as group:
                read=group.create_task(consumer())
                await asyncio.sleep(0)
                async with flag:
                    values.append("ok")
                    flag.notify_all()
            await m.answer(read.result())
        """)
        self.assertEqual(self.run_bot()[0]["text"], "ok")

    def test_failed_group_cancels(self):
        self.bot("""
            parked=asyncio.Event()
            seen=[]
            async def blocked():
                try: await parked.wait()
                finally: seen.append('stopped')
            async def fail():
                raise ValueError('bad')
            try:
                async with asyncio.TaskGroup() as group:
                    group.create_task(blocked())
                    group.create_task(fail())
            except ValueError:
                await m.answer(seen[0])
        """)
        self.assertEqual(self.run_bot()[0]["text"], "stopped")

    def test_timeout_aliases(self):
        self.entry.write_text(
            "import aiogram\nimport asyncio as a\nfrom asyncio import sleep as nap\nnap(2)\na.wait_for(f(),timeout=3)"
        )
        self.assertEqual(len(analyze(self.entry)[0]["errors"]), 2)

    def test_direct_gather_of_session_requests(self):
        self.bot(
            """
            async with aiohttp.ClientSession() as a, httpx.AsyncClient() as b:
                x,y = await asyncio.gather(a.get("https://example.org/a"),b.get("https://example.org/b"))
                await m.answer((await x.text()) + y.text)
        """,
            "import aiohttp, httpx",
        )
        events = [
            dict(
                kind="message",
                event={"chat": {"id": 12}},
                http=[
                    dict(
                        method="GET",
                        url="https://example.org/" + x,
                        response={"text": x},
                    )
                    for x in ["a", "b"]
                ],
            )
        ]
        self.assertEqual(replay(self.out, events)[0][0]["text"], "ab")
