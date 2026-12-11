from __future__ import annotations
import json, os, queue, re, subprocess, sys, threading, time, uuid, urllib.request, urllib.error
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
HISTORY_FILE = APP_DIR / "conversations.json"
DEFAULTS = {"base_url":"https://api.openai.com/v1", "model":"gpt-6.2-astra", "workspace":str(Path.home()), "mcp_servers":{}}
COLORS = {"bg":"#ffffff", "sidebar":"#fafafa", "panel":"#ffffff", "panel2":"#f1f2f3", "line":"#dedfe2", "text":"#282a2e", "muted":"#747980", "accent":"#19a99a", "accent_hover":"#0f9588", "blue":"#48689a", "user":"#f1f2f4"}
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

def history_read():
    try:
        data=json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        items=data.get("conversations",[]) if isinstance(data,dict) else []
        valid=[]
        for item in items:
            if item.get("mode") not in ("Chat","Dev") or not isinstance(item.get("messages"),list):continue
            valid.append({"id":str(item.get("id") or uuid.uuid4()),"mode":item["mode"],"title":str(item.get("title") or "New conversation"),"messages":[m for m in item["messages"] if isinstance(m,dict) and m.get("role") in ("user","assistant") and isinstance(m.get("content"),str)],"updated":float(item.get("updated",0))})
        return sorted(valid,key=lambda x:x["updated"],reverse=True)[:100]
    except Exception:return []

def history_write(conversations):
    temp=HISTORY_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps({"conversations":conversations[-100:]},ensure_ascii=False,indent=2),encoding="utf-8")
    os.replace(temp,HISTORY_FILE)

def chat_completion(messages,cfg,token,tools=None):
    if not token:raise RuntimeError("No API key configured. Enter it when prompted or set OPENAI_API_KEY.")
    url=cfg.get("base_url",DEFAULTS["base_url"]).rstrip("/")+"/chat/completions"
    payload={"model":cfg.get("model",DEFAULTS["model"]),"messages":messages}
    if tools:payload["tools"]=tools; payload["tool_choice"]="auto"
    req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=180) as response:return json.loads(response.read())
    except urllib.error.HTTPError as e:raise RuntimeError(f"Model API returned HTTP {e.code}: {e.read().decode(errors='replace')[:1200]}")

