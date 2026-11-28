from typing import *
import sqlite3
import os
import datetime
import logging
from pathlib import Path
from functools import wraps
import pickle
import hashlib

F = TypeVar("F", bound=Callable[..., Any])

log = logging.getLogger('cached_function')


def encode(value: Any) -> bytes:
    return pickle.dumps(value, protocol=4)


def get_hash(value: Any) -> bytes:
    return hashlib.sha256(encode(value)).digest()


def init_db(name: str):
    db_path = os.path.expanduser(f'~/.cache/{name}-cache.sqlite')
    cache = sqlite3.connect(db_path)
    cache.execute('create table if not exists cache (args blob, kwargs blob, return_value blob, timestamp integer, unique(args, kwargs))')
    cache.execute('create index if not exists cache_args on cache(args)')
    cache.execute('create index if not exists cache_timestamp on cache(timestamp)')
    cache.execute('create index if not exists cache_kwargs on cache(kwargs)')
    return cache


def add_cache_entry(name: str, args: tuple, kwargs: dict, return_value: Any):
    cache = init_db(name)
    now_timestamp = int(datetime.datetime.now().timestamp())
    cache.execute('insert or replace into cache (args, kwargs, return_value, timestamp) values (?, ?, ?, ?)', (get_hash(args), get_hash(kwargs), encode(return_value), now_timestamp))
    cache.commit()


def delete_cache_entry(name: str, args: tuple, kwargs: dict):
    cache = init_db(name)
    cache.execute('delete from cache where args is ? and kwargs is ?', (pickle.dumps(args), pickle.dumps(kwargs)))
    cache.commit()


def cached_function(name: str | None=None, days=28.0) -> Callable[[F], F]:

    def ed(func: F) -> F:
        nonlocal name
        if name is None:
            name = func.__name__
            if hasattr(func, '__module__'):
                name = func.__module__ + '.' + name

        seconds = int(days * 24 * 60 * 60)

        cache = init_db(name)

        cache.execute('delete from cache where timestamp < ?', (datetime.datetime.now().timestamp() - seconds, ))
        cache.commit()

        @wraps(func)
        def cached_func(*args, **kwargs):
            log.debug(f'Checking cache for {name} with args={args} kwargs={kwargs}')

            row = cache.execute('select return_value, timestamp from cache where args is ? and kwargs is ?', (get_hash(args), get_hash(kwargs))).fetchone()
            cache.commit()

            now_timestamp = int(datetime.datetime.now().timestamp())

            if row is not None:
                return_value, timestamp = row
                if timestamp > now_timestamp - seconds:
                    log.debug('Cache hit!')
                    return pickle.loads(return_value)
                else:
                    log.debug(f'Too old: {timestamp} < {datetime.datetime.now().timestamp()} - {seconds}')
            else:
                log.debug('Cache miss')

            return_value = func(*args, **kwargs)

            add_cache_entry(name, args, kwargs, return_value)

            return return_value

        return cached_func
    return ed


def is_cache_hit(name: str | None=None, days=28.0) -> Callable[[F], Callable[..., bool]]:

    def ed(func: F) -> Callable[..., bool]:
        nonlocal name
        if name is None:
            name = func.__name__
            if hasattr(func, '__module__'):
                name = func.__module__ + '.' + name

        log.debug(f'Using name: "{name}"')

        seconds = int(days * 24 * 60 * 60)

        cache = init_db(name)

        cache.execute('delete from cache where timestamp < ?', (datetime.datetime.now().timestamp() - seconds, ))
        cache.commit()

        def cached_func(*args, **kwargs):
            log.debug(f'Checking cache for {name} with args={args} kwargs={kwargs}')

            row = cache.execute('select return_value, timestamp from cache where args is ? and kwargs is ?', (get_hash(args), get_hash(kwargs))).fetchone()
            cache.commit()

            now_timestamp = int(datetime.datetime.now().timestamp())

            if row is not None:
                return_value, timestamp = row
                if timestamp > now_timestamp - seconds:
                    return True
                else:
                    return False
            else:
                return False

        return cached_func

    return ed

    
if __name__ == '__main__':
    import requests

    logging.basicConfig(level=logging.DEBUG)
    get = cached_function(requests.get)

    response = get('https://www.sqlitetutorial.net/sqlite-delete/', headers={'User-Agent': 'Mozilla/5.0 (platform; rv:gecko-version) Gecko/gecko-trail Firefox/firefox-version'})
    