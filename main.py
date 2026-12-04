import asyncio
import logging
from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, ErrorEvent, Message

from config import ADMIN_IDS, BOT_TOKEN
from database import (
    add_product,
    delete_product,
    get_all_settings,
    get_product,
    get_setting,
    init_db,
    list_products,
    set_setting,
    update_product_price,
)
from keyboards import (
    admin_asset_kb,
    admin_cancel_kb,
    admin_menu_kb,
    admin_payments_kb,
    admin_product_manage_kb,
    back_to_main_kb,
    invoice_kb,
    main_menu_kb,
    product_detail_kb,
    products_list_kb,
    profile_menu_kb,
    ton_back_kb,
    ton_menu_kb,
)
from payments import PaymentError, check_cryptobot_invoice, create_cryptobot_invoice

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

router = Router()


class ShopStates(StatesGroup):
    ton_buy_amount = State()
    ton_sell_amount = State()
    admin_add_cat = State()
    admin_add_name = State()
    admin_add_price = State()
    admin_add_desc = State()
    admin_edit_price = State()
    admin_set_rate = State()
    admin_set_reqs = State()
    admin_set_token = State()
    admin_set_provider = State()


def is_admin(user_id: int | None) -> bool:
    return bool(user_id and user_id in ADMIN_IDS)


def parse_positive_float(text: str) -> float | None:
    cleaned = text.strip().replace(",", ".")
    try:
        val = float(cleaned)
    except ValueError:
        return None
    if val <= 0 or val != val or val == float("inf"):
        return None
    return val


async def safe_edit_or_send(
    event: Message | CallbackQuery,
    text: str,
    reply_markup: Any = None,
) -> None:
    try:
        if isinstance(event, CallbackQuery) and event.message:
            await event.message.edit_text(
                text, reply_markup=reply_markup, disable_web_page_preview=True
            )
            await event.answer()
            return
        if isinstance(event, Message):
            await event.answer(
                text, reply_markup=reply_markup, disable_web_page_preview=True
            )
    except TelegramAPIError as exc:
        logger.warning("edit_text fallback to answer: %s", exc)
        target = event.message if isinstance(event, CallbackQuery) else event
        if target:
            await target.answer(
                text, reply_markup=reply_markup, disable_web_page_preview=True
            )
        if isinstance(event, CallbackQuery):
            await event.answer()


def main_menu_text(user_id: int | None) -> str:
    rate = get_setting("ton_rate", "5.50")
    return (
        "🛍 <b>Цифровой магазин &amp; TON Exchange</b>\n\n"
        "<blockquote>💎 Актуальный курс TON: <b>"
        f"{rate} USDT</b></blockquote>\n\n"
        "Выберите нужный раздел в меню ниже:"
    )


# --- Главное меню и навигация ---


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else None
    await message.answer(
        main_menu_text(uid),
        reply_markup=main_menu_kb(is_admin(uid)),
    )


@router.callback_query(F.data == "main:menu")
async def cb_main_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    uid = callback.from_user.id if callback.from_user else None
    await safe_edit_or_send(
        callback,
        main_menu_text(uid),
        reply_markup=main_menu_kb(is_admin(uid)),
    )


# --- Каталог: Юзернеймы и Подарки ---