class ChatLLM:
    def __init__(self,root):
        self.root,self.cfg=root,settings_read(); self.token=load_api_key(); self.events=queue.Queue(); self.busy=False; self.mcp_sessions={}
        self.conversations=history_read(); resume=self.conversations[0] if self.conversations else None
        for mode in ("Chat","Dev"):
            if not any(c["mode"]==mode for c in self.conversations):self._create_conversation(mode,save=False)
        first=resume or next((c for c in self.conversations if c["mode"]=="Chat"),self.conversations[0]); self.current_id=first["id"]; self.mode=first["mode"]
        root.title("Chat LLM"); root.configure(bg=COLORS["bg"]); root.minsize(900,620); root.geometry("1440x900")
        try:root.state("zoomed")
        except tk.TclError:pass
        root.bind("<F11>",self.toggle_fullscreen); root.bind("<Escape>",self.exit_fullscreen)
        self._ui(); self._show_mode(); root.after(100,self._drain); root.protocol("WM_DELETE_WINDOW",self.close)
    def _create_conversation(self,mode,save=True):
        item={"id":uuid.uuid4().hex,"mode":mode,"title":"New conversation","messages":[],"updated":time.time()}
        self.conversations.insert(0,item)
        if save:history_write(self.conversations)
        return item
    def _current(self):return next(c for c in self.conversations if c["id"]==self.current_id)
    def _save_history(self):
        self.conversations.sort(key=lambda c:c.get("updated",0),reverse=True)
        history_write(self.conversations)
    def _ui(self):
        self.root.grid_rowconfigure(0,weight=1); self.root.grid_columnconfigure(0,weight=1)
        shell=tk.Frame(self.root,bg=COLORS["bg"]); shell.grid(row=0,column=0,sticky="nsew")
        shell.grid_rowconfigure(0,weight=1); shell.grid_columnconfigure(1,weight=1)
        self.sidebar=tk.Frame(shell,bg=COLORS["sidebar"],width=272); self.sidebar.grid(row=0,column=0,sticky="nsw"); self.sidebar.grid_propagate(False)
        self.workarea=tk.Frame(shell,bg=COLORS["bg"]); self.workarea.grid(row=0,column=1,sticky="nsew"); self.workarea.grid_rowconfigure(1,weight=1); self.workarea.grid_columnconfigure(0,weight=1)
        self._build_sidebar(); self._build_header(); self._build_conversation_area(); self._build_composer()
    def _button(self,parent,text,command,bg=None,fg=None,active=None,anchor="center",font=None,padx=10,pady=8):
        return tk.Button(parent,text=text,command=command,bg=bg or COLORS["panel"],fg=fg or COLORS["text"],activebackground=active or COLORS["panel2"],activeforeground=fg or COLORS["text"],relief="flat",bd=0,highlightthickness=0,cursor="hand2",anchor=anchor,font=font or ("Segoe UI",10),padx=padx,pady=pady)
    def _build_sidebar(self):
        top=tk.Frame(self.sidebar,bg=COLORS["sidebar"],padx=17,pady=17); top.pack(fill="x")
        self.logo_photo=None
        try:
            from PIL import Image,ImageTk
            icon=self.resource_dir()/"branding"/"ChatLLM-Mark.png"
            im=Image.open(icon).convert("RGBA").resize((34,34),Image.Resampling.LANCZOS)
            self.logo_photo=ImageTk.PhotoImage(im)
        except Exception:pass
        brand=tk.Frame(top,bg=COLORS["sidebar"]); brand.pack(fill="x")
        if self.logo_photo:tk.Label(brand,image=self.logo_photo,bg=COLORS["sidebar"]).pack(side="left",padx=(0,9))
        tk.Label(brand,text="Chat LLM",bg=COLORS["sidebar"],fg=COLORS["text"],font=("Segoe UI",16,"bold")).pack(side="left")
        self._button(self.sidebar,"＋   New conversation",self.new_conversation,bg=COLORS["panel2"],fg=COLORS["text"],active="#e6e7e9",anchor="w",font=("Segoe UI",10,"bold"),padx=14,pady=11).pack(fill="x",padx=14,pady=(8,12))
        tk.Label(self.sidebar,text="RECENT CONVERSATIONS",bg=COLORS["sidebar"],fg=COLORS["muted"],font=("Segoe UI",8,"bold"),anchor="w").pack(fill="x",padx=18,pady=(7,7))
        self.search_var=tk.StringVar(); search=tk.Entry(self.sidebar,textvariable=self.search_var,bg=COLORS["panel"],fg=COLORS["text"],insertbackground=COLORS["text"],relief="flat",font=("Segoe UI",10)); search.pack(fill="x",padx=14,pady=(0,8),ipady=7); search.insert(0,"Search conversations"); search.config(fg=COLORS["muted"])
        search.bind("<FocusIn>",self._search_focus_in); search.bind("<FocusOut>",self._search_focus_out); self.search_var.trace_add("write",lambda *_:self._render_conversations())
        listframe=tk.Frame(self.sidebar,bg=COLORS["sidebar"]); listframe.pack(fill="both",expand=True,padx=8)
        self.session_list=tk.Listbox(listframe,bg=COLORS["sidebar"],fg=COLORS["text"],selectbackground="#e5e6e8",selectforeground=COLORS["text"],activestyle="none",highlightthickness=0,bd=0,font=("Segoe UI",10),exportselection=False)
        scroll=tk.Scrollbar(listframe,orient="vertical",command=self.session_list.yview,relief="flat",troughcolor=COLORS["sidebar"],bg=COLORS["panel"]); self.session_list.configure(yscrollcommand=scroll.set)
        self.session_list.pack(side="left",fill="both",expand=True); scroll.pack(side="right",fill="y"); self.session_list.bind("<<ListboxSelect>>",self._select_conversation)
        footer=tk.Frame(self.sidebar,bg=COLORS["sidebar"],padx=13,pady=12); footer.pack(fill="x")
        self.workspace_btn=self._button(footer,"▣   Workspace",self.choose_workspace,bg=COLORS["sidebar"],fg=COLORS["muted"],anchor="w",padx=7,pady=7); self.workspace_btn.pack(fill="x")
        actions=tk.Frame(footer,bg=COLORS["sidebar"]); actions.pack(fill="x",pady=(4,0))
        self._button(actions,"Draw",self.open_draw,bg=COLORS["sidebar"],fg=COLORS["muted"],anchor="w",padx=7).pack(side="left",fill="x",expand=True)
        self._button(actions,"Settings",self.settings,bg=COLORS["sidebar"],fg=COLORS["muted"],anchor="e",padx=7).pack(side="right",fill="x",expand=True)
        tk.Label(footer,text="History is saved on this PC",bg=COLORS["sidebar"],fg="#737d8d",font=("Segoe UI",8),anchor="w").pack(fill="x",padx=7,pady=(8,0))
    def _build_header(self):
        header=tk.Frame(self.workarea,bg=COLORS["bg"],height=70,padx=27); header.grid(row=0,column=0,sticky="ew"); header.grid_propagate(False)
        left=tk.Frame(header,bg=COLORS["bg"]); left.pack(side="left",fill="y")
        self.header_title=tk.Label(left,text="Chat",bg=COLORS["bg"],fg=COLORS["text"],font=("Segoe UI",14,"bold")); self.header_title.pack(side="left",pady=18)
        self.header_subtitle=tk.Label(left,text="  General assistant",bg=COLORS["bg"],fg=COLORS["muted"],font=("Segoe UI",9)); self.header_subtitle.pack(side="left",pady=19)
        right=tk.Frame(header,bg=COLORS["bg"]); right.pack(side="right",fill="y")
        self._button(right,"Choose workspace",self.choose_workspace,bg=COLORS["panel"],fg=COLORS["muted"],padx=12,pady=8).pack(side="left",padx=(0,8),pady=13)
        self._button(right,"Settings",self.settings,bg=COLORS["panel"],fg=COLORS["muted"],padx=12,pady=8).pack(side="left",pady=13)
    def _build_conversation_area(self):
        self.main_area=tk.Frame(self.workarea,bg=COLORS["bg"]); self.main_area.grid(row=1,column=0,sticky="nsew"); self.main_area.grid_rowconfigure(0,weight=1); self.main_area.grid_columnconfigure(0,weight=1)
        self.transcript=tk.Text(self.main_area,wrap="word",state="disabled",bg=COLORS["bg"],fg=COLORS["text"],insertbackground=COLORS["text"],selectbackground="#dfe8eb",relief="flat",bd=0,highlightthickness=0,padx=30,pady=24,font=("Segoe UI",11),spacing1=3,spacing3=5)
        self.transcript.tag_configure("assistant_head",foreground=COLORS["accent"],font=("Segoe UI",10,"bold"),spacing1=14,spacing3=5)
        self.transcript.tag_configure("assistant_body",foreground=COLORS["text"],lmargin1=4,lmargin2=4,rmargin=80,spacing1=2,spacing3=20)
        self.transcript.tag_configure("user_head",foreground=COLORS["blue"],font=("Segoe UI",10,"bold"),justify="right",spacing1=10,spacing3=4)
        self.transcript.tag_configure("user_body",background=COLORS["user"],foreground=COLORS["text"],lmargin1=130,lmargin2=130,rmargin=8,justify="right",spacing1=7,spacing3=18)
        self.transcript_scroll=tk.Scrollbar(self.main_area,orient="vertical",command=self.transcript.yview,relief="flat",troughcolor=COLORS["bg"],bg=COLORS["panel"]); self.transcript.configure(yscrollcommand=self.transcript_scroll.set)
        self.welcome=tk.Frame(self.main_area,bg=COLORS["bg"])
        self.welcome_content=tk.Frame(self.welcome,bg=COLORS["bg"]); self.welcome_content.place(relx=.5,rely=.36,anchor="center",relwidth=.86)
        tk.Label(self.welcome_content,text="What can I help you with?",bg=COLORS["bg"],fg=COLORS["text"],font=("Segoe UI",26,"bold")).pack(pady=(0,9))
        self.welcome_caption=tk.Label(self.welcome_content,text="Ask a question, research the web, make slides, or work with your code.",bg=COLORS["bg"],fg=COLORS["muted"],font=("Segoe UI",11)); self.welcome_caption.pack(pady=(0,24))
    def _build_composer(self):
        self.dock=tk.Frame(self.workarea,bg=COLORS["bg"],padx=26,pady=(4,15)); self.dock.grid(row=2,column=0,sticky="ew"); self.dock.grid_columnconfigure(0,weight=1)
        self.composer_card=tk.Frame(self.dock,bg=COLORS["bg"],width=680,height=142); self.composer_card.grid(row=0,column=0); self.composer_card.grid_propagate(False); self.composer_card.grid_columnconfigure(0,weight=1)
        self.dock.bind("<Configure>",self._resize_composer)
        composer=tk.Frame(self.composer_card,bg=COLORS["panel"],highlightbackground=COLORS["line"],highlightthickness=1); composer.grid(row=0,column=0,sticky="ew"); composer.grid_columnconfigure(0,weight=1)
        self.entry=tk.Text(composer,height=3,wrap="word",bg=COLORS["panel"],fg=COLORS["text"],insertbackground=COLORS["text"],selectbackground="#dfe8eb",relief="flat",bd=0,highlightthickness=0,padx=16,pady=12,font=("Segoe UI",11),undo=True)
        self.entry.grid(row=0,column=0,sticky="ew"); self.placeholder="Message Chat LLM…"; self._set_placeholder()
        self.entry.bind("<FocusIn>",self._entry_focus_in); self.entry.bind("<FocusOut>",self._entry_focus_out); self.entry.bind("<Return>",self._entry_return); self.entry.bind("<Control-Return>",self._send_key)
        controls=tk.Frame(composer,bg=COLORS["panel"],padx=10,pady=7); controls.grid(row=1,column=0,sticky="ew")
        modes=tk.Frame(controls,bg=COLORS["panel2"]); modes.pack(side="left",padx=(0,9))
        self.chat_mode_btn=self._button(modes,"Chat",lambda:self.set_mode("Chat"),bg=COLORS["panel2"],font=("Segoe UI",9),padx=10,pady=5); self.chat_mode_btn.pack(side="left")
        self.dev_mode_btn=self._button(modes,"Dev",lambda:self.set_mode("Dev"),bg=COLORS["panel"],fg=COLORS["muted"],font=("Segoe UI",9),padx=10,pady=5); self.dev_mode_btn.pack(side="left")
        self.capability_label=tk.Label(controls,text="Web search  ·  Slides",bg=COLORS["panel"],fg=COLORS["muted"],font=("Segoe UI",9)); self.capability_label.pack(side="left",padx=4)
        self.send_btn=self._button(controls,"Send  ↑",self.send,bg=COLORS["accent"],fg="#081417",active=COLORS["accent_hover"],font=("Segoe UI",10,"bold"),padx=15,pady=7); self.send_btn.pack(side="right")
        self.status=tk.Label(self.composer_card,text="Enter to send · Shift+Enter for a new line",bg=COLORS["bg"],fg=COLORS["muted"],font=("Segoe UI",8),anchor="w"); self.status.grid(row=1,column=0,sticky="ew",pady=(7,0))
        self.suggestion_bar=tk.Frame(self.dock,bg=COLORS["bg"]); self.suggestion_bar.grid(row=1,column=0,pady=(8,0))
        self._button(self.suggestion_bar,"Research a topic",lambda:self._suggest("Research this topic on the web and cite the sources: "),bg=COLORS["panel2"],fg=COLORS["text"],font=("Segoe UI",9),padx=11,pady=7).pack(side="left",padx=4)
        self._button(self.suggestion_bar,"Create slides",lambda:self._suggest("Create an editable PowerPoint about "),bg=COLORS["panel2"],fg=COLORS["text"],font=("Segoe UI",9),padx=11,pady=7).pack(side="left",padx=4)
        self._button(self.suggestion_bar,"Help with code",lambda:self._suggest_dev(),bg=COLORS["panel2"],fg=COLORS["text"],font=("Segoe UI",9),padx=11,pady=7).pack(side="left",padx=4)
    def _resize_composer(self,event):
        if hasattr(self,"composer_card"):
            width=max(420,min(680,event.width))
            if int(self.composer_card.cget("width"))!=width:self.composer_card.configure(width=width)
    def resource_dir(self):return Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parent))
    def _set_placeholder(self):
        self.entry.delete("1.0","end"); self.entry.insert("1.0",self.placeholder); self.entry.config(fg=COLORS["muted"]); self.has_placeholder=True
    def _entry_focus_in(self,_=None):
        if getattr(self,"has_placeholder",False):self.entry.delete("1.0","end"); self.entry.config(fg=COLORS["text"]); self.has_placeholder=False
    def _entry_focus_out(self,_=None):
        if not self.entry.get("1.0","end").strip():self._set_placeholder()
    def _entry_return(self,event):
        if event.state & 0x0001:return None
        self.send(); return "break"
    def _send_key(self,_):self.send(); return "break"
    def _suggest(self,text):
        self._entry_focus_in(); self.entry.delete("1.0","end"); self.entry.insert("1.0",text); self.entry.focus_set(); self.entry.mark_set("insert","end")
    def _suggest_dev(self):self.set_mode("Dev"); self._suggest("Help me understand and improve this code project.")
    def _search_focus_in(self,event):
        if self.search_var.get()=="Search conversations":self.search_var.set(""); event.widget.config(fg=COLORS["text"])
    def _search_focus_out(self,event):
        if not self.search_var.get():self.search_var.set("Search conversations"); event.widget.config(fg=COLORS["muted"])
    def _render_conversations(self):
        if not hasattr(self,"session_list"):return
        query=self.search_var.get().strip().lower()
        if query=="search conversations":query=""
        self.session_list.delete(0,"end"); self.visible_sessions=[]
        for item in sorted(self.conversations,key=lambda c:c.get("updated",0),reverse=True):
            title=item.get("title","New conversation") or "New conversation"
            if query and query not in title.lower():continue
            mark="●" if item["mode"]=="Chat" else "⌘"
            label=f"{mark}  {title[:33]}"
            self.session_list.insert("end",label); self.visible_sessions.append(item["id"])
            index=self.session_list.size()-1
            if item["id"]==self.current_id:self.session_list.selection_set(index); self.session_list.see(index)
        self.chat_mode_btn.config(bg=COLORS["panel2"] if self.mode=="Chat" else COLORS["panel"],fg=COLORS["text"] if self.mode=="Chat" else COLORS["muted"])
        self.dev_mode_btn.config(bg=COLORS["panel2"] if self.mode=="Dev" else COLORS["panel"],fg=COLORS["text"] if self.mode=="Dev" else COLORS["muted"])
        self.workspace_btn.config(text="▣   "+Path(self.cfg.get("workspace",str(Path.home()))).name[:22])
    def _select_conversation(self,_=None):
        picked=self.session_list.curselection()
        if not picked:return
        index=picked[0]
        if index>=len(self.visible_sessions):return
        self.current_id=self.visible_sessions[index]; self.mode=self._current()["mode"]; self._show_mode()
    def _show_mode(self):
        if not hasattr(self,"transcript"):return
        current=self._current(); title=current.get("title") if current["messages"] else self.mode
        self.header_title.config(text=(title or self.mode)[:48])
        self.header_subtitle.config(text="  General assistant" if self.mode=="Chat" else "  Coding workspace")
        self.capability_label.config(text="Web search  ·  Slides" if self.mode=="Chat" else "Workspace files  ·  approved commands")
        if current["messages"]:
            self.dock.grid_configure(row=2,sticky="ew",pady=(4,15)); self.suggestion_bar.grid_remove()
            self.welcome.grid_forget(); self.welcome.pack_forget(); self.transcript.pack(side="left",fill="both",expand=True); self.transcript_scroll.pack(side="right",fill="y"); self.transcript.master.grid_rowconfigure(0,weight=1)
            self.transcript.configure(state="normal"); self.transcript.delete("1.0","end")
            for m in current["messages"]:
                if m["role"]=="user":
                    self.transcript.insert("end","You\n","user_head"); self.transcript.insert("end",m["content"].strip()+"\n\n","user_body")
                else:
                    self.transcript.insert("end","Chat LLM\n","assistant_head"); self.transcript.insert("end",m["content"].strip()+"\n\n","assistant_body")
            self.transcript.configure(state="disabled"); self.transcript.see("end")
        else:
            self.dock.grid_configure(row=1,sticky="sew",pady=(0,125)); self.suggestion_bar.grid()
            self.transcript.pack_forget(); self.transcript_scroll.pack_forget(); self.welcome.pack(fill="both",expand=True)
        self._render_conversations()
    def new_conversation(self):
        item=self._create_conversation(self.mode); self.current_id=item["id"]; self._show_mode(); self.entry.focus_set()
    def set_mode(self,mode):
        if mode not in ("Chat","Dev"):return
        candidates=[c for c in sorted(self.conversations,key=lambda x:x.get("updated",0),reverse=True) if c["mode"]==mode]
        if not candidates:candidates=[self._create_conversation(mode)]
        self.mode=mode; self.current_id=candidates[0]["id"]; self._show_mode()
    def toggle_fullscreen(self,_=None):
        current=bool(self.root.attributes("-fullscreen")); self.root.attributes("-fullscreen",not current); return "break"
    def exit_fullscreen(self,_=None):
        if self.root.attributes("-fullscreen"):self.root.attributes("-fullscreen",False); self.root.state("zoomed"); return "break"
    def send(self):
        if self.busy:return
        if self.has_placeholder:self._entry_focus_in()
        prompt=self.entry.get("1.0","end").strip()
        if not prompt:return
        if not self.token:
            entered=simpledialog.askstring("API key required","Enter your model-provider API key. It will be saved in this Windows user's Credential Manager, not in GitHub or the app files:",show="•",parent=self.root)
            if not entered:return
            self.token=entered.strip()
            try:save_api_key(self.token); messagebox.showinfo("API key saved","Your API key is saved in Windows Credential Manager on this PC.",parent=self.root)
            except Exception as e:messagebox.showwarning("Key kept for this session",f"The key could not be saved securely and will only last until Chat LLM closes.\n\n{e}",parent=self.root)
            if not self.token:return
        self.entry.delete("1.0","end"); self._set_placeholder()
        current=self._current(); current["messages"].append({"role":"user","content":prompt}); current["updated"]=time.time()
        if current["title"]=="New conversation":current["title"]=prompt.splitlines()[0][:56]
        self._save_history(); self._show_mode(); self.busy=True; self.send_btn.config(state="disabled",text="Working…"); self.status.config(text="Chat LLM is working…")
        threading.Thread(target=self._work,args=(self.mode,current["id"],list(current["messages"])),daemon=True).start()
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
                definitions.append({"type":"function","function":{"name":alias,"description":f"MCP server {server}: {spec.get('description','')}","parameters":schema}}); dispatch[alias]=(proc,original,spec.get("description",""),server)
        return definitions,dispatch
    def _work(self,mode,session_id,conversation_messages):
        try:
            root=Path(self.cfg.get("workspace",str(Path.home()))).resolve()
            system=("You are Chat LLM, a capable general assistant. Use public web research tools when current facts are needed, cite the exact source URLs you used, and create editable PowerPoint decks when requested. Be clear about uncertainty. Do not create or deploy websites or mobile apps; offer research or explanation instead." if mode=="Chat" else "You are Chat LLM Dev, a careful coding assistant. Inspect the project before editing, use small changes, run relevant tests, explain what changed, and never claim success without tool evidence. Workspace: "+str(root)+". Do not build or deploy websites or mobile apps; offer general research or explanation for such requests instead.")
            msgs=[{"role":"system","content":system}]+conversation_messages[-16:]
            tools=BASE_TOOLS+(DEV_TOOLS if mode=="Dev" else []); dispatch={}; mcp_tools,mcp_map=self._active_mcp_tools(); tools+=mcp_tools; dispatch.update(mcp_map); answer={"content":""}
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
            self.events.put(("result",(mode,session_id,text,None)))
        except Exception as e:self.events.put(("result",(mode,session_id,f"Request failed: {e}",str(e))))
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
                    mode,session_id,text,err=payload; item=next((c for c in self.conversations if c["id"]==session_id),None)
                    if item:item["messages"].append({"role":"assistant","content":text}); item["updated"]=time.time(); self._save_history()
                    if session_id==self.current_id:self._show_mode()
                    self.status.config(text=("Request failed" if err else "Ready")); self.busy=False; self.send_btn.config(state="normal",text="Send  ↑")
        except queue.Empty:pass
        self.root.after(100,self._drain)
    def settings(self):
        win=tk.Toplevel(self.root); win.title("Chat LLM settings"); win.transient(self.root); win.grab_set(); win.geometry("720x650"); win.configure(bg=COLORS["bg"])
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
            self.cfg.update(base_url=url.get().strip(),model=model.get().strip(),mcp_servers=mcp); SETTINGS.write_text(json.dumps(self.cfg,indent=2),encoding="utf-8")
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
        except Exception as e:messagebox.showerror("Drawable unavailable",f"Drawable's optional image-generation dependencies are missing.\n\n{e}",parent=self.root)
    def close(self):
        self._save_history()
        for server in self.mcp_sessions.values():
            try:server.close()
            except Exception:pass
        self.root.destroy()

def main():
    root=tk.Tk(); app=ChatLLM(root)
    try:root.iconbitmap(str(app.resource_dir()/"branding"/"ChatLLM.ico"))
    except Exception:pass
    root.mainloop()
if __name__=="__main__":main()
