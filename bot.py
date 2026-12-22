import asyncio
import random
import os
import logging
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import imageio

from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, FSInputFile, ChatMemberUpdated
from aiogram.enums import ParseMode, ChatMemberStatus
from aiogram.client.default import DefaultBotProperties

# ================== КОНФИГ ==================
BOT_TOKEN = "9059306158:AAFWjONEfS2tnh7r9PqwT3uFENqicAnJjSk"
HOUR = 3600  # интервал в секундах (1 час)
VIDEO_DIR = Path("videos")
VIDEO_DIR.mkdir(exist_ok=True)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("roulette")

# Вариации сообщений. {user} — упоминание победителя
MESSAGES = [
    "🎰 Сегодня ответственный момент, ведь {user} идет нахуй! Поздравляем и радуемся 🎉",
    "🔥 Крутили-вертели, и вот итог: {user} — официально идет нахуй! Аплодисменты 👏",
    "🎯 Судьба решила так: {user} сегодня идет нахуй. Не благодари 🙃",
    "💀 Барабан показал: {user} идет нахуй! Поздравляем, радуемся, плачем 🥳",
    "🎲 Рандом сказал слово: {user} — идет нахуй. С чем вас и поздравляю 🍾",
    "🚀 {user}, ты избран! Иди нахуй, но с гордостью 🏆",
]

# chat_id -> {user_id: full_name}
participants_cache: dict[int, dict[int, str]] = {}

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()


# ================== ГЕНЕРАЦИЯ ВИДЕО ==================
def make_roulette_video(names: list[str], winner_index: int, output_path: str):
    W, H = 800, 400
    FPS = 30
    DURATION = 5
    total_frames = FPS * DURATION

    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44
        )
    except Exception:
        font = ImageFont.load_default()

    n = max(len(names), 1)
    if not names:
        names = ["—"]

    item_h = 80
    visible = 5
    center_y = H // 2

    start_offset = random.uniform(0, n * item_h)
    target_offset = winner_index * item_h
    rounds = 5
    total_distance = rounds * n * item_h + ((target_offset - start_offset) % (n * item_h))

    frames_imgs = []
    for f in range(total_frames):
        t = f / (total_frames - 1)
        ease = 1 - (1 - t) ** 3
        offset = start_offset + total_distance * ease

        img = Image.new("RGB", (W, H), (18, 18, 28))
        draw = ImageDraw.Draw(img)

        draw.rectangle(
            [0, center_y - item_h // 2, W, center_y + item_h // 2],
            outline=(255, 200, 0),
            width=4,
        )

        base_idx = int(offset // item_h)
        frac = offset % item_h

        for i in range(-visible, visible + 1):
            idx = (base_idx + i) % n
            name = names[idx]
            if len(name) > 18:
                name = name[:17] + "…"

            y = center_y + i * item_h - frac + item_h // 2
            if -item_h < y < H + item_h:
                color = (255, 255, 255) if i == 0 else (180, 180, 190)
                try:
                    bbox = draw.textbbox((0, 0), name, font=font)
                    tw = bbox[2] - bbox[0]
                    th = bbox[3] - bbox[1]
                except Exception:
                    tw, th = 200, 40
                draw.text(((W - tw) / 2, y - th / 2), name, font=font, fill=color)

        draw.text((20, 10), "🎰 РУЛЕТКА", font=font, fill=(255, 200, 0))

        frames_imgs.append(img)

    writer = imageio.get_writer(
        output_path, fps=FPS, codec="libx264", quality=7, macro_block_size=None
    )
    for img in frames_imgs:
        writer.append_data(img)
    writer.close()


# ================== УЧАСТНИКИ ==================
async def fetch_participants(chat_id: int) -> dict[int, str]:
    result: dict[int, str] = {}
    try:
        admins = await bot.get_chat_administrators(chat_id)
        for m in admins:
            if not m.user.is_bot:
                result[m.user.id] = m.user.full_name
        if chat_id in participants_cache:
            result.update(participants_cache[chat_id])
    except Exception as e:
        log.warning(f"fetch_participants({chat_id}) error: {e}")
    participants_cache[chat_id] = result
    return result


# ================== РУЛЕТКА ==================
async def run_roulette_for_chat(chat_id: int):
    participants = await fetch_participants(chat_id)
    if len(participants) < 2:
        log.info(f"[{chat_id}] мало участников ({len(participants)}), пропуск")
        return

    items = list(participants.items())
    winner_id, winner_name = random.choice(items)
    winner_index = [i for i, (uid, _) in enumerate(items) if uid == winner_id][0]

    names = [name for _, name in items]

    video_path = str(VIDEO_DIR / f"roulette_{chat_id}.mp4")
    try:
        make_roulette_video(names, winner_index, video_path)
    except Exception:
        log.exception("Ошибка генерации видео")
        return

    user_link = f'<a href="tg://user?id={winner_id}">{winner_name}</a>'
    text = random.choice(MESSAGES).format(user=user_link)

    try:
        await bot.send_video(chat_id, FSInputFile(video_path), caption=text)
    except Exception:
        log.exception(f"Не смог отправить видео в {chat_id}")
        try:
            await bot.send_message(chat_id, text)
        except Exception:
            pass
    finally:
        try:
            os.remove(video_path)
        except Exception:
            pass


# ================== ФОНОВЫЙ ЦИКЛ ==================
async def roulette_loop():
    await asyncio.sleep(30)
    while True:
        log.info("🎲 Час прошёл — запускаем рулетки…")
        try:
            chat_ids = list(participants_cache.keys())
            for chat_id in chat_ids:
                try:
                    await run_roulette_for_chat(chat_id)
                except Exception as e:
                    log.exception(f"Ошибка рулетки для {chat_id}: {e}")
        except Exception:
            log.exception("Ошибка в основном цикле")
        await asyncio.sleep(HOUR)


# ================== ХЕНДЛЕРЫ ==================
@dp.my_chat_member()
async def on_my_chat_member(update: ChatMemberUpdated):
    status = update.new_chat_member.status
    chat = update.chat
    if status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.MEMBER):
        if chat.type in ("group", "supergroup"):
            log.info(f"Бот добавлен в группу {chat.title} ({chat.id}), статус={status}")
            await fetch_participants(chat.id)


@dp.message(F.text.startswith("/start"))
async def cmd_start(msg: Message):
    await msg.answer(
        "👋 Привет! Добавь меня в группу и дай права администратора — "
        "и я раз в час буду крутить рулетку среди участников 🎰"
    )


@dp.message(F.text == "/roulette")
async def cmd_roulette(msg: Message):
    if msg.chat.type not in ("group", "supergroup"):
        await msg.answer("Эта команда работает только в группах.")
        return
    await fetch_participants(msg.chat.id)
    await run_roulette_for_chat(msg.chat.id)


@dp.message(F.text == "/id")
async def cmd_id(msg: Message):
    await msg.answer(f"ID этого чата: <code>{msg.chat.id}</code>")


@dp.message()
async def track_user(msg: Message):
    if msg.chat.type in ("group", "supergroup") and msg.from_user:
        participants_cache.setdefault(msg.chat.id, {})
        participants_cache[msg.chat.id][msg.from_user.id] = msg.from_user.full_name


# ================== MAIN ==================
async def main():
    asyncio.create_task(roulette_loop())
    log.info("Бот запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
