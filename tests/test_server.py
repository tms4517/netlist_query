import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.fspath(ROOT))
import server


class LaunchTest(unittest.TestCase):
    def test_design_environment_is_scoped_to_request(self):
        with patch.object(server.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = ""
            run.return_value.stderr = ""
            with patch.dict(os.environ, {"NETLIST_TEST_ROOT": "original"}):
                result = server.query_netlist("drivers", [], ".", signal="top.signal",
                                              design_env={"NETLIST_TEST_ROOT": "/design"})
                self.assertEqual(os.environ["NETLIST_TEST_ROOT"], "original")
        self.assertTrue(result["ok"])
        self.assertEqual(run.call_args.kwargs["env"]["NETLIST_TEST_ROOT"], "/design")

    def test_missing_executable_and_timeout_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(server, "BIN_DIR", Path(directory)):
                result = server.run_tool("missing", ["argument with spaces"], directory, 1)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["exit_code"])
        self.assertIn("missing", result["error"])
        self.assertEqual(result["command"][-1], "argument with spaces")
        with self.assertRaises(ValueError):
            server.run_tool("missing", [], ".", 0)
        with self.assertRaisesRegex(ValueError, "filters are not supported"):
            server.query_netlist("path", [], ".", signal="a", destination="b", scope="top")


class ServerTest(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_queries(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "example.sv"
            source.write_text("module example(input logic a, output logic y); assign y = a; endmodule\n")
            parameters = StdioServerParameters(
                command=os.fspath(ROOT / ".venv/bin/python"),
                args=[os.fspath(ROOT / "server.py")],
                env=dict(os.environ),
            )
            async with stdio_client(parameters) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    self.assertEqual({tool.name for tool in tools.tools}, {"query_netlist", "report_design"})
                    query_tool = next(tool for tool in tools.tools if tool.name == "query_netlist")
                    self.assertIn("workspace", query_tool.description)
                    self.assertIn("design_env", query_tool.inputSchema["properties"])
                    common = {"design_args": [os.fspath(source), "--top", "example"], "cwd": directory}
                    result = await session.call_tool("report_design", {**common, "kind": "ports"})
                    self.assertFalse(result.isError, result)
                    report = result.structuredContent
                    self.assertTrue(report["ok"], report)
                    ports = json.loads(report["stdout"])
                    self.assertIn("example.a", json.dumps(ports))
                    result = await session.call_tool("query_netlist", {
                        **common, "action": "find", "signal": "example.*"})
                    self.assertTrue(result.structuredContent["ok"], result)
                    self.assertIn("example.y", json.dumps(json.loads(result.structuredContent["stdout"])))
                    result = await session.call_tool("query_netlist", {
                        **common, "action": "fan_in", "signal": "example.y"})
                    self.assertTrue(result.structuredContent["ok"], result)
                    self.assertIn("example.a", json.dumps(json.loads(result.structuredContent["stdout"])))
                    result = await session.call_tool("query_netlist", {
                        **common, "action": "path", "signal": "example.a", "destination": "example.y"})
                    self.assertFalse(result.isError, result)
                    path = result.structuredContent
                    self.assertTrue(path["ok"], path)
                    self.assertIn("example.y", path["stdout"] + path["stderr"])
                    result = await session.call_tool("query_netlist", {
                        **common, "action": "drivers", "signal": "example.y"})
                    self.assertTrue(result.structuredContent["ok"], result)
                    json.loads(result.structuredContent["stdout"])
                    result = await session.call_tool("query_netlist", {
                        **common, "action": "path", "signal": "example.y", "destination": "example.a"})
                    self.assertFalse(result.structuredContent["ok"], result)
                    self.assertIn("no path", result.structuredContent["stderr"].lower())
                    result = await session.call_tool("query_netlist", {**common, "action": "path"})
                    self.assertTrue(result.isError, result)

    async def test_file_list_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "example.sv"
            source.write_text("module example(input logic a, output logic y); assign y = a; endmodule\n")
            file_list = Path(directory) / "sources.f"
            file_list.write_text("${NETLIST_TEST_DESIGN}/example.sv\n")
            parameters = StdioServerParameters(
                command=os.fspath(ROOT / ".venv/bin/python"),
                args=[os.fspath(ROOT / "server.py")],
                env=dict(os.environ),
            )
            async with stdio_client(parameters) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool("query_netlist", {
                        "action": "fan_in", "cwd": directory,
                        "design_args": ["-F", os.fspath(file_list), "--top", "example"],
                        "design_env": {"NETLIST_TEST_DESIGN": directory}, "signal": "example.y"})
                    self.assertFalse(result.isError, result)
                    self.assertTrue(result.structuredContent["ok"], result)
                    self.assertIn("example.a", json.dumps(json.loads(result.structuredContent["stdout"])))

    @unittest.skipUnless(os.environ.get("IP_COMMS_DMA"), "set IP_COMMS_DMA to run the DMA integration test")
    async def test_comms_dma(self):
        dma = Path(os.environ["IP_COMMS_DMA"]).resolve()
        parameters = StdioServerParameters(
            command=os.fspath(ROOT / ".venv/bin/python"),
            args=[os.fspath(ROOT / "server.py")],
            env=dict(os.environ),
        )
        design_args = ["-F", os.fspath(dma / "hdl/comms_dma_lint.f"),
                       "--top", "comms_dma_top", "--timescale=1ns/1ps",
                       "-DOBSOLETE", "-DNO_ASSERT", "-DMEM__MEM_PG__1", "-DSECUREIP", "-DSIM_MEM"]
        async with stdio_client(parameters) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool("report_design", {
                    "kind": "ports", "cwd": os.fspath(dma), "design_args": design_args,
                    "scope": "comms_dma_top", "timeout": 600})
                self.assertFalse(result.isError, result)
                report = result.structuredContent
                self.assertTrue(report["ok"], report)
                self.assertIn("comms_dma_top", json.dumps(json.loads(report["stdout"])))
                result = await session.call_tool("query_netlist", {
                    "action": "find", "cwd": os.fspath(dma), "design_args": design_args,
                    "signal": "comms_dma_top.i_core_clk", "timeout": 600})
                self.assertFalse(result.isError, result)
                netlist = result.structuredContent
                self.assertTrue(netlist["ok"], netlist)
                self.assertIn("comms_dma_top.i_core_clk", json.dumps(json.loads(netlist["stdout"])))
                design_args[design_args.index("comms_dma_top")] = "comms_dma_interrupt_controller"
                result = await session.call_tool("query_netlist", {
                    "action": "path", "cwd": os.fspath(dma), "design_args": design_args,
                    "signal": "comms_dma_interrupt_controller.stat_s2mm_of_q",
                    "destination": "comms_dma_interrupt_controller.o_stat_s2mm_of", "timeout": 600})
                self.assertFalse(result.isError, result)
                path = result.structuredContent
                self.assertTrue(path["ok"], path)
                self.assertIn("o_stat_s2mm_of", path["stdout"] + path["stderr"])


if __name__ == "__main__":
    unittest.main()
