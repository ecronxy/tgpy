import os
import asyncio
from aiogram import Bot, Dispatcher
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.filters import Command

dp = Dispatcher()


@dp.message(Command("queue"))
async def queue_example(message):
    queue = asyncio.Queue(maxsize=1)
    lock = asyncio.Lock()
    complete = []

    async def consume():
        for _ in range(3):
            value = await queue.get()
            async with lock:
                complete.append(value)
            queue.task_done()

    worker = asyncio.create_task(consume(), name="consumer")
    for item in ["A", "B", "C"]:
        await queue.put(item)
    await queue.join()
    await worker
    await message.answer("".join(complete))


@dp.message(Command("gather"))
async def parallel(message):
    sem = asyncio.Semaphore(2)

    async def worker(text):
        async with sem:
            await asyncio.sleep(0)
            response = await message.answer(text)
            return response.text

    results = await asyncio.gather(worker("one"), worker("two"), worker("three"))
    await message.answer(",".join(results))


@dp.message(Command("cancel"))
async def cancellation(message):
    ready = asyncio.Event()
    parked = asyncio.Event()
    cleanup = []

    async def worker():
        try:
            ready.set()
            await parked.wait()
        finally:
            cleanup.append("clean")

    task = asyncio.create_task(worker())
    await ready.wait()
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        await message.answer(cleanup[0] if task.cancelled() else "unexpected")


@dp.message(Command("recover"))
async def recover(message):
    async def fail():
        raise ValueError("oops")

    result = await asyncio.gather(
        fail(), asyncio.sleep(0, result=42), return_exceptions=True
    )
    await message.answer(str(result[0]) + " " + str(result[1]))


@dp.message(Command("wait"))
async def wait_example(message):
    loop = asyncio.get_running_loop()
    future = loop.create_future()
    gate = asyncio.Event()

    async def work():
        await gate.wait()
        return 2

    waiting = asyncio.create_task(work())
    future.set_result(1)
    done, pending = await asyncio.wait(
        [future, waiting], return_when=asyncio.FIRST_COMPLETED
    )
    gate.set()
    await message.answer(
        f"{len(done)}/{len(pending)} = {future.result() + await waiting}"
    )


@dp.message(Command("menu"))
async def menu(message):
    builder = InlineKeyboardBuilder()
    for name in ["A", "B", "C"]:
        builder.button(text=name, callback_data=name)
    await message.answer("Menu", reply_markup=builder.adjust(2).as_markup())


@dp.message(Command("file"))
async def file(message):
    await message.answer_document("example-file-id", caption="Report")


async def main():
    await dp.start_polling(Bot(token=os.environ["BOT_TOKEN"]))


if __name__ == "__main__":
    asyncio.run(main())
