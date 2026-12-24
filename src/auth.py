import os

import psycopg
from anthropic import Anthropic
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()


def connect_neon(dsn: str | None = None) -> psycopg.Connection:
    """Read-only connection to the synthetic database."""
    conn = psycopg.connect(dsn or os.environ["NEON_CONNECT"], row_factory=dict_row)
    conn.read_only = True
    return conn


def get_ant_client() -> Anthropic:
    return Anthropic()  # reads ANTHROPIC_API_KEY
