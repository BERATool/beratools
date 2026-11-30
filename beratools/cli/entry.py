"""Unified BERATools CLI entry point."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from beratools.utility.env_checks import put_conda_dlls_on_path

# Before any tool imports numpy: the environment's DLL folders go first on PATH, for a start
# without activating it (e.g. from an IDE)
put_conda_dlls_on_path()

from beratools.core.registry import get_registry, tool_function  # noqa: E402
from beratools.utility.tool_args import CallMode, to_bool  # noqa: E402


def tool_aliases() -> dict[str, str]:
    """{cli_name: tool_api} for every tool of the loaded modules."""
    return get_registry().cli_names()


def _load_tools_config() -> dict[str, dict[str, Any]]:
    return get_registry().by_api()


def _parse_subtype(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        return [token.strip() for token in value.split("|") if token.strip()]
    return []


def _to_bool(value: Any) -> bool:
    try:
        return to_bool(value, strict=True)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _coerce_value(value: Any, subtype: str) -> Any:
    if subtype == "bool":
        return _to_bool(value)
    if subtype == "int":
        return int(value)
    if subtype == "float":
        return float(value)
    return value


def _argparse_type_for_param(param: dict[str, Any]):
    ptype = param.get("type")
    subtypes = _parse_subtype(param.get("subtype"))
    subtype = subtypes[0] if subtypes else ""

    if ptype == "number":
        if subtype == "int":
            return int
        return float

    if ptype == "list":
        if subtype == "bool":
            return _to_bool
        if subtype == "int":
            return int
        if subtype == "float":
            return float
        return str

    return str


def _add_framework_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("-p", "--processes", type=int, default=0, help="Number of CPU processes (default: 0)")
    parser.add_argument(
        "-c",
        "--call_mode",
        default=CallMode.CLI.value,
        help="Tool call mode: CLI or GUI (default: CLI)",
    )
    parser.add_argument(
        "-l",
        "--log_level",
        default="INFO",
        help="Logging level: DEBUG, INFO, WARNING, ERROR (default: INFO)",
    )


def _add_tool_args(parser: argparse.ArgumentParser, tool_cfg: dict[str, Any]) -> None:
    required_group = parser.add_argument_group("Required Parameters")
    optional_group = parser.add_argument_group("Optional Parameters")

    for param in tool_cfg.get("parameters", []):
        variable = param.get("variable")
        if not variable:
            continue

        ptype = _argparse_type_for_param(param)
        optional = bool(param.get("optional", False))
        default = param.get("default")
        required = not optional
        help_text = (param.get("description") or "").replace("%", "%%")

        kwargs: dict[str, Any] = {
            "required": required,
            "help": help_text,
            "type": ptype,
        }

        if optional and default not in (None, ""):
            subtypes = _parse_subtype(param.get("subtype"))
            subtype = subtypes[0] if subtypes else ""
            kwargs["default"] = _coerce_value(default, subtype)

        if param.get("type") == "list" and isinstance(param.get("data"), list):
            subtypes = _parse_subtype(param.get("subtype"))
            subtype = subtypes[0] if subtypes else ""
            kwargs["choices"] = [_coerce_value(choice, subtype) for choice in param.get("data", [])]

        target_group = optional_group if optional else required_group
        target_group.add_argument(f"--{variable}", **kwargs)


def _get_subparser(parser: argparse.ArgumentParser, name: str) -> argparse.ArgumentParser | None:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action.choices.get(name)
    return None


def _build_parser(prog: str, tools_cfg: dict[str, dict[str, Any]]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=prog, description="BERATools unified CLI")
    subparsers = parser.add_subparsers(dest="command")

    gui_parser = subparsers.add_parser("gui", help="Launch BERATools GUI")
    gui_parser.set_defaults(handler=lambda _args: launch_gui())

    list_parser = subparsers.add_parser("list-tools", help="List available short tool commands")
    list_parser.set_defaults(handler=lambda _args: print_tool_list())

    for short_name, tool_api in tool_aliases().items():
        tool_cfg = tools_cfg.get(tool_api)
        if tool_cfg is None:
            continue

        tool_parser = subparsers.add_parser(short_name, help=tool_cfg.get("info", ""))
        _add_tool_args(tool_parser, tool_cfg)
        _add_framework_args(tool_parser)
        tool_parser.set_defaults(tool_api=tool_api, handler=run_tool_command)

    return parser


def _resolve_tool_function(tool_api: str):
    return tool_function(tool_api)


def run_tool_command(args: argparse.Namespace) -> int:
    from beratools.utility import env_checks

    env_checks.configure_gdal_proj_environment()
    env_checks.warn_gdal_proj_env()

    tool_api = args.tool_api
    fn = _resolve_tool_function(tool_api)
    payload = vars(args).copy()
    payload.pop("command", None)
    payload.pop("handler", None)
    payload.pop("tool_api", None)
    fn(**payload)
    return 0


def launch_gui() -> int:
    from beratools.gui.main import gui_main

    gui_main()
    return 0


def print_tool_list() -> int:
    print("Available tools:")
    for short_name, tool_api in tool_aliases().items():
        print(f"- {short_name} ({tool_api})")
    return 0


def print_basic_info(prog: str) -> int:
    print("BERATools CLI")
    print(f"Alias: {prog}")
    print("Use 'gui' to launch the GUI.")
    print("Use '--help' to see all commands.")
    print("Use 'list-tools' to list tool subcommands.")
    return 0


def run(argv: list[str] | None = None, prog_name: str | None = None) -> int:
    import sys

    if argv is None:
        argv = sys.argv[1:]

    prog = prog_name or Path(sys.argv[0]).name
    tools_cfg = _load_tools_config()
    parser = _build_parser(prog=prog, tools_cfg=tools_cfg)

    if not argv:
        return print_basic_info(prog)

    if len(argv) == 1 and argv[0] in tool_aliases():
        subparser = _get_subparser(parser, argv[0])
        if subparser is not None:
            subparser.print_help()
            return 0

    args = parser.parse_args(argv)
    handler = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 0
    return int(handler(args))
