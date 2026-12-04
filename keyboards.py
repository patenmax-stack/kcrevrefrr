from typing import Any
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def main_menu_kb(is_admin: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🛒 Купить Юзернейм", callback_data="cat:username"),
        InlineKeyboardButton(text="🎁 Купить Подарок", callback_data="cat:gift"),
    )
    builder.row(InlineKeyboardButton(text="💎 TON (Купить / Продать)", callback_data="ton:menu"))
    builder.row(InlineKeyboardButton(text="👤 Профиль / Поддержка", callback_data="profile:menu"))
    if is_admin:
        builder.row(InlineKeyboardButton(text="⚙️ Админ-панель", callback_data="admin:menu"))
    return builder.as_markup()


def back_to_main_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⬅️ В главное меню", callback_data="main:menu"))
    return builder.as_markup()


def products_list_kb(category: str, products: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for p in products:
        builder.row(
            InlineKeyboardButton(
                text=f"{p['name']} — {p['price']} USDT",
                callback_data=f"prod:view:{p['id']}",
            )
        )
    builder.row(InlineKeyboardButton(text="⬅️ В главное меню", callback_data="main:menu"))
    return builder.as_markup()


def product_detail_kb(product_id: int, category: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="💳 Оплатить заказ", callback_data=f"order:buy:{product_id}")
    )
    builder.row(InlineKeyboardButton(text="⬅️ Назад к списку", callback_data=f"cat:{category}"))
    return builder.as_markup()


def invoice_kb(pay_url: str, invoice_id: str, back_cb: str = "main:menu") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔗 Перейти к оплате", url=pay_url))
    builder.row(
        InlineKeyboardButton(
            text="🔄 Проверить оплату", callback_data=f"pay:check:{invoice_id}"
        )
    )
    builder.row(InlineKeyboardButton(text="⬅️ Назад", callback_data=back_cb))
    return builder.as_markup()


def ton_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📈 Купить TON", callback_data="ton:buy"),
        InlineKeyboardButton(text="📉 Продать TON", callback_data="ton:sell"),
    )
    builder.row(InlineKeyboardButton(text="⬅️ В главное меню", callback_data="main:menu"))
    return builder.as_markup()


def ton_back_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⬅️ Назад в TON", callback_data="ton:menu"))
    return builder.as_markup()


def profile_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⬅️ В главное меню", callback_data="main:menu"))
    return builder.as_markup()


def admin_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="➕ Добавить товар", callback_data="admin:add_prod"),
        InlineKeyboardButton(text="📦 Товары и цены", callback_data="admin:list_prod"),
    )
    builder.row(
        InlineKeyboardButton(text="💱 Курс TON и реквизиты", callback_data="admin:ton_reqs"),
        InlineKeyboardButton(text="💳 Платежи", callback_data="admin:payments"),
    )
    builder.row(InlineKeyboardButton(text="⬅️ В главное меню", callback_data="main:menu"))
    return builder.as_markup()


def admin_product_manage_kb(product_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✏️ Изменить цену", callback_data=f"admin:edit_price:{product_id}"),
        InlineKeyboardButton(text="🗑 Удалить", callback_data=f"admin:del_prod:{product_id}"),
    )
    builder.row(InlineKeyboardButton(text="⬅️ К списку товаров", callback_data="admin:list_prod"))
    return builder.as_markup()


def admin_payments_kb(payments_enabled: bool, asset: str) -> InlineKeyboardMarkup:
    status_text = "🟢 Приём включён" if payments_enabled else "🔴 Приём выключён"
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text=f"Статус: {status_text}", callback_data="admin:pay_toggle")
    )
    builder.row(
        InlineKeyboardButton(text="🔑 Токен CryptoBot", callback_data="admin:pay_token"),
        InlineKeyboardButton(text="🌐 Платёжный шлюз", callback_data="admin:pay_provider"),
    )
    builder.row(
        InlineKeyboardButton(
            text=f"Валюта: {asset} (сменить)", callback_data="admin:pay_asset_menu"
        )
    )
    builder.row(InlineKeyboardButton(text="⬅️ В админ-панель", callback_data="admin:menu"))
    return builder.as_markup()


def admin_asset_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="TON", callback_data="admin:set_asset:TON"),
        InlineKeyboardButton(text="USDT", callback_data="admin:set_asset:USDT"),
        InlineKeyboardButton(text="BTC", callback_data="admin:set_asset:BTC"),
    )
    builder.row(InlineKeyboardButton(text="⬅️ Назад в Платежи", callback_data="admin:payments"))
    return builder.as_markup()


def admin_cancel_kb(back_cb: str = "admin:menu") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=back_cb))
    return builder.as_markup()