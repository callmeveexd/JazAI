"""Fixed answers to common questions about using JazAI, so that the small model does not have to guess.

Only whole messages that are clearly about this app are answered. Each statement comes from the README, docs/,
setup/ or the window's own labels; keep them in step.
"""
from __future__ import annotations

import re

from app.core import updater

FACTS = (
    "About the JazAI app (use only these facts about it):\n"
    "- From ordinary chat you cannot do actions, change settings or run anything. Never invent commands, buttons or "
    "menus. For the list of real commands, tell the user to type .help tools. When you explain how to run one, write it like for example \"find zim for first aid\".\n"
    "- Pages: Chat, Brain, Settings, Knowledge Library, Browser.\n"
    "- Settings tabs: Voice / Persona, Internet Access (lookups, companion, calendar, home), Wiki (Kiwix permissions), "
    "Folder Access, About (updates, service status, model).\n"
    "- Changelog: Settings > About > What's new. Never guess changes.\n"
    "- The Observation Lock button on the Chat page is locked by default: new conversation is not saved. Existing memory "
    "may still be used.\n"
    "- Internet lookups are off by default.\n"
    "- The AI model runs on this computer in Ollama.\n"
    "- Data on Windows: %LOCALAPPDATA%\\JazAI.\n"
    "- Backup and Restore are in JazAI Setup (Start menu). Backup does not include the memory database.\n"
    "- .zim files: you cannot list or download them. Never make up a list. The user types \"find zim for first aid\", "
    "then \"download 1\". \"save wiki X\" keeps a Wikipedia article; \"what have you learned\" lists additions."
)

