"""The contract with wevie: tests/contract/summary.schema.json.

Here we check that the schema and parse_summary agree: whatever the schema accepts parses, and the
changes the schema refuses are refused by the parser too.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
import pytest

from custom_components.wevie.api import WevieResponseError, parse_summary

from .conftest import load_summary

SCHEMA = json.loads((Path(__file__).parent / "contract" / "summary.schema.json").read_text())
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())


def test_schema_is_valid() -> None:
    Draft202012Validator.check_schema(SCHEMA)


def test_fixture_follows_the_contract() -> None:
    VALIDATOR.validate(load_summary())


def _leaves(value: Any, path: tuple = ()) -> list[tuple]:
    if isinstance(value, dict):
        return [leaf for key, child in value.items() for leaf in _leaves(child, (*path, key))] or [path]
    return [path]


def _set(data: dict, path: tuple, value: Any) -> None:
    for key in path[:-1]:
        data = data[key]
    data[path[-1]] = value


def _drop(data: dict, path: tuple) -> None:
    for key in path[:-1]:
        data = data[key]
    del data[path[-1]]


SUMMARY = load_summary()
PATHS = [path for path in _leaves(SUMMARY) if path]
WRONG_VALUES = [None, "text", 1.5, True, [], {}]


@pytest.mark.parametrize("path", PATHS, ids=".".join)
def test_parser_refuses_a_missing_field_the_schema_requires(path: tuple) -> None:
    data = copy.deepcopy(SUMMARY)
    _drop(data, path)
    if VALIDATOR.is_valid(data):
        parse_summary(data)
    else:
        with pytest.raises(WevieResponseError):
            parse_summary(data)


@pytest.mark.parametrize("path", PATHS, ids=".".join)
@pytest.mark.parametrize("value", WRONG_VALUES, ids=repr)
def test_parser_and_schema_agree_on_every_value(path: tuple, value: Any) -> None:
    data = copy.deepcopy(SUMMARY)
    _set(data, path, value)
    if VALIDATOR.is_valid(data):
        parse_summary(data)
    else:
        with pytest.raises(WevieResponseError):
            parse_summary(data)
