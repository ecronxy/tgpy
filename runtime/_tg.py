"""Small event-driven subset of the bot frameworks. Runs inside MicroPython."""

import json
import os
import sys

_root = None
_pending = None
_outbox = []
_config = {}


def configure(settings):
    global _config
    _config = settings
    os.environ = settings["env"]
    os.getenv = os.environ.get


def rpc(method, **params):
    reply = yield [method, params]
    if "error" in reply:
        raise RuntimeError(reply["error"])
    return reply.get("value")


def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items() if v is not None}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def wrap(x):
    if isinstance(x, list):
        return [wrap(v) for v in x]
    if isinstance(x, dict):
        return Message(x)
    return x


class Message:
    def __init__(self, data):
        self._data = data

    def __getattr__(self, name):
        return wrap(self._data.get("from" if name == "from_user" else name))

    def __getitem__(self, key):
        return wrap(self._data[key])

    @property
    def bot(self):
        return _bot

    @property
    def full_name(self):
        return ((self.first_name or "") + " " + (self.last_name or "")).strip()

    async def answer(self, text=None, **kw):
        if "id" in self._data and "chat" not in self._data:
            return await self.bot.answer_callback_query(self.id, text=text, **kw)
        return await self.bot.send_message(self.chat.id, text, **kw)

    async def reply(self, text, **kw):
        kw["reply_parameters"] = {"message_id": self.message_id}
        return await self.answer(text, **kw)

    async def edit_text(self, text, **kw):
        return await self.bot.edit_message_text(
            text, self.chat.id, self.message_id, **kw
        )

    async def delete(self):
        return await self.bot.delete_message(self.chat.id, self.message_id)

    async def answer_photo(self, photo, **kw):
        return await self.bot.send_photo(self.chat.id, photo, **kw)

    async def edit_reply_markup(self, reply_markup=None, **kw):
        return await self.bot.edit_message_reply_markup(
            self.chat.id, self.message_id, reply_markup=reply_markup, **kw
        )

    async def answer_document(self, document, **kw):
        return await self.bot.send_document(self.chat.id, document, **kw)

    async def answer_audio(self, audio, **kw):
        return await self.bot.send_audio(self.chat.id, audio, **kw)

    async def answer_video(self, video, **kw):
        return await self.bot.send_video(self.chat.id, video, **kw)

    async def answer_animation(self, animation, **kw):
        return await self.bot.send_animation(self.chat.id, animation, **kw)

    async def answer_voice(self, voice, **kw):
        return await self.bot.send_voice(self.chat.id, voice, **kw)

    async def answer_sticker(self, sticker, **kw):
        return await self.bot.send_sticker(self.chat.id, sticker, **kw)


CallbackQuery = Message
InlineKeyboardMarkup = InlineKeyboardButton = ReplyKeyboardMarkup = dict
KeyboardButton = ReplyKeyboardRemove = DefaultBotProperties = dict


class ParseMode:
    HTML = "HTML"
    MARKDOWN = "Markdown"
    MARKDOWN_V2 = "MarkdownV2"


class Bot:
    def __init__(self, token, *, default=None):
        global _bot
        _bot = self
        self.default = default or {}

    async def send_message(self, chat_id, text, **kw):
        return wrap(
            await rpc(
                "sendMessage", chat_id=chat_id, text=text, **dict(self.default, **kw)
            )
        )

    async def send_photo(self, chat_id, photo, **kw):
        return wrap(
            await rpc(
                "sendPhoto", chat_id=chat_id, photo=photo, **dict(self.default, **kw)
            )
        )

    async def edit_message_text(self, text, chat_id=None, message_id=None, **kw):
        return wrap(
            await rpc(
                "editMessageText",
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                **dict(self.default, **kw),
            )
        )

    async def delete_message(self, chat_id, message_id):
        return await rpc("deleteMessage", chat_id=chat_id, message_id=message_id)

    async def answer_callback_query(self, callback_query_id, text=None, **kw):
        return await rpc(
            "answerCallbackQuery", callback_query_id=callback_query_id, text=text, **kw
        )

    async def edit_message_reply_markup(
        self, chat_id=None, message_id=None, *, reply_markup=None, **kw
    ):
        return wrap(
            await rpc(
                "editMessageReplyMarkup",
                chat_id=chat_id,
                message_id=message_id,
                reply_markup=reply_markup,
                **kw,
            )
        )

    async def send_chat_action(self, chat_id, action, **kw):
        return await rpc("sendChatAction", chat_id=chat_id, action=action, **kw)

    async def send_document(self, chat_id, document, **kw):
        return wrap(await rpc("sendDocument", chat_id=chat_id, document=document, **kw))

    async def send_audio(self, chat_id, audio, **kw):
        return wrap(await rpc("sendAudio", chat_id=chat_id, audio=audio, **kw))

    async def send_video(self, chat_id, video, **kw):
        return wrap(await rpc("sendVideo", chat_id=chat_id, video=video, **kw))

    async def send_animation(self, chat_id, animation, **kw):
        return wrap(
            await rpc("sendAnimation", chat_id=chat_id, animation=animation, **kw)
        )

    async def send_voice(self, chat_id, voice, **kw):
        return wrap(await rpc("sendVoice", chat_id=chat_id, voice=voice, **kw))

    async def send_sticker(self, chat_id, sticker, **kw):
        return wrap(await rpc("sendSticker", chat_id=chat_id, sticker=sticker, **kw))

    async def get_me(self):
        return wrap(await rpc("getMe"))


