# JazAI Knowledge Library

The Knowledge Library is local SQLite/FTS5 retrieval, separate from Hindsight
personal memory. Qwen is not retrained: retrieved passages are added to its prompt.

Kiwix catalog search uses the public OPDS endpoint:
https://library.kiwix.org/catalog/v2/entries

Catalog search retrieves metadata only. No archive is downloaded automatically.
To get one, press **Download** under the results and confirm the size. JazAI saves it to
`%LOCALAPPDATA%\JazAI\data\knowledge\zim`, keeps it only if it matches Kiwix's SHA-256, and adds its
first 1,000 articles to the library. You can still import a `.zim` file you already have.

## Asking for a guide

"Pull up a guide how to ...", "put together a survival fire guide" and "search my zim files for ..."
search your `.zim` files (the whole archive) and the library, and show the article's own text with the file
it came from. Practical "how do I start / build / fix ..." questions do the same when you have a `.zim` file.
The AI model does not rewrite these answers. Say "find a zim for ..." when nothing covers the subject.

The **Browser** page shows web pages and `.zim` articles as plain text.

## Practice questions

"practice from wiki" (or "practice 5 questions from wiki about rivers") takes sentences from your own `.zim`
files and saved wiki articles, asks the AI model about them and checks the answers with plain rules. It runs only
when you ask, asks 3 questions unless you say otherwise (at most 10), and downloads nothing. "stop practice" ends it.
The same run is in `tools/practice_wiki.py`.

This does not retrain the model. What it did not get right is kept on this computer, marked unverified, with the
sentence, archive name, licence and attribution. A later question that clearly asks the same thing gets that one
sentence added to the prompt as reference data, at most 500 characters in all. "show practice" lists the results
and "clear practice" removes them. A definition is never marked wrong, and unclear answers count as "not sure".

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
