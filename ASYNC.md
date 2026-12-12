# Async bot recipes and limits

## Event lifetime

Each update owns one MicroPython interpreter. The event driver resumes ready Python tasks and hands outstanding API, KV and HTTP calls to JavaScript together. When an SDK promise settles, its result goes back to the waiting coroutine. Moving the network wait out of the interpreter lets several requests be in flight. CPU-heavy operations still run on one thread.

An update ends when the handler returns. Await every child task. Detached tasks, deadlocks and excessive scheduling steps fail explicitly. A cancelled Python task cannot undo a message already sent or retract an in-flight HTTP request. Telegram may terminate a slow invocation before cleanup. Use idempotent writes and avoid sharing mutable application globals across updates.

The [concurrency example](examples/concurrency/bot.py) covers task cancellation, a bounded queue, locks, ordered gather, error recovery, a future, keyboard layout and document replies. Supported paths include:

- `asyncio.run` for registering the bot, `create_task`, `ensure_future`, `current_task`, `all_tasks`, `get_running_loop().create_future()`, and `sleep(0)`.
- `gather` with optional `return_exceptions`, `wait` with completion modes, `as_completed`, `shield`, and `wait_for(aw, None)`.
- `Event`, `Lock`, `Condition`, `Semaphore`, `BoundedSemaphore`, and FIFO `Queue` including join and task_done.
- `TaskGroup` with scope exit and sibling cancellation. The first failure propagates. There is no CPython ExceptionGroup implementation. Future callbacks may run inline. The loop is designed for bot handlers rather than arbitrary asyncio internals.

[Telegram Serverless](https://core.telegram.org/bots/serverless/) has no in-process timers. Positive sleeps and numeric timeouts are rejected. For delays across updates use a separate Telegram task with explicit serializable state. The converter cannot automatically suspend a Python stack into that task. Threads, subprocesses, sockets, TCP servers, WebSockets and persistent workers are outside this model.

## HTTP without an external Python host

See [examples/http](examples/http). The aiohttp.ClientSession and httpx.AsyncClient adapters accept GET, POST, PUT, PATCH and DELETE. Use absolute HTTP(S) URLs, or a simple base URL, query parameters, headers, JSON, text or form fields. Both clients use Telegram SDK fetch. They support text and JSON responses, status and response headers. HTTPX uses synchronous response.json() and .text, while aiohttp uses await response.json() and await response.text().

This is a subset. TLS settings, connection pools, cookies, proxies, streaming, binary bodies, custom transports and configurable deadlines are absent. Redirects use SDK behavior. Decoded response text is capped at 512,000 JS code units after reading. Keep payloads small. Only use trusted destinations. Do not construct request URLs directly from incoming chat text.

During tests, supply a case-level `http` list with one fixture per HTTP call, in dispatch order. Each fixture matches method, URL, headers (lowercase keys) and body or parsed JSON. Its response supplies status and text or json. Use response.error for a connection failure. Unexpected and unused requests fail replay. Both test and cloud-test use these fixtures. Live deployed handlers use the network.

## Third-party modules

Use a separate directory for reviewed **pure Python** dependency sources. Install only packages you trust and pin their versions. For a bot importing hashids, for example:

```sh
python3 -m pip install --target .cache/vendor --only-binary=:all: --no-deps hashids==1.3.1
./tgpy check ../mybot/bot.py --vendor .cache/vendor --json
./tgpy test ../mybot/bot.py --vendor .cache/vendor
```

Pass the same --vendor option to build, cloud-test and deploy. Install required transitive dependencies separately. The import walker checks the entry directory before the vendor directory and follows normal package imports. It reports bundled vendor paths and SHA-256 hashes. Library code is included verbatim. Check the package license and any notice requirements before sharing a build.

A wheel containing only Python can still depend on missing APIs. There is no general compatibility with CPython's standard library. Binary modules, package data, dynamic imports, metadata lookup, namespace packages and install hooks are unsupported. Built-ins and framework adapters take precedence over vendor files. Tests must exercise the specific API you need.
