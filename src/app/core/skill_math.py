"""Sums, tips, bill splitting and unit conversions, answered by plain rules rather than the model.

Only a whole message that is clearly one of these is answered; anything else returns None.
Nothing is ever eval'd, and input length and number size are bounded so nothing can freeze the app.
"""
from __future__ import annotations

import re
from decimal import Context, Decimal, DecimalException, DivisionByZero, InvalidOperation, Overflow, ROUND_HALF_UP

MAX_LENGTH = 200
MAX_EXPONENT = 1000
MAX_AMOUNT = Decimal("1e12")

EXAMPLES: tuple[str, ...] = (
    "what is 12 times 7",
    "(3 + 4) * 2",
    "what is 23% of 80",
    "what percent of 80 is 20",
    "20% off 50",
    "square root of 144",
    "2 to the power of 10",
    "what is a 20% tip on $48",
    "split $120 4 ways",
    "split an $85 bill between 3 people with an 18% tip",
    "convert 5 miles to km",
    "how many ounces in a pound",
    "what is 70 f in celsius",
    "2 cups in ml",
    "60 mph in km/h",
    "how many mb in 2 gb",
    "give me 20 digits of pi",
)

_CTX = Context(prec=28, Emax=2000, Emin=-2000, traps=[DivisionByZero, InvalidOperation, Overflow])


class _Zero(Exception):
    pass


class _TooBig(Exception):
    pass


# ------------------------------------------------------------ units
# Each unit: (category, size in the category's base unit, singular, plural, spellings)
_UNITS: dict[str, tuple[str, Decimal, str, str]] = {}


def _unit(category, size, one, many, *spellings):
    entry = (category, Decimal(size), one, many)
    for word in (one, many, *spellings):
        _UNITS[word.lower()] = entry


_unit("length", "0.001", "millimeter", "millimeters", "mm", "millimetre", "millimetres")
_unit("length", "0.01", "centimeter", "centimeters", "cm", "centimetre", "centimetres")
_unit("length", "1", "meter", "meters", "m", "metre", "metres")
_unit("length", "1000", "kilometer", "kilometers", "km", "kms", "kilometre", "kilometres")
_unit("length", "0.0254", "inch", "inches", "in")
_unit("length", "0.3048", "foot", "feet", "ft")
_unit("length", "0.9144", "yard", "yards", "yd", "yds")
_unit("length", "1609.344", "mile", "miles", "mi")
_unit("weight", "0.001", "milligram", "milligrams", "mg")
_unit("weight", "1", "gram", "grams", "g")
_unit("weight", "1000", "kilogram", "kilograms", "kg", "kgs", "kilo", "kilos")
_unit("weight", "28.349523125", "ounce", "ounces", "oz")
_unit("weight", "453.59237", "pound", "pounds", "lb", "lbs")
_unit("weight", "6350.29318", "stone", "stone", "stones")
_unit("weight", "907184.74", "US ton", "US tons", "ton", "tons")
_unit("weight", "1000000", "metric ton", "metric tons", "tonne", "tonnes")
_unit("volume", "1", "milliliter", "milliliters", "ml", "millilitre", "millilitres")
_unit("volume", "1000", "liter", "liters", "l", "litre", "litres")
_unit("volume", "4.92892159375", "teaspoon", "teaspoons", "tsp")
_unit("volume", "14.78676478125", "tablespoon", "tablespoons", "tbsp")
_unit("volume", "29.5735295625", "fluid ounce", "fluid ounces", "fl oz")
_unit("volume", "236.5882365", "cup", "cups")
_unit("volume", "473.176473", "pint", "pints", "pt")
_unit("volume", "946.352946", "quart", "quarts", "qt", "qts")
_unit("volume", "3785.411784", "gallon", "gallons", "gal")
_unit("speed", "0.44704", "mph", "mph", "miles per hour", "miles an hour")
_unit("speed", "0.2777777777777777777777777778", "km/h", "km/h", "kph", "kmh", "kilometers per hour",
      "kilometres per hour", "kilometers an hour")
_unit("speed", "1", "meter per second", "meters per second", "m/s")
_unit("speed", "0.3048", "foot per second", "feet per second", "ft/s", "fps")
_unit("speed", "0.5144444444444444444444444444", "knot", "knots")
_unit("data", "0.125", "bit", "bits")
_unit("data", "1", "byte", "bytes")
for _i, (_short, _long) in enumerate((("kb", "kilobyte"), ("mb", "megabyte"), ("gb", "gigabyte"), ("tb", "terabyte")), 1):
    _unit("data", 1024 ** _i, _short.upper(), _short.upper(), _long, _long + "s", *(["gig", "gigs"] if _short == "gb" else []))