_TEXT = {
    "model": "Open Settings > About > Model. \"Check model fit for this computer\" suggests one; choose a model and press "
             "\"Switch to the selected model\". It asks first, downloads it if needed and tests it before saving. Then "
             "close JazAI and open it again so the memory service uses it too.",
    "voice": "Open Settings > Voice / Persona > Voice, pick one under \"Speaking voice\" and press \"Hear it\" to preview it. Tick "
             "\"Speak replies out loud\" to hear answers. Voice is an add-on: see docs/voice.md if it is not set up.",
    "personality": "Open Settings > Voice / Persona > Personality. You can set the assistant's name (also an extra wake word for "
                   "commands), what it calls you, and a style: Friendly, Concise and dry, or Plain and brief. Then "
                   "press \"Save personality\". The chat label stays \"JazAI\".",
    "avatar": "Open Settings > Voice / Persona > Avatar and press \"Change avatar...\". You can use your own picture, make a face, or go "
              "back to the JazAI orb.",
    "app": "Open Settings > Folder Access > Commands and press \"Edit my apps, folders and sites\". Add a name and its program under "
           "\"apps\" in commands.json and save. Then say \"open\" and that name; JazAI asks the first time.",
    "calendar": "Open Settings > Internet Access > Calendar. Press \"Add online calendar link...\" and paste your calendar's private "
                "link, or \"Add calendar file...\" for an .ics file. JazAI only reads it. Treat the link like a "
                "password. docs/calendar.md says where to find it.",
    "lookups": "In Settings > Internet Access, tick \"Let JazAI look things up on the internet when I ask\". It "
               "is off by default. Then type it like for example \"look up the moon on wikipedia\".",
    "lock": "The Observation Lock stops new conversation from being saved to memory. It is locked by default; existing "
            "memory can still be used to answer. The button at the top of the Chat page shows \"LOCKED - Conversation "
            "saving paused\" or \"UNLOCKED - Conversation saving enabled\"; click it to switch.",
    "update": "When a new release exists, a banner on the Chat page offers \"Update now\". You can also open Settings "
              "> About > Updates and press \"Check for updates\", then \"Update now\". \"Go back to the previous version\" is "
              "there too. A copy run from source does not update itself.",
    "data": "On Windows, JazAI keeps chats, memories, the Knowledge Library, reminders, settings and calendar copies in "
            "%LOCALAPPDATA%\\JazAI. On Linux it is ~/.local/share/JazAI and on macOS ~/Library/Application "
            "Support/JazAI.",
    "backup": "On Windows, open JazAI Setup from the Start menu and choose Backup. It saves your settings and Knowledge "
              "Library to Documents\\JazAI-Backups. The memory database is not included.",
    "restore": "On Windows, close JazAI, open JazAI Setup from the Start menu and choose Restore. It brings back "
               "settings and the Knowledge Library from your newest backup, after making a safety backup of the "
               "current ones.",
    "uninstall": "On Windows, close JazAI, then run the setup file with the action uninstall, for example "
                 "JazAI-Setup-X.Y.Z.exe uninstall (X.Y.Z is the version). Your settings, memory and Knowledge Library "
                 "are kept unless you add --remove-data.",
    "zim": "On the Knowledge Library page, \"Import Existing ZIM\" adds a .zim file you have (this needs the .zim "
           "import extra: JazAI Setup > Extras). To get one, type a topic, press \"Search Kiwix Catalog\", then "
           "\"Download...\"; it asks first. You can also type it like for example \"find a zim for first aid\".",
    "wiki": "There is no import command to type. On the Knowledge Library page press \"Import Existing ZIM\" and pick "
            "the wiki's .zim file (this needs the .zim import extra: JazAI Setup > Extras). No file yet? Type it like for example \"find a "
            "zim for first aid\". To keep one Wikipedia article, type it like for example \"save wiki first aid\" (internet lookups on).",
    "run": "JazAI does not run it for you. In File Explorer, right-click the folder that holds x.py and open a "
           "terminal there (or use cd), then type: py x.py (on Linux or macOS: python3 x.py).",
    "home": "Create a long-lived access token on your Home Assistant profile page. In JazAI open Settings > Internet Access > Home > "
            "\"Home Assistant...\", enter the address and token, click \"Connect and list devices\", tick devices and "
            "Save. To allow changes, use \"What JazAI may control...\".",
    "companion": "Open Settings > Internet Access > Companion and tick \"Turn on the companion link\" (for a real board, also \"Allow "
                 "devices on my network\"). Start pairing on the device, type its 6-digit code into JazAI and press "
                 "\"Pair\". \"Open simulator\" lets you try it without hardware.",
    "privacy": "The AI model runs on your computer, and there are no accounts, analytics or crash reports. JazAI checks "
               "GitHub for new releases. Some features contact other places when you use or set them up, such as "
               "internet lookups, calendar links, Home Assistant or a companion device. docs/privacy.md lists them all.",
}

_HOW = r"(?:(?:how (?:do|can|would) (?:i|you)|how to|where (?:do|can) i(?: go to)?|can i) )?"
_CHANGE = r"(?:change|switch|choose|pick|set)"
_ADD = r"(?:add|connect|set up|setup|link)"


