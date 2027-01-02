"""The password form Linux keeps in /etc/shadow (SHA-512 crypt, "$6$"), so that the password itself is not on the card.
Python no longer has it built in. Method: https://www.akkadia.org/drepper/SHA-crypt.txt"""
import hashlib
import secrets

_LETTERS = "./0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
ROUNDS = 5000


def crypt(password: str, salt: str = "") -> str:
    salt = (salt or "".join(secrets.choice(_LETTERS) for _ in range(16)))[:16]
    p, s = password.encode(), salt.encode()
    sha = lambda data: hashlib.sha512(data).digest()
    stretch = lambda block, size: (block * (size // 64 + 1))[:size]
    b = sha(p + s + p)
    a, n = p + s + stretch(b, len(p)), len(p)
    while n:
        a += b if n & 1 else p
        n >>= 1
    c = sha(a)
    ps = stretch(sha(p * len(p)), len(p))
    ss = stretch(sha(s * (16 + c[0])), len(s))
    for i in range(ROUNDS):
        c = sha((ps if i & 1 else c) + (ss if i % 3 else b"") + (ps if i % 7 else b"") + (c if i & 1 else ps))
    out, x, y, z = "", 0, 21, 42
    for _ in range(21):
        n = c[x] << 16 | c[y] << 8 | c[z]
        out += "".join(_LETTERS[n >> shift & 63] for shift in (0, 6, 12, 18))
        x, y, z = y + 1, z + 1, x + 1
    return "$6$%s$%s%s" % (salt, out, _LETTERS[c[63] & 63] + _LETTERS[c[63] >> 6])
