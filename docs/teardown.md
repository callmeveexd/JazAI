# Website teardown

Ask JazAI how a public website is built, in the chat or by voice:

- how is igloo.inc built
- what is stripe.com built with
- what tech does github.com use
- tear down example.org

JazAI downloads that one page and writes a short report: the framework or site builder, graphics (three.js, canvas), motion (GSAP and similar), hosting and delivery (Cloudflare, Vercel...), tracking, fonts, how many scripts, stylesheets and images the page holds, and which security headers it sends.

**How it stays safe**
- The first time for each website, JazAI asks you. Your Yes is remembered for that site only (Settings > Folder Access > Commands > Forget saved approvals clears it).
- It reads only the HTML and the response headers of one page. It never runs the page's scripts, never signs in and never follows links.
- It only opens http or https addresses on the normal ports, and refuses anything that is not on the public internet: your own computer, your home network and cloud metadata addresses, including after a redirect.
- It reads at most 2 MB and waits at most 10 seconds.
- The report is written by fixed rules from a list of fingerprints, not by the AI model, so a web page cannot give JazAI instructions.

**Limits.** It sees only what the page itself reveals. A site that loads everything with scripts shows less, and JazAI says so. It does not look at other files such as the scripts themselves, so a small framework used deep inside a bundle can be missed. Some sites refuse automated visits and answer with an error.