_unit("data rate", "1", "Mbps", "Mbps", "megabits per second")
_unit("data rate", "1000", "Gbps", "Gbps", "gigabits per second")
_unit("data rate", "8", "MB/s", "MB/s", "megabytes per second")
# Temperatures are converted by formula, not by size.
_unit("temperature", "1", "°F", "°F", "f", "fahrenheit", "degrees f", "degrees fahrenheit", "degree fahrenheit")
_unit("temperature", "1", "°C", "°C", "c", "celsius", "centigrade", "degrees c", "degrees celsius", "degree celsius")
_unit("temperature", "1", "K", "K", "kelvin")

_U = r"(?:" + "|".join(sorted((re.escape(u) for u in _UNITS), key=len, reverse=True)) + r")"
_N = r"-?(?:\d+(?:\.\d+)?|\.\d+)"

# ------------------------------------------------------------ wording
_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
         "sixteen seventeen eighteen nineteen").split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORDS = {w: i for i, w in enumerate(_ONES)}
_WORDS.update({w: (i + 2) * 10 for i, w in enumerate(_TENS)})
_SCALES = {"hundred": 100, "thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9}
_W = "|".join([*_WORDS, *_SCALES])
_RE_WORDS = re.compile(rf"\b(?:{_W})(?:(?:[ -]|(?<=hundred) and |(?<=thousand) and )(?:{_W}))*\b")


def _words_to_number(match) -> str:
    total = current = 0
    last = None
    for word in re.split(r"[ -]", match.group(0)):
        if word == "and":
            continue
        if word in _SCALES:
            if word == "hundred":
                current = (current or 1) * 100
            else:
                total += (current or 1) * _SCALES[word]
                current = 0
            last = None
        else:
            value = _WORDS[word]
            # "five five" is not one number; only "twenty five" joins.
            if last is not None and not (last >= 20 and 0 < value < 10):
                return match.group(0)
            current += value
            last = value
    return str(total + current)


def _clean(text: str, name: str) -> str:
    text = text.lower().strip().replace("’", "'").replace("×", "*").replace("÷", "/").replace("−", "-")
    text = re.sub(r"\s+", " ", text).rstrip(" ?.!=")
    wake = "|".join({re.escape(name.lower()), "jazai"} - {""})
    lead = re.compile(rf"^(?:(?:(?:hey|ok|okay|hi|yo) )?(?:{wake})\b|please\b|(?:can|could|would|will) you\b)[ ,:]*")
    while True:
        shorter = re.sub(r"[ ,]+(?:please|thanks|thank you|for me)$", "", lead.sub("", text))
        if shorter == text:
            break
        text = shorter
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = _RE_WORDS.sub(_words_to_number, text)
    text = re.sub(r"(\d) point (\d)", r"\1.\2", text)
    return text.strip()


# ------------------------------------------------------------ numbers
def _fmt(value: Decimal, digits: int = 12) -> str:
    value = Context(prec=digits, Emax=2000, Emin=-2000).plus(value)
    if value == 0:
        return "0"
    if value.adjusted() >= 18 or value.adjusted() < -9:
        mantissa, _, exponent = format(value, "e").partition("e")
        if "." in mantissa:
            mantissa = mantissa.rstrip("0").rstrip(".")
        return f"{mantissa} × 10^{int(exponent)}"
    text = format(value, ",f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _money(value: Decimal) -> str:
    return f"${value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,}"


# ------------------------------------------------------------ arithmetic
_PHRASES = (
    (r"\bmultiplied by\b|\btimes\b|(?<=[\d)]) ?x ?(?=[\d(])", "*"),
    (r"\bdivided by\b|(?<=\d) over (?=\d)", "/"),
    (r"\bplus\b", "+"),
    (r"\bminus\b", "-"),
    (r"\bmod(?:ulo)?\b", " m "),
    (r"\bto the power of\b|\braised to(?: the)?\b|\*\*", "^"),
    (r"\bsquared\b", "^2"),
    (r"\bcubed\b", "^3"),
    (r"\b(?:the )?square root of\b|\bsqrt(?: of)?\b|√", " r "),
    (r"\b(?:the )?cube root of\b", " k "),
    (r"\bpercent\b", "%"),
    (r"% of\b", "% o "),
    (r"\bnegative (?=\d)", "-"),
)
_RE_TOKEN = re.compile(r"\s*(\d+(?:\.\d+)?|\.\d+|[-+*/^()%mrko])")


class _Parser:
    def __init__(self, tokens):
        self.tokens, self.pos, self.depth = tokens, 0, 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else ""

    def take(self):
        token = self.peek()
        self.pos += 1
        return token

    def expr(self) -> Decimal:
        value = self.term()
        while self.peek() in ("+", "-"):
            sign = 1 if self.take() == "+" else -1
            start = self.pos
            other = self.term()
            # "80 + 20%" means 20% of the 80.
            if self.tokens[self.pos - 1] == "%" and self.pos - start == 2:
                other = _CTX.multiply(value, other)
            value = _CTX.add(value, sign * other)
        return value

    def term(self) -> Decimal:
        value = self.unary()
        while self.peek() in ("*", "/", "m", "o"):
            op = self.take()
            other = self.unary()
            if op in ("*", "o"):
                value = _CTX.multiply(value, other)
            elif other == 0:
                raise _Zero
            else:
                value = _CTX.divide(value, other) if op == "/" else _CTX.remainder(value, other)
        return value

    def unary(self) -> Decimal:
        self.depth += 1
        if self.depth > 40:
            raise ValueError("too deep")
        token = self.peek()
        if token in ("-", "+"):
            self.take()
            value = self.unary()
            value = -value if token == "-" else value
        elif token in ("r", "k"):
            self.take()
            value = self.unary()
            if token == "r":
                value = _CTX.sqrt(value)
            else:
                root = _CTX.power(abs(value), _CTX.divide(1, 3)) if value else Decimal(0)
                if root.quantize(Decimal(1)) ** 3 == abs(value):
                    root = root.quantize(Decimal(1))
                value = root.copy_sign(value)
        else:
            value = self.power()
        self.depth -= 1
        return value

    def power(self) -> Decimal:
        value = self.atom()
        if self.peek() == "^":
            self.take()
            exponent = self.unary()
            if abs(exponent) > MAX_EXPONENT:
                raise _TooBig
            if value == 0 and exponent < 0:
                raise _Zero
            value = Decimal(1) if exponent == 0 else _CTX.power(value, exponent)
        return value

    def atom(self) -> Decimal:
        token = self.take()
        if token == "(":
            value = self.expr()
            if self.take() != ")":
                raise ValueError("bracket")
        elif token[:1].isdigit() or token[:1] == ".":
            value = Decimal(token)
        else:
            raise ValueError("not a number")
        if self.peek() == "%":
            self.take()
            value = _CTX.divide(value, 100)
        return value


def _arithmetic(text: str) -> str | None:
    lead = re.match(r"^(?:what(?:'s| is| does)|whats|how much is|calculate|compute|work out|solve)\b ?", text)
    body = text[lead.end():] if lead else text
    body = re.sub(r" (?:equals?|is)$", "", body).rstrip(" =?")
    # Everyday phrases that look like sums, and dates or phone numbers typed on their own.
    if re.fullmatch(r"24 ?/ ?7|9 ?/ ?11|50 ?/ ?50|20 ?/ ?20", body) or re.search(r"\d+/\d+/\d+|\d+-\d+-\d+", body):
        return None
    date = re.fullmatch(r"(\d+)/(\d+)", body)
    if not lead and (re.fullmatch(r"\d+(?:-\d+)+", body) or date and all(1 <= int(n) <= 31 for n in date.groups())):
        return None
    expression = body
    for pattern, symbol in _PHRASES:
        expression = re.sub(pattern, symbol, expression)
    tokens, pos = [], 0
    expression = expression.strip()
    while pos < len(expression):
        match = _RE_TOKEN.match(expression, pos)
        if not match:
            return None
        tokens.append(match.group(1))
        pos = match.end()
    # A lone number (even negative or bracketed) is not a sum.
    if not any(t in "+*/^%mrko" for t in tokens) and "-" not in tokens[1:]:
        return None
    parser = _Parser(tokens)
    try:
        value = parser.expr()
        if parser.pos != len(tokens):
            return None
    except ValueError:
        return None
    shown = re.sub(r"^the ", "", body)
    return f"{shown} = {_fmt(value)}"


def _percent_question(text: str) -> str | None:
    text = re.sub(r"^(?:what(?:'s| is)|whats|how much is|calculate) ", "", text)
    match = (re.fullmatch(rf"(?:what )?(?:percent|percentage|%) of ({_N}) is ({_N})", text)
             or re.fullmatch(rf"({_N}) is (?:what|which) (?:percent|percentage|%) of ({_N})", text))
    if match:
        a, b = Decimal(match.group(1)), Decimal(match.group(2))
        whole, part = (a, b) if "of " + match.group(1) + " is" in text else (b, a)
        if whole == 0:
            raise _Zero
        return f"{_fmt(part)} is {_fmt(_CTX.divide(part * 100, whole), 6)}% of {_fmt(whole)}."
    match = re.fullmatch(rf"({_N}) ?(?:%|percent) off(?: of)? (\$)?({_N})( dollars| bucks)?", text)
    if match:
        rate, price = Decimal(match.group(1)), Decimal(match.group(3))
        show = _money if match.group(2) or match.group(4) else _fmt
        saved = _CTX.divide(price * rate, 100)
        return f"{_fmt(rate)}% off {show(price)} is {show(price - saved)} (you save {show(saved)})."
    return None


# ------------------------------------------------------------ tips and bills
_AMOUNT = rf"\$?({_N})(?: dollars| bucks)?"
_PCT = rf"({_N}) ?(?:%|percent)"
_PEOPLE = r"(?:(\d+) ?ways|(?:between|among|amongst|by|for) (\d+)(?: (?:people|persons|of us|friends))?|in (half))"


def _bill(text: str) -> str | None:
    text = re.sub(r"^(?:what(?:'s| is)|whats|how much is|calculate|figure out) ", "", text)
    rate = people = None
    match = (re.fullmatch(rf"(?:an? )?{_PCT} tip (?:on|for|of) (?:an? )?{_AMOUNT}(?: bill| check)?(.*)", text)
             or re.fullmatch(rf"tip (?:{_PCT} )?(?:on|for) (?:an? )?{_AMOUNT}(?: bill| check)?(?: at {_PCT})?(.*)", text))
    if match and text.startswith("tip"):
        rate, amount, rest = match.group(1) or match.group(3), match.group(2), match.group(4)
    elif match:
        rate, amount, rest = match.group(1), match.group(2), match.group(3)
    else:
        match = re.fullmatch(rf"split (?:(?:an?|the) )?(?:(?:bill|check) (?:of )?)?{_AMOUNT}(?: (?:bill|check|dinner))?"
                             rf" (.+)", text)
        if not match:
            return None
        amount, rest = match.group(1), match.group(2)
    rest = re.sub(r"^ ?,? ?(?:and )?(?:split(?: it)? )?", "", rest)
    if rest:
        tail = re.fullmatch(rf"(?:{_PEOPLE})?(?:,? ?(?:(?:with|plus|and) )?(?:an? )?{_PCT} tip)?", rest)
        if not tail:
            return None
        ways, between, half, extra = tail.groups()
        people = 2 if half else (ways or between)
        rate = rate or extra
        if people is None and rate is None:
            return None
    amount = Decimal(amount)
    if amount < 0 or amount > MAX_AMOUNT:
        raise _TooBig
    if rate is not None and not 0 <= Decimal(rate) <= 1000:
        raise _TooBig
    cent = Decimal("0.01")
    amount = amount.quantize(cent, rounding=ROUND_HALF_UP)
    if rate is None and people is None:
        return "; ".join(f"{p}% tip is {_money(amount * p / 100)}" for p in (15, 18, 20)) + "."
    tip = (amount * Decimal(rate or 0) / 100).quantize(cent, rounding=ROUND_HALF_UP)
    total = amount + tip
    reply = f"A {_fmt(Decimal(rate))}% tip on {_money(amount)} is {_money(tip)}, for a total of {_money(total)}." if rate else ""
    if people is not None:
        count = int(people)
        if count == 0:
            raise _Zero
        if count > 1000:
            raise _TooBig
        each, left = divmod(int(total * 100), count)
        share = f"Split {count} ways, that is {_money(Decimal(each) / 100)} each"
        if left:
            share = (f"Split {count} ways, {left} {'pays' if left == 1 else 'pay'} {_money(Decimal(each + 1) / 100)} and "
                     f"{count - left} {'pays' if count - left == 1 else 'pay'} {_money(Decimal(each) / 100)}")
        reply = f"{reply} {share}.".strip()
    return reply


# ------------------------------------------------------------ digits of pi and e
MAX_DIGITS = 1000
_CONSTANT = r"(?P<{0}>pi|π|e|euler's number)"
_COUNT = r"(?P<{0}>\d+) (?P<{1}>digits?|decimals?(?: places?)?)"
_RE_DIGITS = re.compile(
    r"(?:(?:(?:give|show|tell)(?: me)?|what(?: is| are|'s)|calculate|print|list) )?(?:the )?(?:first )?"
    rf"(?:{_COUNT.format('n', 'kind')} (?:of|for) {_CONSTANT.format('c')}"
    rf"|{_CONSTANT.format('c2')} (?:to|with) {_COUNT.format('n2', 'kind2')})")


def _constant(which: str, places: int) -> str:
    """pi (Machin's formula) or e (sum of 1/k!) in whole numbers, with 10 spare places that are cut off."""
    unit = 10 ** (places + 10)
    if which[0] == "e":
        total, term, k = unit, unit, 1
        while term:
            term //= k
            total, k = total + term, k + 1
    else:
        def atan(x):
            total, power, k = 0, unit // x, 1
            while power:
                total, power, k = total + (power // k if k % 4 == 1 else -(power // k)), power // (x * x), k + 2
            return total
        total = 16 * atan(5) - 4 * atan(239)
    return str(total // 10 ** 10)


def _digits(text: str) -> str | None:
    match = _RE_DIGITS.fullmatch(text)
    if not match:
        return None
    count = int(match.group("n") or match.group("n2"))
    kind = "decimal places" if (match.group("kind") or match.group("kind2")).startswith("decimal") else "digits"
    if not 1 <= count <= MAX_DIGITS:
        return f"I can give 1 to {MAX_DIGITS} digits."
    which = match.group("c") or match.group("c2")
    number = _constant(which, count if kind == "decimal places" else count - 1)
    return (f"{'e' if which[0] == 'e' else 'pi'} to {count} {kind} (cut off, not rounded):\n"
            + number[0] + ("." + number[1:] if number[1:] else ""))


# ------------------------------------------------------------ conversions
def _convert(text: str) -> str | None:
    amount = rf"(?:({_N})|(an?))"
    ask = r"(?:(?:what(?:'s| is)|whats|how much is|convert|change) )?"
    match = re.fullmatch(rf"{ask}{amount} ?({_U}) (?:to|in|into|as) ({_U})", text)
    if match:
        number, source, target = match.group(1), match.group(3), match.group(4)
    else:
        match = re.fullmatch(rf"how (?:many|much) ({_U}) (?:(?:are|is) )?(?:there )?(?:in|is|are) (?:{amount} ?)?({_U})", text)
        if not match:
            return None
        target, number, source = match.group(1), match.group(2), match.group(4)
    number = Decimal(number or 1)
    if abs(number) > MAX_AMOUNT:
        raise _TooBig
    a, b = _UNITS[source], _UNITS[target]
    # "ounces" next to a volume means fluid ounces.
    if a[2] == "ounce" and b[0] == "volume":
        a = _UNITS["fl oz"]
    if b[2] == "ounce" and a[0] == "volume":
        b = _UNITS["fl oz"]
    if a[0] != b[0]:
        return f"I can't convert {a[3]} to {b[3]}: one is {a[0]} and the other is {b[0]}."
    if a[0] == "temperature":
        kelvin = {"°F": (number - 32) * 5 / 9 + Decimal("273.15"), "°C": number + Decimal("273.15"), "K": number}[a[2]]
        result = {"°F": (kelvin - Decimal("273.15")) * 9 / 5 + 32, "°C": kelvin - Decimal("273.15"), "K": kelvin}[b[2]]
        result = result.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        space = lambda u: " " + u if u == "K" else u
        return f"{_fmt(number)}{space(a[2])} is {_fmt(result)}{space(b[2])}."
    result = _CTX.divide(number * a[1], b[1])
    digits = max(6, result.adjusted() + 3) if result else 6
    name = lambda unit, value: unit[2] if value == 1 else unit[3]
    note = " (using 1024 per step)" if a[0] == "data" and min(a[1], b[1]) >= 1 and a[1] != b[1] else ""
    return f"{_fmt(number)} {name(a, number)} is {_fmt(result, digits)} {name(b, result)}{note}."


def answer(text: str, name: str = "JazAI") -> str | None:
    """The reply to say, or None when this is ordinary chat."""
    if not isinstance(text, str) or len(text) > MAX_LENGTH:
        return None
    text = _clean(text, name or "")
    if not re.search(r"\d|\b(?:an?)\b", text) or len(text) > MAX_LENGTH:
        return None
    try:
        for rule in (_digits, _bill, _convert, _percent_question, _arithmetic):
            reply = rule(text)
            if reply:
                return reply
    except (_Zero, DivisionByZero):
        return "You can't divide by zero."
    except (_TooBig, Overflow):
        return "That number is too big for me to work out."
    except DecimalException:
        return "That has no real-number answer."
    return None
