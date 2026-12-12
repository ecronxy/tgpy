"""Static import closure. Never import or execute the input on the host."""

import ast
import hashlib
from pathlib import Path
import re

SHIMS = {
    "aiogram": "Bot Dispatcher Router F",
    "aiogram.types": "Message CallbackQuery InlineKeyboardMarkup InlineKeyboardButton KeyboardButton ReplyKeyboardMarkup ReplyKeyboardRemove",
    "aiogram.utils.keyboard": "InlineKeyboardBuilder ReplyKeyboardBuilder",
    "aiogram.filters": "Command CommandStart",
    "aiogram.filters.command": "Command CommandStart",
    "aiogram.fsm.state": "StatesGroup State",
    "aiogram.fsm.context": "FSMContext",
    "aiogram.client.default": "DefaultBotProperties",
    "aiogram.enums": "ParseMode",
    "telebot": "TeleBot",
    "asyncio": "run create_task ensure_future current_task all_tasks get_running_loop get_event_loop Task Future CancelledError InvalidStateError sleep gather wait wait_for ALL_COMPLETED FIRST_COMPLETED FIRST_EXCEPTION Queue QueueFull QueueEmpty Event Lock Semaphore BoundedSemaphore shield as_completed TaskGroup Condition",
    "aiohttp": "ClientSession ClientResponse ClientError ClientResponseError",
    "httpx": "AsyncClient Response HTTPError HTTPStatusError",
    "urllib": "",
    "urllib.parse": "urlencode quote quote_plus",
    "warnings": "warn",
    "dotenv": "load_dotenv",
}
STDLIB = set(
    "abc array base64 binascii builtins cmath collections collections.defaultdict copy datetime deflate errno fnmatch functools gzip hashlib heapq hmac html inspect io itertools json locale logging math operator os os.path pathlib platform random re stat string struct sys time types weakref zlib".split()
)
TOKEN = re.compile(
    r"(?:\d{6,}:[\w-]{25,}|app\d+:[\w-]{15,}|-----BEGIN [\w ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9_]{20,}|sk-[\w-]{24,})"
)
SENSITIVE = re.compile(
    r"(?:^|_)(?:token|password|api_key|secret|private_key|passwd)$", re.I
)


def shims():
    files = {
        "_tg.py": (Path(__file__).resolve().parents[1] / "runtime/_tg.py").read_text()
    }
    for module, names in SHIMS.items():
        path = module.replace(".", "/")
        if module.startswith("aiogram") or module == "urllib":
            path += "/__init__"
        file = path + ".py"
        for parent in Path(file).parents:
            if parent.parts:
                files.setdefault(str(parent / "__init__.py"), "")
        source = "_http" if module in ("aiohttp", "httpx", "urllib.parse") else "_tg"
        files[file] = (
            "from " + source + " import " + ", ".join(names.split()) + "\n"
            if names
            else ""
        )
    files["warnings.py"] = (
        'def warn(message, category=None, stacklevel=1, source=None):\n    print("Warning:",message)\n'
    )
    files["dotenv.py"] = "def load_dotenv():\n    return False\n"
    for lib in ("asyncio.py", "_http.py"):
        files[lib] = (
            Path(__file__).resolve().parents[1].joinpath("runtime", lib).read_text()
        )
    return files


