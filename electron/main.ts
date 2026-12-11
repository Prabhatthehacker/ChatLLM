import { app, BrowserWindow, dialog, ipcMain, safeStorage, shell } from 'electron';
import { spawn } from 'node:child_process';
import { promises as fs } from 'node:fs';
import path from 'node:path';
import os from 'node:os';

type Settings = { baseUrl: string; model: string; apiKey?: string; workspace?: string };
type Message = { role: 'user' | 'assistant'; content: string; citations?: { title: string; url: string }[] };
type Conversation = { id: string; title: string; mode: 'Chat' | 'Dev'; messages: Message[]; updated: number };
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
ipcMain.handle('chat:send', async (_e, req: { messages: Message[]; useWeb: boolean }) => {
  const config = await readSettings(); const key = await apiKey(); if (!key) throw new Error('Add your API key in Settings before sending a message.');
  const latest = req.messages.filter(m => m.role === 'user').at(-1)?.content || ''; let citations: { title: string; url: string }[] = []; let context = '';
  if (req.useWeb) { citations = await searchWeb(latest); context = citations.length ? `\n\nPublic web search results (cite relevant sources as Markdown links):\n${citations.map(x => `- [${x.title}](${x.url})`).join('\n')}` : '\n\nNo public web results were found.'; }
  const system = `You are Chat LLM, a helpful desktop assistant. You cannot create websites or mobile apps. ${req.useWeb ? 'Use the provided search results for current facts and cite sources as Markdown links.' : ''}`;
  const response = await fetch(config.baseUrl + '/chat/completions', { method: 'POST', headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ model: config.model, messages: [{ role: 'system', content: system }, ...req.messages.map((m, i) => ({ role: m.role, content: i === req.messages.length - 1 ? m.content + context : m.content }))] }), signal: AbortSignal.timeout(180000) });
  const body = await response.json().catch(() => ({})) as any; if (!response.ok) throw new Error(body?.error?.message || `Model API returned HTTP ${response.status}`);
  const text = body?.choices?.[0]?.message?.content; if (typeof text !== 'string') throw new Error('The model response did not contain text.'); return { content: text, citations };
});
ipcMain.handle('dev:list', async (_e, rel: string) => { const s = await readSettings(); const dir = safeTarget(s.workspace || os.homedir(), rel); await verifyInside(s.workspace || os.homedir(), dir); return (await fs.readdir(dir, { withFileTypes: true })).slice(0, 300).map(d => ({ name: d.name, directory: d.isDirectory() })); });
ipcMain.handle('dev:read', async (_e, rel: string) => { const s = await readSettings(); const file = safeTarget(s.workspace || os.homedir(), rel); await verifyInside(s.workspace || os.homedir(), file); const st = await fs.stat(file); if (st.size > 500000) throw new Error('File exceeds the 500 KB preview limit.'); return fs.readFile(file, 'utf8'); });
ipcMain.handle('dev:write', async (_e, rel: string, content: string) => { const s = await readSettings(); const file = safeTarget(s.workspace || os.homedir(), rel); const answer = await dialog.showMessageBox(win, { type: 'warning', buttons: ['Cancel', 'Write file'], defaultId: 0, cancelId: 0, message: `Allow Chat LLM to create or replace this file?\n\n${file}` }); if (answer.response !== 1) return false; await fs.mkdir(path.dirname(file), { recursive: true }); const parent = await verifyInside(s.workspace || os.homedir(), path.dirname(file)); const existing = await fs.realpath(file).catch(() => null); if (existing) await verifyInside(s.workspace || os.homedir(), existing); await fs.writeFile(path.join(parent, path.basename(file)), content, 'utf8'); return true; });
ipcMain.handle('dev:command', async (_e, command: string) => { const s = await readSettings(); const answer = await dialog.showMessageBox(win, { type: 'warning', buttons: ['Cancel', 'Run command'], defaultId: 0, cancelId: 0, message: 'Allow this command to run in the selected workspace?', detail: command }); if (answer.response !== 1) return 'Command canceled.'; return new Promise<string>((resolve, reject) => { const p = spawn(command, { cwd: s.workspace || os.homedir(), shell: true, windowsHide: true }); let out = ''; p.stdout.on('data', d => out += d.toString()); p.stderr.on('data', d => out += d.toString()); const timer = setTimeout(() => p.kill(), 120000); p.on('close', code => { clearTimeout(timer); resolve(`${out.slice(0, 20000)}\n[exit ${code}]`); }); p.on('error', reject); }); });
app.whenReady().then(() => { void fs.mkdir(root(), { recursive: true }); createWindow(); app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); }); });
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
