"""Static import closure. Never import or execute the input on the host."""

import ast
import hashlib
from pathlib import Path
import re

SHIMS = {
    "aiogram": "Bot Dispatcher Router F",
    "aiogram.types": "Message CallbackQuery InlineKeyboardMarkup InlineKeyboardButton KeyboardButton ReplyKeyboardMarkup ReplyKeyboardRemove",
    "aiogram.filters": "Command CommandStart",
    "aiogram.filters.command": "Command CommandStart",
    "aiogram.fsm.state": "StatesGroup State",
    "aiogram.fsm.context": "FSMContext",
    "aiogram.client.default": "DefaultBotProperties",
    "aiogram.enums": "ParseMode",
    "telebot": "TeleBot",
    "asyncio": "run",
    "dotenv": "load_dotenv",
}
STDLIB = {
    "sys",
    "os",
    "math",
    "json",
    "re",
    "time",
    "random",
    "gc",
    "io",
    "struct",
    "binascii",
    "hashlib",
    "collections",
}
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
        if module.startswith("aiogram"):
            path += "/__init__"
        file = path + ".py"
        for parent in Path(file).parents:
            if parent.parts:
                files.setdefault(str(parent / "__init__.py"), "")
        files[file] = "from _tg import " + ", ".join(names.split()) + "\n"
    files["dotenv.py"] = "def load_dotenv():\n    return False\n"
    return files


def analyze(entry):
    if Path(entry).is_symlink():
        raise ValueError("Entry point cannot be a symbolic link")
    entry = Path(entry).resolve()
    if not entry.is_file() or entry.suffix != ".py":
        raise ValueError("Expected an existing .py entry point")
    root = entry.parent
    files, errors, warnings, imports, inject = {}, [], [], set(), {}
    kinds = {"message"}
    fsm = False
    supports = set(shims())

    def visit(path):
        nonlocal fsm
        rel = path.relative_to(root).as_posix()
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
            target = root.joinpath(*name.split("."))
            if base in STDLIB or base in ("aiogram", "telebot", "asyncio", "dotenv"):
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
                visit(root.joinpath(*parts[:i], "__init__.py"))
            if target.with_suffix(".py").is_file():
                visit(target.with_suffix(".py"))
            elif (target / "__init__.py").is_file():
                visit(target / "__init__.py")
                for m in members:
                    if (target / (m + ".py")).is_file() or (
                        target / m / "__init__.py"
                    ).is_file():
                        module(name + "." + m, line)
            else:
                errors.append(f"{rel}:{line}: no adapter or local source for {name}")

        for n in ast.walk(tree):
            at = f"{rel}:{getattr(n, 'lineno', 1)}"
            if isinstance(n, ast.Import):
                for part in n.names:
                    module(part.name, n.lineno)
            elif isinstance(n, ast.ImportFrom):
                parts = list(path.parent.relative_to(root).parts)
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
                    "asyncio.create_task",
                    "asyncio.sleep",
                    "asyncio.gather",
                    "time.sleep",
                    "os.system",
                ):
                    errors.append(at + ": unsupported operation " + fn)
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
            elif not re.match(
                r"(aiogram|pytelegrambotapi|python-dotenv)\b", line, re.I
            ):
                warnings.append(
                    f"requirements.txt:{i}: package not bundled; only reachable Python sources are included"
                )
    return dict(
        entry=entry.name,
        framework=sorted(framework),
        imports=sorted(imports),
        handlers=sorted(kinds),
        hashes={p: hashlib.sha256(s.encode()).hexdigest() for p, s in files.items()},
        warnings=warnings,
        errors=list(dict.fromkeys(errors)),
        fsm=fsm,
        inject=inject,
    ), files
