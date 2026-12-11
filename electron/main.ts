import { app, BrowserWindow, dialog, ipcMain, safeStorage, shell } from 'electron';
import { spawn } from 'node:child_process';
import { promises as fs } from 'node:fs';
import path from 'node:path';
import os from 'node:os';

type Settings = { baseUrl: string; model: string; apiKey?: string; workspace?: string };
type Message = { role: 'user' | 'assistant'; content: string; citations?: { title: string; url: string }[]; artifacts?: Artifact[] };
type Conversation = { id: string; title: string; mode: 'Chat' | 'Dev'; messages: Message[]; updated: number };
type Artifact = { name: string; path: string; destination: 'workspace' | 'download'; mimeType: string };
const producedDownloads = new Set<string>();
function mimeFor(file: string) { const ext = path.extname(file).toLowerCase(); return ({ '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp', '.svg': 'text/plain', '.html': 'text/html', '.htm': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.ts': 'text/plain', '.tsx': 'text/plain', '.jsx': 'text/plain', '.json': 'application/json', '.md': 'text/markdown', '.txt': 'text/plain', '.xml': 'text/xml', '.yml': 'text/plain', '.yaml': 'text/plain', '.py': 'text/plain', '.sh': 'text/plain', '.sql': 'text/plain' } as Record<string, string>)[ext] || 'application/octet-stream'; }
const defaults: Settings = { baseUrl: 'https://api.openai.com/v1', model: 'gpt-4o-mini', workspace: os.homedir() };
let win: BrowserWindow;
const root = () => path.join(app.getPath('userData'));
const settingsPath = () => path.join(root(), 'settings.json');
const historyPath = () => path.join(root(), 'conversations.json');
const secretPath = () => path.join(root(), 'credential.bin');
async function readSettings(): Promise<Settings> {
  try { const raw = JSON.parse(await fs.readFile(settingsPath(), 'utf8')); return { ...defaults, ...raw, apiKey: undefined }; } catch { return { ...defaults }; }
}
async function saveSettings(input: Settings) {
  const baseUrl = input.baseUrl.trim().replace(/\/+$/, '');
  if (!/^https?:\/\//i.test(baseUrl)) throw new Error('API base URL must start with http:// or https://');
  const config: Settings = { baseUrl, model: input.model.trim(), workspace: input.workspace || os.homedir() };
  if (!config.model) throw new Error('Model name is required');
  await fs.mkdir(root(), { recursive: true });
  await fs.writeFile(settingsPath(), JSON.stringify(config, null, 2), { mode: 0o600 });
  if (typeof input.apiKey === 'string') {
    if (input.apiKey.trim()) {
      if (!safeStorage.isEncryptionAvailable()) throw new Error('OS credential encryption is unavailable; no key was saved.');
      await fs.writeFile(secretPath(), safeStorage.encryptString(input.apiKey.trim()));
    }
  }
  return { ...config, apiKeyConfigured: Boolean(await fs.stat(secretPath()).catch(() => null)) };
}
async function apiKey() { try { return safeStorage.decryptString(await fs.readFile(secretPath())); } catch { return ''; } }
async function readHistory(): Promise<Conversation[]> { try { const x = JSON.parse(await fs.readFile(historyPath(), 'utf8')); return Array.isArray(x) ? x : []; } catch { return []; } }
async function saveHistory(items: Conversation[]) { await fs.mkdir(root(), { recursive: true }); const tmp = historyPath() + '.tmp'; await fs.writeFile(tmp, JSON.stringify(items.slice(0, 100), null, 2)); await fs.rename(tmp, historyPath()); return true; }
function createWindow() {
  win = new BrowserWindow({ width: 1440, height: 920, minWidth: 900, minHeight: 650, backgroundColor: '#f7f8fa', title: 'Chat LLM', icon: path.join(app.getAppPath(), 'branding', 'ChatLLM.ico'), webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true } });
  win.webContents.setWindowOpenHandler(({ url }) => { if (url.startsWith('https://') || url.startsWith('http://')) void shell.openExternal(url); return { action: 'deny' }; });
  if (process.env.VITE_DEV_SERVER_URL) void win.loadURL(process.env.VITE_DEV_SERVER_URL); else void win.loadFile(path.join(app.getAppPath(), 'dist', 'index.html'));
}
function safeTarget(workspace: string, userPath: string) { const base = path.resolve(workspace); const dest = path.resolve(base, userPath || '.'); if (dest !== base && !dest.startsWith(base + path.sep)) throw new Error('Path is outside the selected workspace.'); return dest; }
async function verifyInside(workspace: string, target: string) { const base = await fs.realpath(workspace); const real = await fs.realpath(target); if (real !== base && !real.startsWith(base + path.sep)) throw new Error('Resolved path is outside the selected workspace.'); return real; }
async function ensureWorkspaceParent(workspace: string, parent: string) {
  const base = await fs.realpath(workspace); const relative = path.relative(base, path.resolve(parent));
  if (relative.startsWith('..' + path.sep) || relative === '..' || path.isAbsolute(relative)) throw new Error('Path is outside the selected workspace.');
  let current = base;
  for (const part of relative.split(path.sep).filter(Boolean)) {
    current = path.join(current, part);
    try { const stat = await fs.lstat(current); if (stat.isSymbolicLink() || !stat.isDirectory()) throw new Error('Workspace write path contains a non-directory or symbolic link.'); }
    catch (error) { if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error; await fs.mkdir(current); }
    await verifyInside(workspace, current);
  }
  return current;
}
async function searchWeb(query: string) {
  const url = 'https://html.duckduckgo.com/html/?q=' + encodeURIComponent(query);
  const resp = await fetch(url, { headers: { 'User-Agent': 'ChatLLM/1.0 (public web research)' }, signal: AbortSignal.timeout(15000) });
  if (!resp.ok) throw new Error(`Web search failed (${resp.status})`);
  const html = await resp.text(); const results: { title: string; url: string }[] = [];
  const re = /<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/gi; let match: RegExpExecArray | null;
  while ((match = re.exec(html)) && results.length < 6) {
    let target = match[1].replaceAll('&amp;', '&'); try { const u = new URL(target); if (u.hostname.includes('duckduckgo.com')) target = u.searchParams.get('uddg') || target; const parsed = new URL(target); if (!['http:', 'https:'].includes(parsed.protocol)) continue; } catch { continue; }
    const title = match[2].replace(/<[^>]+>/g, '').replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&#x27;/g, "'").trim(); if (title) results.push({ title, url: target });
  }
  return results;
}
ipcMain.handle('settings:get', async () => ({ ...(await readSettings()), apiKeyConfigured: Boolean(await apiKey()) }));
ipcMain.handle('settings:save', async (_e, data: Settings) => saveSettings(data));
ipcMain.handle('history:get', () => readHistory());
ipcMain.handle('history:save', (_e, items: Conversation[]) => saveHistory(items));
ipcMain.handle('workspace:choose', async () => { const r = await dialog.showOpenDialog(win, { properties: ['openDirectory', 'createDirectory'] }); return r.canceled ? null : r.filePaths[0]; });
ipcMain.handle('web:search', async (_e, query: string) => searchWeb(query));
ipcMain.handle('artifact:preview', async (_e, request: { path: string; destination: 'workspace' | 'download' }) => {
  if (!request || typeof request.path !== 'string' || !['workspace', 'download'].includes(request.destination)) throw new Error('Invalid artifact reference.');
  let file: string;
  if (request.destination === 'workspace') { const config = await readSettings(); file = await verifyInside(config.workspace || os.homedir(), safeTarget(config.workspace || os.homedir(), request.path)); }
  else { file = path.resolve(request.path); if (!producedDownloads.has(file)) throw new Error('Download artifact was not produced by this process.'); }
  const stat = await fs.stat(file); if (!stat.isFile() || stat.size > 5 * 1024 * 1024) throw new Error('Artifact preview is limited to files up to 5 MB.');
  const mimeType = mimeFor(file); const image = ['image/png', 'image/jpeg', 'image/gif', 'image/webp'].includes(mimeType);
  if (!image && mimeType === 'application/octet-stream') throw new Error('This file type cannot be previewed.');
  if (!image && stat.size > 500000) throw new Error('Text preview is limited to 500 KB.');
  const data = await fs.readFile(file); return image ? { mimeType, dataBase64: data.toString('base64') } : { mimeType, dataBase64: data.toString('base64'), text: data.toString('utf8') };
});
ipcMain.handle('chat:send', async (_e, req: { messages: Message[]; useWeb: boolean; mode?: 'Chat' | 'Dev' }) => {
  const config = await readSettings(); const key = await apiKey(); if (!key) throw new Error('Add your API key in Settings before sending a message.');
  const latest = req.messages.filter(m => m.role === 'user').at(-1)?.content || ''; let citations: { title: string; url: string }[] = []; let context = '';
  if (req.useWeb) { citations = await searchWeb(latest); context = citations.length ? `\n\nPublic web search results (cite relevant sources as Markdown links):\n${citations.map(x => `- [${x.title}](${x.url})`).join('\n')}` : '\n\nNo public web results were found.'; }
  const isDev = req.mode === 'Dev'; const workspace = path.resolve(config.workspace || os.homedir());
  const system = isDev
    ? `You are Chat LLM, a practical coding assistant. Help users inspect, modify, and run code in the selected workspace. Workspace root: ${workspace}. Use the provided workspace tools for all workspace access; never claim to have performed actions unless tool results confirm them. Ask for approval through native confirmation before every workspace write or shell command. Default all generated/saved files to the selected workspace using write_workspace_file. Use create_download_file ONLY when the user explicitly asks for a downloadable file/export to their computer; it opens a native save dialog defaulting to Downloads, and cancellation must be honored. Never infer download intent. If destination intent is ambiguous, ask the user before calling a write/download tool. Keep changes focused. Do not access files outside the workspace except create_download_file's user-selected destination.`
    : `You are Chat LLM, a helpful desktop assistant. You cannot create websites or mobile apps. ${req.useWeb ? 'Use the provided search results for current facts and cite sources as Markdown links.' : ''}`;
  const messages: any[] = [{ role: 'system', content: system }, ...req.messages.map((m, i) => ({ role: m.role, content: i === req.messages.length - 1 ? m.content + context : m.content }))];
  const tools = isDev ? [
    { type: 'function', function: { name: 'list_workspace_files', description: 'List entries in a workspace directory.', parameters: { type: 'object', properties: { relative_path: { type: 'string', description: 'Directory relative to workspace root; use . for root.' } }, required: ['relative_path'], additionalProperties: false } } },
    { type: 'function', function: { name: 'read_workspace_file', description: 'Read a UTF-8 workspace file (up to 500 KB).', parameters: { type: 'object', properties: { relative_path: { type: 'string' } }, required: ['relative_path'], additionalProperties: false } } },
    { type: 'function', function: { name: 'write_workspace_file', description: 'Write or replace a workspace file; always requires user approval.', parameters: { type: 'object', properties: { relative_path: { type: 'string' }, content: { type: 'string' } }, required: ['relative_path', 'content'], additionalProperties: false } } },
    { type: 'function', function: { name: 'create_download_file', description: 'Create a downloadable file on the user’s computer ONLY when explicitly requested; opens a native save dialog.', parameters: { type: 'object', properties: { file_name: { type: 'string' }, content: { type: 'string' } }, required: ['file_name', 'content'], additionalProperties: false } } },
    { type: 'function', function: { name: 'run_workspace_command', description: 'Run a shell command in the workspace; always requires user approval.', parameters: { type: 'object', properties: { command: { type: 'string' } }, required: ['command'], additionalProperties: false } } },
  ] : undefined;
  const callModel = async () => {
    const response = await fetch(config.baseUrl + '/chat/completions', { method: 'POST', headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ model: config.model, messages, ...(tools ? { tools, tool_choice: 'auto' } : {}) }), signal: AbortSignal.timeout(180000) });
    const body = await response.json().catch(() => ({})) as any; if (!response.ok) throw new Error(body?.error?.message || `Model API returned HTTP ${response.status}`); return body?.choices?.[0]?.message;
  };
  let toolRequestCount = 0; const artifacts: Artifact[] = [];
  for (let round = 0; round < (isDev ? 6 : 1); round++) {
    const assistant = await callModel(); if (!assistant) throw new Error('The model response did not contain a message.');
    const calls = isDev && Array.isArray(assistant.tool_calls) ? assistant.tool_calls : [];
    if (!calls.length) { if (typeof assistant.content !== 'string') throw new Error('The model response did not contain text.'); return { content: assistant.content, citations, artifacts }; }
    messages.push(assistant);
    for (const call of calls) {
      toolRequestCount++;
      let result: unknown;
      if (toolRequestCount > 6) { messages.push({ role: 'tool', tool_call_id: call.id, content: 'Tool limit reached; no action was run.' }); continue; }
      try {
        const args = JSON.parse(call.function?.arguments || '{}'); const name = call.function?.name;
        if (name === 'list_workspace_files' || name === 'read_workspace_file') {
          const rel = args.relative_path; if (typeof rel !== 'string') throw new Error('relative_path must be a string.');
          const target = safeTarget(workspace, rel); await verifyInside(workspace, target);
          if (name === 'list_workspace_files') result = (await fs.readdir(target, { withFileTypes: true })).slice(0, 300).map(d => ({ name: d.name, directory: d.isDirectory() }));
          else { const st = await fs.stat(target); if (st.size > 500000) throw new Error('File exceeds the 500 KB preview limit.'); result = await fs.readFile(target, 'utf8'); }
        } else if (name === 'write_workspace_file') {
          if (typeof args.relative_path !== 'string' || typeof args.content !== 'string') throw new Error('relative_path and content must be strings.');
          const file = safeTarget(workspace, args.relative_path);
          const answer = await dialog.showMessageBox(win, { type: 'warning', buttons: ['Cancel', 'Write file'], defaultId: 0, cancelId: 0, message: `Allow Chat LLM to create or replace this file?\n\n${file}` });
          if (answer.response !== 1) result = 'Write canceled by user.';
          else {
            const baseReal = await fs.realpath(workspace); const parent = await ensureWorkspaceParent(workspace, path.dirname(file)); const existing = await fs.realpath(file).catch(() => null);
            if (existing && existing !== baseReal && !existing.startsWith(baseReal + path.sep)) throw new Error('Resolved path is outside the selected workspace.');
            await fs.writeFile(path.join(parent, path.basename(file)), args.content, 'utf8'); artifacts.push({ name: path.basename(file), path: path.relative(baseReal, file), destination: 'workspace', mimeType: mimeFor(file) }); result = 'File written.';
          }
        } else if (name === 'create_download_file') {
          if (typeof args.file_name !== 'string' || !args.file_name.trim() || typeof args.content !== 'string') throw new Error('file_name and content must be provided.');
          const fileName = path.basename(args.file_name); if (!fileName || fileName === '.' || fileName === path.sep) throw new Error('Invalid file name.');
          const suggested = path.join(app.getPath('downloads'), fileName); const chosen = await dialog.showSaveDialog(win, { defaultPath: suggested, title: 'Save downloadable file' });
          if (chosen.canceled || !chosen.filePath) result = 'Download canceled by user; no file was created.';
          else { const target = path.resolve(chosen.filePath); await fs.writeFile(target, args.content, 'utf8'); producedDownloads.add(target); artifacts.push({ name: path.basename(target), path: target, destination: 'download', mimeType: mimeFor(target) }); result = `Download created: ${target}`; }
        } else if (name === 'run_workspace_command') {
          if (typeof args.command !== 'string' || !args.command.trim()) throw new Error('command must be a non-empty string.');
          const cwd = await fs.realpath(workspace);
          const answer = await dialog.showMessageBox(win, { type: 'warning', buttons: ['Cancel', 'Run command'], defaultId: 0, cancelId: 0, message: 'Allow this command to run in the selected workspace?', detail: args.command });
          if (answer.response !== 1) result = 'Command canceled by user.';
          else result = await new Promise<string>((resolve, reject) => {
            const p = spawn(args.command, { cwd, shell: true, windowsHide: true }); let out = ''; let finished = false;
            const append = (data: Buffer) => { if (out.length < 20000) out += data.toString().slice(0, 20000 - out.length); };
            const timer = setTimeout(() => { if (!finished) { finished = true; p.kill(); resolve(`${out}\n[command timed out after 120 seconds; output truncated to 20,000 characters]`); } }, 120000);
            p.stdout.on('data', append); p.stderr.on('data', append);
            p.on('close', code => { if (!finished) { finished = true; clearTimeout(timer); resolve(`${out}\n[exit ${code}]`); } });
            p.on('error', error => { if (!finished) { finished = true; clearTimeout(timer); reject(error); } });
          });
        } else throw new Error(`Unknown workspace tool: ${String(name)}`);
      } catch (error) { result = `Tool error: ${error instanceof Error ? error.message : String(error)}`; }
      messages.push({ role: 'tool', tool_call_id: call.id, content: typeof result === 'string' ? result : JSON.stringify(result) });
    }
    if (toolRequestCount >= 6) return { content: 'I reached the maximum number of workspace tool steps. Please review the actions above and ask me to continue if needed.', citations, artifacts };
  }
  return { content: 'I reached the maximum number of workspace tool steps. Please review the actions above and ask me to continue if needed.', citations, artifacts };
});
ipcMain.handle('dev:list', async (_e, rel: string) => { const s = await readSettings(); const dir = safeTarget(s.workspace || os.homedir(), rel); await verifyInside(s.workspace || os.homedir(), dir); return (await fs.readdir(dir, { withFileTypes: true })).slice(0, 300).map(d => ({ name: d.name, directory: d.isDirectory() })); });
ipcMain.handle('dev:read', async (_e, rel: string) => { const s = await readSettings(); const file = safeTarget(s.workspace || os.homedir(), rel); await verifyInside(s.workspace || os.homedir(), file); const st = await fs.stat(file); if (st.size > 500000) throw new Error('File exceeds the 500 KB preview limit.'); return fs.readFile(file, 'utf8'); });
ipcMain.handle('dev:write', async (_e, rel: string, content: string) => { const s = await readSettings(); const file = safeTarget(s.workspace || os.homedir(), rel); const answer = await dialog.showMessageBox(win, { type: 'warning', buttons: ['Cancel', 'Write file'], defaultId: 0, cancelId: 0, message: `Allow Chat LLM to create or replace this file?\n\n${file}` }); if (answer.response !== 1) return false; await fs.mkdir(path.dirname(file), { recursive: true }); const parent = await verifyInside(s.workspace || os.homedir(), path.dirname(file)); const existing = await fs.realpath(file).catch(() => null); if (existing) await verifyInside(s.workspace || os.homedir(), existing); await fs.writeFile(path.join(parent, path.basename(file)), content, 'utf8'); return true; });
ipcMain.handle('dev:command', async (_e, command: string) => { const s = await readSettings(); const answer = await dialog.showMessageBox(win, { type: 'warning', buttons: ['Cancel', 'Run command'], defaultId: 0, cancelId: 0, message: 'Allow this command to run in the selected workspace?', detail: command }); if (answer.response !== 1) return 'Command canceled.'; return new Promise<string>((resolve, reject) => { const p = spawn(command, { cwd: s.workspace || os.homedir(), shell: true, windowsHide: true }); let out = ''; p.stdout.on('data', d => out += d.toString()); p.stderr.on('data', d => out += d.toString()); const timer = setTimeout(() => p.kill(), 120000); p.on('close', code => { clearTimeout(timer); resolve(`${out.slice(0, 20000)}\n[exit ${code}]`); }); p.on('error', reject); }); });
app.whenReady().then(() => { void fs.mkdir(root(), { recursive: true }); createWindow(); app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); }); });
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
