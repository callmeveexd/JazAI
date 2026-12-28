# JazAI Knowledge Library

The Knowledge Library is local SQLite/FTS5 retrieval, separate from Hindsight
personal memory. Qwen is not retrained: retrieved passages are added to its prompt.

Kiwix catalog search uses the public OPDS endpoint:
https://library.kiwix.org/catalog/v2/entries

Catalog search retrieves metadata only. No archive is downloaded automatically.
The user selects an archive and imports a local `.zim` file.

For ZIM import, install the optional dependency:
`py -m pip install -r requirements-knowledge-library.txt` (from source), or for the installed copy, in PowerShell:
`& "$env:LOCALAPPDATA\Programs\JazAI\venv\Scripts\python.exe" -m pip install -r "$env:LOCALAPPDATA\Programs\JazAI\app\requirements-knowledge-library.txt"`.
A Repair that rebuilds the Python environment removes it again.

The separate helper `src/app/core/zim_helper.py` uses python-libzim, licensed
GPL-3.0-or-later. See `src/app/core/ZIM_HELPER_LICENSE.txt`. Do not call the helper
MIT licensed.

Local DB: `%LOCALAPPDATA%\JazAI\data\knowledge\knowledge.sqlite3` (outside the repository). Keep `.zim` archives and database
out of Git. Imported material starts `unverified`; importing several pages does
not verify a factual claim. Retain each archive's original copyright, license,
attribution and ShareAlike notices.

Current importer is bounded: defaults to 1,000 HTML entries, skips non-HTML and
individual items over 2 MB, and stores at most 250,000 characters per article.
It does not preserve images, video, layout or every ZIM metadata field.
Kiwix catalog search sends the query phrase to Kiwix over HTTPS with timeouts.

Run the tests from the repository root with `src` on the Python path:
`set PYTHONPATH=src` then `py -m unittest discover -s tests`
