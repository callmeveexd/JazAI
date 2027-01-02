"""Your .zim files: search them whole, read an article, and fetch a new archive only when you say so.

Reading is done by zim_helper.py (GPL, a separate process). Archive text is source material, never instructions, and
JazAI shows it as it is: the AI model does not rewrite it. Nothing here downloads unless the window calls download()
after you chose that archive.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import requests

from app.core import platform_support as plat
from app.core import safe_files

FOLDER = plat.local_dir() / "data" / "knowledge" / "zim"
# An archive's address and checksum must come from Kiwix itself (mirrors may serve the file).
HOSTS = ("download.kiwix.org", "lb.download.kiwix.org")
LANGUAGES = {"english": "eng", "spanish": "spa", "french": "fra", "german": "deu", "italian": "ita", "portuguese": "por"}
SEARCH_SECONDS = 40
NO_READER = "Reading .zim files is not set up. Open JazAI Setup, choose Extras and tick .zim file import."


class ZimError(Exception):
    pass


def archives(library=None) -> list:
    """Archives in JazAI's own folder, plus the ones you imported from elsewhere."""
    found = sorted(FOLDER.glob("*.zim")) if FOLDER.is_dir() else []
    if library is not None:
        try:
            with library._session() as db:
                rows = db.execute("SELECT uri FROM sources WHERE kind='kiwix-zim'").fetchall()
            found += [Path(row["uri"]) for row in rows if row["uri"]]
        except Exception:
            pass
    unique = {}
    for path in found:
        if path.is_file():
            unique.setdefault(path.resolve(), path.resolve())
    return list(unique.values())


def permissions_file() -> Path:
    return plat.local_dir() / "config" / "wiki.json"


def load_permissions() -> dict:
    """What you allow in Settings > Wiki. All allowed until you change it; a damaged file allows nothing."""
    keys = ("search", "download", "save")
    try:
        saved = json.loads(permissions_file().read_text(encoding="utf-8"))
        return {key: saved.get(key, True) is True for key in keys}
    except FileNotFoundError:
        return dict.fromkeys(keys, True)
    except (OSError, ValueError, AttributeError):
        return dict.fromkeys(keys, False)


def save_permission(key: str, on: bool) -> None:
    safe_files.save_text(permissions_file(), json.dumps(dict(load_permissions(), **{key: bool(on)}), indent=2))


def clean_partial(folder=None):
    """Remove half-downloaded files left by a download that was cut off."""
    for part in Path(folder or FOLDER).glob("*.zim.part"):
        try:
            part.unlink()
        except OSError:
            pass


