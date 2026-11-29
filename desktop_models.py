"""Friendly model labels and validation of a compatible model catalog."""
from __future__ import annotations

import re

PRESETS = (
    "anthropic/claude-haiku-4-5",
    "anthropic/claude-sonnet-4-6",
    "anthropic/claude-haiku-5-5",
    "anthropic/claude-sonnet-5-5",
    "anthropic/claude-opus-5-5",
)


def label(model):
    name = model.split("/", 1)[-1]
    match = re.fullmatch(r"claude-(haiku|sonnet|opus|fable)-(\d+)-(\d+)(?:-(\d{8}))?", name)
    if not match:
        return model
    family, major, minor, dated = match.groups()
    role = {"haiku": "быстрая", "sonnet": "универсальная", "opus": "для сложных задач",
            "fable": "флагманская"}[family]
    return f"Claude {family.title()} {major}.{minor}" + (f" ({dated})" if dated else "") + f" · {role}"


def catalog_ids(value):
    if not isinstance(value, dict) or not isinstance(value.get("data"), list):
        raise ValueError("Провайдер вернул неизвестный формат списка моделей.")
    found = set()
    for item in value["data"][:5000]:
        name = item.get("id", "") if isinstance(item, dict) else ""
        if isinstance(name, str) and re.fullmatch(r"(?:anthropic/)?claude-[a-z0-9][a-z0-9.-]{0,110}", name):
            found.add(name)
    return sorted(found, key=lambda name: label(name).casefold())
