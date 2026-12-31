from datetime import datetime, timezone

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

CATEGORIES = [
    ("clothes", "Одежда"),
    ("home", "Дом"),
    ("services", "Услуги"),
    ("work", "Работа"),
    ("other", "Другое"),
]
CAT_NAME = dict(CATEGORIES)


def main_menu(admin: bool) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="Витрина", callback_data="menu:shop"),
            InlineKeyboardButton(text="Доска", callback_data="menu:board"),
        ],
        [
            InlineKeyboardButton(text="Мои покупки", callback_data="menu:buys"),
            InlineKeyboardButton(text="Мои объявления", callback_data="menu:ads"),
        ],
        [InlineKeyboardButton(text="Помощь", callback_data="menu:help")],
    ]
    if admin:
        rows.append([InlineKeyboardButton(text="Кабинет", callback_data="menu:admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back(data: str = "menu:main", text: str = "Назад") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=text, callback_data=data)]])


def shop_list(products: list[dict]) -> InlineKeyboardMarkup:
    rows = []
    for p in products[:20]:
        mark = "заявка" if p["kind"] == "lead" else f"{p['price']} зв."
        rows.append([InlineKeyboardButton(text=f"{p['title']} · {mark}", callback_data=f"prod:{p['id']}")])
    rows.append([InlineKeyboardButton(text="Назад", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_card(product: dict) -> InlineKeyboardMarkup:
    if product["kind"] == "lead":
        buy = InlineKeyboardButton(text="Оставить заявку", callback_data=f"lead:{product['id']}")
    else:
        buy = InlineKeyboardButton(text=f"Купить за {product['price']} звёзд", callback_data=f"buy:{product['id']}")
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [buy],
            [InlineKeyboardButton(text="К витрине", callback_data="menu:shop")],
        ]
    )


def board_menu() -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="Все объявления", callback_data="board:all:0")]]
    row = []
    for key, title in CATEGORIES:
        row.append(InlineKeyboardButton(text=title, callback_data=f"board:{key}:0"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="Разместить объявление", callback_data="ad:new")])
    rows.append([InlineKeyboardButton(text="Назад", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def ads_page(ads: list[dict], category: str, page: int, total: int, page_size: int) -> InlineKeyboardMarkup:
    rows = []
    for ad in ads:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        pin = "↑ " if (ad.get("pinned_until") or "") > now else ""
        rows.append([InlineKeyboardButton(text=f"{pin}{ad['title'][:40]}", callback_data=f"openad:{ad['id']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="Назад", callback_data=f"board:{category}:{page - 1}"))
    if (page + 1) * page_size < total:
        nav.append(InlineKeyboardButton(text="Дальше", callback_data=f"board:{category}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="К разделам", callback_data="menu:board")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def ad_card(ad_id: int, can_pin: bool, can_write: bool = True) -> InlineKeyboardMarkup:
    rows = []
    if can_write:
        rows.append([InlineKeyboardButton(text="Написать автору", callback_data=f"msg:{ad_id}")])
    if can_pin:
        rows.append([InlineKeyboardButton(text="Поднять в топ", callback_data=f"pin:{ad_id}")])
    rows.append([InlineKeyboardButton(text="К доске", callback_data="menu:board")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def category_choice() -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=title, callback_data=f"adcat:{key}")] for key, title in CATEGORIES]
    rows.append([InlineKeyboardButton(text="Отмена", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def skip_photo() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Без фото", callback_data="adphoto:skip")],
            [InlineKeyboardButton(text="Отмена", callback_data="menu:main")],
        ]
    )


def confirm_ad(price: int, free: bool) -> InlineKeyboardMarkup:
    pay = "Опубликовать" if free else f"Оплатить {price} звёзд"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=pay, callback_data="adpay:go")],
            [InlineKeyboardButton(text="Отмена", callback_data="menu:main")],
        ]
    )


def my_ads_kb(ads: list[dict]) -> InlineKeyboardMarkup:
    rows = []
    for ad in ads[:10]:
        if ad["status"] == "active":
            label = f"#{ad['id']} {ad['title'][:18]}"
            open_data = f"openad:{ad['id']}"
        else:
            label = f"#{ad['id']} {ad['status']}"
            open_data = "menu:ads"
        rows.append(
            [
                InlineKeyboardButton(text=label, callback_data=open_data),
                InlineKeyboardButton(text="Снять", callback_data=f"adhide:{ad['id']}"),
            ]
        )
    rows.append([InlineKeyboardButton(text="Назад", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def buys_kb(orders: list[dict], titles: dict[int, str]) -> InlineKeyboardMarkup:
    rows = []
    for order in orders:
        title = titles.get(order["product_id"], "Товар")
        rows.append([InlineKeyboardButton(text=f"Получить снова: {title[:28]}", callback_data=f"again:{order['id']}")])
    rows.append([InlineKeyboardButton(text="Назад", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Добавить товар", callback_data="adm:add"),
                InlineKeyboardButton(text="Товары", callback_data="adm:goods"),
            ],
            [
                InlineKeyboardButton(text="Стартовые товары", callback_data="adm:starters"),
                InlineKeyboardButton(text="Заявка-пример", callback_data="adm:leadex"),
            ],
            [
                InlineKeyboardButton(text="Своё объявление", callback_data="adm:freead"),
                InlineKeyboardButton(text="Цены", callback_data="adm:prices"),
            ],
            [
                InlineKeyboardButton(text="Статистика", callback_data="adm:stats"),
                InlineKeyboardButton(text="Баланс", callback_data="adm:balance"),
            ],
            [
                InlineKeyboardButton(text="Город и контакты", callback_data="adm:profile"),
                InlineKeyboardButton(text="Текст для чатов", callback_data="adm:promo"),
            ],
            [
                InlineKeyboardButton(text="Рассылка", callback_data="adm:cast"),
                InlineKeyboardButton(text="Возвраты", callback_data="adm:refunds"),
            ],
            [InlineKeyboardButton(text="В меню", callback_data="menu:main")],
        ]
    )


def goods_admin(products: list[dict]) -> InlineKeyboardMarkup:
    rows = []
    for p in products[:15]:
        mark = "вкл" if p["active"] else "выкл"
        rows.append(
            [
                InlineKeyboardButton(text=f"{p['title'][:22]} · {mark}", callback_data=f"padm:{p['id']}"),
            ]
        )
    rows.append([InlineKeyboardButton(text="Назад", callback_data="menu:admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_admin(product: dict) -> InlineKeyboardMarkup:
    toggle = "Скрыть" if product["active"] else "Показать"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=toggle, callback_data=f"ptoggle:{product['id']}")],
            [InlineKeyboardButton(text="Удалить", callback_data=f"pdel:{product['id']}")],
            [InlineKeyboardButton(text="К товарам", callback_data="adm:goods")],
        ]
    )


def add_kind() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Файл за звёзды", callback_data="addkind:digital")],
            [InlineKeyboardButton(text="Заявка без предоплаты", callback_data="addkind:lead")],
            [InlineKeyboardButton(text="Отмена", callback_data="menu:admin")],
        ]
    )


def price_menu(ad_price: int, pin_price: int, ad_days: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"Объявление: {ad_price}", callback_data="price:ad")],
            [InlineKeyboardButton(text=f"Поднятие: {pin_price}", callback_data="price:pin")],
            [InlineKeyboardButton(text=f"Срок объявления: {ad_days} дн.", callback_data="price:days")],
            [InlineKeyboardButton(text="Назад", callback_data="menu:admin")],
        ]
    )


def presets(kind: str, values: list[int]) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=str(v), callback_data=f"set:{kind}:{v}")] for v in values]
    rows.append([InlineKeyboardButton(text="Своё число", callback_data=f"set:{kind}:custom")])
    rows.append([InlineKeyboardButton(text="Назад", callback_data="adm:prices")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def confirm_cast() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Отправить всем", callback_data="cast:yes")],
            [InlineKeyboardButton(text="Отмена", callback_data="menu:admin")],
        ]
    )


def refunds_kb(orders: list[dict]) -> InlineKeyboardMarkup:
    rows = []
    for order in orders:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"#{order['id']} {order['amount']} зв. вернуть",
                    callback_data=f"refund:{order['id']}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="Назад", callback_data="menu:admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Город", callback_data="profile:city")],
            [InlineKeyboardButton(text="Адрес и телефон", callback_data="profile:shop")],
            [InlineKeyboardButton(text="Назад", callback_data="menu:admin")],
        ]
    )


def reply_kb(user_id: int, ad_id: int) -> InlineKeyboardMarkup:
      return InlineKeyboardMarkup(
          inline_keyboard=[[InlineKeyboardButton(text="Ответить", callback_data=f"reply:{user_id}:{ad_id}")]]
      )


def no_file() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Без файла, отдать текст", callback_data="addfile:text")],
            [InlineKeyboardButton(text="Отмена", callback_data="menu:admin")],
        ]
    )
