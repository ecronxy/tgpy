from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext

router = Router()


class Profile(StatesGroup):
    name = State()


@router.message(CommandStart())
async def start(message: Message):
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Help", callback_data="help")]]
    )
    await message.answer(
        "Hello, " + message.from_user.first_name, reply_markup=keyboard
    )


@router.callback_query(F.data == "help")
async def help_button(query: CallbackQuery):
    await query.answer()
    await query.message.edit_text("Send /name")


@router.message(Command("name"))
async def name(message: Message, state: FSMContext):
    await state.set_state(Profile.name)
    await message.answer("Your name?")


@router.message(Profile.name)
async def remember(message: Message, state: FSMContext):
    await state.update_data(name=message.text)
    await state.set_state(None)
    await message.answer("Saved")


@router.message(Command("me"))
async def me(message: Message, state: FSMContext):
    data = await state.get_data()
    await message.answer(data.get("name", "Unknown"))


@router.message(F.text)
async def echo(message: Message):
    await message.answer(message.text)
