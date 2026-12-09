import os
import math
import aiohttp
import asyncio
import shutil
import zipfile

from pathlib import Path
from urllib.parse import quote
from aiohttp import ClientTimeout
from pyrogram.errors import MessageNotModified
from concurrent.futures import ThreadPoolExecutor
from pyrogram.errors import FloodWait

from config import Config
import bot.helpers.translations as lang

from ..logger import LOGGER
from ..settings import bot_set
from .buttons.links import links_button
from .message import send_message, edit_message


MAX_SIZE = 1.9 * 1024 * 1024 * 1024  # 2GB


async def download_file(url, path, retries=3, timeout=30):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    
    for attempt in range(1, retries + 1):
        try:
            async with aiohttp.ClientSession(timeout=ClientTimeout(total=timeout)) as session:
                async with session.get(url) as response:
                    if response.status == 200:
                        with open(path, 'wb') as f:
                            while True:
                                chunk = await response.content.read(1024 * 4)
                                if not chunk:
                                    break
                                f.write(chunk)
                        return None
                    else:
                        return f"HTTP Status: {response.status}"
        except aiohttp.ClientError as e:
            if attempt == retries:
                return f"Connection failed after {retries} attempts: {str(e)}"
            await asyncio.sleep(2 ** attempt)
        except asyncio.TimeoutError:
            if attempt == retries:
                return "Download failed due to timeout."
            await asyncio.sleep(2 ** attempt)
        except Exception as e:
            return e


async def format_string(text:str, data:dict, user=None):
    text = text.replace(R'{title}', data['title'])
    text = text.replace(R'{album}', data['album'])
    text = text.replace(R'{artist}', data['artist'])
    text = text.replace(R'{albumartist}', data['albumartist'])
    text = text.replace(R'{tracknumber}', str(data['tracknumber']))
    text = text.replace(R'{date}', str(data['date']))
    text = text.replace(R'{upc}', str(data['upc']))
    text = text.replace(R'{isrc}', str(data['isrc']))
    text = text.replace(R'{totaltracks}', str(data['totaltracks']))
    text = text.replace(R'{volume}', str(data['volume']))
    text = text.replace(R'{totalvolume}', str(data['totalvolume']))
    text = text.replace(R'{extension}', data['extension'])
    text = text.replace(R'{duration}', str(data['duration']))
    text = text.replace(R'{copyright}', data['copyright'])
    text = text.replace(R'{genre}', data['genre'])
    text = text.replace(R'{provider}', data['provider'].title())
    text = text.replace(R'{quality}', data['quality'])
    text = text.replace(R'{explicit}', str(data['explicit']))
    if user:
        text = text.replace(R'{user}', user['name'])
        text = text.replace(R'{username}', user['user_name'])
    return text


async def run_concurrent_tasks(tasks, progress_details=None):
    semaphore = asyncio.Semaphore(Config.MAX_WORKERS)

    i = [0]
    l = len(tasks)
    async def sem_task(task):
        async with semaphore:
            try:
                result = await task
            except Exception as e:
                LOGGER.error(f"Concurrent task skipped due to error: {e}")
                result = False
            i[0] += 1
            if progress_details and result:
                await progress_message(i[0], l, progress_details)

    await asyncio.gather(*(sem_task(task) for task in tasks))


async def create_link(path, basepath):
    path = str(Path(path).relative_to(basepath))

    rclone_link = None
    index_link = None

    if bot_set.link_options == 'RCLONE' or bot_set.link_options=='Both':
        cmd = f'rclone link --config ./rclone.conf "{Config.RCLONE_DEST}/{path}"'
        task = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )

        stdout, stderr = await task.communicate()

        if task.returncode == 0:
            rclone_link = stdout.decode().strip()
        else:
            error_message = stderr.decode().strip()
            LOGGER.debug(f"Failed to get link: {error_message}")
    if bot_set.link_options == 'Index' or bot_set.link_options=='Both':
        if Config.INDEX_LINK:
            index_link = Config.INDEX_LINK + '/' + quote(path)

    return rclone_link, index_link


async def zip_handler(folderpath):
    loop = asyncio.get_running_loop()
    with ThreadPoolExecutor() as pool:
        if bot_set.upload_mode == 'Telegram':
            zips = await loop.run_in_executor(pool, split_zip_folder, folderpath)
        else:
            zips = await loop.run_in_executor(pool, zip_folder, folderpath)
        return zips


