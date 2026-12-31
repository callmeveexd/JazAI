
import contextlib
import html
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
import requests
from app.core import platform_support as plat
from app.core import zim_library

APP_DATA = plat.local_dir()
DB = APP_DATA / "data" / "knowledge" / "knowledge.sqlite3"
CATALOG = "https://library.kiwix.org/catalog/v2/entries"
ATOM = "{http://www.w3.org/2005/Atom}"

def clean(text):
    text = html.unescape(text or "")
    text = re.sub(r"<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>", " ", text, flags=re.I|re.S)
    text = re.sub(r"<(?:/?[A-Za-z]|[!?])[^<>]*>", " ", text)     # tags only: "x < 5 and y > 2" is text
    return re.sub(r"\s+", " ", text).strip()

COMMON_WORDS = frozenset("""about again also an and any are as at be but by can could did do does for from get give go had has
have he her him his how if in into is it its just like make me more my no not now of off on one or our out please she so some
tell than thank thanks that the their them then there these they this to too up us use want was we were what when where which
who why will with would yes you your""".split())


class KnowledgeLibrary:
    def __init__(self, db_path=DB):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # The library is an extra: a damaged or locked file must not stop JazAI from opening.
        try:
            self._create_tables()
        except sqlite3.OperationalError as error:
            print("Knowledge Library is not available:", error)
        except sqlite3.DatabaseError as error:
            print("Knowledge Library file is damaged:", error)
            try:
                self._set_aside()
                self._create_tables()
            except (OSError, sqlite3.Error) as problem:
                print("Knowledge Library is not available:", problem)
    def _set_aside(self):
        # Kept under another name, never deleted, so it can still be rescued.
        stamp = time.strftime(".damaged-%Y%m%d-%H%M%S")
        for ending in ("", "-wal", "-shm"):
            path = Path(str(self.db_path) + ending)
            if path.exists():
                path.rename(str(self.db_path) + stamp + ending)
    def _create_tables(self):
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
    def _source_for(self, kind, title, uri, license, attribution):
        # The same archive imported again (to get more articles, say) updates its documents instead of doubling them.
        with self._session() as db:
            row = db.execute("SELECT id FROM sources WHERE kind=? AND uri=? ORDER BY id DESC", (kind,uri)).fetchone()
        return row["id"] if row else self.add_source(kind,title,uri,license,attribution)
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
        words = re.findall(r"\w{2,}", query or "")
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
        # Everyday words would match almost any saved article and drag it into an unrelated answer.
        words = [w for w in re.findall(r"\w{2,}", query or "") if w.lower() not in COMMON_WORDS]
        rows = self.search(" ".join(words),limit)
        return "\n\n".join(
          f"Title: {x['title']}\nSource: {x['source_title']}\nURL: {x['uri'] or 'Not supplied'}\n"
          f"License: {x['license'] or 'Not recorded'}\nVerification: {x['verification_status']}\n"
          f"Passage: {x['content'][:1600]}" for x in rows)
    def sources(self):
        """What has been put into the library: (kind, title, how many documents)."""
        try:
            with self._session() as db:
                rows = db.execute("SELECT s.kind,s.title,count(d.id) FROM sources s JOIN documents d ON d.source_id=s.id "
                                  "GROUP BY s.id ORDER BY s.id DESC").fetchall()
        except sqlite3.Error:
            return []
        return [tuple(r) for r in rows]
    def search_kiwix_catalog(self, query, limit=15):
        words,language=zim_library.split_language(query)
        params={"q":words,"start":0,"count":max(1,min(limit,50))}
        if language: params["lang"]=language
        r = requests.get(CATALOG, params=params,
          headers={"User-Agent":"JazAI-KnowledgeLibrary/0.1","Accept":"application/atom+xml"},
          timeout=(5,20))
        r.raise_for_status()
        root = ET.fromstring(r.content)
        if not root.findall(f"{ATOM}entry") and "-" in words:       # "ifix-it" is listed as "iFixit"
            return self.search_kiwix_catalog(query.replace("-",""), limit)
        out=[]
        for e in root.findall(f"{ATOM}entry"):
            links=[x.attrib.get("href","") for x in e.findall(f"{ATOM}link") if x.attrib.get("href")]
            downloads=[{"href":x.attrib.get("href",""),"length":x.attrib.get("length","0") if x.attrib.get("length","0").isdigit() else "0"}
              for x in e.findall(f"{ATOM}link") if x.attrib.get("type")=="application/x-zim"]
            out.append({"downloads":downloads,"title":e.findtext(f"{ATOM}title",default="Untitled"),
              "summary":clean(e.findtext(f"{ATOM}summary",default=""))[:900],
              "id":e.findtext(f"{ATOM}id",default=""),"links":links})
        return out
    def import_zim(self, archive, limit=1000):
        archive=Path(archive).resolve()
        if not archive.is_file() or archive.suffix.lower()!=".zim":
            raise ValueError("Select an existing .zim archive.")
        helper=Path(__file__).with_name("zim_helper.py")
        errors=tempfile.TemporaryFile()    # a pipe that nobody reads yet would fill up and stop the helper
        proc=subprocess.Popen([sys.executable,str(helper),"--archive",str(archive),"--limit",str(limit)],
          stdout=subprocess.PIPE,stderr=errors,text=True,encoding="utf-8",errors="replace",
          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        sid=None    # made with the first article, so a failed import leaves nothing behind
        count=0
        try:
            for line in proc.stdout:
                if line.strip():
                    item=__import__("json").loads(line)
                    if sid is None:
                        sid=self._source_for("kiwix-zim",archive.stem,str(archive),
                          "See archive metadata; source-specific license applies",
                          "Retain the archive's original attribution and license notices.")
                    if self.add_document(sid,item.get("path",""),item.get("title",""),item.get("text","")):
                        count+=1
            code=proc.wait()
            errors.seek(0)
            err=errors.read().decode("utf-8","replace")
            if code: raise RuntimeError(err[-2500:] or f"ZIM helper exit code {code}")
        except Exception:
            proc.kill()
            raise
        finally:
            proc.stdout.close()
            proc.wait()
            errors.close()
        return count
    def stats(self):
        try:
            with self._session() as db:
                return {"documents":db.execute("SELECT count(*) FROM documents").fetchone()[0],
                        "sources":db.execute("SELECT count(*) FROM sources").fetchone()[0],
                        "database":str(self.db_path)}
        except sqlite3.Error as error:
            print("Knowledge Library could not be read:", error)
            return {"documents":0,"sources":0,"database":str(self.db_path)}
    def close(self): pass
