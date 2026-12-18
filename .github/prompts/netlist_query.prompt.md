---
description: "Query RTL connectivity using the active workspace's design setup"
argument-hint: "Find the drivers of a signal, trace a path, or inspect a design"
agent: "agent"
---

Use the netlist-query MCP server to answer the user's connectivity question supplied after the slash command.

**Top-level rule:** Always identify and use the enclosing design top from the
workspace's checked-in synthesis, lint, simulation, or build configuration.
Pass it through the MCP `top` argument. Never switch to a leaf/block module to
avoid compile errors or make a query succeed. If the project top is ambiguous,
ask a focused question rather than silently changing hierarchy.

**Saved-graph preference:** If the user provides a serialized `slang-netlist`
graph, prefer loading it for `query_netlist` instead of recompiling the RTL. Add
`--load-netlist <path>` to `design_args` and still pass the required MCP `top`
and an absolute `cwd`. Do not pass the JSON path as a source file. If loading
fails, report the diagnostic and ask before falling back to RTL sources.
`report_design` requires RTL source inputs; it cannot query a saved graph.

**CDC limitation:** The MCP exposes no dedicated CDC-analysis action. Do not
claim an exhaustive CDC-path analysis from connectivity queries alone; state
this limitation and report only crossings that the available queries can
establish.

1. Inspect the active workspace and any relevant open file or selection to identify the design and signal. Search nearby synthesis, lint, simulation, and build configurations for the appropriate top module, source file list, working directory, include paths, defines, parameters, and library inputs. Prefer the configuration for the requested IP and preserve file-list ordering and relative-path semantics. Follow nested file lists and referenced configuration as needed.
2. Translate the relevant configuration into the required MCP `top` argument, Slang-compatible `design_args` (excluding `--top`), an absolute `cwd`, and, when needed, a per-request `design_env` mapping for file-list variables. Infer variable values from the workspace and its checked-in configuration when supported by evidence; do not require the user to set environment variables. Do not invent missing paths, defines, or parameters, or run project scripts just to discover their settings. If tech cells or TSMC memory models prevent `query_netlist` elaboration, pass `black_boxes` patterns grounded in the file list/library names; do not change `top`. `report_design` has no black-box option, so report its diagnostics instead of substituting a leaf top. If a necessary choice remains ambiguous, ask a focused question.
3. Use `report_design` or the `find` action of `query_netlist` to resolve an incomplete signal name to an elaborated hierarchical name when needed. If multiple matches remain, use the surrounding context or ask which one the user means.
4. Call `query_netlist` with the appropriate action and the discovered design settings. Inspect `ok`, `error`, and `stderr`; use diagnostics to correct the setup when possible. Do not interpret a failed query as a connectivity result.
5. Summarize the result with relevant signal names and source locations. State the top module and any consequential compile assumptions or limitations. These are source-level static dependencies for the chosen elaboration, not a synthesized netlist or formal proof.