def split_zip_folder(folderpath) -> list:
    zip_paths = []
    part_num = 1
    current_size = 0
    current_files = []

    def add_to_zip(zip_name, files_to_add):
        if part_num == 1:
            zip_path = f"{zip_name}.zip"
        else:
            zip_path = f"{zip_name}.part{part_num}.zip"

        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for file_path, arcname in files_to_add:
                zipf.write(file_path, arcname)
                os.remove(file_path)
        return zip_path

    for root, dirs, files in os.walk(folderpath):
        for file in files:
            file_path = os.path.join(root, file)
            file_size = os.path.getsize(file_path)
            arcname = os.path.relpath(file_path, folderpath)

            if current_size + file_size > MAX_SIZE:
                zip_paths.append(add_to_zip(folderpath, current_files))
                part_num += 1
                current_files = []
                current_size = 0

            current_files.append((file_path, arcname))
            current_size += file_size

    if current_files:
        zip_paths.append(add_to_zip(folderpath, current_files))

    return zip_paths


def zip_folder(folderpath) -> str:
    zip_path = f"{folderpath}.zip"
    
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(folderpath):
            for file in files:
                file_path = os.path.join(root, file)
                zipf.write(file_path, os.path.relpath(file_path, folderpath))
                os.remove(file_path)
    
    return zip_path


async def move_sorted_playlist(metadata, user) -> str:
    source_folder = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/{metadata['provider']}"
    destination_folder = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/{metadata['provider']}/{metadata['title']}"

    os.makedirs(destination_folder, exist_ok=True)

    folders = [
        os.path.join(source_folder, name) for name in os.listdir(source_folder) if os.path.isdir(os.path.join(source_folder, name))
    ]

    for folder in folders:
        shutil.move(folder, destination_folder)

    return destination_folder


async def post_art_poster(user:dict, meta:dict):
    photo = meta['cover']
    if meta['type'] == 'album':
        caption = await format_string(lang.s.ALBUM_TEMPLATE, meta, user)
    else:
        caption = await format_string(lang.s.PLAYLIST_TEMPLATE, meta, user)
    
    if bot_set.art_poster:
        msg = await send_message(user, photo, 'pic', caption)
        return msg


async def create_simple_text(meta, user):
    caption = await format_string(
        lang.s.SIMPLE_TITLE.format(
            meta['title'],
            meta['type'].title(),
            meta['provider']
        ), 
        meta, 
        user
    )
    return caption


async def edit_art_poster(metadata, user, r_link, i_link, caption):
    markup = links_button(r_link, i_link)
    await edit_message(
        metadata['poster_msg'],
        caption,
        markup
    )


async def post_simple_message(user, meta, r_link=None, i_link=None):
    caption = await create_simple_text(meta, user)
    markup = links_button(r_link, i_link)
    await send_message(user, caption, markup=markup)


async def progress_message(done, total, details):
    if total <= 0:
        return
    progress_bar = "{0}{1}".format(
        ''.join(["▰" for i in range(math.floor((done/total) * 10))]),
        ''.join(["▱" for i in range(10 - math.floor((done/total) * 10))])
    )

    try:
        await edit_message(
            details['msg'],
            details['text'].format(
                progress_bar, 
                done, 
                total, 
                details['title'],
                details['type'].title()
            ),
            None,
            False
        )
    except FloodWait:
        pass


async def cleanup(user=None, metadata=None):
    if metadata and metadata.get('folderpath'):
        try:
            if metadata['type'] == 'album':
                is_zip = True if bot_set.album_zip else False
            elif metadata['type'] == 'artist':
                is_zip = True if bot_set.artist_zip else False
            else:
                is_zip = True if bot_set.playlist_zip else False
            if is_zip:
                if isinstance(metadata['folderpath'], list):
                    for i in metadata['folderpath']:
                        if os.path.exists(i):
                            os.remove(i)
                else:
                    if os.path.exists(metadata['folderpath']):
                        os.remove(metadata['folderpath'])
            else:
                if os.path.exists(metadata['folderpath']):
                    shutil.rmtree(metadata['folderpath'])
        except Exception as e:
            LOGGER.debug(f"Metadata cleanup notice: {e}")

    if user and user.get('r_id'):
        try:
            base_dir = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/"
            if os.path.exists(base_dir):
                shutil.rmtree(base_dir)
        except Exception as e:
            LOGGER.debug(f"User dir cleanup notice: {e}")
        try:
            temp_dir = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}-temp/"
            if os.path.exists(temp_dir):
                shutil.rmtree(temp_dir)
        except Exception as e:
            LOGGER.debug(f"Temp dir cleanup notice: {e}")
