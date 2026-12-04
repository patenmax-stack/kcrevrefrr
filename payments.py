from typing import Any, Optional
import aiohttp
from config import CRYPTOBOT_API_URL
from database import get_setting


class PaymentError(Exception):
    pass


async def create_cryptobot_invoice(
    amount: float,
    description: str,
    payload: str,
    asset: Optional[str] = None,
) -> dict[str, Any]:
    token = get_setting("cryptobot_token", "").strip()
    if not token:
        raise PaymentError("????? CryptoBot ?? ????? ? ?????-??????.")

    currency = (asset or get_setting("payment_asset", "TON")).strip().upper()
    url = f"{CRYPTOBOT_API_URL}/createInvoice"
    headers = {"Crypto-Pay-API-Token": token}
    data = {
        "asset": currency,
        "amount": f"{amount:.4f}".rstrip("0").rstrip("."),
        "description": description[:1024],
        "payload": payload[:4096],
    }

    timeout = aiohttp.ClientTimeout(total=15)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, headers=headers, json=data) as resp:
                body = await resp.json(content_type=None)
    except aiohttp.ClientError as exc:
        raise PaymentError(f"?????? ???? ??? ????????? ? CryptoBot: {exc}") from exc
    except Exception as exc:
        raise PaymentError(f"???????????? ????? CryptoBot: {exc}") from exc

    if not isinstance(body, dict) or not body.get("ok"):
        err_info = body.get("error") if isinstance(body, dict) else body
        raise PaymentError(f"CryptoBot ???????? ??????: {err_info}")

    result = body.get("result") or {}
    invoice_id = result.get("invoice_id")
    pay_url = result.get("bot_invoice_url") or result.get("pay_url")
    if not invoice_id or not pay_url:
        raise PaymentError("CryptoBot ?? ?????? invoice_id ??? ?????? ?? ??????.")

    return {
        "invoice_id": str(invoice_id),
        "pay_url": str(pay_url),
        "amount": str(result.get("amount", data["amount"])),
        "asset": str(result.get("asset", currency)),
        "status": str(result.get("status", "active")),
    }


async def check_cryptobot_invoice(invoice_id: str) -> dict[str, Any]:
    token = get_setting("cryptobot_token", "").strip()
    if not token:
        raise PaymentError("????? CryptoBot ?? ?????.")

    url = f"{CRYPTOBOT_API_URL}/getInvoices"
    headers = {"Crypto-Pay-API-Token": token}
    params = {"invoice_ids": str(invoice_id)}

    timeout = aiohttp.ClientTimeout(total=15)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, headers=headers, params=params) as resp:
                body = await resp.json(content_type=None)
    except aiohttp.ClientError as exc:
        raise PaymentError(f"?????? ???? ??? ???????? ?????: {exc}") from exc
    except Exception as exc:
        raise PaymentError(f"?????? ??????? ?????? CryptoBot: {exc}") from exc

    if not isinstance(body, dict) or not body.get("ok"):
        err_info = body.get("error") if isinstance(body, dict) else body
        raise PaymentError(f"?? ??????? ????????? ????: {err_info}")

    items = (body.get("result") or {}).get("items") or []
    if not items:
        raise PaymentError("???? ? ????????? ID ?? ??????.")

    item = items[0]
    return {
        "invoice_id": str(item.get("invoice_id")),
        "status": str(item.get("status", "unknown")),  # active, paid, expired
        "amount": str(item.get("amount", "")),
        "asset": str(item.get("asset", "")),
        "payload": str(item.get("payload", "")),
    }