# Migrating a bot with tgpy

Act as a migration engineer. Treat the user's existing bot as the specification. Keep tgpy, the bot project and generated output in separate directories. Read README.md, COMPATIBILITY.md and ASYNC.md before changing code.

## 1. Inventory

Find the entry point, interpreter version, framework version, imports, routers, callbacks, middleware, startup tasks, chat types, permissions, keyboards, files, payments, secrets, database, external APIs, scheduled work and shutdown behavior. Identify unsupported behavior even if a static check misses it. Report findings with file and line numbers. Record source hashes and preserve existing uncommitted changes. Never copy credentials, customer records or production conversations into examples or a public fork.

## 2. Establish the baseline

Run `./tgpy check PATH/TO/bot.py --json` from the tgpy root. This step only reads files. Inspect source before running code. Only execute trusted projects. For each flow, record synthetic input, expected Bot API methods, chat IDs, text, markup, state changes and errors from the original Python program. Use mocked transports and disposable storage. See tests/parity.py for the reference pattern. Never start production polling for tests.

## 3. Preserve the source

Use `npm ci --ignore-scripts`. For reviewed pure Python dependencies pass the same --vendor directory to every command. Use synthetic HTTP fixtures for replay and validate actual network behavior separately. Flag positive sleeps and detached tasks. Create cases outside the bot and pass `--cases PATH`. Include rejected users, callbacks, non-text inputs, different chats and users, duplicate events, state transitions and error paths where relevant. Check that failing expectations really fail. Compare byte hashes after building.

When a behavior needs support, implement a reusable adapter in tgpy with tests against the native framework. Keep original .py files unchanged unless the user explicitly approves source changes. Do not remove branches, bypass auth checks, stub successful writes, move work to an undisclosed server, or call a limited port an exact migration. If a capability cannot be delivered, report that gap and keep production intact.

## 4. Validate and release

- Run `./tgpy test ENTRY --cases CASES` and `./tgpy build ENTRY --cases CASES --out NEW_DIR`. Inspect the dependency report and generated project for secrets. Do not publish the build.
- Confirm the owner authorized uploading this code. Use `TGCLOUD_TOKEN` from a secret manager. Run `./tgpy cloud-test ENTRY --cases CASES --username NAME` with synthetic fixtures only. Mocked replay cannot verify actual message delivery.
- Use `./tgpy deploy ENTRY --cases CASES --target BOT_ID --username NAME` only for an authorized target. Back up the current deployment and webhook configuration before replacing anything. Check for module conflicts and leftover handlers. The CLI has no automatic rollback.
- Test on a separate Telegram bot before moving production. Verify real message delivery, callbacks, authorization, state persistence and error handling. Explicitly plan data migration and recovery. Stop or disable an old service only with authorization. Never report that a production bot has switched when only a replay ran.

Return a short report listing tested flows, unsupported flows, changed files, source hash comparison, deployment target, webhook state, live checks and any remaining blockers. Keep tokens out of logs and answers.