class Field:
    def __init__(self, path=()):
        self.path = path

    def __getattr__(self, key):
        return Field(self.path + (key,))

    def __call__(self, m):
        for k in self.path:
            if m is None:
                break
            m = getattr(m, k, None)
        return m

    def __eq__(self, v):
        return lambda m: self(m) == v

    def __ne__(self, v):
        return lambda m: self(m) != v

    def startswith(self, v):
        return lambda m: (self(m) or "").startswith(v)

    def endswith(self, v):
        return lambda m: (self(m) or "").endswith(v)

    def in_(self, values):
        return lambda m: self(m) in values


F = Field()


class Command:
    def __init__(self, *names, **kw):
        names = kw.pop("commands", names)
        self.names = [names] if isinstance(names, str) else names
        if kw:
            raise ValueError("unsupported Command options")

    def __call__(self, m):
        parts = (m.text or "").split()
        if not parts or not parts[0].startswith("/"):
            return False
        command, _, target = parts[0][1:].partition("@")
        if target and target.lower() != _config["username"].lower():
            return False
        return command in self.names


class CommandStart(Command):
    def __init__(self):
        Command.__init__(self, "start")


class State:
    def __init__(self, state=None):
        self.state = state

    def __call__(self, m):
        return self.state == _state


class StatesGroup:
    pass


class FSMContext:
    def __init__(self, m):
        self.key = "tgpy:" + str(m.chat.id) + ":" + str(m.from_user.id)

    async def load(self):
        global _state
        self.record = (await rpc("$get", key=self.key)) or {}
        _state = self.record.get("state")

    async def save(self):
        await rpc("$set", key=self.key, value=self.record)

    async def set_state(self, state=None):
        global _state
        _state = state.state if isinstance(state, State) else state
        self.record["state"] = _state
        await self.save()

    async def get_state(self):
        return self.record.get("state")

    async def get_data(self):
        return dict(self.record.get("data", {}))

    async def update_data(self, data=None, **kw):
        d = self.record.setdefault("data", {})
        d.update(data or {})
        d.update(kw)
        await self.save()
        return dict(d)

    async def clear(self):
        global _state
        _state = None
        self.record = {}
        await rpc("$delete", key=self.key)


class Observer:
    def __init__(self):
        self.items = []

    def register(self, fn, *filters):
        self.items.append((filters, fn))
        return fn

    def __call__(self, *filters):
        def register(fn):
            return self.register(fn, *filters)

        return register


class Router:
    def __init__(self, name=None):
        self.message = Observer()
        self.callback_query = Observer()
        self.children = []

    def include_router(self, router):
        self.children.append(router)
        return router

    def include_routers(self, *routers):
        for r in routers:
            self.include_router(r)

    def handlers(self, kind):
        yield from getattr(self, kind).items
        for child in self.children:
            yield from child.handlers(kind)


class Dispatcher(Router):
    async def start_polling(self, bot):
        global _root
        _root = self

    def run_polling(self, bot):
        global _root
        _root = self


def run(coro):
    global _pending
    if _pending is not None:
        raise RuntimeError("multiple asyncio.run calls")
    _pending = coro


