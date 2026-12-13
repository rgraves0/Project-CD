import os
import json
import base64

from pathvalidate import sanitize_filepath

from .tidal_api import tidalapi
from .utils import *
from .metadata import *

from ..utils import *
from ..metadata import set_metadata, get_audio_extension
from ..uploder import *
from ..message import send_message

from ...settings import bot_set
import bot.helpers.translations as lang

from bot.logger import LOGGER
from config import Config


async def start_tidal(url:str, user:dict):
    item_id, type_ = await parse_url(url)

    if type_ == 'track':
        await start_track(item_id, user, None)
    elif type_ == 'artist':
        await start_artist(item_id, user)
    elif type_ == 'album':
        await start_album(item_id, user)
    elif type_ == 'playlist':
        await start_playlist(item_id, user)
    else:
        await send_message(user, "Invalid Tidal URL")
        

async def start_track(track_id:int, user:dict, track_meta:dict | None, \
    upload=True, basefolder=None, session=None, quality=None, disable_link=False, disable_msg=False):
    if not track_meta:
        try:
            track_data = await tidalapi.get_track(track_id)
        except Exception as e:
            if not disable_msg:
                await send_message(user, e)
            return False

        track_meta = await get_track_metadata(track_id, track_data, user['r_id'])
        filepath = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/{track_meta['provider']}/{track_meta['albumartist']}/{track_meta['album']}"
        session, quality = await get_stream_session(track_data)
    else:
        if basefolder:
            filepath = basefolder
        else:
            filepath = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/{track_meta['provider']}/{track_meta['albumartist']}/{track_meta['album']}"

    if not session or not quality:
        try:
            t_data = await tidalapi.get_track(track_id)
            session, quality = await get_stream_session(t_data)
        except Exception as e:
            LOGGER.error(f"Tidal track session error [{track_id}]: {e}")
            if not disable_msg:
                await send_message(user, e)
            return False

    try:
        stream_data = await tidalapi.get_stream_url(track_id, quality, session)
    except Exception as e:
        error = e
        if 'Asset is not ready for playback' in str(e):
            error = f'Track [{track_id}] is not available in your region'
        LOGGER.error(error)
        if not disable_msg:
            await send_message(user, error)
        return False

    if stream_data is not None:
        if stream_data['manifestMimeType'] == 'application/dash+xml':
            manifest = base64.b64decode(stream_data['manifest'])
            urls, track_codec = parse_mpd(manifest)
        else:
            manifest = json.loads(base64.b64decode(stream_data['manifest']))
            track_codec = 'AAC' if 'mp4a' in manifest['codecs'] else manifest['codecs'].upper()
            urls = manifest['urls'][0]

        track_meta['folderpath'] = filepath
        filename = await format_string(Config.TRACK_NAME_FORMAT, track_meta, user)
        filepath += f"/{filename}"
        filepath = sanitize_filepath(filepath)

        if type(urls) == list:
            i = 0
            temp_files = []
            for url in urls[0]:
                temp_path = f"{filepath}.{i}"
                err = await download_file(url, temp_path)
                if err:
                    if not disable_msg:
                        await send_message(user, err)
                    return False
                i += 1
                temp_files.append(temp_path)
            await merge_tracks(temp_files, filepath)
        else:
            err = await download_file(urls, filepath)
            if err:
                if not disable_msg:
                    await send_message(user, err)
                return False

        track_meta['extension'] = await get_audio_extension(filepath)
        
        if quality in ['HI_RES', 'HI_RES_LOSSLESS'] and Config.TIDAL_CONVERT_M4A:
            await ffmpeg_convert(filepath)
            final_path = filepath + '.flac'
            os.remove(filepath)
        else:
            final_path = filepath + f".{track_meta['extension']}"
            os.rename(filepath, final_path)

        # ဒေါင်းလုဒ်ဆွဲပြီးသား ဖိုင်အစစ်မှ Bit depth နှင့် Sample rate ကို တိတိကျကျ ဖတ်ယူမည်
        track_meta['quality'] = await get_quality(stream_data, final_path)

        track_meta['filepath'] = final_path
        await set_metadata(track_meta)

        if upload:
            await track_upload(track_meta, user, disable_link)

        return True

    return False


