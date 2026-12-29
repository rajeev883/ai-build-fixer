"""Shared by the tests that need a real PostgreSQL."""

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from build_fixer.backend.settings import DEFAULT_DATABASE_URL

URL = os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
PASSWORD = os.environ.get("DATABASE_PASSWORD", "")


@contextmanager
def empty_database() -> Iterator[str]:
    """The address of a new database, which is deleted at the end."""
    name = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(URL, password=PASSWORD, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        yield make_conninfo(URL, dbname=name)
        connection.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