class TeleBot(Router):
    def __init__(self, token, parse_mode=None):
        Router.__init__(self)
        self.parse_mode = parse_mode

    def message_handler(self, commands=None, func=None, content_types=None):
        if content_types and list(content_types) != ["text"]:
            raise ValueError("only text content_types supported")
        filters = [lambda m: m.text is not None]
        if commands:
            filters.append(Command(commands=commands))
        if func:
            filters.append(func)
        return self.message(*filters)

    def callback_query_handler(self, func):
        return self.callback_query(func)

    def polling(self, non_stop=False, skip_pending=False):
        global _root
        _root = self

    infinity_polling = polling

    def send_message(self, chat_id, text, **kw):
        kw.setdefault("parse_mode", self.parse_mode)
        _outbox.append(("sendMessage", dict(chat_id=chat_id, text=text, **kw)))

    def reply_to(self, message, text, **kw):
        self.send_message(
            message.chat.id,
            text,
            reply_parameters={"message_id": message.message_id},
            **kw,
        )

    def answer_callback_query(self, callback_query_id, text=None, **kw):
        _outbox.append(
            (
                "answerCallbackQuery",
                dict(callback_query_id=callback_query_id, text=text, **kw),
            )
        )


async def dispatch(kind, raw):
    if _pending is not None:
        await _pending
    if _root is None:
        raise RuntimeError("no supported polling entry point registered")
    if kind == "check":
        return
    m = Message(raw)
    sync = isinstance(_root, TeleBot)
    state = None
    if _config["fsm"]:
        base = dict(raw)
        if kind == "callback_query":
            base["chat"] = raw["message"]["chat"]
        state = FSMContext(Message(base))
        await state.load()
    for filters, fn in _root.handlers(kind):
        if all(f(m) for f in filters):
            if sync:
                fn(m)
            else:
                params = _config["inject"].get(fn.__name__, [])
                values = {"bot": _bot, "state": state}
                await fn(m, **{k: values[k] for k in params})
            break
    for method, params in _outbox:
        await rpc(method, **params)


def step(work, reply):
    try:
        return json.dumps(clean(work.send(reply)))
    except StopIteration:
        return ""


def start(entry, event):
    namespace = {"__name__": "__main__", "__file__": entry}
    with open(entry) as f:
        exec(compile(f.read(), entry, "exec"), namespace)
    if _config["fsm"]:
        for scope in [namespace] + [
            getattr(m, "__dict__", {}) for m in list(sys.modules.values())
        ]:
            for cls in scope.values():
                if isinstance(cls, type) and issubclass(cls, StatesGroup):
                    for key in dir(cls):
                        v = getattr(cls, key, None)
                        if isinstance(v, State) and not v.state:
                            v.state = cls.__name__ + ":" + key
    import asyncio

    return asyncio._drive(dispatch(*event))


class InlineKeyboardBuilder:
    _field = "inline_keyboard"
    _width = 8

    def __init__(self, markup=None):
        self.rows = [list(row) for row in (markup or [])]

    def button(self, **kwargs):
        return self.add(dict(kwargs))

    def add(self, *buttons):
        for button in buttons:
            if not self.rows or len(self.rows[-1]) >= self._width:
                self.rows.append([])
            self.rows[-1].append(button)
        return self

    def row(self, *buttons, width=None):
        width = self._width if width is None else width
        if not 1 <= width <= self._width:
            raise ValueError("invalid row width")
        for i in range(0, len(buttons), width):
            self.rows.append(list(buttons[i : i + width]))
        return self

    def adjust(self, *sizes, repeat=False):
        sizes = sizes or (self._width,)
        if any(w < 1 or w > self._width for w in sizes):
            raise ValueError("invalid keyboard width")
        buttons = [b for row in self.rows for b in row]
        self.rows = []
        pos = 0
        while pos < len(buttons):
            index = len(self.rows)
            width = sizes[index % len(sizes) if repeat else min(index, len(sizes) - 1)]
            self.rows.append(buttons[pos : pos + width])
            pos += width
        return self

    def export(self):
        return [[dict(button) for button in row] for row in self.rows]

    def as_markup(self, **kw):
        kw[self._field] = self.export()
        return kw


class ReplyKeyboardBuilder(InlineKeyboardBuilder):
    _field = "keyboard"
    _width = 10
