/// <reference types="vite/client" />
import type { Artifact, ArtifactPreview, ChatMessage, Conversation } from '../electron/preload';
declare global {
  interface Window { chatllm: {
    getSettings(): Promise<{baseUrl:string;model:string;workspace:string;apiKeyConfigured:boolean}>;
    saveSettings(s: {baseUrl:string;model:string;workspace:string;apiKey:string}): Promise<{baseUrl:string;model:string;workspace:string;apiKeyConfigured:boolean}>;
    getHistory(): Promise<Conversation[]>; saveHistory(c: Conversation[]): Promise<boolean>; chooseWorkspace(): Promise<string|null>;
    search(q:string): Promise<{title:string;url:string}[]>; send(r:{messages:ChatMessage[];useWeb:boolean;mode?:'Chat'|'Dev'}): Promise<{content:string;citations:{title:string;url:string}[];artifacts:Artifact[]}>;
    previewArtifact(a:Pick<Artifact,'path'|'destination'>):Promise<ArtifactPreview>;
    listFiles(p:string):Promise<{name:string;directory:boolean}[]>; readFile(p:string):Promise<string>; writeFile(p:string,c:string):Promise<boolean>; runCommand(c:string):Promise<string>;
  } }
}
export {};
