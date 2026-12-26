"""The names of all tables, in an order that respects their links."""
import re

from .db import SCHEMA

TABLES = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", SCHEMA.read_text())