def _helper(archive, *arguments) -> list:
    command = [sys.executable, str(Path(__file__).with_name("zim_helper.py")), "--archive", str(archive), *arguments]
    try:
        done = subprocess.run(command, capture_output=True, timeout=SEARCH_SECONDS,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        raise ZimError("%s took too long or could not be opened." % Path(archive).name)
    if done.returncode == 3:
        raise ZimError(NO_READER)
    if done.returncode != 0:
        raise ZimError("%s could not be read." % Path(archive).name)
    return [json.loads(line) for line in done.stdout.decode("utf-8", "replace").splitlines() if line.strip()]


def search(query: str, files: list, limit: int = 5) -> list:
    """[{archive, path, title}] from every archive; a damaged one is skipped if another can be read."""
    hits, problem, read_one = [], None, False
    for archive in files:
        try:
            found = _helper(archive, "--search=" + query, "--limit", str(limit))
            read_one = True
        except ZimError as error:
            problem = error
            continue
        hits += [dict(hit, archive=str(archive)) for hit in found]
    if problem is not None and not read_one:
        raise problem
    return hits


def sample(archive, limit: int) -> list:
    """[{path, title}] of a few articles picked at random."""
    return _helper(archive, "--sample", "--limit", str(limit))


def read(archive, path: str) -> dict:
    result = _helper(archive, "--read=" + path)
    if not result:
        raise ZimError("That article could not be read.")
    return result[0]


# ---- a new archive: only after you picked it ----
def catalog_item(entry: dict):
    """A catalog result as {title, summary, url, size, name}, or None if it has no acceptable .zim link."""
    for link in entry.get("downloads", []):
        url = link.get("href", "")
        if url.endswith(".meta4"):
            url = url[:-len(".meta4")]
        parts = urllib.parse.urlsplit(url)
        name = parts.path.rsplit("/", 1)[-1]
        if parts.scheme == "https" and parts.hostname in HOSTS and re.fullmatch(r"[A-Za-z0-9._()-]+\.zim", name) \
                and not name.startswith("."):
            return {"title": entry.get("title", name), "summary": entry.get("summary", ""), "url": url, "name": name,
                    "size": int(link.get("length") or 0)}
    return None


def split_language(words: str):
    """"ifixit english" -> ("ifixit", "eng"): the catalog searches titles, and takes the language separately."""
    parts = words.split()
    # Only at the end ("wikipedia in spanish"): "french cooking" and "learning spanish" are about the language.
    if len(parts) < 2 or parts[-1].lower() not in LANGUAGES or parts[-2].lower() in ("learn", "learning", "speak", "study"):
        return words, ""
    kept = parts[:-2] if parts[-2].lower() == "in" and len(parts) > 2 else parts[:-1]
    return " ".join(kept), LANGUAGES[parts[-1].lower()]


def best_item(items: list, words: str):
    """The result that matches the most search words; the catalog's own order decides a tie."""
    wanted = [w for w in re.findall(r"[a-z0-9]+", split_language(words)[0].lower().replace("-", ""))]

    def score(item):
        name = (item["title"] + " " + item["name"]).lower().replace("-", "")
        return sum(word in name for word in wanted)

    best = max(items, key=score) if items else None
    return best if best is not None and score(best) else None     # nothing that matches: let the user pick


def fetch(url: str, get, **options):
    """GET, following redirects by hand so that every step stays https."""
    for _ in range(6):
        answer = get(url, allow_redirects=False, **options)
        if answer.status_code not in (301, 302, 303, 307, 308):
            return answer
        url = urllib.parse.urljoin(url, answer.headers.get("Location", ""))
        answer.close()
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        if not url.startswith("https://"):
            break
    raise ZimError("The download was sent to an address I will not use, so I stopped.")


def size_text(size: int) -> str:
    if size <= 0:
        return "size unknown"
    return "%.1f GB" % (size / 1e9) if size >= 1e9 else "%d MB" % max(1, round(size / 1e6))


RETRIES = 5
_DROPPED = (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError)


def download(item: dict, progress=None, stopped=lambda: False, folder=None, get=requests.get,
             wait=time.sleep) -> Path:
    """Fetch one archive and check it against Kiwix's published SHA-256 before it gets its name.
    A dropped connection is carried on from where it stopped, up to RETRIES times in a row."""
    folder = Path(folder or FOLDER)
    folder.mkdir(parents=True, exist_ok=True)
    target, part = folder / item["name"], folder / (item["name"] + ".part")
    if target.is_file():
        return target
    if item["size"] and shutil.disk_usage(folder).free < item["size"] + 500_000_000:
        raise ZimError("Not enough free disk space for this archive (%s)." % size_text(item["size"]))
    try:
        answer = fetch(item["url"] + ".sha256", get, timeout=30)
        found = re.match(r"\s*([0-9a-fA-F]{64})\b", answer.text) if answer.status_code == 200 else None
        if not found:
            raise ZimError("Kiwix gave no checksum for this archive, so I did not download it.")
        digest, done, shown, failures = hashlib.sha256(), 0, -1, 0
        with open(part, "wb") as handle:
            while True:
                before = done
                try:
                    headers = {"headers": {"Range": "bytes=%d-" % done}} if done else {}
                    with fetch(item["url"], get, stream=True, timeout=(10, 60), **headers) as response:
                        response.raise_for_status()
                        if done and not (response.status_code == 206 and
                                         response.headers.get("Content-Range", "").startswith("bytes %d-" % done)):
                            handle.seek(0)                  # this mirror sends it whole: begin again
                            handle.truncate()
                            digest, done, before = hashlib.sha256(), 0, 0
                        length = int(response.headers.get("Content-Length") or 0)
                        start = done
                        for block in response.iter_content(1 << 20):
                            if stopped():
                                raise ZimError("The download was cancelled.")
                            handle.write(block)
                            digest.update(block)
                            done += len(block)
                            if progress and item["size"] and done * 100 // item["size"] != shown:
                                shown = done * 100 // item["size"]
                                progress("Downloading %s: %d%%" % (item["name"], min(shown, 100)))
                        if done - start < length:
                            raise requests.ConnectionError("the connection closed early")
                    break
                except _DROPPED:
                    failures = 1 if done > before else failures + 1
                    if failures > RETRIES:
                        raise
                    if progress:
                        progress("Connection dropped. Trying again...")
                    wait(min(2 ** failures, 20))
                    if stopped():
                        raise ZimError("The download was cancelled.")
        if digest.hexdigest() != found.group(1).lower():
            raise ZimError("The downloaded file does not match Kiwix's checksum, so I removed it.")
        for attempt in range(10):
            try:
                part.replace(target)
                return target
            except PermissionError:          # a virus scanner can hold a new file for a moment
                if attempt == 9:
                    raise
                time.sleep(1)
    except (requests.RequestException, OSError) as error:
        raise ZimError("The download did not finish (%s)." % type(error).__name__)
    finally:
        part.unlink(missing_ok=True)
