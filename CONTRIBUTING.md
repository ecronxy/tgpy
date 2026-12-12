# Adding compatibility

Choose a small real bot pattern. First capture its behavior under the original framework. Keep the fixture public, synthetic and free of tokens. Include a negative case. Record which library release you tested.

```sh
npm ci --ignore-scripts
python3 -m venv .venv
.venv/bin/python -m pip install -r examples/aiogram/requirements.txt -r examples/telebot/requirements.txt
npm test
.venv/bin/python tests/parity.py
```

The example comparison intercepts the real libraries at their network boundary and checks method order, recipients, text, message IDs, callback IDs and markup. It does not cover all optional arguments or prove delivery.

- Add imports and static diagnostics to cli/analyze.py. Do not loosen detection just to make a test green.
- Add behavior to runtime/_tg.py. Yield an explicit operation for every host effect. Preserve the original Python application.
- Add host operations to runtime/host.js and replay equivalents to runtime/replay.js. Keep replay isolated from the live SDK.
- Add a failing test, implement the behavior, and document its limits. If you have an authorized test bot, repeat both examples with cloud-test.

Never commit credentials, private bot fixtures, generated interpreter code, build output or real user data. Report security issues privately to the repository owner.
