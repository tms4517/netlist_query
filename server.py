#!/usr/bin/env python3
"""MCP access to the upstream slang-netlist and slang-report CLIs."""

import os
from pathlib import Path
import subprocess
from typing import Literal

from mcp.server.fastmcp import FastMCP
from typing_extensions import TypedDict


ROOT = Path(__file__).resolve().parent
BIN_DIR = Path(os.environ.get("SLANG_NETLIST_BIN_DIR", ROOT / ".deps/build/bin"))
server = FastMCP("netlist-query")


class ToolResult(TypedDict):
    ok: bool
    exit_code: int | None
    stdout: str
    stderr: str
    error: str | None
    command: list[str]


def build_design_args(design_args: list[str], top: str,
                      black_boxes: list[str] | None = None) -> list[str]:
    if not top.strip():
        raise ValueError("top must name the configured top-level design module")
    if any(arg in {"--top", "-top", "--black-box"} or
           arg.startswith(("--top=", "-top=", "--black-box="))
           for arg in design_args):
        raise ValueError("pass top and black_boxes as dedicated tool arguments")

    result = [*design_args, "--top", top]
    for pattern in black_boxes or []:
        if not pattern.strip():
            raise ValueError("black-box patterns must not be empty")
        result.extend(["--black-box", pattern])
    return result


def run_tool(tool: str, arguments: list[str], cwd: str, timeout: int,
             design_env: dict[str, str] | None = None) -> ToolResult:
    if not 1 <= timeout <= 3600:
        raise ValueError("timeout must be between 1 and 3600 seconds")
    command = [str(BIN_DIR / tool), *arguments]
    try:
        result = subprocess.run(command, cwd=cwd, env={**os.environ, **(design_env or {})},
                    capture_output=True, text=True,
                                errors="replace", timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"ok": False, "exit_code": None, "stdout": "", "stderr": "",
            "error": str(error), "command": command}
    return {"ok": result.returncode == 0, "exit_code": result.returncode,
            "stdout": result.stdout, "stderr": result.stderr, "error": None, "command": command}


@server.tool()
def query_netlist(
    action: Literal["find", "find_regex", "registers", "fan_in", "fan_out",
                    "drivers", "sensitivity", "constant_drivers", "path", "comb_loops"],
    design_args: list[str],
    cwd: str,
    top: str,
    signal: str = "",
    destination: str = "",
    scope: str = "",
    name: str = "",
    timeout: int = 300,
    design_env: dict[str, str] | None = None,
    black_boxes: list[str] | None = None,
) -> ToolResult:
    """Query an elaborated RTL netlist using the configured design top.

    For a workspace question, inspect the relevant synthesis, lint, or simulation
    setup to determine the top, sources, includes, defines, parameters and cwd.
    Resolve required file-list variables from workspace configuration and pass
    them in design_env. Never substitute a leaf module for the configured top.
    Use black_boxes for identified tech-cell or memory models that prevent
    elaboration; keep the configured top unchanged.
    signal is a hierarchical name (or pattern for find/find_regex); path uses
    signal as its start and destination as its endpoint. scope and name are
    optional upstream filters for supported node-listing queries. design_env
    supplies file-list variables for this request without changing the server environment.
    """
    full_design_args = build_design_args(design_args, top, black_boxes)
    flags = {"find": "--find", "find_regex": "--find-regex", "fan_in": "--fan-in",
             "fan_out": "--fan-out", "drivers": "--drivers", "sensitivity": "--sensitivity",
             "constant_drivers": "--constant-drivers"}
    filterable = {"find", "find_regex", "registers", "fan_in", "fan_out", "sensitivity"}
    if (scope or name) and action not in filterable:
        raise ValueError(f"scope and name filters are not supported for {action}")
    if action in flags:
        if not signal:
            raise ValueError(f"{action} requires signal")
        options = [flags[action], signal]
    elif action == "path":
        if not signal or not destination:
            raise ValueError("path requires signal and destination")
        options = ["--from", signal, "--to", destination]
    else:
        options = ["--report-registers" if action == "registers" else "--comb-loops"]
    if action not in ("path", "comb_loops"):
        options += ["--format", "json"]
    if scope:
        options += ["--scope", scope]
    if name:
        options += ["--name", name]
    return run_tool("slang-netlist", [*full_design_args, *options], cwd, timeout, design_env)


@server.tool()
def report_design(
    kind: Literal["ports", "variables", "drivers"],
    design_args: list[str],
    cwd: str,
    top: str,
    scope: str = "",
    name: str = "",
    timeout: int = 300,
    design_env: dict[str, str] | None = None,
    black_boxes: list[str] | None = None,
) -> ToolResult:
    """Report elaborated ports, variables, or AST drivers as JSON.

    Use the configured top-level design module; never substitute a leaf module.
    scope and name accept upstream glob patterns.
    design_args are Slang CLI arguments excluding --top, cwd controls relative
    file-list and source paths, and design_env supplies file-list variables.
    """
    full_design_args = build_design_args(design_args, top)
    options = [f"--{kind}", "--format", "json"]
    if scope:
        options += ["--scope", scope]
    if name:
        options += ["--name", name]
    return run_tool("slang-report", [*full_design_args, *options], cwd, timeout, design_env)


if __name__ == "__main__":
    server.run(transport="stdio")
