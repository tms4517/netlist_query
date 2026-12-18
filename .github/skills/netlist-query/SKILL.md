---
name: netlist-query
description: "Query SystemVerilog connectivity using the netlist-query MCP server. Use to find drivers, trace paths, list clock-domain crossings or inspect signals in an RTL workspace."
argument-hint: "Find the drivers of a signal, trace a path, or inspect a design"
---

# Netlist Query

Use the netlist-query MCP server to answer the user's connectivity question.

**Top-level rule:** Always identify and use the enclosing design top from the
workspace's checked-in synthesis, lint, simulation, or build configuration.
Pass it through the MCP `top` argument. Never switch to a leaf/block module to
avoid compile errors or make a query succeed. If the project top is ambiguous,
ask a focused question rather than silently changing hierarchy.

**Saved netlist first:** The server may be configured with a saved netlist for
each top, built from main. `query_netlist` and `clock_crossings` then answer
from it and ignore `design_args`, so once you know the top, call them with
`design_args: []` before working out any compile settings. The returned
`command` shows the saved netlist's path when it was used; only if it was not
(the call fails for lack of sources) follow steps 1 and 2 to derive compile
settings. Never pass `use_saved_netlist: false` unless the user explicitly asks
to analyse RTL changes that are not yet on main; a question about "the design"
or "the workspace" is not such a request. If the user gives a path to a saved
graph, pass `--load-netlist <path>` in `design_args`; if it fails to load,
report the diagnostic and ask before compiling RTL. `report_design` cannot use
a saved netlist and always compiles the RTL, so resolve signal names with
`find` or `find_regex` and use `report_design` only for declared types and
widths.

**Clock-domain crossings:** For any CDC question, call `clock_crossings` first
with the same design settings; with a dumped graph (`--load-netlist`) it reads
the JSON directly without compiling. It assigns every register a root clock and lists
every register fed by a register on another clock, so do not guess crossings
from signal names. Report its `clocks` and `summary`, then
use `query_netlist` `path` only to explain specific crossings. If `clocks`
looks wrong (one physical clock split by a black-boxed clock cell, or a clock
merged with a mux select), say so. It is a structural RTL check: it does not
recognise synchronizers and is not CDC sign-off.

1. Inspect the active workspace and any relevant open file or selection to identify the design and signal. Search nearby synthesis, lint, simulation, and build configurations for the appropriate top module, source file list, working directory, include paths, defines, parameters, and library inputs. Prefer the configuration for the requested IP and preserve file-list ordering and relative-path semantics. Follow nested file lists and referenced configuration as needed.
2. Translate the relevant configuration into the required MCP `top` argument, Slang-compatible `design_args` (excluding `--top`), an absolute `cwd`, and, when needed, a per-request `design_env` mapping for file-list variables. Infer variable values from the workspace and its checked-in configuration when supported by evidence; do not require the user to set environment variables. Do not invent missing paths, defines, or parameters, or run project scripts just to discover their settings. If tech cells or TSMC memory models prevent `query_netlist` elaboration, pass `black_boxes` patterns grounded in the file list/library names; do not change `top`. `report_design` has no black-box option, so report its diagnostics instead of substituting a leaf top. If a necessary choice remains ambiguous, ask a focused question.
3. Use `report_design` or the `find` action of `query_netlist` to resolve an incomplete signal name to an elaborated hierarchical name when needed. If multiple matches remain, use the surrounding context or ask which one the user means.
4. Call `query_netlist` with the appropriate action and the discovered design settings. Inspect `ok`, `error`, and `stderr`; use diagnostics to correct the setup when possible. Do not interpret a failed query as a connectivity result.
5. Summarize the result with relevant signal names and source locations. State the top module and any consequential compile assumptions or limitations. These are source-level static dependencies for the chosen elaboration, not a synthesized netlist or formal proof.
