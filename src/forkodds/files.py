"""Loads worlds and agents from a user's own Python files."""

import importlib.util
import inspect
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

from forkodds.agent import Model
from forkodds.world import World, WorldError, describe
from forkodds.worlds import READY_MADE


def load_world(name: str) -> type[World]:
    """Find a ready-made world, or the one in a file. ``file.py:Name`` picks one of several."""
    if name in READY_MADE:
        return READY_MADE[name]
    file, wanted = _split(name)
    if file is None:
        raise WorldError(f"{name} is neither a file nor one of: {', '.join(READY_MADE)}")
    module = _run_file(file)
    found = {
        key: value
        for key, value in vars(module).items()
        if inspect.isclass(value)
        and issubclass(value, World)
        and value.__module__ == module.__name__
    }
    if wanted in found:
        return found[wanted]
    if len(found) == 1 and not wanted:
        return next(iter(found.values()))
    if not found:
        raise WorldError(f"{file} has no class based on World.")
    raise WorldError(f"Choose one: {', '.join(f'{file}:{key}' for key in found)}")


def load_agent(name: str) -> Model:
    """Use a function from a file as the AI, such as ``my_agent.py:answer``."""
    from forkodds.models.chat import FunctionModel

    function = load_function(name)
    return FunctionModel(name.replace("\\", "/").rpartition("/")[2].replace(".py:", "."), function)


def load_function(name: str) -> Callable[..., Any]:
    file, wanted = _split(name)
    if file is None and ".py:" in name:
        raise WorldError(f"There is no file {name.rpartition(':')[0]}.")
    if file is None or not wanted:
        raise WorldError(f"{name}: name a file and a function, such as my_agent.py:answer")
    function = getattr(_run_file(file), wanted, None)
    if not callable(function):
        raise WorldError(f"{file} has no function called {wanted}.")
    return function  # type: ignore[no-any-return]


def _split(name: str) -> tuple[Path | None, str]:
    """Split ``file.py:Name`` into an existing file and a name, which may be empty."""
    path, _, wanted = name.rpartition(".py")
    file = Path(path + ".py")
    return (file if path and file.is_file() else None), wanted.removeprefix(":")


def _run_file(file: Path) -> ModuleType:
    name = f"forkodds_user_{file.stem}"  # Can't be mistaken for an installed package.
    spec = importlib.util.spec_from_file_location(name, file)
    if spec is None or spec.loader is None:
        raise WorldError(f"{file} can't be read as Python")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # Dataclasses in the file look themselves up here.
    sys.path.insert(0, str(file.resolve().parent))  # So that it can import its neighbours.
    try:
        spec.loader.exec_module(module)
    except SyntaxError as problem:
        raise WorldError(f"{problem.filename}, line {problem.lineno}: {problem.msg}") from None
    except WorldError as problem:
        raise WorldError(f"{file}: {problem}") from None
    except Exception as problem:
        raise WorldError(f"{file} could not be loaded: {describe(problem)}") from problem
    return module
