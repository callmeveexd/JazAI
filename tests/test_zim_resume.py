import hashlib
import tempfile
import unittest
from pathlib import Path

import requests

from app.core import zim_library

DATA = bytes(range(256)) * 20000
ITEM = {"name": "a.zim", "url": "https://download.kiwix.org/a.zim", "size": len(DATA)}


class Answer:
    def __init__(self, status=200, body=b"", headers=None, drop=False, text=""):
        self.status_code, self.body, self.headers, self.drop, self.text = status, body, headers or {}, drop, text

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def raise_for_status(self):
        pass

    def iter_content(self, _size):
        yield self.body
        if self.drop:
            raise requests.ConnectionError("dropped")


def server(*answers):
    asked, left = [], list(answers)

    def get(url, **options):
        if url.endswith(".sha256"):
            return Answer(text=hashlib.sha256(DATA).hexdigest())
        asked.append(options.get("headers", {}).get("Range"))
        answer = left.pop(0) if left else None
        if answer is None:
            raise requests.ConnectionError("offline")
        return answer

    return get, asked


class Resume(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())

    def fetch(self, get, **options):
        return zim_library.download(ITEM, folder=self.folder, get=get, wait=lambda _s: None, **options)

    def test_carries_on_where_it_stopped(self):
        half = len(DATA) // 2
        get, asked = server(Answer(body=DATA[:half], drop=True),
                            Answer(206, DATA[half:], {"Content-Range": "bytes %d-%d/%d" % (half, len(DATA) - 1, len(DATA))}))
        self.assertEqual(self.fetch(get).read_bytes(), DATA)
        self.assertEqual(asked, [None, "bytes=%d-" % half])

    def test_a_mirror_without_ranges_starts_again(self):
        get, _ = server(Answer(body=DATA[:1000], drop=True), Answer(body=DATA))
        self.assertEqual(self.fetch(get).read_bytes(), DATA)

    def test_a_short_answer_is_continued(self):
        get, _ = server(Answer(body=DATA[:1000], headers={"Content-Length": str(len(DATA))}),
                        Answer(206, DATA[1000:], {"Content-Range": "bytes 1000-/"}))
        self.assertEqual(self.fetch(get).read_bytes(), DATA)

    def test_gives_up_and_leaves_nothing(self):
        get, asked = server()
        with self.assertRaises(zim_library.ZimError):
            self.fetch(get)
        self.assertEqual(len(asked), zim_library.RETRIES + 1)
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
