from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row


@contextmanager
def connect(database_url):
    connection = psycopg.connect(database_url, connect_timeout=2, row_factory=dict_row)
    try:
        yield connection
    finally:
        connection.close()


@contextmanager
def transaction(database_url):
    connection = psycopg.connect(database_url, connect_timeout=2, row_factory=dict_row)
    try:
        with connection:
            yield connection
    finally:
        connection.close()
