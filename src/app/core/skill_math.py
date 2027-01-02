"""Sums, step-by-step sums, averages, percent changes, a few word problems, tips, bill splitting and unit conversions, answered by plain rules rather than the model.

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
    lead = re.compile(rf"^(?:(?:(?:hey|ok|okay|hi|yo) )?(?:{wake})\b|please\b|(?:can|could|would|will) you\b|(?:tell me|do you know)\b)[ ,:]*")
    while True:
        shorter = re.sub(r"[ ,]+(?:please|thanks|thank you|for me)$", "", lead.sub("", text))
        if shorter == text:
            break
        text = shorter
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = _RE_WORDS.sub(_words_to_number, text)
    text = re.sub(r"(\d) point (\d)", r"\1.\2", text)
    text = re.sub(r"^(?:work out|figure out|evaluate|compute)\b", "calculate", text)
    text = re.sub(r"^(what(?:'s| is)|whats) the (?:answer|result) (?:to|of)\b", r"\1", text)
    text = re.sub(r"^what ([\d(].*) is$", r"what is \1", text)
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
    (r"\b(?:a |1 )?half of (?=[\d(])", "0.5 o "),
    (r"\b(?:a |1 )?(third|quarter) of (?=[\d(])", lambda m: "(1/%d) o " % (3 if m[1] == "third" else 4)),
    (r"\b2 thirds of (?=[\d(])", "(2/3) o "),
    (r"\b3 quarters of (?=[\d(])", "(3/4) o "),
    (r"\b(?:double|twice) (?=[\d(])", "2 o "),
    (r"\btriple (?=[\d(])", "3 o "),
    (r"\bto the (\d+)(?:st|nd|rd|th) power\b", r"^\1"),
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
    value = _evaluate(body)
    if value is None:
        return None
    shown = re.sub(r"^the ", "", body)
    return f"{shown} = {_fmt(value)}"


def _evaluate(body: str, lone: bool = False) -> Decimal | None:
    """The value of a written or spoken sum, or None if any of it is not understood."""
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
    if not lone and not any(t in "+*/^%mrko" for t in tokens) and "-" not in tokens[1:]:
        return None
    parser = _Parser(tokens)
    try:
        value = parser.expr()
        if parser.pos != len(tokens):
            return None
    except ValueError:
        return None
    return value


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


# ------------------------------------------------------------ spoken operations, lists, percent change
_ASK = re.compile(r"^(?:(?:what(?:'s| is| are)|whats|how much is|calculate|find|give me|solve) )?(?:the )?")
_V = rf"\$?{_N}"
_SEP = r"(?: ?, ?(?:and )?| and )"
_LIST_OF = rf"({_V}(?:{_SEP}{_V})+)"
_STATS = (
    ("average", rf"(?:average|mean)(?: of)?:? {_LIST_OF}"),
    ("median", rf"median(?: of)?:? {_LIST_OF}"),
    ("sum", rf"(?:(?:sum|total)(?: of)?|add up|add):? {_LIST_OF}"),
    ("smallest", rf"(?:min|minimum|smallest|lowest)(?: number)?(?: of| in)?:? {_LIST_OF}"),
    ("largest", rf"(?:max|maximum|largest|biggest|highest)(?: number)?(?: of| in)?:? {_LIST_OF}"),
    ("product", rf"product of {_LIST_OF}"),
    ("difference", rf"difference (?:between|of) ({_V} and {_V})"),
)


def _number(text: str) -> Decimal:
    value = Decimal(text.replace("$", ""))
    if abs(value) > MAX_AMOUNT:
        raise _TooBig
    return value


def _shown(value: Decimal, money: bool) -> str:
    if not money:
        return _fmt(value)
    return "-" + _money(-value) if value < 0 else _money(value)


def _stats(text: str) -> str | None:
    text = _ASK.sub("", text)
    for kind, pattern in _STATS:
        match = re.fullmatch(pattern, text)
        if not match:
            continue
        parts = re.findall(_V, match.group(1))
        numbers, money = [_number(p) for p in parts], "$" in match.group(1)
        show = lambda v: _shown(v, money)
        total = sum(numbers, Decimal(0))
        if kind == "average":
            mean = _CTX.divide(total, len(numbers))
            return f"Average: {show(mean)} (sum {show(total)} ÷ {len(numbers)} numbers)."
        if kind == "median":
            ordered, half = sorted(numbers), len(numbers) // 2
            middle = ordered[half] if len(ordered) % 2 else (ordered[half - 1] + ordered[half]) / 2
            return f"Median: {show(middle)} (in order: {', '.join(map(show, ordered))})."
        if kind == "sum":
            return f"{' + '.join(map(show, numbers))} = {show(total)}"
        if kind == "difference":
            high, low = max(numbers), min(numbers)
            return f"{show(high)} - {show(low)} = {show(high - low)}"
        if kind == "product":
            result = Decimal(1)
            for value in numbers:
                result = _CTX.multiply(result, value)
            return f"{' × '.join(map(show, numbers))} = {_shown(result, False)}"
        return f"The {kind} is {show(min(numbers) if kind == 'smallest' else max(numbers))}."
    match = re.fullmatch(rf"(subtract|take away) ({_N}) from ({_N})", text)
    if match:
        a, b = _number(match.group(2)), _number(match.group(3))
        return f"{_fmt(b)} - {_fmt(a)} = {_fmt(b - a)}"
    match = re.fullmatch(rf"(multiply|divide) ({_N}) (?:by|and) ({_N})", text)
    if match and not (match.group(1) == "divide" and " and " in text):
        a, b = _number(match.group(2)), _number(match.group(3))
        if match.group(1) == "multiply":
            return f"{_fmt(a)} × {_fmt(b)} = {_fmt(_CTX.multiply(a, b))}"
        if b == 0:
            raise _Zero
        return f"{_fmt(a)} ÷ {_fmt(b)} = {_fmt(_CTX.divide(a, b))}"
    match = re.fullmatch(rf"add ({_N}) to ({_N})", text)
    if match:
        a, b = _number(match.group(1)), _number(match.group(2))
        return f"{_fmt(b)} + {_fmt(a)} = {_fmt(a + b)}"
    return None


def _percent_change(text: str) -> str | None:
    text = _ASK.sub("", text)
    match = re.fullmatch(rf"(?:percent|percentage|%) (?:change|increase|decrease|difference in price)"
                         rf" (?:from|between) ({_V}) (?:to|and) ({_V})", text)
    if match and not ("difference" in text or "between" in text):
        old, new = _number(match.group(1)), _number(match.group(2))
        if old == 0:
            return "There is no percent change from zero."
        if old < 0 or new < 0:
            return None
        rate = _CTX.divide((new - old) * 100, old)
        money = "$" in match.group(0)
        word = "increase" if rate > 0 else "decrease" if rate < 0 else "change"
        return (f"From {_shown(old, money)} to {_shown(new, money)} is a {_fmt(abs(rate), 6)}% {word} "
                f"({_shown(new - old, money)} ÷ {_shown(old, money)}).")
    rate_text = rf"({_N}) ?(?:%|percent)"
    for pattern, sign, value_group, rate_group in (
            (rf"(?:increase|raise) ({_V}) by {rate_text}", 1, 1, 2),
            (rf"(?:decrease|reduce|lower) ({_V}) by {rate_text}", -1, 1, 2),
            (rf"({_V}) (?:increased|raised) by {rate_text}", 1, 1, 2),
            (rf"({_V}) (?:decreased|reduced) by {rate_text}", -1, 1, 2),
            (rf"{rate_text} (?:more|greater|higher) than ({_V})", 1, 2, 1),
            (rf"{rate_text} (?:less|lower|smaller) than ({_V})", -1, 2, 1),
            (rf"add {rate_text} to ({_V})", 1, 2, 1),
            (rf"(?:subtract|take) {rate_text} (?:from|off) ({_V})", -1, 2, 1)):
        match = re.fullmatch(pattern, text)
        if match:
            value, rate = _number(match.group(value_group)), _number(match.group(rate_group))
            money = "$" in match.group(value_group)
            part = _CTX.divide(value * rate, 100)
            op = "+" if sign > 0 else "-"
            return (f"{_shown(value, money)} {op} {_fmt(rate)}% ({_shown(part, money)}) = "
                    f"{_shown(value + sign * part, money)}")
    return None


# ------------------------------------------------------------ one step after another
_IT = r"(?: (?:it|that|the result|the answer))"
_STEPS = (
    (rf"(?:add|plus) ({_N})(?: to{_IT})?", "+"),
    (rf"(?:subtract|minus|take away) ({_N})(?: from{_IT})?", "-"),
    (rf"(?:multiply{_IT}? by|times) ({_N})", "×"),
    (rf"divide{_IT}?(?: by)? (?<=by )({_N})", "÷"),
    (rf"double{_IT}?()", "double"),
    (rf"triple{_IT}?()", "triple"),
    (rf"(?:halve{_IT}?|take half(?: of{_IT})?)()", "half"),
    (rf"square{_IT}?()", "squared"),
    (rf"cube{_IT}?()", "cubed"),
    (rf"(?:take the )?square root(?: of{_IT})?()", "root"),
)


def _step(value: Decimal, text: str):
    """(new value, working shown) for one step, or None."""
    for pattern, op in _STEPS:
        match = re.fullmatch(pattern, text)
        if not match:
            continue
        n = _number(match.group(1)) if match.group(1) else None
        if op in ("double", "triple", "half"):
            op, n = ("÷", Decimal(2)) if op == "half" else ("×", Decimal(2 if op == "double" else 3))
        before = _fmt(value)
        if op == "squared":
            return _CTX.multiply(value, value), f"{before} squared"
        if op == "cubed":
            return _CTX.power(value, 3), f"{before} cubed"
        if op == "root":
            return _CTX.sqrt(value), f"square root of {before}"
        if op == "÷" and n == 0:
            raise _Zero
        run = {"+": _CTX.add, "-": _CTX.subtract, "×": _CTX.multiply, "÷": _CTX.divide}[op]
        return run(value, n), f"{before} {op} {_fmt(n)}"
    return None


def _in_order(text: str) -> str | None:
    """"square root of 144 then add 5 then double it": each step works on the result of the one before."""
    parts = re.split(r" ?[,;.]? ?\b(?:and )?then\b,? ?", text)
    if len(parts) < 2:
        return None
    first = _ASK.sub("", parts[0])
    start = re.fullmatch(rf"(?:start with|take) ({_N})(?:,? (?:and )?(.+))?", first)
    steps = [s for part in parts[1:] for s in re.split(r" ?, ?(?:and )?| and ", part)]
    working = []
    if start:
        value = _number(start.group(1))
        if start.group(2):
            steps.insert(0, start.group(2))
    else:
        value = _evaluate(first)
        if value is None:
            return None
        working.append(f"{first} = {_fmt(value)}")
    for step in steps:
        done = _step(value, step)
        if done is None:
            return None
        value = done[0]
        working.append(f"{done[1]} = {_fmt(value)}")
    return "; ".join(working) + "."


# ------------------------------------------------------------ word problems, only in these exact shapes
_THING = r"[a-z]+"
_MORE = r"(?:buy|bought|get|got|find|found|receive|received|pick up|picked up)"
_LESS = r"(?:eat|ate|lose|lost|sell|sold|use|used|give away|gave away)"


def _same(a: str | None, b: str | None) -> bool:
    """Whether two nouns are the same thing, singular or plural."""
    forms = lambda w: {w, w + "s", w + "es", w[:-1] + "ies" if w.endswith("y") else w}
    return a is None or b is None or bool(forms(a) & forms(b))


def _word_problem(text: str) -> str | None:
    count = r"(\d+)"
    match = re.fullmatch(
        rf"(?:if )?i (?:have|had) {count} ({_THING}) and (?:then )?(?:i )?(?:({_MORE}) {count} more(?: ({_THING}))?"
        rf"|({_LESS}) {count}(?: of them)?)[,.?]? (?:then )?how many(?: ({_THING}))? "
        rf"(?:do|will|would) i (?:have|have now|have left)(?: now| left)?", text)
    if match:
        have, thing, gain, more, thing2, loss, less, asked = match.groups()
        if not (_same(thing, thing2) and _same(thing, asked)):
            return None
        a, b = _number(have), _number(more if gain else less)
        result = a + b if gain else a - b
        if result < 0:
            return None
        return f"{_fmt(a)} {'+' if gain else '-'} {_fmt(b)} = {_fmt(result)}."
    match = re.fullmatch(rf"(?:if )?i (?:have|had) \$({_N}) and (?:i )?(?:spend|spent) \$({_N})[,.?]? "
                         rf"how much(?: money)? (?:do|will|would) i have(?: left)?", text)
    if match:
        a, b = _number(match.group(1)), _number(match.group(2))
        return f"{_money(a)} - {_money(b)} = {_money(a - b)} left." if a >= b else None
    match = re.fullmatch(rf"(?:if )?(an?|\d+) ({_THING}) costs? \$?({_N})(?: dollars)?[,.?]? (?:then )?"
                         rf"(?:how much (?:do|does|would|will|are|is)|what (?:do|does|would|will)) "
                         rf"(an?|\d+) ({_THING})(?: cost)?", text)
    if match:
        first, thing, price, wanted, asked = match.groups()
        a = Decimal(1) if first[0] == "a" else _number(first)
        b = Decimal(1) if wanted[0] == "a" else _number(wanted)
        if not _same(thing, asked) or a == 0:
            return None
        price = _number(price)
        each = _CTX.divide(price, a)
        total = _CTX.divide(price * b, a)
        return f"{_money(total)} ({_money(price)} ÷ {_fmt(a)} = {_fmt(each, 6)} each, × {_fmt(b)})."
    match = re.fullmatch(rf"(?:if )?i (?:drive|travel|go) (?:at )?({_N}) ?(mph|km/h|kph) for ({_N}) hours?[,.?]? "
                         rf"how far (?:do|will|would|did) i (?:go|get|travel|drive)", text)
    if match:
        speed, hours = _number(match.group(1)), _number(match.group(3))
        unit = "miles" if match.group(2) == "mph" else "km"
        return f"{_fmt(speed)} {match.group(2)} × {_fmt(hours)} h = {_fmt(speed * hours)} {unit}."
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
    # "100,200" in a list with nothing else between the numbers could be one number or two.
    unclear = re.search(r"\d,\d{3}(?!\d)", text) and not re.search(r", | and ", text)
    text = _clean(text, name or "")
    if not re.search(r"\d|\b(?:an?)\b", text) or len(text) > MAX_LENGTH:
        return None
    try:
        rules = (_digits, _bill, _convert, _percent_question, _percent_change, _word_problem, _in_order,
                 _arithmetic) + (() if unclear else (_stats,))
        for rule in rules:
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