def _patterns(name: str):
    app = "(?:%s)" % "|".join({"jazai", re.escape(name.lower())})
    me = r"(?:you|%s)" % app
    my = r"(?:your|%s(?:'s)?)" % app                        # "your voice", "jazai's voice"
    in_app = r"(?: (?:in|on|for|of) %s)" % me
    to_app = r"(?: (?:to|in|into|with) %s)" % me

    def thing(words):
        """The thing has to be named as this app's: "your voice" or "the voice in jazai"."""
        return r"(?:%s %s|(?:the |a |my )?%s%s)" % (my, words, words, in_app)

    return (
        ("model", _HOW + _CHANGE + " " + thing(r"(?:ai )?model")),
        ("voice", _HOW + _CHANGE + " " + thing(r"(?:speaking )?voices?")),
        ("personality", _HOW + _CHANGE + " " + thing(r"(?:name|speaking style|personality)")),
        ("personality", _HOW + r"(?:rename %s|give %s a (?:new |different )?name)" % (me, me)),
        ("avatar", _HOW + _CHANGE + " " + thing("avatar")),
        ("app", _HOW + r"add (?:an? |my )?(?:app|application|program)(?: (?:for %s )?to open%s?|%s? (?:for %s )?to open)"
         % (me, in_app, to_app, me)),
        ("app", _HOW + r"add (?:an? |my )?(?:app|application|program)%s" % to_app),
        ("calendar", _HOW + _ADD + r" (?:a |my |the )?(?:(?:google|outlook|apple|icloud) )?calendar" + to_app),
        ("lookups", _HOW + r"(?:turn on|enable|switch on|allow) (?:the )?(?:internet|web) lookups?(?:%s)?" % in_app),
        ("lock", r"(?:what(?: is|'s| does)) (?:the |an )?observation lock(?: do| mean)?(?:%s)?" % in_app),
        ("lock", _HOW + r"(?:unlock|lock|turn on|turn off|enable|disable) (?:the )?observation lock(?:%s)?" % in_app),
        ("update", _HOW + r"(?:update|upgrade) %s" % me),
        ("data", r"where (?:do you|does %s) (?:store|save|keep) (?:my |your |its |the )?(?:data|files|memories|chats|settings)" % app),
        ("data", r"where (?:is|are) (?:%s (?:data|files|memories|chats|settings)|(?:my |the )?(?:data|files|memories|chats|settings)%s)(?: (?:stored|saved|kept))?" % (my, in_app)),
        ("backup", _HOW + r"back ?up (?:%s|%s (?:data|settings)|(?:my )?(?:data|settings)%s)" % (me, my, in_app)),
        ("restore", _HOW + r"restore (?:%s(?: (?:data|settings|backup))?|%s (?:data|settings|backup)|(?:my |a |the )?(?:backup|data|settings)%s)" % (app, my, in_app)),
        ("uninstall", _HOW + r"(?:uninstall|remove) %s(?: from (?:my |this )?(?:computer|pc))?" % app),
        ("uninstall", _HOW + r"uninstall you"),
        ("zim", _HOW + r"(?:import|download|add|get) (?:a |an |my )?\.?zim(?: files?| archives?)?(?:%s)?" % to_app),
        ("wiki", _HOW + r"(?:load|import|add) (?:a |the |my )?wiki(?:s|pedia)?(?: (?:on ?to|into|to|in) (?:the |your |my )?(?:knowledge )?library)?"),
        ("wiki", r"what(?: is|'s) the command (?:to|for) (?:import|load)(?:ing)? (?:a )?\.?zim(?: files?| archives?)?"),
        ("run", r"how (?:do|can) i run (?:a |the |my )?(?P<file>[\w-]+\.py|python (?:file|script|program))(?: (?:in|from) (?:the |a )?(?:terminal|powershell|command (?:prompt|line)|cmd))?"),
        ("version", r"(?:what|which) version (?:are you(?: running| on)?|of %s (?:is this|are you (?:running|on))|is %s)|what(?: is|'s) %s version|(?:(?:what|which|the) )?version (?:(?:are|of) %s(?: are)?|you(?: are|'re))(?: running| on)?|(?:the|your) version(?: number)?" % (me, app, my, me)),
        ("new", r"(?:what(?: is|'s)|what has|what) (?:new|changed) (?:in|with) (?:%s engine|%s(?: (?:latest |new )?version)?|(?:this|the (?:latest|new)) (?:version|update|release)|%s (?:latest |new )?(?:version|update))" % (my, app, my)),
        ("new", r"what (?:did|does) (?:the |this |that )?(?:(?:last|latest|new|recent) )?(?:%s )?(?:update|upgrade|version) (?:just )?(?:do|change|add|fix)(?:%s)?" % (app, in_app)),
        ("new", r"what (?:was|is) (?:added|changed|fixed|new)(?: (?:in|with) (?:the |this )?(?:(?:last|latest|new|recent) )?(?:update|upgrade|version))?"),
        ("new", r"what(?: is|'s) (?:in|different in) (?:the |this )(?:(?:last|latest|new|recent) )?(?:update|upgrade|version)"),
        ("new", r"(?:what(?: is|'s) new|what(?: has|'s)? changed|what changed)(?: (?:since|after) (?:the )?(?:(?:last )?update))"),
        ("new", r"(?:(?:show|read|open|list|see|view|where is|where's)(?: me)? )?(?:the )?(?:%s )?(?:full )?(?:change ?log|release notes|update notes|patch notes)" % app),
        ("home", _HOW + r"(?:(?:%s|use) home assistant%s|(?:connect|link) %s (?:to|with) home assistant)" % (_ADD, to_app, me)),
        ("companion", _HOW + r"(?:add|connect|pair|set up|setup|use) (?:a |the |my )?companion(?: device| board)?(?:%s)?" % to_app),
        ("companion", r"what(?: is|'s) (?:a |the )?companion device(?:%s)?" % in_app),
        ("privacy", r"(?:are you|is %s) (?:private|safe to use with private (?:data|information))" % app),
        ("privacy", r"(?:do you|does %s) (?:send|share|upload) (?:my )?(?:data|chats|information|conversations|voice)(?: (?:anywhere|online|to (?:the cloud|anyone|the internet)))?" % app),
        ("privacy", r"what(?: is|'s) %s privacy(?: policy)?" % my),
    )


