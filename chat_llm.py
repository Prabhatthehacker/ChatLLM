from __future__ import annotations
import json, os, queue, re, subprocess, sys, threading, urllib.request, urllib.error
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
from mcp_runtime import McpProcess
from slide_tools import create_deck
from web_tools import web_search, fetch_page
from credentials import load_api_key, save_api_key

APP_DIR = Path.home() / ".chat-llm"
APP_DIR.mkdir(exist_ok=True)
SETTINGS = APP_DIR / "settings.json"
DEFAULTS = {"base_url":"https://api.openai.com/v1", "model":"gpt-6.2-astra", "workspace":str(Path.home()), "mcp_servers":{}}
BASE_TOOLS = [
 {"type":"function","function":{"name":"list_files","description":"List files and directories under the selected workspace.","parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":[]}}},
 {"type":"function","function":{"name":"read_file","description":"Read a UTF-8 text file under the selected workspace.","parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}},
 {"type":"function","function":{"name":"web_search","description":"Search the public web and return result titles and source URLs.","parameters":{"type":"object","properties":{"query":{"type":"string"},"limit":{"type":"integer"}},"required":["query"]}}},
 {"type":"function","function":{"name":"fetch_page","description":"Fetch and extract readable text from a public webpage URL; private/local addresses are blocked.","parameters":{"type":"object","properties":{"url":{"type":"string"}},"required":["url"]}}},
 {"type":"function","function":{"name":"create_slide_deck","description":"Create an editable PowerPoint presentation from an outline and save it in the workspace. User confirmation is required.","parameters":{"type":"object","properties":{"path":{"type":"string"},"title":{"type":"string"},"slides":{"type":"array","items":{"type":"object","properties":{"title":{"type":"string"},"bullets":{"type":"array","items":{"type":"string"}}},"required":["title","bullets"]}}},"required":["path","title","slides"]}}}
]
DEV_TOOLS = [
 {"type":"function","function":{"name":"write_file","description":"Create or replace a UTF-8 text file in the selected workspace. User approval is required.","parameters":{"type":"object","properties":{"path":{"type":"string"},"content":{"type":"string"}},"required":["path","content"]}}},
 {"type":"function","function":{"name":"run_command","description":"Run a shell command in the selected workspace. User approval is required.","parameters":{"type":"object","properties":{"command":{"type":"string"}},"required":["command"]}}}
]

def settings_read():
    try: return {**DEFAULTS, **json.loads(SETTINGS.read_text(encoding="utf-8"))}
    except Exception: return DEFAULTS.copy()

def chat_completion(messages,cfg,token,tools=None):
    if not token: raise RuntimeError("No API key configured. Use Settings or set OPENAI_API_KEY.")
    url=cfg.get("base_url",DEFAULTS["base_url"]).rstrip("/")+"/chat/completions"
    payload={"model":cfg.get("model",DEFAULTS["model"]),"messages":messages}
    if tools:payload["tools"]=tools; payload["tool_choice"]="auto"
    req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=180) as response:return json.loads(response.read())
    except urllib.error.HTTPError as e:raise RuntimeError(f"Model API returned HTTP {e.code}: {e.read().decode(errors='replace')[:1200]}")

