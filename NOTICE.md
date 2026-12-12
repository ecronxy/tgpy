# Dependencies

The repository contains original adapter and build code. The interpreter is built locally from the pinned MicroPython WebAssembly npm package. Generated artifacts are excluded from Git. Third-party components retain their own licenses. Preserve applicable notices when redistributing a generated runtime.

- [MicroPython](https://github.com/micropython/micropython/tree/master/ports/webassembly)
- [Binaryen](https://github.com/WebAssembly/binaryen)
- [esbuild](https://github.com/evanw/esbuild)
- [Telegram Serverless CLI](https://www.npmjs.com/package/@tgcloud/cli)
- [aiogram](https://github.com/aiogram/aiogram) and [pyTelegramBotAPI](https://github.com/eternnoir/pyTelegramBotAPI) are used as independent test references.

tgpy is an independent project. The upstream frameworks are not bundled into the application.
