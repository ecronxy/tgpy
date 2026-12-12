# Compatibility contract

The adapters implement these specific paths. A framework import does not imply its entire API is available.

| Area | Implemented | Boundary |
| --- | --- | --- |
| Python | MicroPython, UTF-8 entry script, reachable local modules and regular packages | CPython extensions, wheels, dynamic imports, filesystem persistence and process APIs are outside this release |
| aiogram 3 | Bot, Dispatcher, Router, include_router(s), message and callback decorators, basic register, start_polling and run_polling | One bot per project. Startup runs for every update. No long-running loop, middleware, background tasks or custom injection |
| Filters | CommandStart(), Command, F attributes, equality, startswith, endswith, in_, State | No filter combinators, magic data, command argument injection or asynchronous predicates |
| Replies | answer, reply, edit_text, delete, answer_photo, answer_document, video, audio, animation, voice, sticker, callback answer, get_me, inline markup | File IDs and URLs only. No binary upload or local media. Returned objects expose payload fields, without pydantic validation |
| FSM | StatesGroup, State, FSMContext, get/set state, get/update data, clear | Chat plus user key in Telegram KV. No migration from another backend, no locking of simultaneous updates. JSON values only |
| pyTelegramBotAPI | TeleBot, text message_handler, callback_query_handler, polling, infinity_polling, send_message, reply_to, answer_callback_query | Synchronous effects are queued until the handler returns. No response objects, threaded execution, next-step registration or async TeleBot |
| Settings | os.getenv or os.environ for BOT_TOKEN, TOKEN or TELEGRAM_BOT_TOKEN | Values are placeholders. Telegram SDK supplies bot identity. No .env upload, arbitrary environment sync or token-based HTTP |
| Asyncio | [Per-update task scheduler](ASYNC.md), gather, task groups, wait, futures, cancellation, locks, queues, sleep(0) | No positive timers, exception groups, executors, subprocesses or detached work |
| HTTP | [aiohttp.ClientSession and httpx.AsyncClient](examples/http), urllib.parse helpers | SDK fetch, text and JSON, no cookies, custom timeouts, streaming or raw sockets |
| Keyboard builders | InlineKeyboardBuilder and ReplyKeyboardBuilder, add, button, row, adjust, export and as_markup | Basic dictionaries, no typed callback factories |
| Dependencies | Reachable local modules, selected MicroPython built-ins, [--vendor sources](ASYNC.md) | requirements.txt is inspected for hints. There is no pip installation in Telegram |
| Events | message and callback_query | No inline queries, web apps, payments, scheduled jobs or edited messages |

## Known limits

Each invocation creates a new interpreter. Mutable module globals reset. SDK calls can overlap. Limits are 128 host operations and 10,000 scheduling steps per event. The current build allocates a 4 MiB MicroPython heap. Local modules over 2 MB and cloud test payloads over 100 KB are rejected by tooling. Telegram has its own execution and storage limits. Profile large jobs separately.

The CLI assumes the entry script's parent is the import root. Package directories need __init__.py. It tracks static imports, including conditional ones. Unknown APIs may be discovered only at execution time. Dynamic calls and aliases can escape static checks. The secret scanner is a backstop, not an audit. Review the report and all shipped source manually.

A user flow is compatible when both the original and the generated bot produce equivalent observable results. Every unsupported flow is a blocker for a full migration. A separate service for a missing feature changes the hosting and cost model and needs the owner's approval.
