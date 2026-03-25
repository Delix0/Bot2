import aiohttp
import asyncio
from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
from bs4 import BeautifulSoup
from itertools import combinations
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)

TOKEN = "8639492578:AAEMDexPUmlqvCleyy_fgmOo5TDdXDw9css"

bot = Bot(TOKEN)
dp = Dispatcher()
state = {}
MAX_WORKERS = 10


def generate_word_variants(words: str):
    words = words.lower().split()
    variants = set()
    for r in range(1, len(words) + 1):
        for combo in combinations(words, r):
            variants.add(" ".join(combo))
            variants.add("-".join(combo))
    return list(variants)


@dp.message(Command("start"))
async def start_cmd(message: types.Message):
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🔍 Поиск медиа")],
            [KeyboardButton(text="📁 Поиск файлов")],
            [KeyboardButton(text="📝 Поиск текста")]
        ],
        resize_keyboard=True
    )
    state[message.from_user.id] = {"step": "choose"}
    await message.answer("Выберите режим поиска:", reply_markup=kb)


@dp.message()
async def handler(message: types.Message):
    uid = message.from_user.id

    if uid in state and state[uid]["step"] == "choose":
        mode = message.text
        if mode == "🔍 Поиск медиа":
            state[uid]["mode"] = "media"
        elif mode == "📁 Поиск файлов":
            state[uid]["mode"] = "files"
        elif mode == "📝 Поиск текста":
            state[uid]["mode"] = "text"
        else:
            return await message.answer("Нажмите кнопку.")
        state[uid]["step"] = "words"
        return await message.answer("Введите одно или несколько слов:")

    if uid in state and state[uid]["step"] == "words":
        state[uid]["words"] = message.text.lower()
        state[uid]["step"] = "months"
        return await message.answer("Введите период в месяцах:")

    if uid in state and state[uid]["step"] == "months":
        try:
            months = int(message.text)
        except:
            return await message.answer("Введите число.")

        mode = state[uid]["mode"]
        words = state[uid]["words"]
        del state[uid]

        word_variants = generate_word_variants(words)

        await message.answer(
            f"🔎 Поиск…\n<b>{', '.join(word_variants)}</b>",
            parse_mode="HTML"
        )

        results = []
        for w in word_variants:
            part = await search_pages(w, months, mode)
            results.extend(part)

        if not results:
            return await message.answer("❌ Ничего не найдено.")

        await send_previews(message, results, mode)


def generate_urls(word, months):
    today = datetime.today()
    start = today - relativedelta(months=months)
    urls = []
    slug = word.replace(" ", "-")
    for i in range((today - start).days + 1):
        d = start + timedelta(days=i)
        urls.append(f"https://telegra.ph/{slug}-{d:%m-%d}")
    return urls


async def search_pages(word, months, mode):
    urls = generate_urls(word, months)
    results = []
    sem = asyncio.Semaphore(MAX_WORKERS)

    async with aiohttp.ClientSession() as session:
        async def worker(url):
            async with sem:
                return await parse_page(session, url, mode, word)

        tasks = [asyncio.create_task(worker(u)) for u in urls]
        for task in asyncio.as_completed(tasks):
            data = await task
            if data:
                results.append(data)

    return results


async def parse_page(session, url, mode, search_word):
    try:
        async with session.get(url) as resp:
            if resp.status != 200:
                return None
            html = await resp.text()
    except:
        return None

    soup = BeautifulSoup(html, "html.parser")

    title_tag = soup.find("h1")
    title = title_tag.text if title_tag else "Без названия"

    p = soup.find("p")
    desc = p.text[:200] + "..." if p else "Нет описания"

    full_text = soup.get_text(" ").lower()
    text_match = search_word in full_text

    img = soup.find("img")
    img_url = None
    if img:
        img_url = img.get("src")
        if img_url and img_url.startswith("/"):
            img_url = "https://telegra.ph" + img_url

    video = soup.find("video")
    video_url = video.get("src") if video else None

    gif = soup.find("img", src=lambda x: x and x.endswith(".gif"))
    gif_url = gif.get("src") if gif else None

    file_hosts = [
        "mega.nz","anonfiles","dropmefiles","pixeldrain","gofile",
        "krakenfiles","mediafire.com","zippyshare.com","mixdrop.co",
        "file.io","filebin.net","catbox.moe","cyberfile.is","bayfiles.com",
        "upload.ee","sendspace.com","wetransfer.com","tusfiles.com",
        "1fichier.com","rapidgator.net","nitroflare.com","ddownload.com",
        "keep2share.cc","k2s.cc","uploadhaven.com","usersdrive.com",
        "drive.google.com","docs.google.com","dropbox.com",
        "onedrive.live.com","icloud.com","femto.pw","files.fm",
        "uploadfiles.io","ufile.io","send.cm","workupload.com",
        "oshi.at","hxfile.co","letsupload.cc","dbr.ee","racaty.net"
    ]

    file_links = [
        a["href"]
        for a in soup.find_all("a", href=lambda x: x and any(h in x for h in file_hosts))
    ]

    if mode == "media":
        if not (img_url or video_url or gif_url or text_match):
            return None

    if mode == "files":
        if not (file_links or text_match):
            return None

    if mode == "text":
        if not text_match:
            return None

    return {
        "url": url,
        "title": title,
        "desc": desc,
        "img": img_url,
        "video": video_url,
        "gif": gif_url,
        "files": file_links
    }


async def send_previews(message, pages, mode):
    for page in pages:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🔗 Открыть статью", url=page["url"])]
            ]
        )

        if mode == "files" and page["files"]:
            kb.inline_keyboard.append(
                [InlineKeyboardButton(text="📁 Открыть файлы", url=page["files"][0])]
            )

        caption = (
            f"🏷 <b>{page['title']}</b>\n"
            f"📝 {page['desc']}"
        )

        if page["img"]:
            await message.answer_photo(page["img"], caption=caption, parse_mode="HTML", reply_markup=kb)
            continue

        if page["video"]:
            await message.answer_video(page["video"], caption=caption, parse_mode="HTML", reply_markup=kb)
            continue

        if page["gif"]:
            await message.answer_animation(page["gif"], caption=caption, parse_mode="HTML", reply_markup=kb)
            continue

        await message.answer(caption, parse_mode="HTML", reply_markup=kb)


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
