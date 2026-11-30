"""
Tool registry: the merged toolbox of every module.

Each module describes its tools in its own tools.json. The registry finds those files, checks each one
against gui/assets/module.schema.json and against the others, and merges them into one toolbox that
the GUI, CLI and pipeline read. A module whose file breaks a rule is skipped with a warning that names
the problem; the other modules still load.

A module or tool with "status": "wip" is work in progress: it is left out of the registry, so the
GUI, CLI and pipelines don't offer it, unless the environment variable BERATOOLS_WIP is set to 1.
Its code is also left out of the packages (see the excludes in pyproject.toml), so with BERATOOLS_WIP
set an installed copy still leaves out a WIP tool whose code isn't there.

A module's requires_frame names the frame versions it works with, e.g. ">=0.7"; a module that
doesn't include this frame's version (beratools.__version__) is skipped like a broken one.
"""

from __future__ import annotations

import copy
import functools
import importlib
import importlib.util
import json
import logging
import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from packaging.specifiers import InvalidSpecifier, SpecifierSet

log = logging.getLogger(__name__)

PACKAGE_DIR = Path(__file__).resolve().parents[1]
ASSETS_DIR = PACKAGE_DIR / "gui" / "assets"
SCHEMA_PATH = ASSETS_DIR / "module.schema.json"
MODULES_DIRS = (PACKAGE_DIR / "modules",)

UNIQUE_TOOL_KEYS = ("name", "tool_api", "cli_name")

WIP_ENV = "BERATOOLS_WIP"


def wip_enabled() -> bool:
    """Whether work-in-progress modules and tools are loaded (BERATOOLS_WIP=1)."""
    return os.environ.get(WIP_ENV, "").strip() == "1"


def _code_exists(tool: dict[str, Any]) -> bool:
    module_name = tool["entry"].partition(":")[0]
    try:
        return importlib.util.find_spec(module_name) is not None
    except ImportError:  # a parent package is missing too
        return False


@dataclass
class Registry:
    """Toolboxes in load order, one per module, and why any module was skipped."""

    toolbox: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def tools(self) -> Iterator[dict[str, Any]]:
        for box in self.toolbox:
            yield from box["tools"]

    def by_api(self) -> dict[str, dict[str, Any]]:
        return {tool["tool_api"]: tool for tool in self.tools()}

    def tool(self, tool_api: str) -> dict[str, Any]:
        for tool in self.tools():
            if tool["tool_api"] == tool_api:
                return tool
        raise ValueError(f"Unsupported tool_api: {tool_api}")

    def cli_names(self) -> dict[str, str]:
        """{cli_name: tool_api} in toolbox order."""
        return {tool["cli_name"]: tool["tool_api"] for tool in self.tools()}

    def as_dict(self) -> dict[str, Any]:
        """Return a copy in the shape of the old beratools.json: {"toolbox": [{category, tools, ...}]}."""
        return {"toolbox": copy.deepcopy(self.toolbox)}


def module_files(modules_dirs: tuple[Path, ...] = MODULES_DIRS) -> list[Path]:
    files = [p for d in modules_dirs for p in d.glob("*/tools.json")]
    return sorted(files, key=lambda p: p.parent.name)


@functools.lru_cache(maxsize=1)
def _schema_validator():
    try:
        import jsonschema
    except ImportError:
        log.warning("jsonschema is not installed; module files are checked without the schema")
        return None
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema)


def _schema_errors(data: Any) -> list[str]:
    validator = _schema_validator()
    if validator is None:
        return _basic_errors(data)
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
    return [f"{_json_path(e.absolute_path)}: {e.message}" for e in errors]


def _basic_errors(data: Any) -> list[str]:
    """Check what the rest of the frame depends on, for when jsonschema is missing."""
    if not isinstance(data, dict):
        return ["the file is not a JSON object"]
    errors = [f"'{k}' is a required property" for k in ("module", "category", "tools") if k not in data]
    tools = data.get("tools")
    if not isinstance(tools, list):
        return errors + ["tools: not a list"]
    for i, tool in enumerate(tools):
        if not isinstance(tool, dict):
            errors.append(f"tools[{i}]: not an object")
            continue
        for key in ("name", "tool_api", "cli_name", "entry", "parameters"):
            if key not in tool:
                errors.append(f"tools[{i}]: '{key}' is a required property")
    return errors


def _json_path(parts: Iterable[Any]) -> str:
    text = ""
    for part in parts:
        text += f"[{part}]" if isinstance(part, int) else (f".{part}" if text else str(part))
    return text or "(top level)"


