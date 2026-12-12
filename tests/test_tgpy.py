import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cli.analyze import analyze
from cli.main import ROOT, materialize, replay, scenarios, verify, main


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.entry = self.root / "bot.py"
        self.entry.write_text((ROOT / "examples/telebot/bot.py").read_text())
        self.out = self.root / "output"

    def build(self):
        report, files = analyze(self.entry)
        self.assertEqual(report["errors"], [])
        materialize(self.out, report, files, "test_bot")
        return report

    def test_examples(self):
        for name in ("aiogram", "telebot", "concurrency", "http"):
            with self.subTest(name=name):
                self.entry = ROOT / "examples" / name / "bot.py"
                self.out = self.root / name
                self.build()
                events, expected = scenarios(self.entry.with_name("cases.json"))
                verify(replay(self.out, events), expected)

    def test_preserves_exact_source_bytes_and_excludes_secrets(self):
        self.entry.write_bytes(self.entry.read_bytes().replace(b"\n", b"\r\n"))
        for name in (".env", "store.db", "unused.py", "session.session"):
            (self.root / name).write_text("never-upload-this")
        report = self.build()
        data = (self.out / "tgcloud/lib/app.js").read_text()
        self.assertNotIn("never-upload-this", data)
        src = json.loads(data.removeprefix("export default ").removesuffix(";\n"))[
            "files"
        ]["bot.py"]
        self.assertEqual(src.encode(), self.entry.read_bytes())
        self.assertEqual(
            report["hashes"]["bot.py"], hashlib.sha256(src.encode()).hexdigest()
        )

    def test_relative_package(self):
        d = self.root / "pkg"
        d.mkdir()
        (d / "__init__.py").write_text("from .reply import hello")
        (d / "reply.py").write_text('hello = "Привет"')
        self.entry.write_text(
            "from pkg import hello\n"
            + self.entry.read_text().replace('"Hello, "', "hello")
        )
        self.build()
        events, _ = scenarios(ROOT / "examples/telebot/cases.json")
        self.assertEqual(replay(self.out, events)[0][0]["text"], "ПриветAda")

    def test_blocks_unsafe_or_unimplemented_features(self):
        for text in [
            "import sqlite3",
            "import aiogram",
            "import requests",
            "import subprocess",
            "import telebot.types",
            'eval("1")',
            'open("test")',
            'os.environ["PASSWORD"]',
            "bot.send_invoice()",
            "from telebot import AsyncTeleBot",
            'bot = telebot.TeleBot("demo")',
            'token="sensitive"',
            'x="1234567:' + "a" * 34 + '"',
            "def broken(",
        ]:
            with self.subTest(text=text):
                self.entry.write_text("import telebot\n" + text)
                report, _ = analyze(self.entry)
                self.assertTrue(report["errors"])
                self.assertNotIn("sensitive", json.dumps(report))

    def test_check_does_not_execute_input(self):
        flag = self.root / "flag"
        self.entry.write_text("import telebot\nopen(" + repr(str(flag)) + ',"w")')
        analyze(self.entry)
        self.assertFalse(flag.exists())

    def test_symlink(self):
        (self.root / "link.py").symlink_to(self.entry)
        self.entry.write_text("import telebot, link")
        self.assertIn("symlink", str(analyze(self.entry)[0]["errors"]))

    def test_bot_isolation(self):
        self.build()
        events, _ = scenarios(ROOT / "examples/telebot/cases.json")
        events[0]["event"]["text"] = "/start@someone_else"
        self.assertEqual(replay(self.out, events)[0][0]["text"], "/start@someone_else")

    def test_negative_assertion(self):
        with self.assertRaises(ValueError):
            verify([[]], [[{"method": "sendMessage"}]])
        with self.assertRaises(ValueError):
            verify([[{"method": "sendMessage"}]], [[{"text": "secret"}]])

    def test_deploy_requires_matching_target(self):
        with (
            patch.dict("os.environ", {"TGCLOUD_TOKEN": "app123:test"}),
            patch("cli.main.invoke") as invoke,
        ):
            with patch(
                "sys.argv",
                [
                    "tgpy",
                    "deploy",
                    str(ROOT / "examples/telebot/bot.py"),
                    "--target",
                    "999",
                    "--username",
                    "demo_bot",
                ],
            ):
                with self.assertRaises(SystemExit) as exc:
                    main()
                self.assertEqual(exc.exception.code, 1)
            invoke.assert_not_called()

    def test_deploy_limits_targets_and_checks_replay(self):
        from cli.main import invoke
        import contextlib
        import io

        history = []

        def fake(args, cwd, stdin=None, cloud=False):
            if not cloud:
                return invoke(args, cwd, stdin)
            history.append(tuple(args[1:]))
            if args[2:3] == ["tasks/tgpy_identity"]:
                return "< {id:123,username:'demo_bot'}"
            if args[2:3] == ["tasks/tgpy_replay"]:
                fixture = json.loads(args[-1])
                self.assertEqual(len(fixture["expected"]), 2)
                return "< TGPY_OK_2"
            return "ok"

        argv = [
            "tgpy",
            "deploy",
            str(ROOT / "examples/telebot/bot.py"),
            "--target",
            "123",
            "--username",
            "demo_bot",
        ]
        with (
            patch.dict("os.environ", {"TGCLOUD_TOKEN": "app123:test"}),
            patch("cli.main.invoke", side_effect=fake),
            patch("sys.argv", argv),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            main()
        self.assertEqual(
            [x[0] for x in history],
            ["run", "run", "fetch", "status", "push", "webhook"],
        )
        self.assertEqual(history[-2], ("push", "tgcloud/lib", "tgcloud/handlers"))
