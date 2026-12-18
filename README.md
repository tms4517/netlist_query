# Netlist Query

An MCP stdio server for [slang-netlist](https://github.com/jameshanlon/slang-netlist),
a source-level SystemVerilog connectivity analyzer based on Slang. It builds
the upstream native command-line tools from the latest GitHub release and runs each query
in a separate local process. Query results and diagnostics, including source
snippets, are returned to the MCP client.

## Setup

Prerequisites: Git, CMake 3.28 or newer, a C++20 compiler (GCC 13+ or Clang
17+), Python 3.10+, and network access to fetch upstream dependencies. From this
directory:

```sh
make setup PYTHON=python3.12 JOBS=4
make test
```

Use `CMAKE=/path/to/cmake` to select CMake, `CC` and `CXX` to select the
compiler, and `CMAKE_ARGS` for additional configuration options. A first build
downloads and builds Slang and may take a while. The build and virtual
environment are kept under `.deps/` and `.venv/`, respectively.
Each `make setup` or `make native` fetches the latest published upstream release,
so builds can change when a new release is published.

## MCP Configuration

Register the server once in your MCP client's user-level configuration. In VS
Code, run `MCP: Add Server`, choose a stdio server and a user-level destination,
and use the Python interpreter in this checkout's `.venv` to run its `server.py`.
The server and its native binaries run on the machine hosting the workspace.
For remote workspaces, install and configure them on that host.

## VS Code Slash Command

For Copilot chat sessions, install the included
[netlist-query skill](.github/skills/netlist-query/SKILL.md) into a
[personal skill location](https://code.visualstudio.com/docs/agents/reference/agent-skills-reference#_skill-locations)
to make it available across workspaces. Open the IP's workspace and ask:

```text
/netlist-query find the drivers of this signal
```

For Local chat sessions, the included
[netlist_query prompt](.github/prompts/netlist_query.prompt.md) provides the
underscore command. To use it across workspaces, add it to your VS Code user
profile via `Chat: New Prompt File`, choosing User and the name `netlist_query`,
and use the included prompt's contents. Then ask:

```text
/netlist_query find the drivers of this signal
```

Include a signal name or select it in the editor. The agent inspects the active
workspace's existing synthesis, lint, simulation, and build configuration to
derive the top, file list, and other compile settings. It supplies any discovered
file-list variables per request, so no environment setup is needed for ordinary
queries. If the workspace does not contain enough information, or multiple
designs or signals match, the agent may need to ask a question. Discovery is
agent-driven and depends on the available configuration and Slang support;
not every vendor-specific flow can be translated automatically.

## Tools

For the upstream `slang-netlist` CLI, graph model, Python bindings, and
limitations, see the local [Slang Netlist user guide](docs/slang-netlist-user-guide.md).

All tools require `top`, the configured top-level design module, separately
from `design_args`, a list of individual Slang command-line arguments excluding
`--top`. The server appends `--top <top>` and rejects top overrides in
`design_args`; never choose a leaf module to work around an elaboration error.
`cwd` is the absolute working directory used to resolve relative paths. For
`query_netlist`, the optional `black_boxes` list appends Slang `--black-box`
patterns for identified tech-cell or memory models that block elaboration,
while preserving the design top. Black-boxing can cut connectivity through
those models. `report_design` does not accept black-box patterns. The optional
`design_env` supplies file-list variables for one request
without changing the server's environment. A `timeout` in seconds defaults to
300 and is limited to 3600. The
response contains `ok`, the process exit code, stdout, stderr, and the invoked
argument vector, or an error for launch failures and timeouts. Nonzero exit
codes and diagnostics should be checked before interpreting results.

`query_netlist` supports:

| Action | Required inputs | Result |
| --- | --- | --- |
| `find`, `find_regex` | `signal` pattern | Matching named nodes |
| `registers` | none | Registers |
| `fan_in`, `fan_out` | `signal` | Combinational cone |
| `drivers` | `signal` | Per-bit drivers; bit selections are accepted |
| `sensitivity` | `signal` | Associated clock/reset edges |
| `constant_drivers` | `signal` | Constant-only combinational drivers |
| `path` | `signal`, `destination` | A source-to-destination connectivity path |
| `comb_loops` | none | Combinational loops |

Tabular results are JSON in `stdout`; paths and loop diagnostics are native
text. Optional `scope` and `name` filters apply to `find`, `find_regex`,
`registers`, `fan_in`, `fan_out`, and `sensitivity`; other actions reject
them. `find` supports upstream glob syntax (`*`, `?`, `**`,
and `...`); `find_regex` accepts a regular expression.

`report_design` returns JSON ports, variables, or AST drivers (`kind` is
`ports`, `variables`, or `drivers`), optionally filtered by `scope` and `name`.
Use the configured top to discover hierarchical names before requesting
connectivity; do not elaborate a leaf as a substitute.

`clock_crossings` lists every register fed by a register on a different
clock. With `--load-netlist <json>` in `design_args` the server reads the
dumped graph directly in Python and keeps it in memory until the file changes,
so nothing is compiled; otherwise it builds the netlist from RTL once per call.
Each register's
clock is traced back through ports, buffers, gates and muxes to its root (a
top input, an undriven/black-box output, or a generating register). Async
resets, clock-gate enables and mux selects are told apart from clocks because
they also feed register data. The result has `clocks` (register count per
root), `unclocked`, `summary` (crossings per clock pair, including
`multi_source` destinations fed by more than one source register), and
`crossings` (destination, location, data or clock/reset pin, and converging
source registers), capped by `limit` (default 500, `truncated` is set). It
does not recognise synchronizers. Black-boxed clock cells start a new clock at
their outputs. `timeout` defaults to 600.

## Recommended usage

By default each request recompiles the design which takes time. Instead, create
a github action that on every push to main rebuilds the netlist and stores it in
an area accessible to all users of the design. Every request then simply needs
to load the design.

```sh
slang-netlist -f design.f --top design_top --save-netlist /shared/design_top.json
```

Point the server at the dumps once, in its MCP server entry, so agents use
them without being told:

```json
"env": { "NETLIST_QUERY_NETLIST": "/shared/{top}.json" }
```

`{top}` is replaced by the requested top; a plain path without it serves a
single design. When that file exists, `query_netlist` and `clock_crossings`
load it instead of compiling `design_args` and ignore `black_boxes`; the
returned `command` shows the dump path. If it does not exist they compile the
RTL as usual. The dump reflects main, so pass `use_saved_netlist: false` to
compile the workspace sources instead.

Without that setting, pass `["--load-netlist", "/shared/design_top.json"]` as
`design_args`.
`query_netlist` loads and traverses it in `slang-netlist`; `clock_crossings`
reads it directly in Python. Dump with the same `slang-netlist` release the
server uses, since the JSON format is versioned. `report_design` still needs
RTL sources.