def _tool_errors(data: dict[str, Any]) -> list[str]:
    """Rules the schema can't express: variables unique in a tool, and links to real variables."""
    errors = []
    for i, tool in enumerate(data["tools"]):
        params = tool["parameters"]
        variables = [p["variable"] for p in params]
        for var in sorted({v for v in variables if variables.count(v) > 1}):
            errors.append(f"tools[{i}] ({tool['name']}): variable '{var}' is used more than once")
        known = set(variables)
        for j, param in enumerate(params):
            where = f"tools[{i}].parameters[{j}] ({param['variable']})"
            if param.get("field_of") and param["field_of"] not in known:
                errors.append(f"{where}: field_of '{param['field_of']}' is not a variable of this tool")
            depends = param.get("depends_on") or {}
            conditions = depends.get("conditions", [depends] if "variable" in depends else [])
            for cond in conditions:
                if cond["variable"] not in known:
                    errors.append(f"{where}: depends_on '{cond['variable']}' is not a variable of this tool")
    return errors


def _clash_errors(data: dict[str, Any], seen: dict[str, dict[str, str]]) -> list[str]:
    """Names, tool_api and cli_name already taken by a module loaded earlier, or twice in this one."""
    errors = []
    own: dict[str, set[str]] = {key: set() for key in UNIQUE_TOOL_KEYS}
    for i, tool in enumerate(data["tools"]):
        for key in UNIQUE_TOOL_KEYS:
            value = tool[key]
            if value in seen[key]:
                errors.append(f"tools[{i}]: {key} '{value}' is already used by module '{seen[key][value]}'")
            elif value in own[key]:
                errors.append(f"tools[{i}]: {key} '{value}' is used more than once in this module")
            own[key].add(value)
    return errors


def _frame_errors(data: dict[str, Any], frame_version: str) -> list[str]:
    spec = data["requires_frame"]
    try:
        # a development frame (0.8.0.dev1, say) still counts as the version it leads to
        fits = SpecifierSet(spec).contains(frame_version, prereleases=True)
    except InvalidSpecifier:
        return [f"requires_frame '{spec}' is not a version range such as '>=0.7'"]
    return [] if fits else [f"needs frame {spec}, this frame is {frame_version}"]


def load_registry(
    paths: Iterable[Path] | None = None, wip: bool | None = None, frame_version: str | None = None
) -> Registry:
    """
    Load and merge module files, in the given order (default: every modules/*/tools.json).

    wip: load work-in-progress modules and tools too; None (the default) reads BERATOOLS_WIP. WIP
    entries are still checked, and still count for name clashes, when they are left out.

    frame_version: the version to check each module's requires_frame against; None (the default) is
    beratools.__version__.
    """
    if wip is None:
        wip = wip_enabled()
    if frame_version is None:
        import beratools

        frame_version = beratools.__version__
    registry = Registry()
    seen: dict[str, dict[str, str]] = {key: {} for key in UNIQUE_TOOL_KEYS}

    for path in module_files() if paths is None else paths:
        path = Path(path)
        label = path.parent.name if path.name == "tools.json" else path.name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            problems = [f"cannot read {path}: {err}"]
        else:
            problems = _schema_errors(data)
            if not problems:
                label = data["module"]
                problems = (
                    _frame_errors(data, frame_version) or _tool_errors(data) or _clash_errors(data, seen)
                )

        if problems:
            registry.errors.extend(f"{label}: {p}" for p in problems)
            log.warning("Module '%s' skipped:\n  %s", label, "\n  ".join(problems))
            continue

        docs_url = data.get("docs_url")
        module_status = data.get("status", "released")
        tools = []
        for tool in data["tools"]:
            for key in UNIQUE_TOOL_KEYS:
                seen[key][tool[key]] = data["module"]
            # a tool in a WIP module is WIP whatever it says itself
            tool["status"] = "wip" if module_status == "wip" else tool.get("status", "released")
            if tool["status"] == "wip" and not (wip and _code_exists(tool)):
                continue
            tool.setdefault("tool_type", "python")
            # a relative tech_link is a page on the module's docs site; a full URL stays as it is
            if docs_url and tool.get("tech_link"):
                tool["tech_link"] = urljoin(docs_url, tool["tech_link"])
            tools.append(tool)

        if not tools:
            log.info("Module '%s' left out: work in progress (set %s=1 to load it)", label, WIP_ENV)
            continue
        registry.toolbox.append(
            {
                "module": data["module"],
                "category": data["category"],
                "description": data.get("description", ""),
                "status": module_status,
                "tools": tools,
            }
        )
    return registry


@functools.lru_cache(maxsize=1)
def get_registry() -> Registry:
    """Return the registry of the installed modules, loaded once per process."""
    return load_registry()


def _split_entry(tool_api: str) -> tuple[str, str]:
    module_name, _, func_name = get_registry().tool(tool_api)["entry"].partition(":")
    return module_name, func_name


def tool_function(tool_api: str):
    """Import and return the function a tool's entry names."""
    module_name, func_name = _split_entry(tool_api)
    return getattr(importlib.import_module(module_name), func_name)


def tool_script(tool_api: str) -> Path:
    """Return the file of the module a tool's entry names, to run as a script in its own process."""
    module_name, _ = _split_entry(tool_api)
    spec = importlib.util.find_spec(module_name)
    if spec is None or spec.origin is None:
        raise ValueError(f"Cannot find module {module_name} for tool {tool_api}")
    return Path(spec.origin)
