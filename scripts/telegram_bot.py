"""Sends ESCALATE requests to Telegram with Approve/Reject buttons."""
import os
import time
from contextlib import closing

import httpx

from app.config import load_policy
from app.db import connect
from app.service import pending, resolve


def handle(conn, callback, chat_id, policy):
    if str(callback["from"]["id"]) != chat_id:
        return "NOT_ALLOWED"
    action, _, key = callback["data"].partition(":")
    for row in pending(conn):
        if row["payload_hash"][:32] == key and action in ("yes", "no"):
            return resolve(conn, row["request_id"], action == "yes", policy)
    return "NOT_PENDING"


def main():
    token, chat_id = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    base = f"https://api.telegram.org/bot{token}/"
    policy, sent, offset = load_policy(), set(), 0

    def call(method, **body):
        reply = httpx.post(base + method, json=body, timeout=30).json()
        if not reply["ok"]:
            raise RuntimeError(reply.get("description"))
        return reply["result"]

    print("Bot running. Ctrl+C to stop.")
    while True:
        try:
            with closing(connect()) as conn:
                for r in pending(conn):
                    if r["request_id"] in sent:
                        continue
                    key = r["payload_hash"][:32]
                    call("sendMessage", chat_id=chat_id,
                         text=f"Approve Rs {r['amount_paise'] / 100:,.2f} to {r['payee_id']} "
                              f"for {r['invoice_id']}?\nReason: {r['rule']}",
                         reply_markup={"inline_keyboard": [[
                             {"text": "Approve", "callback_data": f"yes:{key}"},
                             {"text": "Reject", "callback_data": f"no:{key}"}]]})
                    sent.add(r["request_id"])
                for u in call("getUpdates", offset=offset, timeout=5):
                    offset = u["update_id"] + 1
                    if cb := u.get("callback_query"):
                        result = handle(conn, cb, chat_id, policy)
                        call("answerCallbackQuery", callback_query_id=cb["id"], text=result)
                        call("sendMessage", chat_id=chat_id, text=result)
        except (httpx.HTTPError, RuntimeError) as e:
            print("Telegram problem:", type(e).__name__)  # never print the URL: it holds the token
            time.sleep(5)


if __name__ == "__main__":
    main()
