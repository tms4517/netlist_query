#!/usr/bin/env python3
"""MCP access to the upstream slang-netlist and slang-report CLIs."""

from collections import defaultdict, deque
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any, Literal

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


class CrossingResult(TypedDict):
    ok: bool
    exit_code: int | None
    stderr: str
    error: str | None
    command: list[str]
    registers: int
    clocks: list[dict[str, Any]]
    unclocked: list[str]
    summary: list[dict[str, Any]]
    crossings: list[dict[str, Any]]
    truncated: bool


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
    use_saved_netlist: bool = True,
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
    If the server has NETLIST_QUERY_NETLIST configured and a dump exists for top,
    that dump is loaded instead of compiling design_args (command shows
    --load-netlist), so design_args may be empty. Leave use_saved_netlist true
    unless the user explicitly asks to analyse RTL changes not yet on main.
    """
    design_args, configured = configured_netlist(design_args, top, cwd, use_saved_netlist)
    full_design_args = build_design_args(design_args, top, None if configured else black_boxes)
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


def analyze_clock_crossings(graph: dict[str, Any], limit: int) -> dict[str, Any]:
    nodes = {node["id"]: node for node in graph["nodes"]}
    files = graph.get("fileTable", [])
    inputs: dict[int, list[dict]] = defaultdict(list)
    outputs: dict[int, list[dict]] = defaultdict(list)
    for edge in graph["edges"]:
        if not edge.get("disabled"):
            inputs[edge["target"]].append(edge)
            outputs[edge["source"]].append(edge)
    states = [i for i, node in nodes.items() if node["kind"] == "State"]

    def is_data(edge: dict) -> bool:
        return edge.get("edgeKind", "None") == "None"

    def name(i: int) -> str:
        return nodes[i].get("path") or f"<{nodes[i]['kind']} {i}>"

    def location(i: int) -> str:
        loc = nodes[i].get("location")
        if not loc:
            return ""
        index = loc.get("fileIndex", -1)
        source = files[index] if 0 <= index < len(files) else "?"
        return f"{source}:{loc.get('line')}:{loc.get('column')}"

    # Everything in some register's data fan-in; separates resets/enables from clocks.
    data: set[int] = set()
    stack = [e["source"] for s in states for e in inputs[s] if is_data(e)]
    while stack:
        i = stack.pop()
        if i not in data:
            data.add(i)
            if nodes[i]["kind"] != "State":
                stack.extend(e["source"] for e in inputs[i] if is_data(e))

    root_cache: dict[int, frozenset[str]] = {}

    def clock_roots(pin: int) -> frozenset[str]:
        if pin in root_cache:
            return root_cache[pin]
        seen: set[int] = set()
        found: set[int] = set()
        stack = [pin]
        while stack:
            i = stack.pop()
            if i in seen or nodes[i]["kind"] == "Constant":
                continue
            seen.add(i)
            sources = [e["source"] for e in inputs[i] if is_data(e)]
            if nodes[i]["kind"] == "State" or not sources:
                found.add(i)
            else:
                stack.extend(sources)
        undriven = {i for i in found if nodes[i]["kind"] != "State"}
        # Prefer true clock sources over gate enables, mux selects and divider registers.
        tiers = [undriven - data, undriven, found - data, found]
        roots = next((tier for tier in tiers if tier), set())
        root_cache[pin] = frozenset(name(i) for i in roots)
        return root_cache[pin]

    domain: dict[int, str] = {}
    unclocked: list[str] = []
    for s in states:
        pins = {e["source"] for e in inputs[s] if not is_data(e)}
        if len(pins) > 1:
            pins = {p for p in pins if p not in data} or pins
        roots = frozenset().union(*(clock_roots(p) for p in pins))
        if roots:
            domain[s] = " | ".join(sorted(roots))
        elif name(s) not in unclocked:
            unclocked.append(name(s))

    by_domain: dict[str, list[int]] = defaultdict(list)
    for s, clock in domain.items():
        by_domain[clock].append(s)
    found_crossings: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    targets: dict[tuple[str, str, str, str], set[int]] = defaultdict(set)
    for clock, sources in by_domain.items():
        seen: set[int] = set(sources)
        queue = deque(e for s in sources for e in outputs[s])
        while queue:
            edge = queue.popleft()
            i = edge["target"]
            if nodes[i]["kind"] == "State":
                target_clock = domain.get(i)
                if target_clock and target_clock != clock:
                    pin = "data" if is_data(edge) else "clock_or_reset"
                    key = (clock, target_clock, name(i), pin)
                    found_crossings.setdefault(key, {
                        "source_clock": clock, "destination_clock": target_clock,
                        "destination": name(i), "location": location(i), "pin": pin})
                    targets[key].add(i)
                continue
            if is_data(edge) and i not in seen:
                seen.add(i)
                queue.extend(outputs[i])

    # Collect every foreign-clock register converging on each destination.
    for key, entry in found_crossings.items():
        clock, _, _, pin = key
        stack = [e["source"] for t in targets[key] for e in inputs[t]
                 if is_data(e) == (pin == "data")]
        seen = set()
        sources: set[str] = set()
        while stack:
            i = stack.pop()
            if i in seen:
                continue
            seen.add(i)
            if nodes[i]["kind"] == "State":
                if domain.get(i) == clock:
                    sources.add(name(i))
            else:
                stack.extend(e["source"] for e in inputs[i] if is_data(e))
        entry["source_count"] = len(sources)
        entry["sources"] = sorted(sources)[:20]

    crossings = sorted(found_crossings.values(), key=lambda c: (
        c["source_clock"], c["destination_clock"], c["destination"], c["pin"]))
    pairs: dict[tuple[str, str], dict[str, Any]] = {}
    for c in crossings:
        pair = pairs.setdefault((c["source_clock"], c["destination_clock"]), {
            "source_clock": c["source_clock"], "destination_clock": c["destination_clock"],
            "destinations": 0, "multi_source": 0, "clock_or_reset_pin": 0})
        pair["destinations"] += 1
        pair["multi_source"] += c["source_count"] > 1
        pair["clock_or_reset_pin"] += c["pin"] == "clock_or_reset"
    counts: dict[str, set[str]] = defaultdict(set)
    for s, clock in domain.items():
        counts[clock].add(name(s))
    clocks = [{"clock": clock, "registers": len(regs)} for clock, regs in sorted(counts.items())]
    return {"registers": len({name(s) for s in states}), "clocks": clocks,
            "unclocked": unclocked, "summary": list(pairs.values()),
            "crossings": crossings[:limit], "truncated": len(crossings) > limit}


def saved_netlist(design_args: list[str]) -> str:
    for index, arg in enumerate(design_args):
        if arg == "--load-netlist" and index + 1 < len(design_args):
            return design_args[index + 1]
        if arg.startswith("--load-netlist="):
            return arg.split("=", 1)[1]
    return ""


def configured_netlist(design_args: list[str], top: str, cwd: str,
                       use_saved_netlist: bool) -> tuple[list[str], bool]:
    template = os.environ.get("NETLIST_QUERY_NETLIST", "")
    if (not use_saved_netlist or not template or saved_netlist(design_args)
            or not re.fullmatch(r"[\w$]+", top)):
        return design_args, False
    path = Path(cwd) / template.replace("{top}", top)
    if not path.is_file():
        return design_args, False
    return ["--load-netlist", os.fspath(path)], True


_graph_cache: dict[Path, tuple[tuple[int, int], dict[str, Any]]] = {}


def load_graph(path: Path) -> dict[str, Any]:
    stat = path.stat()
    stamp = (stat.st_mtime_ns, stat.st_size)
    cached = _graph_cache.get(path)
    if cached and cached[0] == stamp:
        return cached[1]
    graph = json.loads(path.read_text())
    # Keep only the latest dump to bound memory.
    _graph_cache.clear()
    _graph_cache[path] = (stamp, graph)
    return graph


@server.tool()
def clock_crossings(
    design_args: list[str],
    cwd: str,
    top: str,
    limit: int = 500,
    timeout: int = 600,
    design_env: dict[str, str] | None = None,
    black_boxes: list[str] | None = None,
    use_saved_netlist: bool = True,
) -> CrossingResult:
    """Exhaustively list registers fed by a register on a different clock.

    Builds the netlist once, assigns every register a clock by tracing its
    clock pin back through ports, buffers, gates and muxes to the undriven
    source (top input, black-box output or generating register), then walks
    the combinational fan-out of every register to the next registers.
    Each crossing reports source and destination clock, the destination
    register, the source-clock registers converging on it (source_count, first
    20 names; more than one usually means a multi-bit or reconvergent
    crossing), and whether it lands on a data or a clock/reset pin. summary counts all
    crossings per clock pair; crossings is capped at limit. Prefer a dumped
    graph: pass --load-netlist <json> in design_args and the server reads it
    directly (cached until the file changes) without recompiling; a dump
    configured with NETLIST_QUERY_NETLIST is used automatically (design_args
    may then be empty) unless use_saved_netlist is false; leave it true unless
    the user explicitly asks to analyse RTL changes not yet on main. Otherwise
    use the same design_args, cwd, top and design_env as query_netlist. Then
    use query_netlist path to inspect a crossing.
    Black-boxed clock cells start a new clock at their outputs, so avoid
    black-boxing clock buffers, gates and muxes. Source-level structural
    result; it does not recognise synchronizers or replace a CDC sign-off tool.
    """
    if limit < 1:
        raise ValueError("limit must be positive")
    if any(arg == "--save-netlist" or arg.startswith("--save-netlist=") for arg in design_args):
        raise ValueError("clock_crossings manages --save-netlist itself")
    empty = {"registers": 0, "clocks": [], "unclocked": [], "summary": [],
             "crossings": [], "truncated": False}
    design_args, configured = configured_netlist(design_args, top, cwd, use_saved_netlist)
    saved = saved_netlist(design_args)
    if saved:
        if black_boxes and not configured:
            raise ValueError("black_boxes cannot be applied to a saved netlist")
        build_design_args(design_args, top)
        path = (Path(cwd) / saved).resolve()
        process = {"ok": True, "exit_code": None, "stderr": "", "error": None,
                   "command": ["load", os.fspath(path)]}
        try:
            graph = load_graph(path)
        except (OSError, ValueError) as error:
            return {**process, **empty, "ok": False, "error": f"cannot read netlist: {error}"}
        return {**process, **analyze_clock_crossings(graph, limit)}
    with tempfile.TemporaryDirectory() as directory:
        graph_file = Path(directory) / "netlist.json"
        result = run_tool("slang-netlist", [*build_design_args(design_args, top, black_boxes),
                                            "--save-netlist", os.fspath(graph_file)],
                          cwd, timeout, design_env)
        process = {key: result[key] for key in ("ok", "exit_code", "stderr", "error", "command")}
        if not result["ok"]:
            return {**process, **empty}
        try:
            graph = json.loads(graph_file.read_text())
        except (OSError, ValueError) as error:
            return {**process, **empty, "ok": False, "error": f"cannot read netlist: {error}"}
    return {**process, **analyze_clock_crossings(graph, limit)}


if __name__ == "__main__":
    server.run(transport="stdio")
