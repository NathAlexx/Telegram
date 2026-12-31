#!/usr/bin/env python3
"""Minimal Telegram Bot API helper for a private Telegram bot.

The bot token never appears here. dynamic_credentials returns an hsurr:
surrogate that Muse swaps for the real token only on the approved
https://api.telegram.org request. Never print the request URL.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import dynamic_credential_entry, ensure_allowed_url  # noqa: E402

CONNECTION = "custom.telegram-bot"
ALLOWED_HOSTS = ["api.telegram.org"]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def call(method, payload=None, timeout=30):
    # Keep the surrogate's "hsurr:" prefix literal in the path. The stock
    # url_with_surrogate_path_segment percent-encodes the colon, which can
    # hide the surrogate from the egress swap and leave Telegram with a
    # literal placeholder token (HTTP 404).
    import urllib.parse

    entry = dynamic_credential_entry(CONNECTION)
    surrogate = urllib.parse.quote(str(entry["surrogate"]).strip(), safe=":")
    url = f"https://api.telegram.org/bot{surrogate}/{method}"
    ensure_allowed_url(url, ALLOWED_HOSTS)
    data = json.dumps(payload or {}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            parsed = json.loads(exc.read().decode("utf-8"))
            detail = parsed.get("description", "")
        except Exception:
            pass
        raise RuntimeError(f"Telegram API HTTP {exc.code}: {detail or 'sem detalhe'}")
    if not body.get("ok"):
        raise RuntimeError(
            f"Telegram API erro {body.get('error_code')}: {body.get('description', 'sem detalhe')}"
        )
    return body.get("result")


def cmd_get_me(_args):
    me = call("getMe")
    print(json.dumps({
        "ok": True,
        "username": me.get("username"),
        "first_name": me.get("first_name"),
        "can_join_groups": me.get("can_join_groups"),
        "can_read_all_group_messages": me.get("can_read_all_group_messages"),
        "supports_inline_queries": me.get("supports_inline_queries"),
    }, ensure_ascii=False))


def cmd_webhook_info(_args):
    import urllib.parse

    info = call("getWebhookInfo")
    url = info.get("url") or ""
    print(json.dumps({
        "ok": True,
        "webhook_active": bool(url),
        "webhook_host": urllib.parse.urlparse(url).hostname if url else None,
        "pending_update_count": info.get("pending_update_count"),
        "last_error_message": info.get("last_error_message"),
    }, ensure_ascii=False))


def cmd_delete_webhook(_args):
    result = call("deleteWebhook", {"drop_pending_updates": False})
    print(json.dumps({"ok": bool(result)}, ensure_ascii=False))


def cmd_get_updates(args):
    payload = {"timeout": args.timeout, "allowed_updates": ["message", "callback_query"]}
    if args.offset is not None:
        payload["offset"] = args.offset
    updates = call("getUpdates", payload, timeout=args.timeout + 15)
    summary = []
    for update in updates or []:
        item = {"update_id": update.get("update_id")}
        message = update.get("message")
        callback = update.get("callback_query")
        if message:
            item["type"] = "message"
            item["chat_id"] = (message.get("chat") or {}).get("id")
            item["chat_type"] = (message.get("chat") or {}).get("type")
            item["from_id"] = (message.get("from") or {}).get("id")
            item["message_id"] = message.get("message_id")
            item["text"] = message.get("text")
        elif callback:
            cb_message = callback.get("message") or {}
            item["type"] = "callback_query"
            item["callback_id"] = callback.get("id")
            item["chat_id"] = (cb_message.get("chat") or {}).get("id")
            item["chat_type"] = (cb_message.get("chat") or {}).get("type")
            item["from_id"] = (callback.get("from") or {}).get("id")
            item["message_id"] = cb_message.get("message_id")
            item["data"] = callback.get("data")
        else:
            item["type"] = "other"
        summary.append(item)
    print(json.dumps({"ok": True, "count": len(summary), "updates": summary}, ensure_ascii=False))


def cmd_send_message(args):
    payload = {"chat_id": args.chat_id, "text": args.text}
    if args.silent:
        payload["disable_notification"] = True
    if args.button:
        row = []
        for spec in args.button:
            label, _, data = spec.partition(":")
            if not label or not data:
                raise SystemExit("botão precisa ser 'Rótulo:callback_data'")
            row.append({"text": label, "callback_data": data})
        payload["reply_markup"] = {"inline_keyboard": [row]}
    result = call("sendMessage", payload)
    print(json.dumps({
        "ok": True,
        "message_id": result.get("message_id"),
        "chat_id": (result.get("chat") or {}).get("id"),
    }, ensure_ascii=False))


def cmd_answer_callback(args):
    payload = {"callback_query_id": args.callback_id}
    if args.text:
        payload["text"] = args.text
    call("answerCallbackQuery", payload)
    print(json.dumps({"ok": True}, ensure_ascii=False))


def cmd_edit_message(args):
    result = call("editMessageText", {
        "chat_id": args.chat_id,
        "message_id": args.message_id,
        "text": args.text,
    })
    print(json.dumps({"ok": True, "message_id": result.get("message_id")}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description="Telegram Bot API helper")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("get-me").set_defaults(func=cmd_get_me)
    sub.add_parser("webhook-info").set_defaults(func=cmd_webhook_info)
    sub.add_parser("delete-webhook").set_defaults(func=cmd_delete_webhook)

    p = sub.add_parser("get-updates")
    p.add_argument("--offset", type=int)
    p.add_argument("--timeout", type=int, default=0)
    p.set_defaults(func=cmd_get_updates)

    p = sub.add_parser("send-message")
    p.add_argument("--chat-id", required=True)
    p.add_argument("--text", required=True)
    p.add_argument("--button", action="append", help="'Rótulo:callback_data', repetível")
    p.add_argument("--silent", action="store_true")
    p.set_defaults(func=cmd_send_message)

    p = sub.add_parser("answer-callback")
    p.add_argument("--callback-id", required=True)
    p.add_argument("--text")
    p.set_defaults(func=cmd_answer_callback)

    p = sub.add_parser("edit-message")
    p.add_argument("--chat-id", required=True)
    p.add_argument("--message-id", type=int, required=True)
    p.add_argument("--text", required=True)
    p.set_defaults(func=cmd_edit_message)

    args = parser.parse_args()
    try:
        args.func(args)
    except RuntimeError as exc:
        raise SystemExit(str(exc))


if __name__ == "__main__":
    main()
