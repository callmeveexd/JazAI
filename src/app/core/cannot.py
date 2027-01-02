"""Requests to DO something JazAI has no action for (send, call, post, buy, book, print, change files, install),
answered at once and honestly, so the small model cannot pretend it did them.

Asked last, after every real action. Only a whole message that is plainly such an order is answered; questions,
"how do i ...", requests to write or draft, and anything doubtful go on to the model (None).
"""
from __future__ import annotations

import re

MAX_CHARS = 200

_LEAD = (r"(?:(?:hey|ok|okay|hi|hello|yo|now|please|pls|plz|can you|could you|would you|will you|go ahead and|"
         r"i need you to|i want you to)[,:]? +)*")
_TAIL = r"(?:[, ]+(?:please|pls|plz|for me|now|right now|thanks|thank you))+$"
# a request for words or for code is the model's, whatever it starts with
_MODEL = re.compile(r"\b(?:draft|compose)\b|\b(?:and|then) (?:write|explain|summari[sz]e|help)\b"
                    r"|\b(?:code|script|function|command|regex)\b|\b(?:in|with|using) (?:python|javascript|java|bash|"
                    r"powershell|html)\b")

_PEOPLE = (r"(?:him|her|them|everyone|mom|mum|dad|grandma|grandpa|(?:my|the) (?:mom|mum|dad|mother|father|wife|husband|"
           r"partner|boyfriend|girlfriend|brother|sister|son|daughter|friend|boss|manager|team|teacher|landlord|"
           r"neighbou?r|doctor|dentist|vet|bank|office|school|pharmacy|plumber))")
_ABOUT = (r"(?:that|saying|about|to say|to tell|to ask|to let|and (?:tell|say|ask|let)|i'm|i am|i'll|i will|"
          r"at|on|tomorrow|tonight|today|later|back)")
_MORE = r"(?: " + _ABOUT + r"\b.*)?"
_NAME = (r"(?!(?:me|us|a|an|the|my|this|that|it|is|are|was|of|in|to|for|and|or|address|signature|template|list|subject|"
         r"etiquette|format|client|marketing|writing|body|header|server|app|account|validation|campaign|tips|ideas|"
         r"editor|box|file|wrapping|message|messages|functions?|stack|centre|center)\b)[a-z][a-z'-]*")
_MAIL = r"(?:e-?mail|text(?: message)?|sms|whatsapp|imessage|dm)"
_SOCIAL = r"(?:facebook|twitter|instagram|linkedin|reddit|tiktok|youtube|snapchat|bluesky|mastodon|discord|social media)"
_SHOPS = r"(?:amazon|ebay|walmart|target|doordash|uber ?eats|grubhub|instacart)"
_MY = r"(?:all (?:of )?)?(?:my|the|this|that|these|those)"
_STUFF = r"(?:files?|folders?|photos?|pictures?|videos?|documents?|downloads|desktop|screenshots)"
_APPS = (r"(?:chrome|google chrome|firefox|spotify|discord|steam|zoom|python|node(?:js)?|vlc|microsoft office|office|git|"
         r"vs ?code|photoshop|minecraft|whatsapp|telegram|slack|obsidian|ollama|windows updates?)")

_SEND = "I can't send emails or messages. I can write the text for you to send yourself."
_CALL = "I can't make phone calls. I can remind you: say for example \"remind me to call mom at 5 pm\"."
_EMERGENCY = "I can't make phone calls. If this is an emergency, call from a phone right now."
_POST = "I can't post to social media. I can write the post for you to put up yourself."
_BUY = "I can't buy or order anything. I can keep it on your shopping list: say \"add milk to my shopping list\"."
_PAY = "I can't pay or move money. I can remind you: say for example \"remind me to pay the rent tomorrow at 9 am\"."
_BOOK = ("I can't make bookings or add to your calendar. I can set a reminder: say for example "
         "\"remind me to book it tomorrow at 9 am\".")
_PRINT = "I can't print. Open it yourself and print it from that program."
_FILES = "I can't delete, move, copy or rename your files. I can open a folder on your list, such as \"open downloads\"."
_INSTALL = "I can't install or remove programs."

