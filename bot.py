import asyncio
import json
import logging
import os
import sys
from html import escape
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import BotCommand
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

import content
import db
import keyboards as kb

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("vitrina")

router = Router()
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")

PAGE = 5
BOT_USERNAME = "bot"
BOT_ID = 0


class AddProduct(StatesGroup):
    kind = State()
    title = State()
    description = State()
    price = State()
    file = State()


class NewAd(StatesGroup):
    category = State()
    title = State()
    text = State()
    photo = State()
    confirm = State()


class Relay(StatesGroup):
    text = State()


class LeadForm(StatesGroup):
    phone = State()
    comment = State()


class Support(StatesGroup):
    text = State()


class Broadcast(StatesGroup):
    text = State()


class CustomValue(StatesGroup):
    value = State()


def load_env() -> None:
    path = Path(".env")
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def e(value) -> str:
    return escape(str(value or ""), quote=False)


def stars(n: int) -> str:
    n = abs(int(n))
    if 11 <= n % 100 <= 14:
        word = "звёзд"
    elif n % 10 == 1:
        word = "звезда"
    elif 2 <= n % 10 <= 4:
        word = "звезды"
    else:
        word = "звёзд"
    return f"{n} {word}"


def link() -> str:
    return f"https://t.me/{BOT_USERNAME}"


def who(user) -> str:
    if user.username:
        return f"@{e(user.username)}"
    return e(user.full_name)


async def show(call: CallbackQuery, text: str, markup) -> None:
    try:
        await call.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        await call.message.answer(text, reply_markup=markup)
    await call.answer()


async def notify_admins(bot: Bot, text: str) -> None:
    for admin_id in await db.admin_ids():
        try:
            await bot.send_message(admin_id, text)
        except TelegramForbiddenError:
            pass
        except Exception:
            log.exception("admin notify failed")


def log_payment(row: dict) -> None:
    path = Path("data") / "payments.jsonl"
    path.parent.mkdir(exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


async def deliver_product(bot: Bot, chat_id: int, product: dict) -> None:
    caption = e(product["title"])
    if product["file_type"] == "text":
        raw = (product["body"] or product["description"]).encode("utf-8")
        name = f"tovar_{product['id']}.txt"
        await bot.send_document(chat_id, BufferedInputFile(raw, filename=name), caption=caption)
    elif product["file_type"] == "photo":
        await bot.send_photo(chat_id, product["file_id"], caption=caption)
    else:
        await bot.send_document(chat_id, product["file_id"], caption=caption)


async def send_invoice(message: Message, title: str, description: str, order_id: int, amount: int) -> None:
    desc = (description or title).replace("\n", " ")[:255]
    await message.answer_invoice(
        title=title[:32],
        description=desc or "Оплата",
        payload=f"o{order_id}",
        currency="XTR",
        prices=[LabeledPrice(label=(title or "Оплата")[:32], amount=amount)],
    )


async def home_text() -> str:
    city = await db.get_setting("city")
    where = e(city) if city else "вашем городе"
    ads = await db.count_ads()
    goods = len(await db.list_products(True))
    extra = await db.get_setting("shop_info")
    text = (
        f"<b>Витрина</b>\n"
        f"Покупки за звёзды и объявления в {where}.\n\n"
        f"На витрине: {goods}\n"
        f"На доске: {ads}"
    )
    if extra:
        text += f"\n\n{e(extra)}"
    return text


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext) -> None:
    await state.clear()
    user = message.from_user
    await db.ensure_user(user.id, user.username, user.first_name)
    if not await db.has_admins():
        await db.add_admin(user.id)
        await message.answer(
            "Вы первый, поэтому вы владелец.\n"
            "Сначала зайдите в кабинет и поставьте город. Потом добавьте товар или стартовые тексты "
            "и киньте ссылку бота в местные чаты. Пока ссылку никому не давали, так и оставьте, "
            "чтобы владельцем не стал случайный человек."
        )
    arg = (command.args or "").strip()
    if arg.startswith("ref_") and arg[4:].isdigit():
        await db.set_referrer(user.id, int(arg[4:]))
    admin = await db.is_admin(user.id)
    if arg == "board":
        await message.answer("Доска объявлений.", reply_markup=kb.board_menu())
        return
    if arg.startswith("ad_") and arg[3:].isdigit():
        await open_ad_message(message, int(arg[3:]), admin)
        return
    await message.answer(await home_text(), reply_markup=kb.main_menu(admin))


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    admin = await db.is_admin(message.from_user.id)
    await message.answer("Отменил.", reply_markup=kb.main_menu(admin))


