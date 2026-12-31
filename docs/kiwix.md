# Kiwix server (local)

*Held for 0.2. First piece: the client. Nothing here is switched on yet.*

The Knowledge Library imports only the first 1,000 articles of a `.zim` file. The Kiwix
server, `kiwix-serve`, opens the **whole** archive, has its own full-text index and
answers in milliseconds. JazAI can ask it directly instead of copying articles in.

`kiwix-serve` is a separate program from the Kiwix project (GPL). JazAI does not include
it. It is offered as an optional part of setup later in 0.2, never installed without your
yes, and JazAI never downloads a `.zim` archive on its own.

## What the client does

`src/app/core/kiwix_server.py`:

- Talks **only** to a server on this computer (`127.0.0.1`, `localhost` or `::1`), never
  through a proxy, and refuses to follow an answer that points anywhere else.
- Lists the books the server holds, searches them, and fetches an article as plain text.
- Removes scripts, styles, comments and hidden parts from articles. The text is only ever
  shown or given to the model as reference; it can never start a command.
- Marks everything `unverified`, with the book and article it came from.
- Stops at fixed limits: 4 MB for lists and search answers, 3 MB per page, 12,000
  characters of article text, 8 seconds per request.
- Can start `kiwix-serve` for the `.zim` files you name, on `127.0.0.1` only, and stop only
  the server it started itself. It reuses one that is already running on that port, and
  refuses a port that another program is using.

## Which Kiwix addresses it uses

Only the ones the Kiwix documentation lists as public:

| Use | Address |
| --- | --- |
| Is a server there? | `/catalog/v2/root.xml` |
| List books | `/catalog/v2/entries` |
| Full-text search | `/search?books.name=<book>&pattern=<words>&format=xml` (older servers: `content=`) |
| Read an article | `/raw/<book>/content/<path>` |

If the server answers a search with its normal web page instead of XML, the client reads
the links from that page.

## Not yet checked against a real server

The client was tested against a stand-in server built from the Kiwix documentation. I could
not download `kiwix-serve` where it was written, so the exact XML field names Kiwix uses
(`name`, `articleCount`, the search `item` layout) are **not yet confirmed**. The code is
written to skip anything it does not understand rather than fail. First test on a real
server: see the check at the end of this page.

## Trying it by hand (when you have kiwix-serve and a .zim file)

```
kiwix-serve --address 127.0.0.1 --port 8086 C:\path\to\file.zim
py -c "import sys; sys.path.insert(0,'src'); from app.core.kiwix_server import KiwixClient as K; c=K('http://127.0.0.1:8086'); print(c.ping()); b=c.books(); print(b); h=c.search('water', [b[0].name]); print(h); print(c.article(h[0].book, h[0].path).text[:300])"
```

Every line should print something sensible: `True`, a book list, search hits, and the start
of an article. If a line is empty or an error, send me the output.

## Privacy

Everything stays on this computer. See [privacy.md](privacy.md).

Run the tests from the repository root: `set PYTHONPATH=src` then
`py -m unittest tests.test_kiwix_server`.
