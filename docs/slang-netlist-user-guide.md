# Slang Netlist User Guide

This is a local, agent-friendly reference for the upstream Slang Netlist
tools. The canonical documentation is the
[upstream user guide](https://www.jameswhanlon.com/slang-netlist/user-guide.html).
Check it for release-specific changes. The examples below use the 0.14.0
command-line interface.

## What the tools do

Slang Netlist builds a source-level SystemVerilog dependency graph. It keeps
module hierarchy and source locations, and records dependencies between values,
assignments, ports, conditionals, cases, constants, and state elements. It is
not a synthesized gate-level netlist, timing analysis, CDC checker, or formal
proof.

There are two command-line tools:

- `slang-netlist` answers connectivity questions about the dependency graph.
- `slang-report` answers AST-level questions about ports, declarations, and
  drivers.

Both tools accept SystemVerilog source files and the normal Slang compilation
options.

## Build from source

There are currently no pre-built binaries. Prerequisites are:

- CMake 3.20 or newer
- Python 3
- A C++20 compiler: GCC 13+, Clang 17+, or Apple Clang 17+

The upstream build is:

```sh
git clone https://github.com/jameshanlon/slang-netlist.git
cd slang-netlist
cmake -B build \
  -DCMAKE_BUILD_TYPE=Release \
  -DENABLE_PY_BINDINGS=ON \
  -DCMAKE_INSTALL_PREFIX="$PWD/install"
cmake --build build -j --target install
ctest --test-dir build
```

This repository's `Makefile` wraps the native build and Python environment;
see the project [README](../README.md) for the MCP server setup.

## Command-line usage

The basic form is:

```sh
slang-netlist [options] design.sv
```

Use `slang-netlist --help` for the complete option list.

### General options

- `-h`, `--help`: show help.
- `--version`: print version information.
- `--no-colours`: disable coloured output.
- `-q`, `--quiet`: suppress non-essential output.
- `-d`, `--debug`: enable debug logging in debug builds.
- `-j`, `--threads N`: use `N` threads; `0` means hardware concurrency and `1`
  forces sequential execution.
- `--stats`: print phase timings and peak memory to stderr.
- `--stats-json`: print timings and peak memory as JSON to stdout.
- `--no-resolve-assign-bits`: disable bit-aligned dependency resolution.
- `--no-prop-cuts-across-ports`: keep port nodes whole-word at concat
  boundaries.
- `--expand-operations`: create nodes for binary, unary, and conditional
  operators on assignment right-hand sides.
- `--black-box PATTERN`: do not traverse instances whose definition name or
  hierarchical path matches `PATTERN`. Repeat this option for multiple
  patterns.

For example:

```sh
slang-netlist design.sv --top top --threads 4 --stats
slang-netlist design.sv --top top --black-box 'ram_*'
slang-netlist design.sv --top top --black-box 'top.cpu.fpu'
```

Black-boxed instances retain port nodes and external wiring, but their bodies
are not traversed. Connectivity therefore terminates at the instance boundary.

### Connectivity queries

Hierarchical names use dot-separated paths such as `top.cpu.alu.result`.

- `--from NAME --to NAME`: find a path between two named points.
- `--from NAME`: report the combinational fan-out from `NAME`.
- `--to NAME`: report the combinational fan-in to `NAME`.
- `--fan-out NAME`: report the combinational fan-out cone, stopping at state
  nodes.
- `--fan-in NAME`: report the combinational fan-in cone.
- `--sensitivity NAME`: report clocks and resets gating a node. For a register,
  this is its own clocking edges; for combinational logic, it is the union of
  clocking edges of registers in its fan-out.
- `--constant-drivers NAME`: report drivers when the fan-in bottoms out only at
  literals. It prints nothing if a register or external input reaches the node.
- `--drivers NAME[BIT-RANGE]`: report the driver for each bit. For example,
  `top.bus.data[7:0]` or `top.bus.data[2]`.
- `--find PATTERN`: find hierarchical names matching a glob.
- `--find-regex PATTERN`: find hierarchical names matching a regular
  expression.

Examples:

```sh
slang-netlist design.sv --top top --from top.in --to top.out
slang-netlist design.sv --top top --fan-in top.cpu.result
slang-netlist design.sv --top top --drivers 'top.bus.data[7:0]'
slang-netlist design.sv --top top --find '**.*_q'
```

`--from` and `--to` path output alternates nodes and edges. Steps identify
input/output ports, assignments, conditionals, case statements, and values;
source locations are included when available.

### Filters and output

Node-listing queries accept:

- `--scope PATH`: restrict results to a hierarchical subtree. Repeat it for
  multiple scopes.
- `--name PATTERN`: filter hierarchical names using a glob. Repeat it for
  multiple name patterns.

The node must satisfy one of the supplied scopes and one of the supplied name
patterns. For example:

```sh
slang-netlist design.sv --top top --report-registers \
  --scope top.cpu --name '**.q_reg'
```

Tabular queries accept `--format table|json`. JSON is an array of objects with
lower-case keys such as `name`, `location`, `edge`, `value`, `bits`, and
`driver`. Use `-o FILE` or `--output FILE` to write the result; `-` means
stdout.

```sh
slang-netlist design.sv --top top --report-registers \
  --format json --output registers.json
```

### Reports

- `--report-registers`: list `State` nodes created by clocked procedural
  blocks (`always_ff` or edge-sensitive `always` blocks).
- `--comb-loops`: report cycles made entirely of combinational edges.

For declarations, ports, and AST drivers, use `slang-report` below.

### Export and serialization

Write the graph as DOT with `--netlist-dot FILE`. Use `-` for stdout:

```sh
slang-netlist design.sv --top top --netlist-dot - | dot -Tsvg -o netlist.svg
slang-netlist design.sv --top top --netlist-dot - \
  --fan-out top.cpu.enable | dot -Tsvg -o enable-cone.svg
```

`--save-netlist FILE` serializes the graph to JSON. Saving takes precedence
over query and report options. `--load-netlist FILE` skips compilation and
loads a previously serialized graph; analysis queries and another save work on
the loaded graph.

## `slang-report`

`slang-report` uses the elaborated AST that underlies the graph:

```sh
slang-report design.sv --top top --ports
slang-report design.sv --top top --variables --name '**.*_q' --format json
slang-report design.sv --top top --drivers --name top.bus.cmd \
  --output cmd-drivers.txt
slang-report design.sv --top top --ast-json ast.json --scope top.cpu
```

Actions are:

- `--ports`: list direction, hierarchical path, width, net type, and source
  location.
- `--variables`: list variables and net declarations with type, width, kind,
  driver count, and source location.
- `--drivers`: list known drivers for every value symbol, including bit range,
  expression, `proc`/`cont` kind, and source location.
- `--ast-json FILE`: dump the elaborated AST as JSON. Table output is not
  meaningful for this action.

The three tabular actions support `--format table|json` and `-o`/`--output`.
All four actions support `--scope PATH`; the tabular actions also support
`--name PATTERN`. A literal scope that does not resolve, or a glob scope that
matches nothing, is an error. An unmatched `--name` filter returns an empty
result.

## Python bindings

Build with `-DENABLE_PY_BINDINGS=ON`. The binding package depends on the
matching `pyslang` release from the same build. The graph construction order is
important:

```python
import pyslang
import pyslang_netlist

tree = pyslang.syntax.SyntaxTree.fromText("""
module m(input logic a, output logic b);
  assign b = a;
endmodule
""")
compilation = pyslang.ast.Compilation()
compilation.addSyntaxTree(tree)
assert not any(d.isError() for d in compilation.getAllDiagnostics())

# AST construction is lazy. Visit everything before freezing the compilation.
pyslang_netlist.VisitAll().run(compilation)
compilation.freeze()

analysis = pyslang.analysis.AnalysisManager()
analysis.analyze(compilation)
compilation.unfreeze()

graph = pyslang_netlist.NetlistGraph.build(compilation, analysis)
```

`NetlistGraph.build` options include:

- `parallel=True`: dispatch DFA and R-value work to a thread pool.
- `num_threads=0`: use hardware concurrency.
- `resolve_assign_bits=True`: enable bit-aligned dependency resolution.
- `prop_cuts_across_ports=True`: propagate concat cut points across ports.
- `black_boxes=[]`: glob patterns for definition names or instance paths.
- `expand_operations=False`: expose operator nodes in paths.

Common graph operations are:

```python
print(graph.num_nodes(), graph.num_edges())
node = graph.lookup("m.a")
nodes = graph.lookup_by_range("m.a", 0, 7)
nodes = graph.find_nodes("m.*")
nodes = graph.find_nodes_regex(r"m\.[ab]")
drivers = graph.get_drivers("m.b", 0, 0)
fan_out = graph.get_comb_fan_out(node)
fan_in = graph.get_comb_fan_in(node)

finder = pyslang_netlist.PathFinder()
path = finder.find(node, graph.lookup("m.b"))
comb_path = finder.find_comb(node, graph.lookup("m.b"))
```

The Python iterator exposes `ID` and `kind`. Typed nodes include `Port`
(`name`, `path`, `direction`, `bounds`, `is_input()`, `is_output()`,
`is_driven()`), `Variable`, `State`, and `Constant`. Edges expose
`symbol_name`, `symbol_path`, `bounds`, and `disabled`.

Per-bit non-deduplicated drivers and black-box coverage are currently C++-only.

## Graph semantics and limitations

### Source-level elaboration

The graph is built directly from SystemVerilog source. It preserves hierarchy
and treats assignments as atomic operations, rather than flattening operators
into technology cells. This makes it useful for source connectivity and partial
or non-synthesizable designs, but more conservative than synthesized logic.

### Bit dependency resolution

Concatenations, replications, width-changing conversions, and equal-width
conditional operators can be tracked per bit:

```systemverilog
assign {a, b} = {x, y};
assign w = {2{p}};
assign z[31:0] = q[15:0];
```

The same rules apply to port connections, and concat cut points can propagate
through module boundaries. Disable this with
`--no-resolve-assign-bits` or `resolve_assign_bits=False`. Disable cross-port
cut propagation with `--no-prop-cuts-across-ports` or
`prop_cuts_across_ports=False`.

Bit precision is intentionally conservative. Arithmetic, bitwise/relational
operators, reductions, function calls, streaming concatenations, non-constant
selects, narrowing conversions, and pattern-bearing conditionals generally
make every symbol in the expression contribute to every produced bit. The
result remains sound but may report paths a Boolean-level analysis could rule
out.

`--expand-operations` / `expand_operations=True` adds operator nodes to paths;
it does not make operator fan-in bit precise and does not remove existing
paths.

### Glob syntax

Names are dot-separated path segments:

| Pattern | Meaning |
| --- | --- |
| `*` | Zero or more characters within one segment; does not cross `.` |
| `?` | Exactly one character within one segment |
| `**` or `...` | Zero or more characters across path boundaries |

Other characters match literally. Recursive wildcards adjacent to a literal
dot can stand for zero or more intermediate path segments.

### Supported SystemVerilog

Handled constructs include module/interface hierarchies, generate blocks and
instance arrays, input/output/inout ports, interface modports, continuous and
procedural assignments, `always`, `always_ff`, `always_comb`, `initial`,
conditionals, case statements, bit/range selects, and packed/unpacked
struct-member access.

Limited or unsupported constructs include task/function call dependencies,
assertions and coverage constructs, system tasks/functions, `force`/`release`,
`deassign`, dynamic types, classes, constraint blocks, and some cross-module
references. Always inspect diagnostics before treating an empty result as a
real connectivity result.

## Performance

Use `-j N` to control thread count. Small designs may be faster with `-j 1`.
The parallel phases are DFA dispatch and R-value resolution; large designs with
many independent procedural blocks benefit most from additional threads.

Use `--stats` for a human-readable timing and peak-memory breakdown, or
`--stats-json` for machine-readable output:

```sh
slang-netlist design.sv --top top --report-registers --stats
slang-netlist design.sv --top top --report-registers --stats-json
```

## Practical uses

The upstream guide identifies connectivity checks, cone-of-influence
extraction, lightweight critical-path estimation, CDC/RDC exploration,
netlist diffing, and hierarchical complexity metrics as useful applications.
Treat these as analysis building blocks: Slang Netlist does not replace a
synthesis, timing, CDC, or formal sign-off tool.
