"""Read IDs from your own new bot with Telegram getUpdates. Sends no messages."""
import argparse
import asyncio
import logging
import re
import secrets

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.utils.token import TokenValidationError

from bot import load_local_env


def match(message, username, code, mode, owner, group=None):
    if message is None or not message.from_user or message.from_user.is_bot:
        return None
    sender, chat = message.from_user, message.chat
    if mode == "owner" and chat.type == "private" and chat.id == sender.id:
        if message.text == f"/setup {code}":
            return (sender.id, None)
    if mode in ("test", "course") and chat.type in ("group", "supergroup") and sender.id == owner:
        if (message.text or "").lower() == f"/setup@{username} {code}".lower():
            return (chat.id, chat.title)
    if mode == "topic" and group is not None and chat.type == "supergroup" and chat.id == group and sender.id == owner:
        if (message.text or "").lower() == f"/topic@{username} {code}".lower():
            thread = message.message_thread_id
            if thread and message.is_topic_message:
                return (thread, None)
    return None


async def discover(token, mode, owner, target=None, group=None):
    async with Bot(token=token) as bot:
        me = await bot.get_me()
        code = secrets.token_hex(4)
        if mode == "owner":
            print(f"In a private DM with @{me.username}, send: /setup {code}", flush=True)
        elif mode == "topic":
            print(f"Open your {target} group, enter the intended topic itself, and send: /topic@{me.username} {code}", flush=True)
        else:
            print(f"From your own account, in your intended {mode} group, send: /setup@{me.username} {code}", flush=True)
        offset = None
        while True:
            updates = await bot.get_updates(offset=offset, timeout=15, allowed_updates=["message"])
            for update in updates:
                offset = update.update_id + 1
                result = match(update.message, me.username, code, mode, owner, group)
                if result is None:
                    continue
                found, title = result
                key = (f"{target.upper()}_TOPIC_ID" if mode == "topic"
                       else {"owner": "ADMIN_IDS", "test": "TEST_GROUP_ID", "course": "COURSE_GROUP_ID"}[mode])
                if title is not None:
                    title = re.sub(r"[^\S ]|[\x00-\x1f\x7f]", " ", title)
                    print(f"Group title: {title!r}. Verify this is the intended group.")
                print(f"Copy into your local .env: {key}={found}")
                if mode == "topic":
                    print("Verify you sent the command inside the intended topic itself; the bot will route polls there.")
                return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("owner", "test", "course", "topic"))
    parser.add_argument("target", nargs="?", choices=("test", "course"),
                        help="required with mode 'topic': which group's topic to discover")
    args = parser.parse_args()
    mode, target = args.mode, args.target
    if mode == "topic" and target is None:
        raise SystemExit("Usage: python setup_ids.py topic test  (or: topic course)")
    if target is not None and mode != "topic":
        raise SystemExit("The target argument is only valid with mode 'topic'.")
    env = load_local_env()
    token = env.get("BOT_TOKEN", "")
    if not token:
        raise SystemExit("Set BOT_TOKEN in your local .env first.")
    first = env.get("ADMIN_IDS", "").split(",")[0].strip()
    if mode != "owner" and not re.fullmatch(r"[1-9][0-9]*", first):
        raise SystemExit("Run `python setup_ids.py owner` first and set ADMIN_IDS in .env.")
    group = None
    if mode == "topic":
        raw = env.get(f"{target.upper()}_GROUP_ID", "")
        if not re.fullmatch(r"-[1-9][0-9]*", raw):
            raise SystemExit(f"Set {target.upper()}_GROUP_ID in .env first (python setup_ids.py {target}).")
        group = int(raw)
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(asyncio.wait_for(
            discover(token, mode, int(first) if mode != "owner" else None, target, group), 180))
    except (TokenValidationError, TelegramAPIError, asyncio.TimeoutError):
        raise SystemExit("Setup did not finish. Check your .env, stop other polling for this bot, and retry.") from None
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
