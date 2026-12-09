import shutil
from .utils import *
from config import Config

from pathvalidate import sanitize_filepath

from ..utils import *
from ..metadata import set_metadata

from ..uploder import track_upload, album_upload, artist_upload, playlist_upload


async def start_qobuz(url:str, user:dict):
    items, item_id, type_dict, content = await check_type(url)
    if items:
        if type_dict['iterable_key'] == 'albums':
            await start_artist(items, user, content)
        else:
            await start_playlist(items, content, user)
    else:
        if type_dict["album"]:
            await start_album(item_id, user)
        else:
            await start_track(item_id, user, None)


async def start_album(item_id:int, user:dict, upload=True, basefolder=None):
    album_meta, err = await get_album_metadata(item_id, user['r_id'])
    if err:
        return await send_message(user, err)
    
    track_meta = await qobuz_api.get_track_url(album_meta['tracks'][0]['itemid'])
    _, album_meta['quality'] = await get_quality(track_meta)
    
    if upload:
        album_meta['poster_msg'] = await post_art_poster(user, album_meta)

    if basefolder:
        album_folder = basefolder + f"/{album_meta['title']}"
    else:
        album_folder = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/{album_meta['provider']}/{album_meta['artist']}/{album_meta['title']}"
    album_folder = sanitize_filepath(album_folder)
    album_meta['folderpath'] = album_folder
    
    tasks = []
    for track in album_meta['tracks']:
        tasks.append(start_track(track['itemid'], user, track, False, album_folder, disable_msg=True))
    
    update_details = {
        'text': lang.s.DOWNLOAD_PROGRESS,
        'msg': user['bot_msg'],
        'title': album_meta['title'],
        'type': album_meta['type']
    }
    await run_concurrent_tasks(tasks, update_details)

    if bot_set.album_zip:
        await edit_message(user['bot_msg'], lang.s.ZIPPING)
        album_meta['folderpath'] = await zip_handler(album_meta['folderpath'])

    if upload:
        await edit_message(user['bot_msg'], lang.s.UPLOADING)
        await album_upload(album_meta, user)


async def start_track(item_id:int, user:dict, track_meta:dict | None, upload=True, basefolder=None, disable_link=False, disable_msg=False):
    if not track_meta:
        track_meta, err = await get_track_metadata(item_id, user['r_id'])
        if err:
            if not disable_msg:
                await send_message(user, err)
            return False
        filepath = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/{track_meta['provider']}/{track_meta['albumartist']}/{track_meta['album']}"
    else:
        if track_meta['filepath'] == '' and basefolder is None:
            filepath = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/{track_meta['provider']}/{track_meta['albumartist']}/{track_meta['album']}"
        else:
            filepath = basefolder
        
    raw_data = await qobuz_api.get_track_url(item_id)
    try:
        url = raw_data['url']
    except (KeyError, TypeError):
        if not disable_msg:
            await send_message(user, lang.s.ERR_QOBUZ_NOT_AVAILABLE)
        return False
        
    track_meta['extension'], track_meta['quality'] = await get_quality(raw_data)

    filename = await format_string(Config.TRACK_NAME_FORMAT, track_meta, user)
    filepath += f"/{filename}.{track_meta['extension']}"
    filepath = sanitize_filepath(filepath)

    err = await download_file(url, filepath)
    if err:
        if not disable_msg:
            await send_message(user, err)
        return False
    
    track_meta['filepath'] = filepath
    await set_metadata(track_meta)

    if upload:
        await track_upload(track_meta, user, disable_link)
            
    return True


async def start_artist(albums, user, artist):
    artist_meta = await get_artist_meta(artist[0])
    artist_meta['folderpath'] = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/Qobuz/{artist[0]['name']}"
    artist_meta['folderpath'] = sanitize_filepath(artist_meta['folderpath'])

    upload_album = True
    if bot_set.artist_batch:
        upload_album = True if bot_set.upload_mode == 'Telegram' else False
    if bot_set.artist_zip:
        upload_album = False

    for album in albums:
        await start_album(album['id'], user, upload_album, artist_meta['folderpath'])

    if not upload_album:
        if bot_set.artist_zip:
            await edit_message(user['bot_msg'], lang.s.ZIPPING)
            artist_meta['folderpath'] = await zip_handler(artist_meta['folderpath'])
        
        await edit_message(user['bot_msg'], lang.s.UPLOADING)
        await artist_upload(artist_meta, user)


async def start_playlist(tracks, playlist, user):
    play_meta = await get_playlist_meta(playlist[0], tracks, user['r_id'])
    
    playlist_folder = None
    playlist_sort = False if bot_set.upload_mode == 'Telegram' else bot_set.playlist_sort
    
    if not playlist_sort:
        playlist_folder = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/Qobuz/{play_meta['title']}"
        playlist_folder = sanitize_filepath(playlist_folder)
    play_meta['folderpath'] = playlist_folder
    
    play_meta['quality'] = "FLAC"
    for t in tracks:
        try:
            t_url_data = await qobuz_api.get_track_url(t['id'])
            if t_url_data and 'url' in t_url_data:
                _, play_meta['quality'] = await get_quality(t_url_data)
                break
        except Exception:
            continue

    update_details = {
        'text': lang.s.DOWNLOAD_PROGRESS,
        'msg': user['bot_msg'],
        'title': play_meta['title'],
        'type': play_meta['type']
    }

    play_meta['poster_msg'] = await post_art_poster(user, play_meta)

    skipped_tracks = []
    upload = True

    if bot_set.playlist_conc:
        upload = False
        tasks = []
        for track in play_meta['tracks']:
            tasks.append(start_track(track['itemid'], user, track, upload, playlist_folder, disable_msg=True))
        await run_concurrent_tasks(tasks, update_details)
        skipped_tracks = [t['title'] for t in play_meta['tracks'] if not t.get('filepath')]
    else:
        i = 0
        if bot_set.playlist_zip:
            upload = False
        for track in play_meta['tracks']:
            await progress_message(i, len(play_meta['tracks']), update_details)
            try:
                ok = await start_track(
                    track['itemid'], user, track, upload, playlist_folder,
                    disable_link=bot_set.disable_sort_link, disable_msg=True
                )
                if not ok:
                    skipped_tracks.append(track['title'])
            except Exception as e:
                LOGGER.error(f"Skipped Qobuz playlist track {track.get('title')}: {e}")
                skipped_tracks.append(track.get('title', str(track['itemid'])))
            i += 1

    play_meta['tracks'] = [t for t in play_meta['tracks'] if t.get('filepath')]

    if not play_meta['tracks']:
        return await send_message(user, "❌ Playlist ထဲမှ မည်သည့်သီချင်းကိုမျှ ဒေါင်း၍မရပါ။")

    if bot_set.playlist_zip:
        await edit_message(user['bot_msg'], lang.s.ZIPPING)
        if playlist_sort:
            play_meta['folderpath'] = await move_sorted_playlist(play_meta, user)
        play_meta['folderpath'] = await zip_handler(play_meta['folderpath'])
       
    if not upload:
        await edit_message(user['bot_msg'], lang.s.UPLOADING)
        await playlist_upload(play_meta, user)

    if skipped_tracks:
        await send_message(
            user,
            f"⚠️ ဒေါင်းမရ၍ ကျော်လိုက်သော သီချင်း <b>{len(skipped_tracks)}</b> ပုဒ် ရှိပါသည်။"
        )