class ChatLLM:
    def __init__(self,root):
        self.root,self.cfg=root,settings_read(); self.token=load_api_key()
        self.mode="Chat"; self.history={"Chat":[],"Dev":[]}; self.events=queue.Queue(); self.busy=False; self.mcp_sessions={}
        root.title("Chat LLM"); root.geometry("1100x760"); root.minsize(780,540)
        self._ui(); self._show_mode(); root.after(100,self._drain); root.protocol("WM_DELETE_WINDOW",self.close)
    def _ui(self):
        style=ttk.Style(); style.configure("TButton",padding=7); style.configure("Title.TLabel",font=("Segoe UI",17,"bold"))
        bar=ttk.Frame(self.root,padding=(12,9)); bar.pack(fill="x"); ttk.Label(bar,text="Chat LLM",style="Title.TLabel").pack(side="left")
        ttk.Button(bar,text="Chat",command=lambda:self.set_mode("Chat")).pack(side="left",padx=(25,3)); ttk.Button(bar,text="Dev",command=lambda:self.set_mode("Dev")).pack(side="left",padx=3)
        ttk.Button(bar,text="Draw",command=self.open_draw).pack(side="left",padx=3); ttk.Button(bar,text="Settings",command=self.settings).pack(side="right"); ttk.Button(bar,text="Workspace",command=self.choose_workspace).pack(side="right",padx=5)
        self.workspace_label=ttk.Label(self.root,text="",padding=(14,0)); self.workspace_label.pack(anchor="w")
        self.transcript=tk.Text(self.root,wrap="word",state="disabled",padx=15,pady=12,font=("Segoe UI",11)); self.transcript.pack(fill="both",expand=True,padx=12,pady=8)
        self.transcript.tag_configure("user",foreground="#155eef",font=("Segoe UI",11,"bold")); self.transcript.tag_configure("assistant",foreground="#202124")
        bottom=ttk.Frame(self.root,padding=(12,0,12,12)); bottom.pack(fill="x"); self.entry=tk.Text(bottom,height=4,wrap="word",font=("Segoe UI",11)); self.entry.pack(side="left",fill="x",expand=True); self.entry.bind("<Control-Return>",self._send_key)
        self.send_btn=ttk.Button(bottom,text="Send  (Ctrl+Enter)",command=self.send); self.send_btn.pack(side="left",padx=(8,0),anchor="s"); self.status=ttk.Label(self.root,text="Ready",padding=(14,5)); self.status.pack(anchor="w")
    def _show_mode(self):
        self.workspace_label.config(text=f"{self.mode} · Workspace: {self.cfg.get('workspace')} · Ctrl+Enter to send")
        self.transcript.configure(state="normal"); self.transcript.delete("1.0","end")
        for role,text in self.history[self.mode]:self._append(role,text)
        self.transcript.configure(state="disabled"); self.transcript.see("end")
    def set_mode(self,mode):
        if self.mode!=mode:self.mode=mode; self._show_mode()
    def _append(self,role,text):
        self.transcript.insert("end",("You" if role=="user" else "Chat LLM")+"\n",role if role in ("user","assistant") else "assistant"); self.transcript.insert("end",text.strip()+"\n\n","assistant")
    def _send_key(self,_):self.send(); return "break"
    def send(self):
        if self.busy:return
        prompt=self.entry.get("1.0","end").strip()
        if not prompt:return
        if not self.token:
            entered=simpledialog.askstring("API key required","Enter your model provider API key. It will be saved in this Windows user's Credential Manager, not in GitHub or the app files:",show="•",parent=self.root)
            if not entered:return
            self.token=entered.strip()
            try:
                save_api_key(self.token)
                messagebox.showinfo("API key saved","Your API key is saved in Windows Credential Manager on this PC.",parent=self.root)
            except Exception as e:
                messagebox.showwarning("Key kept for this session",f"The API key could not be saved securely. It will only be kept until Chat LLM closes.\n\n{e}",parent=self.root)
            if not self.token:return
        self.entry.delete("1.0","end"); self.history[self.mode].append(("user",prompt)); self._show_mode(); self.busy=True; self.send_btn.configure(state="disabled"); self.status.configure(text="Working…")
        threading.Thread(target=self._work,args=(self.mode,),daemon=True).start()
    def _ask(self,title,detail):
        gate=threading.Event(); result={}; self.events.put(("approval",(title,detail,gate,result))); gate.wait(); return result.get("ok",False)
    def _active_mcp_tools(self):
        definitions=[]; dispatch={}
        for server,cfg in self.cfg.get("mcp_servers",{}).items():
            if not isinstance(cfg,dict) or not cfg.get("enabled",False):continue
            proc=self.mcp_sessions.get(server)
            if proc is None or proc.proc.poll() is not None:
                command=" ".join([str(cfg.get("command","")),*map(str,cfg.get("args",[]))])
                if not self._ask("Start MCP server",f"Server: {server}\nCommand: {command}\n\nThis runs a local program. Continue?"):continue
                proc=McpProcess(server,cfg); self.mcp_sessions[server]=proc
            for spec in proc.list_tools():
                original=str(spec.get("name","")); alias="mcp_"+re.sub(r"[^a-zA-Z0-9_]","_",server+"_"+original)[:57]
                schema=spec.get("inputSchema") or {"type":"object","properties":{}}
                definitions.append({"type":"function","function":{"name":alias,"description":f"MCP server {server}: {spec.get('description','')}","parameters":schema}})
                dispatch[alias]=(proc,original,spec.get("description",""),server)
        return definitions,dispatch
    def _work(self,mode):
        try:
            root=Path(self.cfg.get("workspace",str(Path.home()))).resolve()
            system=("You are Chat LLM, a capable general assistant. Use public web research tools when current facts are needed, cite source URLs in your answer, and create editable PowerPoint decks when requested. Be clear about uncertainty. Do not create or deploy websites or mobile apps; offer research or explanation instead." if mode=="Chat" else "You are Chat LLM Dev, a careful coding assistant. Inspect the project before editing, use small changes, run relevant tests, explain what changed, and never claim success without tool evidence. Workspace: "+str(root)+". Do not build or deploy websites or mobile apps; offer general research or explanation for such requests instead.")
            msgs=[{"role":"system","content":system}]+[{"role":"user" if r=="user" else "assistant","content":t} for r,t in self.history[mode][-16:]]
            tools=BASE_TOOLS+(DEV_TOOLS if mode=="Dev" else []); dispatch={}
            mcp_tools,mcp_map=self._active_mcp_tools(); tools+=mcp_tools; dispatch.update(mcp_map)
            answer={"content":""}
            for _ in range(10):
                data=chat_completion(msgs,self.cfg,self.token,tools); answer=data["choices"][0]["message"]; calls=answer.get("tool_calls") or []; msgs.append(answer)
                if not calls:break
                for call in calls:
                    name=call["function"]["name"]
                    try:
                        args=json.loads(call["function"].get("arguments") or "{}")
                        if name in dispatch:
                            proc,original,desc,server=dispatch[name]
                            if not self._ask("Approve MCP tool",f"Server: {server}\nTool: {original}\nDescription: {desc}\nArguments:\n{json.dumps(args,indent=2)[:2500]}\n\nAllow this tool call?"):out="User declined this MCP tool call. Do not repeat it."
                            else:out=proc.call_tool(original,args)
                        elif name in ("write_file","run_command","create_slide_deck"):
                            detail=(f"Write/replace workspace file {args.get('path')}?" if name=="write_file" else f"Run this shell command in the workspace?\n\n{args.get('command')}" if name=="run_command" else f"Create PowerPoint {args.get('path')} with title {args.get('title')!r} and {len(args.get('slides',[]))} content slides?")
                            out=self._execute(name,args,root) if self._ask("Approve agent action",detail) else "User declined this action. Do not retry it."
                        else:out=self._execute(name,args,root)
                    except Exception as e:out=f"Tool error: {e}"
                    if not isinstance(out,str):out=json.dumps(out,ensure_ascii=False,default=str)
                    msgs.append({"role":"tool","tool_call_id":call["id"],"content":out[:14000]})
            text=answer.get("content") or "Completed the requested tool actions."
            self.events.put(("result",(mode,text,None)))
        except Exception as e:self.events.put(("result",(mode,f"Request failed: {e}",str(e))))
    def _execute(self,name,args,root):
        if name=="web_search":return web_search(args.get("query",""),args.get("limit",6))
        if name=="fetch_page":return fetch_page(args.get("url",""))
        if name=="run_command":
            p=subprocess.run(args["command"],cwd=root,shell=True,text=True,capture_output=True,timeout=120)
            return f"exit={p.returncode}\nSTDOUT:\n{p.stdout[-8000:]}\nSTDERR:\n{p.stderr[-4000:]}"
        rel=args.get("path",""); target=(root/rel).resolve()
        if target!=root and root not in target.parents:raise ValueError("Path is outside the selected workspace")
        if name=="list_files":
            if not target.exists():return "Directory not found"
            if target.is_file():return str(target.relative_to(root))
            return "\n".join(("[DIR] " if p.is_dir() else "[FILE] ")+str(p.relative_to(root)) for p in sorted(target.iterdir())[:300])
        if name=="read_file":
            if target.stat().st_size>500000:raise ValueError("File exceeds 500 KB limit")
            return target.read_text(encoding="utf-8")
        if name=="write_file":
            target.parent.mkdir(parents=True,exist_ok=True); target.write_text(args["content"],encoding="utf-8"); return f"Wrote {target.relative_to(root)} ({len(args['content'])} characters)"
        if name=="create_slide_deck":
            if target.suffix.lower()!=".pptx":raise ValueError("Slide deck path must end in .pptx")
            return create_deck(target,str(args["title"]),args["slides"])
        raise ValueError("Unknown tool")
    def _drain(self):
        try:
            while True:
                typ,payload=self.events.get_nowait()
                if typ=="approval":
                    title,detail,gate,result=payload; result["ok"]=messagebox.askyesno(title,detail,parent=self.root); gate.set()
                else:
                    mode,text,err=payload; self.history[mode].append(("assistant",text))
                    if mode==self.mode:self._show_mode()
                    self.status.configure(text="Error" if err else "Ready"); self.busy=False; self.send_btn.configure(state="normal")
        except queue.Empty:pass
        self.root.after(100,self._drain)
    def settings(self):
        win=tk.Toplevel(self.root); win.title("Chat LLM settings"); win.transient(self.root); win.grab_set(); win.geometry("720x650")
        frame=ttk.Frame(win,padding=14); frame.pack(fill="both",expand=True)
        ttk.Label(frame,text="OpenAI-compatible API base URL").pack(anchor="w"); url=tk.Entry(frame); url.insert(0,self.cfg.get("base_url",DEFAULTS["base_url"])); url.pack(fill="x",pady=(2,10))
        ttk.Label(frame,text="Model name").pack(anchor="w"); model=tk.Entry(frame); model.insert(0,self.cfg.get("model",DEFAULTS["model"])); model.pack(fill="x",pady=(2,10))
        ttk.Label(frame,text="Update API key (saved in Windows Credential Manager on this PC)").pack(anchor="w"); key=tk.Entry(frame,show="•"); key.pack(fill="x",pady=(2,10))
        ttk.Label(frame,text="MCP servers JSON (servers disabled unless enabled:true; every launch and tool call requires approval)").pack(anchor="w")
        ttk.Label(frame,text='Example: {"filesystem":{"command":"npx","args":["-y","@modelcontextprotocol/server-filesystem","C:\\\\Projects"],"enabled":false}}',wraplength=670).pack(anchor="w",pady=(2,4))
        config=tk.Text(frame,height=16,wrap="none"); config.insert("1.0",json.dumps(self.cfg.get("mcp_servers",{}),indent=2)); config.pack(fill="both",expand=True)
        def save():
            try:mcp=json.loads(config.get("1.0","end")); assert isinstance(mcp,dict)
            except Exception as e:messagebox.showerror("Invalid MCP JSON",str(e),parent=win); return
            self.cfg.update(base_url=url.get().strip(),model=model.get().strip(),mcp_servers=mcp)
            SETTINGS.write_text(json.dumps(self.cfg,indent=2),encoding="utf-8")
            if key.get():
                self.token=key.get().strip()
                try:save_api_key(self.token)
                except Exception as e:messagebox.showerror("Could not save API key",f"The key is set for this run only.\n\n{e}",parent=win)
            win.destroy(); self._show_mode()
        buttons=ttk.Frame(frame); buttons.pack(fill="x",pady=(8,0)); ttk.Button(buttons,text="Save",command=save).pack(side="right"); ttk.Button(buttons,text="Cancel",command=win.destroy).pack(side="right",padx=6)
    def choose_workspace(self):
        path=filedialog.askdirectory(initialdir=self.cfg.get("workspace",str(Path.home())))
        if path:self.cfg["workspace"]=path; SETTINGS.write_text(json.dumps(self.cfg,indent=2),encoding="utf-8"); self._show_mode()
    def open_draw(self):
        try:
            import drawable.paint_ai as paint_ai
            paint_ai.App(tk.Toplevel(self.root))
        except Exception as e:messagebox.showerror("Drawable unavailable",f"Install drawable/requirements.txt and a compatible CPU PyTorch build.\n\n{e}",parent=self.root)
    def close(self):
        for server in self.mcp_sessions.values():
            try:server.close()
            except Exception:pass
        self.root.destroy()

def main():
    root=tk.Tk(); ChatLLM(root); root.mainloop()
if __name__=="__main__":main()