_RULES = (
    (_EMERGENCY, r"(?:call|phone|dial|ring) (?:911|999|112|(?:the )?(?:police|ambulance|fire (?:brigade|department))|"
                 r"an ambulance)\b.*"),
    (_SEND, r"(?:send|shoot|fire off) (?:off )?(?:(?:an?|the|that|this|my) )?(?:quick )?" + _MAIL + r"(?: .*)?"),
    (_SEND, r"send (?:(?:a|the|that|this|my) )?message to (?!me\b).+"),
    (_SEND, r"send (?:" + _PEOPLE + "|" + _NAME + r") (?:an? )?(?:quick )?(?:" + _MAIL + r"|message)" + _MORE),
    (_SEND, r"send .+ (?:by|via|through|over) " + _MAIL),
    (_SEND, r"(?:send|forward) (?:that|this|it|the \w+|my \w+) to " + _PEOPLE),
    (_SEND, r"(?:e-?mail|text|send|forward) (?:that|this|it) to (?:" + _PEOPLE + "|" + _NAME + r")"),
    (_SEND, r"e-?mail (?:me|" + _PEOPLE + r")(?: (?:" + _ABOUT + r"|the|this|my|a|an)\b.*)?"),
    (_SEND, r"e-?mail " + _NAME + _MORE),
    (_SEND, r"(?:text|message|whatsapp|dm) " + _PEOPLE + _MORE),
    (_SEND, r"(?:text|message|whatsapp|dm) " + _NAME + r" (?:that|saying|to say|to tell|and (?:tell|say|ask|let)|i'm|"
            r"i am|i'll)\b.*"),
    (_CALL, r"(?:call|phone|ring|dial|facetime) (?:" + _PEOPLE + r"|\+?\(?\d[\d ()-]{5,})(?: up)?"
            r"(?: (?:now|about|and|to|on|at|back|tomorrow|tonight|today|later)\b.*)?"),
    (_CALL, r"(?:make|place) (?:a )?(?:phone )?call(?: to .+)?"),
    (_CALL, r"give " + _PEOPLE + r" a (?:call|ring)"),
    (_POST, r"(?:post|upload|publish|share (?=(?:this|that|it|my|the|a)\b)) ?(?:.+ )?(?:on|to) (?:my )?(?:" + _SOCIAL
            + r"(?: .*)?|x$)"),
    (_POST, r"tweet (?:this|that|it|about .+|out .+)"),
    (_PAY, r"pay (?:off )?(?:my|the|this|that) (?:[\w'-]+ ){0,2}(?:bills?|rent|invoice|mortgage|taxes|fine)(?: .*)?"),
    (_PAY, r"(?:send|transfer|wire) (?:money|\$ ?\d[\d.,]*|\d[\d.,]* (?:dollars|pounds|euros))(?: .*)? to .+"),
    (_PAY, r"(?:venmo|paypal|zelle) (?:" + _PEOPLE + "|" + _NAME + r") \$? ?\d.*"),
    (_BUY, r"(?:buy|purchase) (?!.*\b(?:or|time)\b)(?:me )?(?:a|an|some|\d+|two|three|more) .+"),
    (_BUY, r"(?:buy|purchase|order) .+ (?:on|from) " + _SHOPS),
    (_BUY, r"(?:buy|purchase|order) .+ online"),
    (_BUY, r"order (?:me )?(?:a|an|some|\d+|two|three) (?:[\w'-]+ ){0,3}?(?:pizzas?|food|takeout|takeaway|groceries|"
           r"coffees?|burgers?|sushi|lunch|dinner|breakfast)(?: (?:from|for|to|at) .+)?"),
    (_BOOK, r"(?:book|reserve|order|get|call) (?:me )?(?:an? )?(?:uber|lyft|taxi|cab)(?: (?:to|for|at|from) .+)?"),
    (_BOOK, r"(?:book|reserve) (?:me )?(?:(?:a|an|the|my|\d+|two) )?(?:[\w'-]+ ){0,2}?(?:flights?|hotel|room|table|"
            r"tickets?|appointment|rental car|reservation)(?: .*)?"),
    (_BOOK, r"make (?:me )?(?:a )?(?:dinner |hotel )?reservation(?: .*)?"),
    (_BOOK, r"schedule (?:an? )?(?:meeting|appointment|event) (?:with|for|on|at) .+"),
    (_BOOK, r"(?:add|put|schedule|create) .+ (?:to|on|in) my calendar"),
    (_PRINT, r"print (?:out )?(?:this|that|my|the) (?:[\w'-]+ ){0,2}?(?:document|file|page|pdf|photo|picture|report|"
             r"letter|email|resume|notes|invoice|recipe|article|list)s?(?: out)?(?: on (?:the|my) printer)?"),
    (_PRINT, r"print (?:this|that|it) out"),
    (_FILES, r"(?:delete|erase|remove|trash|move|rename|copy|organi[sz]e|clean up|wipe) " + _MY + r" (?:[\w'-]+ ){0,2}?"
             + _STUFF + r"(?: (?:from|to|into|in|on|off|by)\b.*)?"),
    (_FILES, r"(?:delete|erase|move|rename|copy) (?:.+ )?[\w-]+\.(?:docx?|pdf|txt|jpe?g|png|xlsx?|csv|mp[34]|zip)"
             r"(?: (?:to|into|from)\b.*)?"),
    (_FILES, r"empty (?:the |my )?(?:recycle bin|trash)"),
    (_INSTALL, r"(?:install|uninstall|reinstall) (?:" + _APPS + r"|(?:(?:a|an|the|this|that|my) )?(?:[\w'-]+ ){0,3}?"
               r"(?:app|application|program|software|driver|browser|game|extension))(?: (?:on|from) (?:my |this |the )?"
               r"(?:computer|pc|laptop))?"),
)
_RULES = tuple((reply, re.compile(pattern)) for reply, pattern in _RULES)


def answer(text: str, name: str = "JazAI") -> str | None:
    """"I can't ..." for a plain order to do something there is no action for, otherwise None."""
    text = (text or "").strip()
    if not text or len(text) > MAX_CHARS or "\n" in text:
        return None
    t = " ".join(text.lower().replace("\u2019", "'").split()).rstrip(" .!?")
    names = "|".join({"jazai", "jaz", re.escape(name.lower())})
    t = re.sub(r"^" + _LEAD + r"(?:(?:%s)\b[,:!]? +)?" % names + _LEAD, "", t)
    t = re.sub(_TAIL, "", t)
    if _MODEL.search(t) or re.search(r"[.?!] ", t):
        return None
    return next((reply for reply, pattern in _RULES if pattern.fullmatch(t)), None)
