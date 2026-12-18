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

**Saved-graph preference:** If the user provides a serialized `slang-netlist`
graph, prefer loading it for `query_netlist` instead of recompiling the RTL. Add
`--load-netlist <path>` to `design_args` and still pass the required MCP `top`
and an absolute `cwd`. Do not silently fall back to source compilation if the
graph cannot be loaded; report the diagnostic and ask whether to use the RTL
sources instead. This applies only to `query_netlist`; `report_design` requires
the RTL source inputs.

**Configured dump:** If the server was started with `NETLIST_QUERY_NETLIST`,
`query_netlist` and `clock_crossings` load that dump for the requested `top`
automatically, whatever `design_args` say; the returned `command` shows the
dump path when this happened. The dump reflects main. When the question is
about RTL edits in the workspace, pass `use_saved_netlist: false` to compile
the sources instead, and say which was used.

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