@router.message(Command("shop"))
async def cmd_shop(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(await shop_text(), reply_markup=await shop_markup())


@router.message(Command("board"))
async def cmd_board(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Доска объявлений. Смотреть бесплатно.", reply_markup=kb.board_menu())


@router.message(Command("terms"))
async def cmd_terms(message: Message) -> None:
    await message.answer(content.TERMS)


@router.message(Command("paysupport"))
async def cmd_support(message: Message, state: FSMContext) -> None:
    await state.set_state(Support.text)
    await message.answer(
        "Опишите проблему с оплатой одним сообщением: что покупали и что не пришло. "
        "Ответим здесь. Поддержка Telegram такие покупки не разбирает."
    )


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    if not await db.is_admin(message.from_user.id):
        await message.answer("Кабинет только у владельца.")
        return
    await message.answer(await admin_text(), reply_markup=kb.admin_menu())


@router.callback_query(F.data == "menu:main")
async def menu_main(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    admin = await db.is_admin(call.from_user.id)
    await show(call, await home_text(), kb.main_menu(admin))


async def shop_text() -> str:
    products = await db.list_products(True)
    if not products:
        return "Витрина пока пустая. Загляните на доску: объявления уже можно смотреть."
    return "Витрина. Файл приходит в чат сразу после оплаты звёздами. Заявка на обычный товар без предоплаты."


async def shop_markup():
    products = await db.list_products(True)
    if not products:
        return kb.back()
    return kb.shop_list(products)


@router.callback_query(F.data == "menu:shop")
async def menu_shop(call: CallbackQuery) -> None:
    await show(call, await shop_text(), await shop_markup())


@router.callback_query(F.data.startswith("prod:"))
async def product_open(call: CallbackQuery) -> None:
    product = await db.get_product(int(call.data.split(":")[1]))
    if not product or not product["active"]:
        await call.answer("Товара уже нет", show_alert=True)
        return
    price = "Заявка, без предоплаты" if product["kind"] == "lead" else stars(product["price"])
    text = f"<b>{e(product['title'])}</b>\n{e(product['description'])}\n\n{price}"
    await show(call, text, kb.product_card(product))


@router.callback_query(F.data.startswith("buy:"))
async def buy_product(call: CallbackQuery) -> None:
    product = await db.get_product(int(call.data.split(":")[1]))
    if not product or not product["active"] or product["kind"] != "digital" or product["price"] < 1:
        await call.answer("Товар недоступен", show_alert=True)
        return
    if await db.pending_recent(call.from_user.id) > 8:
        await call.answer("Слишком много неоплаченных счетов. Подождите час.", show_alert=True)
        return
    order_id = await db.create_order(call.from_user.id, "digital", product["price"], product_id=product["id"])
    await call.answer()
    await send_invoice(call.message, product["title"], product["description"], order_id, product["price"])


@router.callback_query(F.data.startswith("lead:"))
async def lead_start(call: CallbackQuery, state: FSMContext) -> None:
    product = await db.get_product(int(call.data.split(":")[1]))
    if not product or product["kind"] != "lead" or not product["active"]:
        await call.answer("Заявки закрыты", show_alert=True)
        return
    await state.set_state(LeadForm.phone)
    await state.update_data(product_id=product["id"])
    await call.answer()
    await call.message.answer(f"Заявка: <b>{e(product['title'])}</b>\nНапишите телефон или @username, как с вами связаться.")


@router.message(LeadForm.phone, F.text, ~F.text.startswith("/"))
async def lead_phone(message: Message, state: FSMContext) -> None:
    phone = message.text.strip()
    if len(phone) < 3 or len(phone) > 40:
        await message.answer("Напишите телефон или @username, до 40 знаков.")
        return
    await state.update_data(phone=phone)
    await state.set_state(LeadForm.comment)
    await message.answer("Что нужно? Размер, цвет, когда заберёте. Одним сообщением.")


@router.message(LeadForm.comment, F.text, ~F.text.startswith("/"))
async def lead_comment(message: Message, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()
    comment = message.text.strip()[:500]
    product = await db.get_product(data["product_id"])
    lead_id = await db.add_lead(message.from_user.id, data["product_id"], data["phone"], comment)
    title = product["title"] if product else "товар"
    await notify_admins(
        bot,
        f"<b>Заявка #{lead_id}</b>\n{e(title)}\nОт: {who(message.from_user)} (id {message.from_user.id})\n"
        f"Связь: {e(data['phone'])}\n{e(comment)}",
    )
    shop = await db.get_setting("shop_info")
    text = "Заявку отправил. Продавец напишет вам сам."
    if shop:
        text += f"\n\n{e(shop)}"
    admin = await db.is_admin(message.from_user.id)
    await message.answer(text, reply_markup=kb.main_menu(admin))


@router.callback_query(F.data == "menu:board")
async def menu_board(call: CallbackQuery) -> None:
    await show(call, "Доска объявлений. Смотреть бесплатно.", kb.board_menu())


@router.callback_query(F.data.startswith("board:"))
async def board_page(call: CallbackQuery) -> None:
    _, category, page_s = call.data.split(":")
    page = max(0, int(page_s))
    cat = None if category == "all" else category
    total = await db.count_ads(cat)
    ads = await db.list_ads(cat, PAGE, page * PAGE)
    title = "Все объявления" if cat is None else kb.CAT_NAME.get(cat, "Объявления")
    if not ads:
        await show(call, f"{title}: пока пусто. Можно разместить своё.", kb.board_menu())
        return
    await show(
        call,
        f"<b>{e(title)}</b>\n{total} шт. Нажмите, чтобы открыть.",
        kb.ads_page(ads, category, page, total, PAGE),
    )


def ad_text(ad: dict, author: dict | None) -> str:
    pin = "В топе\n" if ad.get("pinned_until") and ad["pinned_until"] > db.now() else ""
    cat = kb.CAT_NAME.get(ad["category"], ad["category"])
    name = "автор"
    if author:
        name = f"@{e(author['username'])}" if author.get("username") else e(author.get("first_name") or "автор")
    till = (ad.get("expires_at") or "")[:10]
    return (
        f"{pin}<b>{e(ad['title'])}</b>\n"
        f"{e(cat)} · до {e(till) if till else 'снятия'}\n\n"
        f"{e(ad['text'])}\n\n"
        f"Автор: {name}"
    )


def ad_buttons(ad: dict, viewer_id: int, admin: bool):
    is_author = ad["user_id"] == viewer_id
    return kb.ad_card(ad["id"], can_pin=is_author or admin, can_write=not is_author)


async def open_ad_message(message: Message, ad_id: int, admin: bool) -> None:
    await db.expire_ads()
    ad = await db.get_ad(ad_id)
    if not ad or ad["status"] != "active":
        await message.answer("Объявление уже не активно.", reply_markup=kb.main_menu(admin))
        return
    author = await db.user_brief(ad["user_id"])
    text = ad_text(ad, author)
    markup = ad_buttons(ad, message.from_user.id, admin)
    if ad.get("photo_id"):
        await message.answer_photo(ad["photo_id"], caption=text[:1024], reply_markup=markup)
    else:
        await message.answer(text, reply_markup=markup)


@router.callback_query(F.data.regexp(r"^openad:\d+$"))
async def ad_open(call: CallbackQuery) -> None:
    await db.expire_ads()
    ad_id = int(call.data.split(":")[1])
    ad = await db.get_ad(ad_id)
    if not ad or ad["status"] != "active":
        await call.answer("Объявление снято", show_alert=True)
        return
    author = await db.user_brief(ad["user_id"])
    text = ad_text(ad, author)
    admin = await db.is_admin(call.from_user.id)
    markup = ad_buttons(ad, call.from_user.id, admin)
    if ad.get("photo_id"):
        await call.answer()
        await call.message.answer_photo(ad["photo_id"], caption=text[:1024], reply_markup=markup)
    else:
        await show(call, text, markup)


@router.callback_query(F.data == "ad:new")
async def ad_new(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(NewAd.category)
    await state.update_data(free=False)
    await show(call, "Раздел объявления:", kb.category_choice())


@router.callback_query(F.data == "adm:freead")
async def ad_free(call: CallbackQuery, state: FSMContext) -> None:
    if not await db.is_admin(call.from_user.id):
        await call.answer("Недоступно", show_alert=True)
        return
    await state.set_state(NewAd.category)
    await state.update_data(free=True)
    await show(call, "Ваше объявление выйдет бесплатно. Выберите раздел.", kb.category_choice())


@router.callback_query(NewAd.category, F.data.startswith("adcat:"))
async def ad_category(call: CallbackQuery, state: FSMContext) -> None:
    cat = call.data.split(":")[1]
    if cat not in kb.CAT_NAME:
        await call.answer("Нет такого раздела")
        return
    await state.update_data(category=cat)
    await state.set_state(NewAd.title)
    await call.answer()
    await call.message.answer("Заголовок, до 60 знаков. Например: Пальто 46, 3500.")


@router.message(NewAd.title, F.text, ~F.text.startswith("/"))
async def ad_title(message: Message, state: FSMContext) -> None:
    title = message.text.strip()
    if len(title) < 4 or len(title) > 60:
        await message.answer("Заголовок от 4 до 60 знаков.")
        return
    await state.update_data(title=title)
    await state.set_state(NewAd.text)
    await message.answer("Текст объявления: цена, состояние, район, как связаться. От 20 до 800 знаков.")


@router.message(NewAd.text, F.text, ~F.text.startswith("/"))
async def ad_body(message: Message, state: FSMContext) -> None:
    text = message.text.strip()
    if len(text) < 20 or len(text) > 800:
        await message.answer("Текст от 20 до 800 знаков. Добавьте цену и район.")
        return
    await state.update_data(text=text)
    await state.set_state(NewAd.photo)
    await message.answer("Пришлите одно фото или нажмите «Без фото».", reply_markup=kb.skip_photo())


@router.callback_query(NewAd.photo, F.data == "adphoto:skip")
async def ad_skip_photo(call: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(photo_id=None)
    await state.set_state(NewAd.confirm)
    await call.answer()
    await confirm_new_ad(call.message, state)


@router.message(NewAd.photo, F.photo)
async def ad_photo(message: Message, state: FSMContext) -> None:
    await state.update_data(photo_id=message.photo[-1].file_id)
    await state.set_state(NewAd.confirm)
    await confirm_new_ad(message, state)


async def confirm_new_ad(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    price = int(await db.get_setting("ad_price", "15"))
    days = await db.get_setting("ad_days", "14")
    free = bool(data.get("free"))
    pay = "бесплатно, вы владелец" if free else stars(price)
    await message.answer(
        f"<b>{e(data['title'])}</b>\n{e(data['text'])}\n\n"
        f"Срок: {e(days)} дн. Оплата: {pay}.",
        reply_markup=kb.confirm_ad(price, free),
    )


@router.callback_query(NewAd.confirm, F.data == "adpay:go")
async def ad_pay(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    if not data.get("title") or not data.get("text") or not data.get("category"):
        await call.answer("Начните объявление заново", show_alert=True)
        return
    free = bool(data.get("free")) and await db.is_admin(call.from_user.id)
    ad_id = await db.create_ad(
        call.from_user.id,
        data["category"],
        data["title"],
        data["text"],
        data.get("photo_id"),
        status="draft",
    )
    if free:
        days = int(await db.get_setting("ad_days", "14"))
        await db.activate_ad(ad_id, days, 0)
        await call.answer("Опубликовано")
        await call.message.answer(
            f"Объявление на доске.\n{link()}?start=ad_{ad_id}",
            reply_markup=kb.main_menu(True),
        )
        return
    price = int(await db.get_setting("ad_price", "15"))
    if price < 1:
        await call.answer("Цена не задана", show_alert=True)
        return
    order_id = await db.create_order(call.from_user.id, "ad", price, ad_id=ad_id)
    await call.answer()
    await send_invoice(
        call.message,
        "Объявление на доске",
        f"{data['title']}. Срок {await db.get_setting('ad_days', '14')} дн.",
        order_id,
        price,
    )


@router.callback_query(F.data.startswith("pin:"))
async def pin_start(call: CallbackQuery) -> None:
    ad = await db.get_ad(int(call.data.split(":")[1]))
    if not ad or ad["status"] != "active":
        await call.answer("Объявление не активно", show_alert=True)
        return
    if ad["user_id"] != call.from_user.id and not await db.is_admin(call.from_user.id):
        await call.answer("Поднять может автор", show_alert=True)
        return
    price = int(await db.get_setting("pin_price", "30"))
    order_id = await db.create_order(call.from_user.id, "pin", price, ad_id=ad["id"])
    await call.answer()
    days = await db.get_setting("pin_days", "7")
    await send_invoice(call.message, "Поднятие в топ", f"Объявление вверху доски {days} дн.", order_id, price)


@router.callback_query(F.data.startswith("msg:"))
async def msg_start(call: CallbackQuery, state: FSMContext) -> None:
    ad = await db.get_ad(int(call.data.split(":")[1]))
    if not ad or ad["status"] != "active":
        await call.answer("Объявление снято", show_alert=True)
        return
    if ad["user_id"] == call.from_user.id:
        await call.answer("Это ваше объявление", show_alert=True)
        return
    await state.set_state(Relay.text)
    await state.update_data(to_id=ad["user_id"], ad_id=ad["id"])
    await call.answer()
    await call.message.answer("Напишите сообщение автору. Он получит его здесь, в боте.")


@router.message(Relay.text, F.text, ~F.text.startswith("/"))
async def relay_send(message: Message, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()
    text = message.text.strip()[:800]
    ad = await db.get_ad(data["ad_id"])
    title = ad["title"] if ad else "объявление"
    try:
        await bot.send_message(
            data["to_id"],
            f"Сообщение по объявлению <b>{e(title)}</b>\nОт: {who(message.from_user)}\n\n{e(text)}",
            reply_markup=kb.reply_kb(message.from_user.id, data["ad_id"]),
        )
        await db.log_msg(data["ad_id"], message.from_user.id, data["to_id"], text)
    except TelegramForbiddenError:
        await message.answer("Автор не открыл бота, доставить не получилось. Напишите, если в объявлении есть другой контакт.")
        return
    admin = await db.is_admin(message.from_user.id)
    await message.answer("Отправил.", reply_markup=kb.main_menu(admin))


@router.callback_query(F.data.regexp(r"^reply:\d+:\d+$"))
async def reply_start(call: CallbackQuery, state: FSMContext) -> None:
    _, to_id, ad_id = call.data.split(":")
    to_id, ad_id = int(to_id), int(ad_id)
    if not await db.has_msg(ad_id, to_id, call.from_user.id):
        await call.answer("Ответить можно только тому, кто вам написал", show_alert=True)
        return
    await state.set_state(Relay.text)
    await state.update_data(to_id=to_id, ad_id=ad_id)
    await call.answer()
    await call.message.answer("Напишите ответ. Его увидит только этот человек.")


@router.callback_query(F.data == "menu:ads")
async def my_ads(call: CallbackQuery) -> None:
    ads = await db.my_ads(call.from_user.id)
    if not ads:
        await show(call, "У вас пока нет объявлений.", kb.back())
        return
    lines = []
    for ad in ads[:10]:
        lines.append(f"#{ad['id']} {e(ad['title'])} · {e(ad['status'])}")
    await show(call, "Ваши объявления:\n" + "\n".join(lines), kb.my_ads_kb(ads))


@router.callback_query(F.data.startswith("adhide:"))
async def ad_hide(call: CallbackQuery) -> None:
    ad = await db.get_ad(int(call.data.split(":")[1]))
    if not ad or (ad["user_id"] != call.from_user.id and not await db.is_admin(call.from_user.id)):
        await call.answer("Нельзя", show_alert=True)
        return
    await db.set_ad_status(ad["id"], "hidden")
    await call.answer("Снял")
    await show(call, "Объявление снято. Оплата за уже прошедшие дни не возвращается.", kb.back("menu:ads"))


@router.callback_query(F.data == "menu:buys")
async def my_buys(call: CallbackQuery) -> None:
    orders = await db.user_orders(call.from_user.id)
    if not orders:
        await show(call, "Покупок пока нет.", kb.back())
        return
    titles = {}
    lines = []
    for order in orders:
        product = await db.get_product(order["product_id"]) if order["product_id"] else None
        title = product["title"] if product else "Товар"
        titles[order["product_id"]] = title
        lines.append(f"#{order['id']} {e(title)}")
    await show(call, "Оплаченные файлы. Можно получить ещё раз:\n" + "\n".join(lines), kb.buys_kb(orders, titles))


@router.callback_query(F.data.startswith("again:"))
async def buy_again(call: CallbackQuery, bot: Bot) -> None:
    order = await db.get_order(int(call.data.split(":")[1]))
    if not order or order["user_id"] != call.from_user.id or order["status"] != "paid":
        await call.answer("Покупка не найдена", show_alert=True)
        return
    product = await db.get_product(order["product_id"]) if order["product_id"] else None
    if not product:
        await call.answer("Товар удалён, напишите /paysupport", show_alert=True)
        return
    await call.answer()
    try:
        await deliver_product(bot, call.from_user.id, product)
    except Exception:
        log.exception("redeliver failed")
        await call.message.answer("Не смог отправить файл. Напишите /paysupport.")


@router.callback_query(F.data == "menu:help")
async def menu_help(call: CallbackQuery) -> None:
    days = await db.get_setting("ad_days", "14")
    price = await db.get_setting("ad_price", "15")
    shop = await db.get_setting("shop_info")
    text = (
        "Как это устроено\n\n"
        "Файл с витрины приходит в чат сразу после оплаты звёздами. "
        f"Объявление стоит {stars(int(price))} и висит {e(days)} дней. Смотреть доску бесплатно.\n\n"
        "Проблема с оплатой: /paysupport\n"
        "Условия: /terms\n"
        "Поддержка Telegram сюда не относится."
    )
    if shop:
        text += f"\n\n{e(shop)}"
    await show(call, text, kb.back())


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery) -> None:
    order = await db.get_order_by_payload(query.invoice_payload)
    if not order or order["status"] != "pending":
        await query.answer(ok=False, error_message="Счёт устарел. Откройте бота и оформите заново.")
        return
    if query.currency != "XTR" or query.total_amount != order["amount"]:
        await query.answer(ok=False, error_message="Сумма не сходится. Оформите заново.")
        return
    if order["kind"] == "digital":
        product = await db.get_product(order["product_id"])
        if not product or not product["active"]:
            await query.answer(ok=False, error_message="Этого товара уже нет.")
            return
    if order["kind"] in ("ad", "pin"):
        ad = await db.get_ad(order["ad_id"])
        if not ad:
            await query.answer(ok=False, error_message="Объявление не найдено.")
            return
        if order["kind"] == "pin" and ad["status"] != "active":
            await query.answer(ok=False, error_message="Сначала объявление должно быть на доске.")
            return
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def paid(message: Message, bot: Bot) -> None:
    sp = message.successful_payment
    charge = sp.telegram_payment_charge_id
    log_payment(
        {
            "user_id": message.from_user.id,
            "charge_id": charge,
            "payload": sp.invoice_payload,
            "amount": sp.total_amount,
            "currency": sp.currency,
        }
    )
    if await db.charge_exists(charge):
        return
    order = await db.get_order_by_payload(sp.invoice_payload)
    if not order or not await db.mark_paid(order["id"], charge):
        await notify_admins(
            bot,
            f"Оплата без заказа.\nuser {message.from_user.id}\ncharge {e(charge)}\n{sp.total_amount} зв.",
        )
        await message.answer("Оплата прошла, но заказ не нашёлся. Напишите /paysupport, разберёмся и при необходимости вернём звёзды.")
        return
    admin = await db.is_admin(message.from_user.id)
    if order["kind"] == "digital":
        product = await db.get_product(order["product_id"])
        if not product:
            await message.answer("Оплата прошла, товар уже снят. Напишите /paysupport, вернём звёзды.")
            await notify_admins(bot, f"Оплачен удалённый товар, user {message.from_user.id}, charge {e(charge)}")
            return
        try:
            await deliver_product(bot, message.chat.id, product)
            await message.answer("Готово. Файл можно запросить снова в «Мои покупки».", reply_markup=kb.main_menu(admin))
        except Exception:
            log.exception("deliver failed")
            await message.answer("Оплата прошла, файл не отправился. Напишите /paysupport, пришлём или вернём звёзды.")
            await notify_admins(bot, f"Не доставил товар #{order['product_id']} пользователю {message.from_user.id}, charge {e(charge)}")
    elif order["kind"] == "ad":
        days = int(await db.get_setting("ad_days", "14"))
        await db.activate_ad(order["ad_id"], days, order["amount"])
        await message.answer(
            f"Объявление на доске на {days} дн.\n{link()}?start=ad_{order['ad_id']}",
            reply_markup=kb.main_menu(admin),
        )
    elif order["kind"] == "pin":
        days = int(await db.get_setting("pin_days", "7"))
        await db.pin_ad(order["ad_id"], days)
        await message.answer(f"Поднял в топ на {days} дн.", reply_markup=kb.main_menu(admin))
    await notify_admins(
        bot,
        f"Оплата {stars(order['amount'])} · {e(order['kind'])} · от {who(message.from_user)}",
    )


@router.message(Support.text, F.text, ~F.text.startswith("/"))
async def support_text(message: Message, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    orders = await db.recent_paid(message.from_user.id, 3)
    extra = ""
    if orders:
        extra = "\nПоследние оплаты: " + ", ".join(f"#{o['id']} {o['amount']} зв." for o in orders)
    await notify_admins(
        bot,
        f"<b>Поддержка</b>\n{who(message.from_user)} id {message.from_user.id}\n{e(message.text.strip()[:1000])}{extra}",
    )
    await message.answer("Передал. Ответ придёт в этот чат.", reply_markup=kb.main_menu(await db.is_admin(message.from_user.id)))


async def admin_text() -> str:
    city = await db.get_setting("city") or "не задан"
    return (
        "<b>Кабинет</b>\n"
        f"Город: {e(city)}\n"
        f"Ссылка: {link()}\n\n"
        "Деньги приходят звёздами на баланс бота: с покупок файлов, с объявлений и с поднятия в топ. "
        "Заявки на обычный товар звёздами не оплачиваются, их закрываете сами."
    )


@router.callback_query(F.data == "menu:admin")
async def menu_admin(call: CallbackQuery, state: FSMContext) -> None:
    if not await db.is_admin(call.from_user.id):
        await call.answer("Недоступно", show_alert=True)
        return
    await state.clear()
    await show(call, await admin_text(), kb.admin_menu())


@router.callback_query(F.data == "adm:add")
async def adm_add(call: CallbackQuery, state: FSMContext) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    await state.set_state(AddProduct.kind)
    await show(call, "Что добавляем?", kb.add_kind())


@router.callback_query(AddProduct.kind, F.data.startswith("addkind:"))
async def add_kind(call: CallbackQuery, state: FSMContext) -> None:
    kind = call.data.split(":")[1]
    await state.update_data(kind=kind)
    await state.set_state(AddProduct.title)
    await call.answer()
    await call.message.answer("Название, до 32 знаков.")


@router.message(AddProduct.title, F.text, ~F.text.startswith("/"))
async def add_title(message: Message, state: FSMContext) -> None:
    title = message.text.strip()
    if len(title) < 2 or len(title) > 32:
        await message.answer("От 2 до 32 знаков.")
        return
    await state.update_data(title=title)
    await state.set_state(AddProduct.description)
    await message.answer("Коротко, что получит человек. До 300 знаков.")


@router.message(AddProduct.description, F.text, ~F.text.startswith("/"))
async def add_desc(message: Message, state: FSMContext) -> None:
    desc = message.text.strip()
    if len(desc) < 5 or len(desc) > 300:
        await message.answer("От 5 до 300 знаков.")
        return
    await state.update_data(description=desc)
    data = await state.get_data()
    if data["kind"] == "lead":
        await db.add_product("lead", data["title"], desc, 0, None, None, None)
        await state.clear()
        await message.answer("Заявка на витрине. Оплаты звёздами нет, вам придёт сообщение.", reply_markup=kb.admin_menu())
        return
    await state.set_state(AddProduct.price)
    await message.answer("Цена в звёздах, целое число от 1 до 10000.")


@router.message(AddProduct.price, F.text, ~F.text.startswith("/"))
async def add_price(message: Message, state: FSMContext) -> None:
    if not message.text.strip().isdigit() or not 1 <= int(message.text.strip()) <= 10000:
        await message.answer("Число от 1 до 10000.")
        return
    await state.update_data(price=int(message.text.strip()))
    await state.set_state(AddProduct.file)
    await message.answer(
        "Пришлите файл или фото товара. Либо нажмите кнопку, если отдаёте сам текст описания.",
        reply_markup=kb.no_file(),
    )


@router.callback_query(AddProduct.file, F.data == "addfile:text")
async def add_file_text(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    await db.add_product("digital", data["title"], data["description"], data["price"], "text", None, data["description"])
    await call.answer("Добавил")
    await call.message.answer("Товар на витрине.", reply_markup=kb.admin_menu())


@router.message(AddProduct.file, F.document)
async def add_file_doc(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    await db.add_product("digital", data["title"], data["description"], data["price"], "document", message.document.file_id, None)
    await message.answer("Товар на витрине.", reply_markup=kb.admin_menu())


@router.message(AddProduct.file, F.photo)
async def add_file_photo(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    await db.add_product("digital", data["title"], data["description"], data["price"], "photo", message.photo[-1].file_id, None)
    await message.answer("Товар на витрине.", reply_markup=kb.admin_menu())


@router.callback_query(F.data == "adm:goods")
async def adm_goods(call: CallbackQuery) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    products = await db.list_products(False)
    if not products:
        await show(call, "Товаров нет.", kb.back("menu:admin"))
        return
    await show(call, "Товары. Нажмите, чтобы скрыть или удалить.", kb.goods_admin(products))


@router.callback_query(F.data.startswith("padm:"))
async def product_admin(call: CallbackQuery) -> None:
    product = await db.get_product(int(call.data.split(":")[1]))
    if not product:
        await call.answer("Нет товара")
        return
    mark = "на витрине" if product["active"] else "скрыт"
    price = "заявка" if product["kind"] == "lead" else stars(product["price"])
    await show(call, f"<b>{e(product['title'])}</b>\n{price} · {mark}", kb.product_admin(product))


@router.callback_query(F.data.startswith("ptoggle:"))
async def product_toggle(call: CallbackQuery) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    product = await db.get_product(int(call.data.split(":")[1]))
    if not product:
        return
    await db.set_product_active(product["id"], 0 if product["active"] else 1)
    product = await db.get_product(product["id"])
    await show(call, f"<b>{e(product['title'])}</b>", kb.product_admin(product))


@router.callback_query(F.data.startswith("pdel:"))
async def product_del(call: CallbackQuery) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    await db.delete_product(int(call.data.split(":")[1]))
    await show(call, "Удалил.", kb.back("adm:goods"))


@router.callback_query(F.data == "adm:starters")
async def adm_starters(call: CallbackQuery) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    existing = {p["title"] for p in await db.list_products(False)}
    added = 0
    for item in content.STARTERS:
        if item["title"] in existing:
            continue
        await db.add_product("digital", item["title"], item["description"], item["price"], "text", None, item["body"])
        added += 1
    await show(
        call,
        f"Добавил {added}. Это готовые тексты, их уже можно продавать. Цену и текст потом не поменять здесь, только скрыть и добавить заново.",
        kb.admin_menu(),
    )


@router.callback_query(F.data == "adm:leadex")
async def adm_leadex(call: CallbackQuery) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    await db.add_product(
        "lead",
        "Одежда на заказ",
        "Напишите, что ищете: вещь, размер, цвет. Перезвоним или напишем. Предоплаты нет.",
        0,
        None,
        None,
        None,
    )
    await show(call, "На витрине появилась заявка «Одежда на заказ». В контактах лучше указать адрес.", kb.admin_menu())


@router.callback_query(F.data == "adm:prices")
async def adm_prices(call: CallbackQuery) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    ad_price = int(await db.get_setting("ad_price", "15"))
    pin_price = int(await db.get_setting("pin_price", "30"))
    ad_days = int(await db.get_setting("ad_days", "14"))
    await show(call, "Цены в звёздах. Меняются для новых оплат, старые счета не трогаем.", kb.price_menu(ad_price, pin_price, ad_days))


@router.callback_query(F.data == "price:ad")
async def price_ad(call: CallbackQuery) -> None:
    await show(call, "Цена объявления", kb.presets("ad", [10, 15, 25, 50]))


@router.callback_query(F.data == "price:pin")
async def price_pin(call: CallbackQuery) -> None:
    await show(call, "Цена поднятия", kb.presets("pin", [20, 30, 50, 100]))


@router.callback_query(F.data == "price:days")
async def price_days(call: CallbackQuery) -> None:
    await show(call, "Сколько дней висит объявление", kb.presets("days", [7, 14, 30]))


@router.callback_query(F.data.startswith("set:"))
async def price_set(call: CallbackQuery, state: FSMContext) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    _, kind, value = call.data.split(":")
    if value == "custom":
        await state.set_state(CustomValue.value)
        await state.update_data(kind=kind)
        await call.answer()
        await call.message.answer("Напишите число.")
        return
    await apply_price(kind, int(value))
    await show(call, "Сохранил.", kb.admin_menu())


@router.message(CustomValue.value, F.text, ~F.text.startswith("/"))
async def custom_value(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    raw = message.text.strip()
    if not raw.isdigit():
        await message.answer("Нужно число.")
        return
    value = int(raw)
    kind = data.get("kind")
    if kind == "days" and not 1 <= value <= 90:
        await message.answer("От 1 до 90 дней.")
        return
    if kind in ("ad", "pin") and not 1 <= value <= 10000:
        await message.answer("От 1 до 10000 звёзд.")
        return
    if kind == "city":
        await db.set_setting("city", message.text.strip()[:40])
    elif kind == "shop":
        await db.set_setting("shop_info", message.text.strip()[:300])
    else:
        await apply_price(kind, value)
    await state.clear()
    await message.answer("Сохранил.", reply_markup=kb.admin_menu())


async def apply_price(kind: str, value: int) -> None:
    key = {"ad": "ad_price", "pin": "pin_price", "days": "ad_days"}[kind]
    await db.set_setting(key, str(value))


@router.callback_query(F.data == "adm:profile")
async def adm_profile(call: CallbackQuery) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    city = await db.get_setting("city") or "не задан"
    shop = await db.get_setting("shop_info") or "не заданы"
    await show(call, f"Город: {e(city)}\nКонтакты: {e(shop)}", kb.profile_menu())


@router.callback_query(F.data == "profile:city")
async def profile_city(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(CustomValue.value)
    await state.update_data(kind="city")
    await call.answer()
    await call.message.answer("Напишите город. Например: Буйнакск.")


@router.callback_query(F.data == "profile:shop")
async def profile_shop(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(CustomValue.value)
    await state.update_data(kind="shop")
    await call.answer()
    await call.message.answer("Адрес и телефон одним сообщением. Это увидят в помощи и после заявки.")


@router.callback_query(F.data == "adm:stats")
async def adm_stats(call: CallbackQuery) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    s = await db.stats()
    kinds = s["kinds"]
    lines = [
        f"Людей: {s['users']}",
        f"Активных объявлений: {s['ads']}",
        f"Оплат сегодня: {s['paid_today']} на {stars(s['stars_today'])}",
        f"Оплат всего: {s['paid_count']} на {stars(s['stars'])}",
    ]
    for kind, row in kinds.items():
        lines.append(f"{e(kind)}: {row['count']} на {stars(row['stars'])}")
    await show(call, "\n".join(lines), kb.back("menu:admin"))


@router.callback_query(F.data == "adm:balance")
async def adm_balance(call: CallbackQuery, bot: Bot) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    try:
        bal = await bot.get_my_star_balance()
        amount = bal.amount
    except Exception as exc:
        log.exception("balance")
        await show(call, f"Баланс не прочитался: {e(exc)}", kb.back("menu:admin"))
        return
    text = (
        f"На балансе бота: {stars(amount)}.\n\n"
        "Вывод не на карту напрямую. Звёзды бота выводятся через Fragment (fragment.com) в TON, "
        "дальше TON меняете на рубли. Курс плавает, смотрите его там, здесь я его не фиксирую. "
        "Часть цены звезды забирают магазины приложений, на баланс приходит не вся сумма, которую заплатил человек."
    )
    await show(call, text, kb.back("menu:admin"))


@router.callback_query(F.data == "adm:promo")
async def adm_promo(call: CallbackQuery) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    city = await db.get_setting("city") or "городе"
    await call.answer()
    await call.message.answer(content.promo(link(), city))


@router.callback_query(F.data == "adm:cast")
async def adm_cast(call: CallbackQuery, state: FSMContext) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    await state.set_state(Broadcast.text)
    await call.answer()
    await call.message.answer("Текст рассылки. Уйдёт всем, кто нажимал /start и не блокировал бота.")


@router.message(Broadcast.text, F.text, ~F.text.startswith("/"))
async def cast_text(message: Message, state: FSMContext) -> None:
    await state.update_data(text=message.text.strip()[:1000])
    await message.answer("Отправить это всем?", reply_markup=kb.confirm_cast())


@router.callback_query(Broadcast.text, F.data == "cast:yes")
async def cast_go(call: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()
    await call.answer("Отправляю")
    sent = 0
    blocked = 0
    for user_id in await db.all_user_ids():
        try:
            await bot.send_message(user_id, e(data["text"]))
            sent += 1
        except TelegramForbiddenError:
            await db.set_blocked(user_id)
            blocked += 1
        except Exception:
            log.exception("broadcast")
        await asyncio.sleep(0.05)
    await call.message.answer(f"Ушло: {sent}. Не дошло, бот заблокирован: {blocked}.", reply_markup=kb.admin_menu())


@router.callback_query(F.data == "adm:refunds")
async def adm_refunds(call: CallbackQuery) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    orders = await db.recent_charges(8)
    if not orders:
        await show(call, "Оплат ещё не было.", kb.back("menu:admin"))
        return
    lines = [f"#{o['id']} user {o['user_id']} · {stars(o['amount'])} · {e(o['kind'])}" for o in orders]
    await show(call, "Последние оплаты. Возврат уходит человеку звёздами.\n" + "\n".join(lines), kb.refunds_kb(orders))


@router.callback_query(F.data.startswith("refund:"))
async def do_refund(call: CallbackQuery, bot: Bot) -> None:
    if not await db.is_admin(call.from_user.id):
        return
    order = await db.get_order(int(call.data.split(":")[1]))
    if not order or order["status"] != "paid" or not order["charge_id"]:
        await call.answer("Уже нечего возвращать", show_alert=True)
        return
    try:
        await bot.refund_star_payment(user_id=order["user_id"], telegram_payment_charge_id=order["charge_id"])
    except Exception as exc:
        await call.answer("Не вышло", show_alert=True)
        await call.message.answer(f"Возврат не прошёл: {e(exc)}")
        return
    await db.mark_refunded(order["charge_id"])
    if order["kind"] == "ad" and order["ad_id"]:
        await db.set_ad_status(order["ad_id"], "hidden")
    try:
        await bot.send_message(order["user_id"], f"Вернул {stars(order['amount'])} по оплате #{order['id']}.")
    except Exception:
        pass
    await show(call, f"Вернул {stars(order['amount'])}.", kb.admin_menu())


async def setup_profile(bot: Bot) -> None:
    me = await bot.get_me()
    global BOT_USERNAME, BOT_ID
    BOT_USERNAME = me.username or "bot"
    BOT_ID = me.id
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Меню"),
            BotCommand(command="shop", description="Витрина"),
            BotCommand(command="board", description="Доска"),
            BotCommand(command="paysupport", description="Проблема с оплатой"),
            BotCommand(command="terms", description="Условия"),
            BotCommand(command="cancel", description="Отмена"),
        ]
    )
    try:
        await bot.set_my_short_description("Витрина и доска объявлений. Оплата звёздами.")
        await bot.set_my_description(
            "Покупка файлов за звёзды и платная доска объявлений. "
            "Смотреть объявления бесплатно. По вопросам оплаты: /paysupport."
        )
    except Exception:
        log.exception("profile")


async def main() -> None:
    load_env()
    if "--check" in sys.argv:
        os.environ["DB_PATH"] = os.path.join("data", "check.db")
        await db.init()
        pid = await db.add_product("digital", "Тест", "Описание товара для проверки", 10, "text", None, "текст")
        product = await db.get_product(pid)
        assert product["price"] == 10
        print("ok")
        return
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token or token == "сюда_токен":
        print("Нет токена. Скопируйте .env.example в .env и вставьте токен от @BotFather.")
        sys.exit(1)
    await db.init()
    raw = os.environ.get("ADMIN_IDS", "")
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if part.isdigit():
            await db.add_admin(int(part))
    bot = Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    await setup_profile(bot)
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    log.info("бот @%s запущен", BOT_USERNAME)
    await dp.start_polling(bot, allowed_updates=["message", "callback_query", "pre_checkout_query"])


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    asyncio.run(main())
