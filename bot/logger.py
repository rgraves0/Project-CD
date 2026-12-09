import os
import logging
import inspect
from logging.handlers import RotatingFileHandler

log_file_path = "./bot/bot_logs.log"

class Logger:

    def __init__(self):
        try:
            logging.getLogger().removeHandler(logging.getLogger().handlers[0])
        except:
            pass
        self.logger = logging.getLogger()
        self.logger.setLevel(logging.DEBUG)
        for noisy in [
            "pyrogram", "asyncio", "urllib3", "aiohttp", "charset_normalizer",
            "Librespot:Session", "Librespot:MercuryClient", "Librespot:TokenProvider",
            "librespot.audio", "Librespot:ApiClient", "pydub", "spotipy"
        ]:
            logging.getLogger(noisy).setLevel(logging.WARNING)

        formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')

        file_handler = RotatingFileHandler(
            log_file_path, maxBytes=5 * 1024 * 1024, backupCount=2, encoding='utf-8'
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        self.logger.addHandler(file_handler)

        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.DEBUG)
        console_handler.setFormatter(formatter)
        self.logger.addHandler(console_handler)

    def debug(self, message):
        caller_frame = inspect.currentframe().f_back
        caller_filename = os.path.basename(caller_frame.f_globals['__file__'])
        self.logger.debug(f'{caller_filename} - {message}')

    def info(self, message):
        self.logger.info(message)

    def error(self, message):
        caller_frame = inspect.currentframe().f_back
        caller_filename = os.path.basename(caller_frame.f_globals['__file__'])
        self.logger.error(f'{caller_filename} - {message}')

LOGGER = Logger()