@router.callback_query(F.data.startswith("cat:"))
async def cb_category(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    category = callback.data.split(":", 1)[1]
    if category not in ("username", "gift"):
        await callback.answer("Неизвестная категория", show_alert=True)
        return

    title = "🛒 <b>Каталог юзернеймов</b>" if category == "username" else "🎁 <b>Каталог подарков</b>"
    products = list_products(category)
    if not products:
        await safe_edit_or_send(
            callback,
            f"{title}\n\n<blockquote>В этой категории пока нет товаров.</blockquote>",
            reply_markup=back_to_main_kb(),
        )
        return

    await safe_edit_or_send(
        callback,
        f"{title}\n\nВыберите позицию для просмотра деталей:",
        reply_markup=products_list_kb(category, products),
    )


@router.callback_query(F.data.startswith("prod:view:"))
async def cb_product_view(callback: CallbackQuery) -> None:
    raw_id = callback.data.split(":", 2)[2]
    if not raw_id.isdigit():
        await callback.answer("Ошибка товара", show_alert=True)
        return

    product = get_product(int(raw_id))
    if not product:
        await callback.answer("Товар не найден или удалён", show_alert=True)
        return

    cat_label = "Юзернейм" if product["category"] == "username" else "Подарок"
    text = (
        f"✨ <b>{product['name']}</b>\n"
        f"📂 Категория: <b>{cat_label}</b>\n"
        f"💰 Цена: <b>{product['price']} USDT</b>\n\n"
        f"<blockquote>{product['description']}</blockquote>"
    )
    await safe_edit_or_send(
        callback,
        text,
        reply_markup=product_detail_kb(product["id"], product["category"]),
    )


# --- Оформление заказа и проверка оплаты ---


@router.callback_query(F.data.startswith("order:buy:"))
async def cb_order_buy(callback: CallbackQuery) -> None:
    raw_id = callback.data.split(":", 2)[2]
    if not raw_id.isdigit():
        await callback.answer("Некорректный товар", show_alert=True)
        return

    product = get_product(int(raw_id))
    if not product:
        await callback.answer("Товар недоступен", show_alert=True)
        return

    settings = get_all_settings()
    payments_enabled = settings.get("payments_enabled", "1") == "1"
    provider = settings.get("payment_provider", "cryptobot").lower()
    token = settings.get("cryptobot_token", "").strip()
    asset = settings.get("payment_asset", "TON").strip().upper()
    reqs = settings.get("requisites", "Реквизиты не указаны")
    support = settings.get("support_contact", "@admin")

    if not payments_enabled:
        await safe_edit_or_send(
            callback,
            "⏸ <b>Приём платежей временно отключён</b>\n\n"
            f"Обратитесь в поддержку: <b>{support}</b>",
            reply_markup=product_detail_kb(product["id"], product["category"]),
        )
        return

    if provider == "cryptobot" and token:
        try:
            inv = await create_cryptobot_invoice(
                amount=float(product["price"]),
                description=f"Покупка: {product['name']} (#{product['id']})",
                payload=f"prod:{product['id']}:u:{callback.from_user.id}",
                asset=asset,
            )
            text = (
                "🧾 <b>Счёт сформирован (CryptoBot)</b>\n\n"
                f"📦 Товар: <b>{product['name']}</b>\n"
                f"💵 К оплате: <b>{inv['amount']} {inv['asset']}</b>\n"
                f"🆔 ID счёта: <code>{inv['invoice_id']}</code>\n\n"
                "<blockquote>Нажмите «Перейти к оплате», затем «Проверить оплату».</blockquote>"
            )
            await safe_edit_or_send(
                callback,
                text,
                reply_markup=invoice_kb(
                    pay_url=inv["pay_url"],
                    invoice_id=inv["invoice_id"],
                    back_cb=f"prod:view:{product['id']}",
                ),
            )
            return
        except PaymentError as exc:
            logger.error("CryptoBot invoice error: %s", exc)
            await safe_edit_or_send(
                callback,
                "⚠️ <b>Не удалось создать счёт через CryptoBot</b>\n"
                f"Причина: <code>{exc}</code>\n\n"
                "<b>Реквизиты для ручной оплаты:</b>\n"
                f"<blockquote>{reqs}</blockquote>\n"
                f"После оплаты отправьте чек администратору: <b>{support}</b>",
                reply_markup=product_detail_kb(product["id"], product["category"]),
            )
            return

    # Ручные реквизиты, если токен не задан или выбран иной способ
    text = (
        "💳 <b>Ручная оплата заказа</b>\n\n"
        f"📦 Товар: <b>{product['name']}</b>\n"
        f"💰 Сумма: <b>{product['price']} USDT</b> (или эквивалент)\n\n"
        "<b>Реквизиты для перевода:</b>\n"
        f"<blockquote>{reqs}</blockquote>\n\n"
        f"Для получения товара напишите в поддержку: <b>{support}</b>"
    )
    await safe_edit_or_send(
        callback,
        text,
        reply_markup=product_detail_kb(product["id"], product["category"]),
    )


@router.callback_query(F.data.startswith("pay:check:"))
async def cb_check_payment(callback: CallbackQuery) -> None:
    invoice_id = callback.data.split(":", 2)[2].strip()
    try:
        info = await check_cryptobot_invoice(invoice_id)
    except PaymentError as exc:
        await callback.answer(f"Ошибка проверки: {exc}", show_alert=True)
        return

    status = info["status"]
    if status == "paid":
        support = get_setting("support_contact", "@admin")
        await safe_edit_or_send(
            callback,
            "✅ <b>Оплата подтверждена!</b>\n\n"
            f"🆔 Счёт: <code>{invoice_id}</code>\n"
            f"💰 Сумма: <b>{info['amount']} {info['asset']}</b>\n\n"
            f"<blockquote>Свяжитесь с поддержкой (<b>{support}</b>) и укажите ID счёта для передачи товара.</blockquote>",
            reply_markup=back_to_main_kb(),
        )
    elif status == "active":
        await callback.answer("⏳ Платёж ещё не поступил. Попробуйте через пару секунд.", show_alert=True)
    elif status == "expired":
        await callback.answer("⌛ Срок действия счёта истёк. Создайте новый заказ.", show_alert=True)
    else:
        await callback.answer(f"Статус счёта: {status}", show_alert=True)


# --- Логика TON (Купить / Продать) ---


@router.callback_query(F.data == "ton:menu")
async def cb_ton_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    rate = get_setting("ton_rate", "5.50")
    reqs = get_setting("requisites", "Не указаны")
    text = (
        "💎 <b>Обмен Toncoin (TON)</b>\n\n"
        f"📊 Текущий курс: <b>1 TON = {rate} USDT</b>\n\n"
        "<b>Реквизиты сервиса:</b>\n"
        f"<blockquote>{reqs}</blockquote>\n\n"
        "Выберите действие:"
    )
    await safe_edit_or_send(callback, text, reply_markup=ton_menu_kb())


@router.callback_query(F.data == "ton:buy")
async def cb_ton_buy(callback: CallbackQuery, state: FSMContext) -> None:
    rate = get_setting("ton_rate", "5.50")
    await state.set_state(ShopStates.ton_buy_amount)
    await safe_edit_or_send(
        callback,
        "📈 <b>Покупка TON</b>\n\n"
        f"Текущий курс: <b>1 TON = {rate} USDT</b>\n\n"
        "<blockquote>Введите количество <b>TON</b>, которое хотите купить (например: <code>10</code> или <code>2.5</code>):</blockquote>",
        reply_markup=ton_back_kb(),
    )


@router.message(ShopStates.ton_buy_amount)
async def msg_ton_buy_amount(message: Message, state: FSMContext) -> None:
    ton_amount = parse_positive_float(message.text or "")
    if not ton_amount:
        await message.answer(
            "❌ Введите корректное положительное число (например, <code>5</code>):",
            reply_markup=ton_back_kb(),
        )
        return

    rate = parse_positive_float(get_setting("ton_rate", "5.50")) or 5.5
    total_usdt = round(ton_amount * rate, 4)
    await state.clear()

    payments_enabled = get_setting("payments_enabled", "1") == "1"
    provider = get_setting("payment_provider", "cryptobot").lower()
    token = get_setting("cryptobot_token", "").strip()
    asset = get_setting("payment_asset", "USDT").strip().upper()
    reqs = get_setting("requisites", "Не указаны")
    support = get_setting("support_contact", "@admin")

    if payments_enabled and provider == "cryptobot" and token:
        try:
            inv = await create_cryptobot_invoice(
                amount=total_usdt,
                description=f"Покупка {ton_amount} TON по курсу {rate}",
                payload=f"ton_buy:{ton_amount}:u:{message.from_user.id if message.from_user else 0}",
                asset=asset,
            )
            await message.answer(
                "🧾 <b>Счёт на покупку TON сформирован</b>\n\n"
                f"💎 Объём: <b>{ton_amount} TON</b>\n"
                f"📊 Курс: <b>{rate} USDT</b>\n"
                f"💵 К оплате: <b>{inv['amount']} {inv['asset']}</b>\n"
                f"🆔 ID счёта: <code>{inv['invoice_id']}</code>\n\n"
                "<blockquote>Оплатите счёт по кнопке ниже и нажмите «Проверить оплату».</blockquote>",
                reply_markup=invoice_kb(
                    pay_url=inv["pay_url"],
                    invoice_id=inv["invoice_id"],
                    back_cb="ton:menu",
                ),
            )
            return
        except PaymentError as exc:
            logger.error("CryptoBot TON buy error: %s", exc)

    await message.answer(
        "💳 <b>Инструкция по покупке TON</b>\n\n"
        f"💎 Объём: <b>{ton_amount} TON</b>\n"
        f"📊 Курс: <b>{rate} USDT</b>\n"
        f"💵 Сумма к переводу: <b>{total_usdt} USDT</b>\n\n"
        "<b>Реквизиты для оплаты:</b>\n"
        f"<blockquote>{reqs}</blockquote>\n\n"
        f"После перевода отправьте хеш/скриншот и ваш TON-адрес в поддержку: <b>{support}</b>",
        reply_markup=ton_back_kb(),
    )


@router.callback_query(F.data == "ton:sell")
async def cb_ton_sell(callback: CallbackQuery, state: FSMContext) -> None:
    rate = get_setting("ton_rate", "5.50")
    await state.set_state(ShopStates.ton_sell_amount)
    await safe_edit_or_send(
        callback,
        "📉 <b>Продажа TON</b>\n\n"
        f"Текущий курс: <b>1 TON = {rate} USDT</b>\n\n"
        "<blockquote>Введите количество <b>TON</b>, которое хотите продать:</blockquote>",
        reply_markup=ton_back_kb(),
    )


@router.message(ShopStates.ton_sell_amount)
async def msg_ton_sell_amount(message: Message, state: FSMContext) -> None:
    ton_amount = parse_positive_float(message.text or "")
    if not ton_amount:
        await message.answer(
            "❌ Введите корректное положительное число:",
            reply_markup=ton_back_kb(),
        )
        return

    rate = parse_positive_float(get_setting("ton_rate", "5.50")) or 5.5
    payout_usdt = round(ton_amount * rate, 4)
    reqs = get_setting("requisites", "Не указаны")
    support = get_setting("support_contact", "@admin")
    await state.clear()

    await message.answer(
        "📤 <b>Инструкция по продаже TON</b>\n\n"
        f"💎 Вы отдаёте: <b>{ton_amount} TON</b>\n"
        f"📊 Курс: <b>{rate} USDT</b>\n"
        f"💵 Вы получите: <b>~{payout_usdt} USDT</b>\n\n"
        "<b>1. Отправьте TON на адрес сервиса:</b>\n"
        f"<blockquote>{reqs}</blockquote>\n\n"
        f"<b>2. Напишите в поддержку ({support}):</b> укажите сумму, TXID/хеш транзакции и реквизиты для выплаты.",
        reply_markup=ton_back_kb(),
    )


# --- Профиль / Поддержка ---


@router.callback_query(F.data == "profile:menu")
async def cb_profile_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    user = callback.from_user
    support = get_setting("support_contact", "@admin")
    rate = get_setting("ton_rate", "5.50")
    username_str = f"@{user.username}" if user and user.username else "не указан"
    uid_str = str(user.id) if user else "—"

    text = (
        "👤 <b>Профиль и поддержка</b>\n\n"
        f"🆔 Telegram ID: <code>{uid_str}</code>\n"
        f"🔖 Юзернейм: <b>{username_str}</b>\n"
        f"💎 Текущий курс TON: <b>{rate} USDT</b>\n\n"
        "<blockquote>🛠 <b>Поддержка:</b> по вопросам заказов, юзернеймов, подарков и обмена TON пишите <b>"
        f"{support}</b>.</blockquote>"
    )
    await safe_edit_or_send(callback, text, reply_markup=profile_menu_kb())


# --- Админ-панель ---


@router.callback_query(F.data == "admin:menu")
async def cb_admin_menu(callback: CallbackQuery, state: FSMContext) -> None:
    uid = callback.from_user.id if callback.from_user else None
    if not is_admin(uid):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await state.clear()
    s = get_all_settings()
    pay_state = "ВКЛ" if s.get("payments_enabled", "1") == "1" else "ВЫКЛ"
    token_state = "задан" if s.get("cryptobot_token", "").strip() else "не задан"
    text = (
        "⚙️ <b>Админ-панель</b>\n\n"
        f"💱 Курс TON: <b>{s.get('ton_rate')} USDT</b>\n"
        f"💳 Платежи: <b>{pay_state}</b> ({s.get('payment_provider')} / {s.get('payment_asset')})\n"
        f"🔑 Токен CryptoBot: <b>{token_state}</b>"
    )
    await safe_edit_or_send(callback, text, reply_markup=admin_menu_kb())


# Добавление товара
@router.callback_query(F.data == "admin:add_prod")
async def cb_admin_add_prod(callback: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await state.set_state(ShopStates.admin_add_cat)
    await safe_edit_or_send(
        callback,
        "➕ <b>Добавление товара (шаг 1/4)</b>\n\n"
        "Введите категорию: <code>username</code> или <code>gift</code>",
        reply_markup=admin_cancel_kb(),
    )


@router.message(ShopStates.admin_add_cat)
async def msg_admin_add_cat(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        return
    cat = (message.text or "").strip().lower()
    if cat not in ("username", "gift"):
        await message.answer(
            "❌ Укажите строго <code>username</code> или <code>gift</code>:",
            reply_markup=admin_cancel_kb(),
        )
        return
    await state.update_data(category=cat)
    await state.set_state(ShopStates.admin_add_name)
    await message.answer(
        "➕ <b>Добавление товара (шаг 2/4)</b>\n\nВведите название товара (например: <code>@durov</code> или <code>Plush Pepe</code>):",
        reply_markup=admin_cancel_kb(),
    )


@router.message(ShopStates.admin_add_name)
async def msg_admin_add_name(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        return
    name = (message.text or "").strip()
    if not name or len(name) > 120:
        await message.answer("❌ Название должно быть от 1 до 120 символов:", reply_markup=admin_cancel_kb())
        return
    await state.update_data(name=name)
    await state.set_state(ShopStates.admin_add_price)
    await message.answer(
        "➕ <b>Добавление товара (шаг 3/4)</b>\n\nВведите цену в USDT (например: <code>25</code> или <code>12.5</code>):",
        reply_markup=admin_cancel_kb(),
    )


@router.message(ShopStates.admin_add_price)
async def msg_admin_add_price(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        return
    price = parse_positive_float(message.text or "")
    if not price:
        await message.answer("❌ Введите корректную положительную цену:", reply_markup=admin_cancel_kb())
        return
    await state.update_data(price=price)
    await state.set_state(ShopStates.admin_add_desc)
    await message.answer(
        "➕ <b>Добавление товара (шаг 4/4)</b>\n\nВведите описание товара:",
        reply_markup=admin_cancel_kb(),
    )


@router.message(ShopStates.admin_add_desc)
async def msg_admin_add_desc(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        return
    desc = (message.text or "").strip()
    if not desc:
        await message.answer("❌ Описание не может быть пустым:", reply_markup=admin_cancel_kb())
        return
    data = await state.get_data()
    prod_id = add_product(
        category=data["category"],
        name=data["name"],
        price=data["price"],
        description=desc,
    )
    await state.clear()
    await message.answer(
        f"✅ Товар <b>{data['name']}</b> (ID: <code>{prod_id}</code>) добавлен за <b>{data['price']} USDT</b>.",
        reply_markup=admin_menu_kb(),
    )


# Список товаров, изменение цены, удаление
@router.callback_query(F.data == "admin:list_prod")
async def cb_admin_list_prod(callback: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await state.clear()
    products = list_products()
    if not products:
        await safe_edit_or_send(
            callback,
            "📦 <b>Товары</b>\n\n<blockquote>Список товаров пуст.</blockquote>",
            reply_markup=admin_menu_kb(),
        )
        return

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    from aiogram.types import InlineKeyboardButton

    builder = InlineKeyboardBuilder()
    for p in products:
        icon = "🛒" if p["category"] == "username" else "🎁"
        builder.row(
            InlineKeyboardButton(
                text=f"{icon} #{p['id']} {p['name']} — {p['price']} USDT",
                callback_data=f"admin:prod:{p['id']}",
            )
        )
    builder.row(InlineKeyboardButton(text="⬅️ В админ-панель", callback_data="admin:menu"))
    await safe_edit_or_send(
        callback,
        "📦 <b>Управление товарами</b>\n\nВыберите товар:",
        reply_markup=builder.as_markup(),
    )


@router.callback_query(F.data.startswith("admin:prod:"))
async def cb_admin_prod_detail(callback: CallbackQuery) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    raw_id = callback.data.split(":", 2)[2]
    if not raw_id.isdigit():
        await callback.answer("Некорректный ID", show_alert=True)
        return
    p = get_product(int(raw_id))
    if not p:
        await callback.answer("Товар не найден", show_alert=True)
        return
    text = (
        f"📦 <b>Товар #{p['id']}</b>\n"
        f"Категория: <code>{p['category']}</code>\n"
        f"Название: <b>{p['name']}</b>\n"
        f"Цена: <b>{p['price']} USDT</b>\n\n"
        f"<blockquote>{p['description']}</blockquote>"
    )
    await safe_edit_or_send(callback, text, reply_markup=admin_product_manage_kb(p["id"]))


@router.callback_query(F.data.startswith("admin:edit_price:"))
async def cb_admin_edit_price(callback: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    raw_id = callback.data.split(":", 2)[2]
    if not raw_id.isdigit():
        return
    await state.update_data(edit_prod_id=int(raw_id))
    await state.set_state(ShopStates.admin_edit_price)
    await safe_edit_or_send(
        callback,
        "✏️ <b>Изменение цены</b>\n\nВведите новую цену в USDT:",
        reply_markup=admin_cancel_kb("admin:list_prod"),
    )


@router.message(ShopStates.admin_edit_price)
async def msg_admin_edit_price(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        return
    new_price = parse_positive_float(message.text or "")
    if not new_price:
        await message.answer("❌ Введите корректную положительную цену:", reply_markup=admin_cancel_kb("admin:list_prod"))
        return
    data = await state.get_data()
    prod_id = int(data["edit_prod_id"])
    update_product_price(prod_id, new_price)
    await state.clear()
    await message.answer(
        f"✅ Цена товара #{prod_id} обновлена до <b>{new_price} USDT</b>.",
        reply_markup=admin_menu_kb(),
    )


@router.callback_query(F.data.startswith("admin:del_prod:"))
async def cb_admin_del_prod(callback: CallbackQuery) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    raw_id = callback.data.split(":", 2)[2]
    if raw_id.isdigit():
        delete_product(int(raw_id))
    await cb_admin_list_prod(callback, FSMContext)


# Курс TON и реквизиты
@router.callback_query(F.data == "admin:ton_reqs")
async def cb_admin_ton_reqs(callback: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await state.set_state(ShopStates.admin_set_rate)
    rate = get_setting("ton_rate", "5.50")
    reqs = get_setting("requisites", "Не указаны")
    await safe_edit_or_send(
        callback,
        "💱 <b>Курс TON и реквизиты</b>\n\n"
        f"Текущий курс: <b>{rate} USDT</b>\n"
        f"Текущие реквизиты:\n<blockquote>{reqs}</blockquote>\n\n"
        "Введите новый курс TON в USDT (например: <code>6.10</code>):",
        reply_markup=admin_cancel_kb(),
    )


@router.message(ShopStates.admin_set_rate)
async def msg_admin_set_rate(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        return
    rate = parse_positive_float(message.text or "")
    if not rate:
        await message.answer("❌ Введите корректное число для курса:", reply_markup=admin_cancel_kb())
        return
    set_setting("ton_rate", f"{rate:.4f}".rstrip("0").rstrip("."))
    await state.set_state(ShopStates.admin_set_reqs)
    await message.answer(
        f"✅ Курс сохранён: <b>{rate} USDT</b>.\n\n"
        "Теперь введите новые реквизиты для приёма платежей/TON:",
        reply_markup=admin_cancel_kb(),
    )


@router.message(ShopStates.admin_set_reqs)
async def msg_admin_set_reqs(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        return
    reqs = (message.text or "").strip()
    if not reqs:
        await message.answer("❌ Реквизиты не могут быть пустыми:", reply_markup=admin_cancel_kb())
        return
    set_setting("requisites", reqs)
    await state.clear()
    await message.answer(
        "✅ Реквизиты обновлены:\n"
        f"<blockquote>{reqs}</blockquote>",
        reply_markup=admin_menu_kb(),
    )


# Раздел «Платежи»
def payments_panel_text() -> str:
    s = get_all_settings()
    enabled = "🟢 Включён" if s.get("payments_enabled", "1") == "1" else "🔴 Выключён"
    token = s.get("cryptobot_token", "").strip()
    masked_token = f"{token[:6]}...{token[-4:]}" if len(token) > 10 else ("задан" if token else "не задан")
    return (
        "💳 <b>Настройки платежей</b>\n\n"
        f"• Статус приёма: <b>{enabled}</b>\n"
        f"• Платёжный шлюз: <code>{s.get('payment_provider', 'cryptobot')}</code>\n"
        f"• Валюта счетов: <b>{s.get('payment_asset', 'TON')}</b>\n"
        f"• Токен CryptoBot: <code>{masked_token}</code>"
    )


@router.callback_query(F.data == "admin:payments")
async def cb_admin_payments(callback: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await state.clear()
    enabled = get_setting("payments_enabled", "1") == "1"
    asset = get_setting("payment_asset", "TON")
    await safe_edit_or_send(
        callback,
        payments_panel_text(),
        reply_markup=admin_payments_kb(enabled, asset),
    )


@router.callback_query(F.data == "admin:pay_toggle")
async def cb_admin_pay_toggle(callback: CallbackQuery) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    current = get_setting("payments_enabled", "1") == "1"
    new_val = "0" if current else "1"
    set_setting("payments_enabled", new_val)
    asset = get_setting("payment_asset", "TON")
    await safe_edit_or_send(
        callback,
        payments_panel_text(),
        reply_markup=admin_payments_kb(new_val == "1", asset),
    )


@router.callback_query(F.data == "admin:pay_token")
async def cb_admin_pay_token(callback: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await state.set_state(ShopStates.admin_set_token)
    await safe_edit_or_send(
        callback,
        "🔑 <b>Токен CryptoBot (CryptoPay API)</b>\n\n"
        "Отправьте API-токен из <code>@CryptoBot</code> / <code>@CryptoTestnetBot</code> (или <code>-</code> для очистки):",
        reply_markup=admin_cancel_kb("admin:payments"),
    )


@router.message(ShopStates.admin_set_token)
async def msg_admin_set_token(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        return
    raw = (message.text or "").strip()
    token_val = "" if raw == "-" else raw
    set_setting("cryptobot_token", token_val)
    set_setting("payment_provider", "cryptobot")
    await state.clear()
    await message.answer(
        "✅ Токен CryptoBot сохранён в базе данных.",
        reply_markup=admin_payments_kb(
            get_setting("payments_enabled", "1") == "1",
            get_setting("payment_asset", "TON"),
        ),
    )


@router.callback_query(F.data == "admin:pay_provider")
async def cb_admin_pay_provider(callback: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await state.set_state(ShopStates.admin_set_provider)
    await safe_edit_or_send(
        callback,
        "🌐 <b>Платёжный шлюз</b>\n\n"
        "Введите название или URL/идентификатор платёжной системы (например: <code>cryptobot</code> или <code>manual</code>):",
        reply_markup=admin_cancel_kb("admin:payments"),
    )


@router.message(ShopStates.admin_set_provider)
async def msg_admin_set_provider(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        return
    provider = (message.text or "").strip()
    if not provider:
        await message.answer("❌ Значение не может быть пустым:", reply_markup=admin_cancel_kb("admin:payments"))
        return
    set_setting("payment_provider", provider)
    await state.clear()
    await message.answer(
        f"✅ Платёжный шлюз обновлён: <code>{provider}</code>",
        reply_markup=admin_payments_kb(
            get_setting("payments_enabled", "1") == "1",
            get_setting("payment_asset", "TON"),
        ),
    )


@router.callback_query(F.data == "admin:pay_asset_menu")
async def cb_admin_pay_asset_menu(callback: CallbackQuery) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    await safe_edit_or_send(
        callback,
        "💱 <b>Выберите валюту счетов:</b>",
        reply_markup=admin_asset_kb(),
    )


@router.callback_query(F.data.startswith("admin:set_asset:"))
async def cb_admin_set_asset(callback: CallbackQuery) -> None:
    if not is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("⛔ Доступ запрещён", show_alert=True)
        return
    asset = callback.data.split(":", 2)[2].upper()
    if asset not in ("TON", "USDT", "BTC"):
        await callback.answer("Неподдерживаемая валюта", show_alert=True)
        return
    set_setting("payment_asset", asset)
    await safe_edit_or_send(
        callback,
        payments_panel_text(),
        reply_markup=admin_payments_kb(get_setting("payments_enabled", "1") == "1", asset),
    )


# --- Глобальный обработчик ошибок ---


@router.error()
async def on_error(event: ErrorEvent) -> None:
    logger.exception("Unhandled error in dispatcher: %s", event.exception)
    try:
        if event.update.callback_query:
            await event.update.callback_query.answer(
                "Произошла ошибка. Попробуйте ещё раз.", show_alert=True
            )
        elif event.update.message:
            await event.update.message.answer(
                "⚠️ Произошла временная ошибка. Попробуйте повторить действие."
            )
    except TelegramAPIError:
        pass


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN в файле .env")
    if not ADMIN_IDS:
        logger.warning("ADMIN_IDS пуст — админ-панель будет недоступна никому.")

    init_db()

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(router)

    logger.info("Bot started polling...")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped.")