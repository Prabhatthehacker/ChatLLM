"""Small MCP stdio client for configured servers; servers must be explicitly approved by the user."""
from __future__ import annotations
import json, queue, subprocess, threading, time

class McpProcess:
    def __init__(self, name: str, config: dict):
        command = config.get("command")
        args = config.get("args", [])
        if not isinstance(command, str) or not command.strip() or not isinstance(args, list):
            raise ValueError("MCP config needs a command string and args list")
        self.name = name
        self.proc = subprocess.Popen([command, *map(str, args)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1, env=self._environment(config))
        self.responses: queue.Queue = queue.Queue()
        self._next_id = 0
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        self._stderr = threading.Thread(target=self._drain_stderr, daemon=True); self._stderr.start()
        try:
            self.request("initialize", {"protocolVersion":"2024-11-05", "capabilities":{}, "clientInfo":{"name":"Chat LLM","version":"0.2.0"}})
            self.notify("notifications/initialized", {})
        except Exception:
            self.close()
            raise

    @staticmethod
    def _environment(config):
        import os
        sensitive=("KEY","TOKEN","SECRET","PASSWORD","CREDENTIAL","COOKIE")
        env={k:v for k,v in os.environ.items() if not any(part in k.upper() for part in sensitive)}
        for key,value in config.get("env",{}).items():
            if isinstance(key,str) and isinstance(value,str):
                if value.startswith("${") and value.endswith("}"):
                    secret_name=value[2:-1]
                    if secret_name not in os.environ: raise ValueError(f"Required environment variable {secret_name} is not set")
                    env[key]=os.environ[secret_name]
                else: env[key]=value
        return env

    def _read(self):
        try:
            for line in self.proc.stdout:
                try:self.responses.put(json.loads(line))
                except json.JSONDecodeError:continue
        finally:self.responses.put({"_closed":True})

    def _drain_stderr(self):
        try:
            for _ in self.proc.stderr: pass
        except Exception: pass

    def request(self, method, params):
        if self.proc.poll() is not None: raise RuntimeError("MCP server process has exited")
        self._next_id += 1; ident=self._next_id
        message={"jsonrpc":"2.0","id":ident,"method":method,"params":params}
        self.proc.stdin.write(json.dumps(message)+"\n"); self.proc.stdin.flush()
        deadline=time.monotonic()+35
        while time.monotonic()<deadline:
            try:reply=self.responses.get(timeout=max(.1,deadline-time.monotonic()))
            except queue.Empty:break
            if reply.get("_closed"):raise RuntimeError("MCP server closed its output")
            if reply.get("id")==ident:
                if "error" in reply:raise RuntimeError(str(reply["error"]))
                return reply.get("result",{})
        raise TimeoutError(f"MCP {method} timed out")

    def notify(self, method, params):
        self.proc.stdin.write(json.dumps({"jsonrpc":"2.0","method":method,"params":params})+"\n"); self.proc.stdin.flush()

    def list_tools(self): return self.request("tools/list",{}).get("tools",[])
    def call_tool(self,name,arguments): return self.request("tools/call",{"name":name,"arguments":arguments})
    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:self.proc.kill()
