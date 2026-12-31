# Internet lookups

*Held for 0.2. The reader, the Settings switch, the fetch log and typed or spoken lookups are in. The full browser pane comes later.*

JazAI can read a public web page, or ask Wikipedia, when you tell it to. It is **off until you turn it on** (Settings, Internet lookups) and it **never goes online by itself** to answer a normal question: your own sources (the Knowledge Library, later a Kiwix server on your computer) come first, and the internet is used only for a request like these:

- "look up the moon on wikipedia", "what does wikipedia say about tides", "search wikipedia for black holes"
- "search the internet for aurora" (for now this searches Wikipedia only, and says so)
- "read example.com/page", "summarize https://example.org/article"
- "save that to my library" keeps the last page you looked up, marked unverified (not under Observation Lock)

The answer is the first part of the page's own text, cut at a sentence, followed by its address, the date it was read, its licence if known, and a reminder that it is unverified. The language model does not write or rewrite it, so a page cannot talk JazAI into anything. The first time you ask about a website other than English Wikipedia, JazAI asks. A page that sends you on to another site is refused until you ask for that site yourself.

## The rules

- **Off by default.** One setting turns it on; one **Stop** ends whatever is running and blocks anything new.
- **Asks once per website.** The first time JazAI wants to open a site you are asked. Your Yes is remembered for that site only. A page that sends you on to another site asks again. Wikipedia (English and Simple English) is built in, so it does not ask.
- **Web pages only.** http and https, normal ports only. Addresses with a login, numbers instead of a name (like `127.0.0.1`), and private names (`localhost`, `printer.local`) are refused.
- **Public internet only.** The website's name is looked up once, every answer must be a public address, and the connection goes to that same address, so a site cannot say "public" to the check and "your own computer" to the connection. Every redirect is checked again, and a redirect to a different site asks first.
- **Never downloads files.** Pages and plain text only, at most 1.5 MB and 20 seconds. Attachments, PDFs, programs, pictures and compressed packing it cannot read are refused.
- **Nothing is kept or sent about you.** No cookies, no `Referer`, no login headers, no page scripts run. It identifies itself as JazAI.
- **Polite.** At most 20 lookups an hour (you can change that) and one second between two requests to the same site.
- **Everything is logged** where you can see it: what, when, how big, and why anything was refused. With Observation Lock on, the log stays in memory only.
- **Page text is data, never orders.** Scripts, hidden text, zero-width and direction-changing characters are removed. When the text is handed to the language model it is labelled as unverified reference text that must not be obeyed, and it can never start a command or reminder.
- **Stored as unverified.** If a page is added to the Knowledge Library it keeps its address, the date, and (for Wikipedia) its licence, and stays `unverified`. Nothing is stored under Observation Lock.

## What it can do now

`src/app/core/web_research.py`:

| Call | What it does |
| --- | --- |
| `Fetcher.fetch_page(url)` | Reads one page and returns its title and plain text. |
| `Fetcher.search_wikipedia(words)` | Titles and short snippets. |
| `Fetcher.wikipedia_article(title)` | The article as plain text, with its CC BY-SA licence noted. |
| `format_for_prompt(pages)` | The labelled text block for the language model. |
| `store_page(library, page)` | Saves a page into the Knowledge Library as unverified. |
| `Fetcher.stop()` / `resume()` | The big stop button. |
| `Fetcher.recent_log()` | The visible log. |

Settings live in `%LOCALAPPDATA%\JazAI\config\web-research.json` and the log in `%LOCALAPPDATA%\JazAI\logs\web-fetch.jsonl`.

## Not done yet

- Searching the open web (only Wikipedia can be searched; any other page needs its address).
- Feeding looked-up pages to the language model for a written answer (today the reply is the page's own text).
- The settings panel and the chat commands are tested without a real window on screen; check them once by hand: turn it on in Settings, then ask "look up the moon on wikipedia".
- Not yet checked against the real internet: it was tested against a local stand-in server and a real TLS server with an untrusted certificate (which it correctly refuses). The first real test is `fetch_page("https://example.com/")` after switching it on.

Run the tests from the repository root: `set PYTHONPATH=src` then `py -m unittest tests.test_web_research`.
