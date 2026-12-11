import { contextBridge, ipcRenderer } from 'electron';
export type ChatMessage = { role: 'user' | 'assistant'; content: string; citations?: { title: string; url: string }[] };
export type Conversation = { id: string; title: string; mode: 'Chat' | 'Dev'; messages: ChatMessage[]; updated: number };
contextBridge.exposeInMainWorld('chatllm', {
  getSettings: () => ipcRenderer.invoke('settings:get'), saveSettings: (settings: unknown) => ipcRenderer.invoke('settings:save', settings),
  getHistory: () => ipcRenderer.invoke('history:get'), saveHistory: (items: Conversation[]) => ipcRenderer.invoke('history:save', items),
  chooseWorkspace: () => ipcRenderer.invoke('workspace:choose'), search: (query: string) => ipcRenderer.invoke('web:search', query),
  send: (request: { messages: ChatMessage[]; useWeb: boolean; mode?: 'Chat' | 'Dev' }) => ipcRenderer.invoke('chat:send', request),
  listFiles: (rel: string) => ipcRenderer.invoke('dev:list', rel), readFile: (rel: string) => ipcRenderer.invoke('dev:read', rel),
  writeFile: (rel: string, content: string) => ipcRenderer.invoke('dev:write', rel, content), runCommand: (command: string) => ipcRenderer.invoke('dev:command', command),
});