def analyze(entry, vendor=None):
    if Path(entry).is_symlink():
        raise ValueError("Entry point cannot be a symbolic link")
    entry = Path(entry).resolve()
    if not entry.is_file() or entry.suffix != ".py":
        raise ValueError("Expected an existing .py entry point")
    root = entry.parent
    if vendor is not None:
        vendor = Path(vendor).resolve()
        if not vendor.is_dir() or vendor == root:
            raise ValueError(
                "--vendor must be a separate directory of reviewed Python dependencies"
            )
    bundled = []
    files, errors, warnings, imports, inject = {}, [], [], set(), {}
    kinds = {"message"}
    fsm = False
    supports = set(shims())

    def visit(path, origin=root):
        nonlocal fsm
        rel = path.relative_to(origin).as_posix()
        if rel in files:
            return
        if path.resolve() != path or rel in supports:
            errors.append(f"{rel}: symlink or reserved runtime path")
            return
        if not path.is_file() or path.stat().st_size > 2_000_000:
            errors.append(f"{rel}: missing or over 2 MB")
            return
        src = path.read_bytes().decode("utf-8")
        files[rel] = src
        if origin == vendor:
            bundled.append(rel)
        try:
            tree = ast.parse(src, rel)
        except SyntaxError as exc:
            errors.append(f"{rel}:{exc.lineno}: {exc.msg}")
            return
        for line, text in enumerate(src.splitlines(), 1):
            if TOKEN.search(text):
                errors.append(
                    f"{rel}:{line}: possible secret; use os.getenv('BOT_TOKEN')"
                )

        def module(name, line, members=()):
            nonlocal fsm
            base = name.split(".")[0]
            origin_root = root
            if vendor and not (
                (root / (base + ".py")).is_file()
                or (root / base / "__init__.py").is_file()
            ):
                origin_root = vendor
            target = origin_root.joinpath(*name.split("."))
            if base in STDLIB or base in SHIMS:
                imports.add(name)
                if name in SHIMS:
                    for m in members:
                        if m not in SHIMS[name].split() and name + "." + m not in SHIMS:
                            errors.append(
                                f"{rel}:{line}: unsupported import {name}.{m}"
                            )
                elif name not in STDLIB:
                    errors.append(f"{rel}:{line}: unsupported module {name}")
                if name.startswith("aiogram.fsm"):
                    fsm = True
                return
            parts = name.split(".")
            if not all(p.isidentifier() for p in parts):
                errors.append(f"{rel}:{line}: invalid import")
                return
            for i in range(1, len(parts)):
                visit(origin_root.joinpath(*parts[:i], "__init__.py"), origin_root)
            if target.with_suffix(".py").is_file():
                visit(target.with_suffix(".py"), origin_root)
            elif (target / "__init__.py").is_file():
                visit(target / "__init__.py", origin_root)
                for m in members:
                    if (target / (m + ".py")).is_file() or (
                        target / m / "__init__.py"
                    ).is_file():
                        module(name + "." + m, line)
            else:
                errors.append(f"{rel}:{line}: no adapter or local source for {name}")

        async_names = {"asyncio": "asyncio"}
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                for member in n.names:
                    if member.name == "asyncio":
                        async_names[member.asname or "asyncio"] = "asyncio"
            if isinstance(n, ast.ImportFrom) and n.module == "asyncio":
                for member in n.names:
                    async_names[member.asname or member.name] = "asyncio." + member.name
        for n in ast.walk(tree):
            at = f"{rel}:{getattr(n, 'lineno', 1)}"
            if isinstance(n, ast.Import):
                for part in n.names:
                    module(part.name, n.lineno)
            elif isinstance(n, ast.ImportFrom):
                parts = list(path.parent.relative_to(origin).parts)
                if n.level > len(parts):
                    errors.append(at + ": invalid relative import")
                    continue
                prefix = parts[: len(parts) - n.level + 1] if n.level else []
                name = ".".join(prefix + ([n.module] if n.module else []))
                module(name, n.lineno, [m.name for m in n.names])
            elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                if (
                    isinstance(n.value, ast.Constant)
                    and isinstance(n.value.value, str)
                    and n.value.value
                ):
                    if any(
                        isinstance(t, ast.Name) and SENSITIVE.search(t.id)
                        for t in targets
                    ):
                        errors.append(at + ": literal secret in source")
                if (
                    isinstance(n.value, ast.Call)
                    and isinstance(n.value.func, ast.Attribute)
                    and n.value.func.attr in ("send_message", "reply_to")
                    and any(x.startswith("telebot") for x in imports)
                ):
                    errors.append(at + ": synchronous TeleBot responses cannot be read")
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                decorators = [ast.unparse(d) for d in n.decorator_list]
                if any("callback_query" in d for d in decorators):
                    kinds.add("callback_query")
                if any(
                    re.search(r"\.(message|callback_query)\(", d) for d in decorators
                ):
                    params = [p.arg for p in n.args.args[1:] + n.args.kwonlyargs]
                    if any(k not in ("bot", "state") for k in params):
                        errors.append(
                            at + ": unsupported handler injection " + str(params)
                        )
                    if n.name in inject and inject[n.name] != params:
                        errors.append(at + ": ambiguous handler signature " + n.name)
                    inject[n.name] = params
                    fsm |= "state" in params
            elif isinstance(n, ast.Call):
                fn = ast.unparse(n.func)
                if fn in (
                    "__import__",
                    "eval",
                    "exec",
                    "open",
                    "time.sleep",
                    "os.system",
                ):
                    errors.append(at + ": unsupported operation " + fn)
                first, sep, last = fn.partition(".")
                op = async_names.get(first, first) + sep + last
                if (
                    re.fullmatch(r"asyncio\.\w+", op)
                    and op[8:] not in SHIMS["asyncio"].split()
                ):
                    errors.append(at + ": unsupported asyncio operation " + op)
                if op in (
                    "asyncio.sleep",
                    "asyncio.wait",
                    "asyncio.wait_for",
                    "asyncio.as_completed",
                ):
                    is_sleep = op == "asyncio.sleep"
                    arg = "delay" if is_sleep else "timeout"
                    delay = next((k.value for k in n.keywords if k.arg == arg), None)
                    if is_sleep and n.args:
                        delay = n.args[0]
                    if op == "asyncio.wait_for" and len(n.args) > 1:
                        delay = n.args[1]
                    if (
                        isinstance(delay, ast.Constant)
                        and isinstance(delay.value, (float, int))
                        and (not is_sleep or delay.value > 0)
                    ):
                        errors.append(
                            at
                            + ": "
                            + op
                            + " delay requires timers; consider Telegram Tasks"
                        )
                    elif delay is not None and not isinstance(delay, ast.Constant):
                        warnings.append(
                            at
                            + ": dynamic "
                            + arg
                            + "; timers unavailable in Serverless"
                        )
                if fn in ("Bot", "aiogram.Bot", "telebot.TeleBot", "TeleBot"):
                    args = n.args + [k.value for k in n.keywords if k.arg == "token"]
                    if args and isinstance(args[0], ast.Constant):
                        errors.append(
                            at
                            + ": literal bot token; read BOT_TOKEN from the environment"
                        )
                if fn in ("os.getenv", "os.environ.get", "getenv"):
                    if (
                        not n.args
                        or not isinstance(n.args[0], ast.Constant)
                        or n.args[0].value
                        not in ("BOT_TOKEN", "TOKEN", "TELEGRAM_BOT_TOKEN")
                    ):
                        errors.append(at + ": unsupported environment variable")
                if fn.endswith(".callback_query.register"):
                    kinds.add("callback_query")
                if fn.startswith("bot.") and fn.split(".")[-1] not in (
                    "message_handler",
                    "callback_query_handler",
                    "infinity_polling",
                    "polling",
                    "send_message",
                    "send_photo",
                    "send_document",
                    "send_audio",
                    "send_video",
                    "send_animation",
                    "send_voice",
                    "send_sticker",
                    "send_chat_action",
                    "edit_message_reply_markup",
                    "reply_to",
                    "delete_message",
                    "edit_message_text",
                    "answer_callback_query",
                    "get_me",
                ):
                    errors.append(at + ": unsupported bot method " + fn)
            elif isinstance(n, ast.Subscript) and ast.unparse(n.value) == "os.environ":
                if not isinstance(n.slice, ast.Constant) or n.slice.value not in (
                    "BOT_TOKEN",
                    "TOKEN",
                    "TELEGRAM_BOT_TOKEN",
                ):
                    errors.append(at + ": unsupported environment variable")

    visit(entry)
    framework = {i.split(".")[0] for i in imports} & {"aiogram", "telebot"}
    if len(framework) != 1:
        errors.append("Expected exactly one framework: aiogram 3 or telebot")
    requirements = root / "requirements.txt"
    if requirements.is_file():
        for i, line in enumerate(requirements.read_text().splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if re.match(r"aiogram\s*(?:==|~=|<=)\s*2\b", line, re.I):
                errors.append(f"requirements.txt:{i}: aiogram 2 is unsupported")
            elif any(
                path.split("/")[0].removesuffix(".py").lower()
                == re.split(r"[<=>!~ ;]", line)[0].lower()
                for path in bundled
            ):
                continue
            elif not re.match(
                r"(aiogram|pytelegrambotapi|python-dotenv|aiohttp|httpx)\b", line, re.I
            ):
                warnings.append(
                    f"requirements.txt:{i}: package not bundled; only reachable Python sources are included"
                )
    return dict(
        entry=entry.name,
        framework=sorted(framework),
        vendor=sorted(bundled),
        imports=sorted(imports),
        handlers=sorted(kinds),
        hashes={p: hashlib.sha256(s.encode()).hexdigest() for p, s in files.items()},
        warnings=warnings,
        errors=list(dict.fromkeys(errors)),
        fsm=fsm,
        inject=inject,
    ), files