def answer(text: str, name: str = "JazAI") -> str | None:
    """The fixed answer for a question about this app, or None to leave the message to everything else."""
    name = (name or "").strip() or "JazAI"
    t = " ".join(re.sub(r"[,!?]+", " ", (text or "").lower().replace("\u2019", "'")).split()).rstrip(" .")
    t = re.sub(r"\bwhats\b", "what's", re.sub(r"\bu\b", "you", t))
    app = "|".join({"jazai", re.escape(name.lower())})
    t = re.sub(r"^(?:(?:hey|ok|okay) )?(?:(?:%s) )" % app, "", t)
    t = re.sub(r"^(?:(?:hey|ok|okay|so|please|can you tell me|could you tell me|tell me) )+", "", t)
    t = re.sub(r"(?: (?:please|thanks|thank you))+$", "", t)
    for key, pattern in _patterns(name):
        match = re.fullmatch(pattern, t)
        if not match:
            continue
        if key == "version":
            return "I am JazAI %s." % updater.current_version()
        if key == "new":
            return whats_new()
        file = match.groupdict().get("file") or ""
        return _TEXT[key].replace("x.py", file) if file.endswith(".py") else _TEXT[key]
    return None


def whats_new(root=None) -> str:
    """The headlines of this version's section in CHANGELOG.md."""
    root = root or updater.app_root()
    version = updater.current_version(root)
    try:
        text = (root / "CHANGELOG.md").read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        text = ""
    found = re.search(r"^## \[%s\][^\n]*\n(.*?)(?=^## |\Z)" % re.escape(version), text, re.M | re.S)
    heads = []                                  # the first sentence of each point, kept short
    for line in re.findall(r"^- (.+)", found.group(1), re.M) if found else []:
        line = re.split(r"(?<=\.) |; ", line.replace("**", "").strip())[0].rstrip(" .")
        heads.append(line if len(line) <= 90 else line[:90].rsplit(" ", 1)[0] + "...")
    if not heads:
        return "I am JazAI %s, but I found no notes for it in CHANGELOG.md." % version
    return "\n".join(["New in JazAI %s:" % version] + ["- " + h for h in heads[:8]] + ["The full list is in Settings > About > What's new."])


EXAMPLES = (
    "how do i change your model",
    "how do i change your voice",
    "how do i change your name",
    "how do i change your speaking style",
    "how do i change your avatar",
    "how do i add an app for you to open",
    "how do i add my calendar to jazai",
    "how do i turn on internet lookups",
    "what is the observation lock",
    "how do i update jazai",
    "where do you store my data",
    "how do i back up jazai",
    "how do i restore jazai",
    "how do i uninstall jazai",
    "how do i import a .zim file",
    "how do i download a zim file",
    "how do i connect you to home assistant",
    "how do i pair a companion device",
    "do you send my data anywhere",
    "how do i load a wiki onto the knowledge library",
    "how do i run x.py in the terminal",
)
