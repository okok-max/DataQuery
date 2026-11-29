"""Deterministic Chinese phrase/SQL identifier tokens for GIN array retrieval.

Chinese uses character n-grams, not an English full-text parser or a claim of
linguistic word segmentation. Keep the index/query tokenization identical.
"""
import re
import unicodedata


LEXICAL_VERSION = 1
_LATIN = re.compile(r'[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*')
_HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff]+')
_STOP = set('''a an the is are was were be been to of in on for by and or not as
    select from where join left right inner outer cross full with union all
    group order having limit offset asc desc null true false case when then
    else end over partition rows between unbounded preceding following distinct
    count sum avg min max coalesce cast extract date timestamp interval
    sql postgresql postgres source version review draft unknown shared
    business definition example table column field find show return please
    how what which does do can this that it its into if exists current_timestamp'''.split())


def identifier_terms(text: str) -> list[str]:
    """Preserve complete names and their qualified components; ignore SQL words."""
    terms = set()
    for match in _LATIN.finditer(unicodedata.normalize('NFKC', text)):
        name = match.group().lower()
        for token in (name, *name.split('.')):
            if len(token) > 1 and token not in _STOP:
                terms.add(token)
    return sorted(terms)


def keyword_terms(text: str) -> list[str]:
    text = unicodedata.normalize('NFKC', text)
    terms = set(identifier_terms(text))
    for match in _LATIN.finditer(text):
        # SalesYTD -> Sales YTD, sales_order -> sales order, while preserving
        # the exact identifier above for field-name queries.
        expanded = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', match.group())
        terms.update(identifier_terms(expanded.replace('_', ' ')))
    for match in _HAN.finditer(text):
        phrase = match.group()
        for width in (2, 3, 4):
            terms.update(phrase[i:i + width] for i in range(len(phrase) - width + 1))
    return sorted(terms)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def index_terms(title: str, content: str, metadata: dict) -> tuple[list[str], list[str]]:
    """Only index retrieval content, never credentials/ACL/provenance JSON."""
    names = ' '.join(value for key in (
        'tables', 'table_names', 'fields', 'field_names', 'columns', 'required_fields',
    ) for value in _strings(metadata.get(key)))
    aliases = ' '.join(_strings(metadata.get('aliases')))
    keywords = keyword_terms(f'{title}\n{aliases}\n{names}\n{content}')
    fields = identifier_terms(f'{names}\n{content}')
    return keywords, fields
