"""Reads settings files, and explains every mistake in terms of the setting to change."""

import tomllib
from collections.abc import Mapping
from difflib import get_close_matches
from fractions import Fraction
from pathlib import Path
from typing import Any

from forkodds.world import WorldError

_NOTHING = object()


class Section:
    """One table of a settings file. ``done`` reports settings that nothing has read."""

    def __init__(self, file: Path, name: str, values: Mapping[str, Any]) -> None:
        self.file = file
        self.name = name
        self._values = dict(values)
        self._read: set[str] = set()

    def __contains__(self, key: str) -> bool:
        return key in self._values

    def wrong(self, key: str, why: str) -> WorldError:
        where = f"{self.name}.{key}" if self.name and key else self.name or key
        return WorldError(f"{self.file.name}: {where} {why}")

    def raw(self, key: str, default: Any = _NOTHING) -> Any:
        self._read.add(key)
        if key not in self._values:
            if default is _NOTHING:
                meant = get_close_matches(key, self._values.keys() - self._read)
                hint = f". Is it what you wrote as {meant[0]}?" if meant else ""
                raise self.wrong(key, f"is missing{hint}")
            return default
        return self._values[key]

    def text(self, key: str, default: Any = _NOTHING) -> Any:
        value = self.raw(key, default)
        if value is not default and not isinstance(value, str):
            raise self.wrong(key, "must be text in quotes")
        return value

    def number(self, key: str, default: Any = _NOTHING, low: float = 0, high: float = 1e15) -> Any:
        value = self.raw(key, default)
        if value is default:
            return value
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise self.wrong(key, "must be a number")
        if not low <= value <= high:
            raise self.wrong(key, f"must be from {low:g} to {high:g}")
        return value

    def words(self, key: str, default: Any = _NOTHING) -> Any:
        value = self.raw(key, default)
        if value is default:
            return value
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise self.wrong(key, 'must be a list of texts, such as ["a", "b"]')
        return value

    def choice(self, key: str, options: Mapping[str, str], default: Any = _NOTHING) -> Any:
        value = self.raw(key, default)
        if value is default:
            return value
        if not isinstance(value, str) or value not in options:
            known = ", ".join(f'"{name}" ({meaning})' for name, meaning in options.items())
            raise self.wrong(key, f"must be one of: {known}")
        return value

    def section(self, key: str) -> "Section":
        value = self.raw(key, {})
        name = f"{self.name}.{key}" if self.name else key
        if not isinstance(value, Mapping):
            raise self.wrong(key, f"must be a table, written as [{name}]")
        return Section(self.file, name, value)

    def names(self) -> list[str]:
        return list(self._values)

    def path(self, key: str, default: Any = _NOTHING) -> Any:
        """A file, looked up from the folder of the settings file."""
        value = self.text(key, default)
        if value is default:
            return value
        found = self.file.parent / value
        if not found.is_file():
            raise self.wrong(key, f"names a file that doesn't exist: {found}")
        return found

    def done(self) -> None:
        self.only(*sorted(self._read))

    def only(self, *names: str) -> None:
        """Report anything that isn't one of these."""
        extra = [key for key in self._values if key not in names]
        if extra:
            known = ", ".join(names)
            meant = get_close_matches(extra[0], names, 1)
            hint = f"Did you mean {meant[0]}? " if meant else ""
            raise self.wrong(extra[0], f"is not a setting. {hint}Known here: {known}")


def read_toml(file: Path) -> Section:
    if not file.exists():
        raise WorldError(f"There is no file {file}.")
    try:
        return Section(file, "", tomllib.loads(read_words(file)))
    except tomllib.TOMLDecodeError as problem:
        raise WorldError(f"{file.name} can't be read: {problem}") from None


def read_words(file: Path) -> str:
    """The text in a file that a person wrote, in any of the ways that Windows saves it."""
    try:
        found = file.read_bytes()
        marked = found.startswith((b"\xff\xfe", b"\xfe\xff"))
        return found.decode("utf-16" if marked else "utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise WorldError(f"{file.name} can't be read. Save it again as UTF-8.") from None
    except OSError as problem:
        raise WorldError(f"{file} can't be read: {problem.strerror}") from None


def read_odds(text: str) -> float:
    try:
        value = float(Fraction(text.replace(" in ", "/").replace(",", "").replace(" ", "")))
    except (ValueError, ZeroDivisionError):
        raise ValueError('must be odds such as "1/1000" or 0.001') from None
    if not 0 < value < 1:
        raise ValueError("must be between 0 and 1")
    return value
