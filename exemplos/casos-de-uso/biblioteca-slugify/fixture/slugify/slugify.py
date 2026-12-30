from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

__all__ = ['slugify', 'smart_truncate']

DEFAULT_SEPARATOR = '-'


def smart_truncate(string: str, max_length: int = 0, separator: str = ' ') -> str:
    if not max_length or len(string) <= max_length:
        return string
    return string[:max_length].rsplit(separator, 1)[0]


def slugify(text: str, max_length: int = 0, separator: str = DEFAULT_SEPARATOR, lowercase: bool = True) -> str:
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    if lowercase:
        text = text.lower()
    text = re.sub(r'[^-a-zA-Z0-9]+', '-', text).strip('-')
    text = re.sub(r'-{2,}', '-', text)
    if max_length:
        text = smart_truncate(text, max_length, '-')
    if separator != '-':
        text = text.replace('-', separator)
    return text
