"""Small, public-web-only research helpers; blocks local/private network targets."""
from __future__ import annotations
import base64, ipaddress, socket
from html.parser import HTMLParser
from urllib.parse import urlparse, urlencode, urljoin
from urllib.request import Request, build_opener, HTTPRedirectHandler

class PageText(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts=[]; self.title=[]; self.in_title=False; self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","noscript","svg"):self.skip+=1
        if tag=="title":self.in_title=True
    def handle_endtag(self,tag):
        if tag in ("script","style","noscript","svg") and self.skip:self.skip-=1
        if tag=="title":self.in_title=False
        if tag in ("p","div","li","h1","h2","h3","br"):self.parts.append("\n")
    def handle_data(self,data):
        if self.in_title:self.title.append(data.strip())
        if not self.skip and data.strip():self.parts.append(data.strip())

def _check_public(url):
    u=urlparse(url)
    if u.scheme not in ("http","https") or not u.hostname:raise ValueError("Only public http(s) URLs are supported")
    host=u.hostname.lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith((".local",".internal")):raise ValueError("Local/private hosts are blocked")
    try:addresses=[ipaddress.ip_address(host)]
    except ValueError:
        try:addresses=[ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(host,None)]
        except OSError as e:raise ValueError(f"Host lookup failed: {e}")
    if not addresses or any(not x.is_global for x in addresses):raise ValueError("Private or non-public network addresses are blocked")
    return url

class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        _check_public(urljoin(req.full_url,newurl))
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def _get(url,limit=1_000_000):
    _check_public(url)
    opener=build_opener(SafeRedirect())
    req=Request(url,headers={"User-Agent":"ChatLLM/0.2 (public web research)","Accept":"text/html,application/xhtml+xml,text/plain"})
    with opener.open(req,timeout=20) as r:
        content_type=r.headers.get_content_type()
        if content_type not in ("text/html","application/xhtml+xml","text/plain"):raise ValueError(f"Unsupported page type: {content_type}")
        raw=r.read(limit+1)
    if len(raw)>limit:raw=raw[:limit]
    return raw.decode("utf-8",errors="replace")

class SearchParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.items=[]; self.href=None; self.text=[]; self.in_result=False; self.in_h2=False
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=="li" and "b_algo" in attrs.get("class",""):self.in_result=True
        if tag=="h2" and self.in_result:self.in_h2=True
        classes=attrs.get("class","").split()
        if tag=="a" and ("result__a" in classes or self.in_result and self.in_h2):
            self.href=attrs.get("href"); self.text=[]
    def handle_data(self,data):
        if self.href is not None:self.text.append(data)
    def handle_endtag(self,tag):
        if tag=="a" and self.href is not None:
            title=" ".join(" ".join(self.text).split())
            url=self.href
            from urllib.parse import parse_qs
            params=parse_qs(urlparse(url).query)
            if params.get("uddg"):url=params["uddg"][0]
            elif params.get("u") and params["u"][0].startswith("a1"):
                encoded=params["u"][0][2:]
                try:url=base64.urlsafe_b64decode(encoded+"="*((4-len(encoded)%4)%4)).decode("utf-8")
                except Exception:pass
            if title and url.startswith("http"):self.items.append((title,url))
            self.href=None
        if tag=="h2":self.in_h2=False
        if tag=="li" and self.in_result:self.in_result=False

def web_search(query:str,limit:int=6)->str:
    query=query.strip()
    if not query:raise ValueError("Search query is required")
    html=_get("https://html.duckduckgo.com/html/?"+urlencode({"q":query}),600_000)
    p=SearchParser(); p.feed(html)
    if not p.items:
        html=_get("https://www.bing.com/search?"+urlencode({"q":query,"setlang":"en-US","cc":"US"}),1_000_000)
        p=SearchParser(); p.feed(html)
    results=[]
    for title,url in p.items[:max(1,min(int(limit),10))]:results.append(f"- {title}\n  {url}")
    return "Search results:\n"+"\n".join(results) if results else "No results extracted. Try a narrower query or another search provider."

def fetch_page(url:str)->str:
    html=_get(url)
    p=PageText(); p.feed(html)
    title=" ".join(" ".join(p.title).split())
    text=" ".join(" ".join(" ".join(p.parts).split()).split())
    return f"Title: {title or '(untitled)'}\nURL: {url}\n\n{text[:16000]}"
