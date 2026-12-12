# tgpy

[Русский](README.ru.md) · [Instructions for AI agents](AGENTS.md) · [Compatibility](COMPATIBILITY.md) · [Async and HTTP guide](ASYNC.md)

Run supported Python Telegram bots on [Telegram Serverless](https://core.telegram.org/bots/serverless/) while keeping the original Python files. The deployed bot needs no separate Python server. You need Python and Node.js on the build machine.

**Experimental.** Supports selected aiogram 3, synchronous pyTelegramBotAPI, asyncio, aiohttp and HTTPX APIs. Start with a test bot. The --vendor option packages compatible Python dependencies. SQLite, native extensions and persistent processes need separate ports.

## Give this to your coding agent

> Use https://github.com/ecronxy/tgpy to migrate this bot to Telegram Serverless. Read AGENTS.md. Keep the original .py files byte-for-byte identical. Inventory the handlers, dependencies, storage and scheduled jobs. Run the compatibility check and add synthetic replay tests for each user flow. Report blockers with file and line numbers. Do not silently drop behavior. Compare results with the original bot. Only deploy to a target I authorize. Leave the old service running until the new bot passes live checks and I approve cutover.

## Try it locally

Use Linux, macOS or WSL with Python 3.11+ and Node.js 22+.

```sh
git clone https://github.com/ecronxy/tgpy.git
cd tgpy
npm ci --ignore-scripts
./tgpy test examples/aiogram/bot.py
./tgpy test examples/telebot/bot.py
./tgpy test examples/concurrency/bot.py
./tgpy test examples/http/bot.py
```

The first run builds MicroPython locally and caches the result. No token is needed. The [aiogram example](examples/aiogram) uses a router, a button and state shared across messages. The [telebot example](examples/telebot) handles a command and echoes text.

The [concurrency example](examples/concurrency) includes multiple in-flight calls, cancellation and queue handling. The [HTTP example](examples/http) runs with strict fixtures and no outbound HTTP during replay.

## Check your bot

Point to the entry file. Its directory is the import root. Keep the tgpy clone outside the bot project.

```sh
./tgpy check ../mybot/bot.py --json
./tgpy test ../mybot/bot.py --cases ../mybot/cases.json
./tgpy build ../mybot/bot.py --out out
```

| Command | What it checks |
| --- | --- |
| `check` | Reads the Python import graph, reports known blockers and SHA-256 hashes. Runs no bot code. |
| `test` | Starts the packaged bot in MicroPython and checks emitted Bot API actions against scenarios. |
| `build` | Checks startup and writes a new tgcloud project plus report.json. Add `--cases` to test behavior. |
| `cloud-test` | Sends code and synthetic events to Telegram's CLI runner. Compares every simulated action with the local run. |
| `deploy` | Runs both test stages, checks the bot ID and username, pushes handlers and libraries, then requests webhook status. |

### Write scenarios

Create `cases.json` next to the entry point, or use `--cases`. Each test checks the number and order of actions. Specify the fields you care about. An empty list expects no actions.

```json
[
  {"text":"/start","expect":[{"method":"sendMessage","text":"Hello, Ada"}]},
  {"text":"hello","expect":[{"method":"sendMessage","text":"hello"}]}
]
```

The default private user is Ada with ID 1. Set `user` to test isolation, use `callback` for button data, or supply `kind` and a raw Bot API `event` object. Each event gets a fresh interpreter. The test KV store lives for one scenario file. See [the full example](examples/aiogram/cases.json).

### Test in Telegram and deploy

Enable Serverless in BotFather. Put the **CLI Access token** in the environment variable `TGCLOUD_TOKEN` through your secret manager. Keep the raw Bot API token out of the build. Replace the sample target with your own bot ID and username.

```sh
./tgpy cloud-test ../mybot/bot.py --username my_test_bot
./tgpy deploy ../mybot/bot.py --target 123456789 --username my_test_bot
```

Deployment changes the target's handlers and webhook. Use a dedicated test bot first. Existing modules with the same paths can be replaced. Save a copy of the previous deployment and record the old webhook before switching production traffic. Verify private messages, buttons, state, group behavior and failure paths in a real client. Restoring polling requires removing the Serverless webhook and restarting the previous service. Do not run both against one token.

## How it works

The build uses Binaryen to compile the MicroPython interpreter into JavaScript. Python sources are packaged as UTF-8 strings in a module, loaded into an in-memory filesystem and executed by that interpreter. Framework adapters register Python handlers and dispatch one Telegram event per invocation. A small JS host performs SDK calls and KV operations. The runtime never installs the original framework or a requirements file.

## Safety and verification

- Use trusted source only. The tool executes your bot in a local Node process. It is not a security sandbox.
- Review every file listed in the report. Automated secret detection is incomplete. Local modules, comments and constants are included. Keep generated output private.
- Use synthetic scenarios. Telegram receives the source and scenarios during cloud checks. CLI arguments may be visible locally. Never include real conversations or secrets in fixtures.
- A passing suite covers only the tested paths. Cloud replay mocks outgoing methods and storage. It does not prove message delivery or production throughput.
- [Contributing](CONTRIBUTING.md) explains how to compare the examples against CPython and add adapters.

Released under the [MIT license](LICENSE). See [third-party notices](NOTICE.md).