async def start_album(album_id:int, user:dict, upload=True, basefolder=None):
    try:
        album_data = await tidalapi.get_album(album_id)
    except Exception as e:
        return await send_message(user, e)
        
    tracks_data = await tidalapi.get_album_tracks(album_id)
    
    album_meta = await get_album_metadata(album_id, album_data, tracks_data, user['r_id'])

    if basefolder:
        album_folder = basefolder + f"/{album_meta['title']}"
    else:
        album_folder = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/{album_meta['provider']}/{album_meta['artist']}/{album_meta['title']}"
    
    album_folder = sanitize_filepath(album_folder)
    album_meta['folderpath'] = album_folder

    track_id = tracks_data['items'][0]['id']
    track_data = await tidalapi.get_track(track_id)
    session, quality = await get_stream_session(track_data)
    stream_data = await tidalapi.get_stream_url(track_id, quality, session)

    album_meta['quality'] = await get_quality(stream_data)

    # MAX ဖြစ်နေပါက ပထမဆုံး သီချင်း ၁ ပုဒ်ကို အရင်ဒေါင်းပြီး Bit/Sample Rate အမှန်ကို ယူမည်
    first_track_downloaded = False
    if album_meta['quality'] == 'MAX' and album_meta['tracks']:
        first_track = album_meta['tracks'][0]
        ok = await start_track(first_track['itemid'], user, first_track, False, album_folder, session, quality, disable_msg=True)
        if ok and first_track.get('quality'):
            album_meta['quality'] = first_track['quality']
            first_track_downloaded = True

    if upload:
        album_meta['poster_msg'] = await post_art_poster(user, album_meta)

    tasks = []
    start_idx = 1 if first_track_downloaded else 0
    for track in album_meta['tracks'][start_idx:]:
        tasks.append(start_track(track['itemid'], user, track, False, album_folder, session, quality, disable_msg=True))

    update_details = {
        'text': lang.s.DOWNLOAD_PROGRESS,
        'msg': user['bot_msg'],
        'title': album_meta['title'],
        'type': album_meta['type']
    }
    if tasks:
        await run_concurrent_tasks(tasks, update_details)

    if bot_set.album_zip:
        await edit_message(user['bot_msg'], lang.s.ZIPPING)
        album_meta['folderpath'] = await zip_handler(album_meta['folderpath'])

    if upload:
        await edit_message(user['bot_msg'], lang.s.UPLOADING)
        await album_upload(album_meta, user)


async def start_playlist(playlist_id:str, user:dict):
    try:
        playlist_data = await tidalapi.get_playlist(playlist_id)
        tracks_data = await tidalapi.get_playlist_tracks(playlist_id)
    except Exception as e:
        return await send_message(user, e)

    play_meta = await get_playlist_metadata(playlist_id, playlist_data, tracks_data, user['r_id'])
    if not play_meta['tracks']:
        return await send_message(user, "⚠️ Playlist ထဲတွင် ဒေါင်း၍ရသော သီချင်းမရှိပါ။")

    playlist_folder = None
    playlist_sort = False if bot_set.upload_mode == 'Telegram' else bot_set.playlist_sort

    if not playlist_sort:
        playlist_folder = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/Tidal/{play_meta['title']}"
        playlist_folder = sanitize_filepath(playlist_folder)
    play_meta['folderpath'] = playlist_folder

    play_meta['quality'] = tidalapi.quality
    for t in tracks_data.get('items', []):
        try:
            sess, qual = await get_stream_session(t)
            s_data = await tidalapi.get_stream_url(t['id'], qual, sess)
            play_meta['quality'] = await get_quality(s_data)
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
                LOGGER.error(f"Skipped Tidal playlist track {track.get('title')}: {e}")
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


async def start_artist(artist_id:int, user:dict):
    artist_data = await tidalapi.get_artist(artist_id)
    artist_meta = await get_artist_metadata(artist_data, user['r_id'])
    artist_meta['folderpath'] = f"{Config.DOWNLOAD_BASE_DIR}/{user['r_id']}/{artist_meta['provider']}/{artist_meta['artist']}"
    artist_meta['folderpath'] = sanitize_filepath(artist_meta['folderpath'])
    
    try:
        artist_albums = await tidalapi.get_artist_albums(artist_id)
        artist_eps = await tidalapi.get_artist_albums_ep_singles(artist_id)
    except Exception as e:
        return await send_message(user, e)

    albums = await sort_album_from_artist(artist_albums['items'])
    ep_singles = await sort_album_from_artist(artist_eps['items'])
    
    albums.extend(ep_singles)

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
