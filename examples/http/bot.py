import os
import asyncio
import aiohttp
import httpx
from aiogram import Bot, Dispatcher
from aiogram.filters import Command

dp = Dispatcher()


async def read_item():
    async with aiohttp.ClientSession() as session:
        async with session.get(
            "https://example.org/items", params={"q": "green tea"}
        ) as response:
            response.raise_for_status()
            return (await response.json())["name"]


async def price():
    async with httpx.AsyncClient() as client:
        response = await client.post("https://example.org/quote", json={"id": 7})
        response.raise_for_status()
        return response.json()["price"]


@dp.message(Command("quote"))
async def quote(message):
    name, cost = await asyncio.gather(read_item(), price())
    await message.answer(f"{name} = {cost}")


@dp.message(Command("missing"))
async def missing(message):
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get("https://example.org/missing")
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            await message.answer(str(error.response.status_code))


async def main():
    await dp.start_polling(Bot(token=os.environ["BOT_TOKEN"]))


if __name__ == "__main__":
    asyncio.run(main())
