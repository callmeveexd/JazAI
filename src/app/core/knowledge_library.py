
import contextlib
import html
import os
import re
import sqlite3
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
import requests

APP_DATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "JazAI"
DB = APP_DATA / "data" / "knowledge" / "knowledge.sqlite3"
CATALOG = "https://library.kiwix.org/catalog/v2/entries"
ATOM = "{http://www.w3.org/2005/Atom}"

def clean(text):
    text = html.unescape(text or "")
    text = re.sub(r"<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>", " ", text, flags=re.I|re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()

class KnowledgeLibrary:
    def __init__(self, db_path=DB):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._session() as db:
            db.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS sources(
              id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
              uri TEXT, license TEXT, attribution TEXT);
            CREATE TABLE IF NOT EXISTS documents(
              id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL, external_id TEXT,
              title TEXT NOT NULL, content TEXT NOT NULL,
              verification_status TEXT NOT NULL DEFAULT 'unverified',
              UNIQUE(source_id, external_id));
            CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(title,content);
            CREATE TRIGGER IF NOT EXISTS docs_ai AFTER INSERT ON documents BEGIN
              INSERT INTO docs_fts(rowid,title,content) VALUES(new.id,new.title,new.content);
            END;
            CREATE TRIGGER IF NOT EXISTS docs_au AFTER UPDATE ON documents BEGIN
              DELETE FROM docs_fts WHERE rowid=old.id;
              INSERT INTO docs_fts(rowid,title,content) VALUES(new.id,new.title,new.content);
            END;
            ''')
    @contextlib.contextmanager
    def _session(self):
        # sqlite3's own 'with' only commits; it never closes. On Windows an unclosed
        # connection keeps the .sqlite3 / -wal / -shm files locked, so close explicitly.
        db = self.connect()
        try:
            with db:
                yield db
        finally:
            db.close()
    def connect(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        return db
    def add_source(self, kind, title, uri="", license="", attribution=""):
        with self._session() as db:
            cur = db.execute("INSERT INTO sources(kind,title,uri,license,attribution) VALUES(?,?,?,?,?)",
                             (kind,title,uri,license,attribution))
            return cur.lastrowid
    def add_document(self, source_id, external_id, title, content):
        content = clean(content)[:250000]
        if not content: return False
        with self._session() as db:
            db.execute("INSERT INTO documents(source_id,external_id,title,content) "
                       "VALUES(?,?,?,?) ON CONFLICT(source_id,external_id) DO UPDATE SET "
                       "title=excluded.title,content=excluded.content,verification_status='unverified'",
                       (source_id,external_id,(title or external_id or "Untitled")[:500],content))
        return True
    def search(self, query, limit=10):
        words = re.findall(r"[A-Za-z0-9_]{2,}", query or "")
        if not words: return []
        expr = " OR ".join('"' + w.replace('"','""') + '"' for w in words[:12])
        with self._session() as db:
            rows = db.execute('''SELECT d.*,s.title AS source_title,s.uri,s.license,s.attribution
              FROM docs_fts f JOIN documents d ON d.id=f.rowid
              JOIN sources s ON s.id=d.source_id
              WHERE docs_fts MATCH ? ORDER BY rank LIMIT ?''',
              (expr,max(1,min(int(limit),50)))).fetchall()
        return [dict(x) for x in rows]
    def context_for(self, query, limit=4):
        rows = self.search(query,limit)
        return "\n\n".join(
          f"Title: {x['title']}\nSource: {x['source_title']}\nURL: {x['uri'] or 'Not supplied'}\n"
          f"License: {x['license'] or 'Not recorded'}\nVerification: {x['verification_status']}\n"
          f"Passage: {x['content'][:1600]}" for x in rows)
    def search_kiwix_catalog(self, query, limit=15):
        r = requests.get(CATALOG, params={"q":query,"start":0,"count":max(1,min(limit,50))},
          headers={"User-Agent":"JazAI-KnowledgeLibrary/0.1","Accept":"application/atom+xml"},
          timeout=(5,20))
        r.raise_for_status()
        root = ET.fromstring(r.content)
        out=[]
        for e in root.findall(f"{ATOM}entry"):
            links=[x.attrib.get("href","") for x in e.findall(f"{ATOM}link") if x.attrib.get("href")]
            out.append({"title":e.findtext(f"{ATOM}title",default="Untitled"),
              "summary":clean(e.findtext(f"{ATOM}summary",default=""))[:900],
              "id":e.findtext(f"{ATOM}id",default=""),"links":links})
        return out
    def import_zim(self, archive, limit=1000):
        archive=Path(archive).resolve()
        if not archive.is_file() or archive.suffix.lower()!=".zim":
            raise ValueError("Select an existing .zim archive.")
        helper=Path(__file__).with_name("zim_helper.py")
        proc=subprocess.Popen([sys.executable,str(helper),"--archive",str(archive),"--limit",str(limit)],
          stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf-8",errors="replace")
        sid=self.add_source("kiwix-zim",archive.stem,str(archive),
          "See archive metadata; source-specific license applies",
          "Retain the archive's original attribution and license notices.")
        count=0
        try:
            for line in proc.stdout:
                if line.strip():
                    item=__import__("json").loads(line)
                    if self.add_document(sid,item.get("path",""),item.get("title",""),item.get("text","")):
                        count+=1
            err=proc.stderr.read()
            code=proc.wait()
            if code: raise RuntimeError(err[-2500:] or f"ZIM helper exit code {code}")
        except Exception:
            proc.kill()
            raise
        return count
    def stats(self):
        with self._session() as db:
            return {"documents":db.execute("SELECT count(*) FROM documents").fetchone()[0],
                    "sources":db.execute("SELECT count(*) FROM sources").fetchone()[0],
                    "database":str(self.db_path)}
    def close(self): pass
