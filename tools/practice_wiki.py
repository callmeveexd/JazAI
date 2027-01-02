r"""Practice questions from wiki articles you already have, asked of the local model.

The same as typing "practice from wiki" in JazAI. Nothing is downloaded, only 127.0.0.1 is contacted, and
Ctrl+C stops it. Results are kept in %LOCALAPPDATA%\JazAI\data\knowledge\practice.json, marked unverified.
The model is not retrained.

    $jazai = "$env:LOCALAPPDATA\Programs\JazAI"
    $env:PYTHONPATH = "$jazai\app\src"
    & "$jazai\venv\Scripts\python.exe" "$jazai\app\tools\practice_wiki.py" --count 3
    Remove-Item Env:PYTHONPATH

Options: --count N (default 3, at most 10), --topic WORDS, --model NAME, --port NUMBER, --show, --clear.
"""
import argparse
import os
import sys
from pathlib import Path

import requests

# After PYTHONPATH, so that it can point at the installed app.
sys.path.append(str(Path(__file__).resolve().parents[1] / "src"))


def say(text):
    print(text.encode("ascii", "replace").decode("ascii"), flush=True)


def main(argv=None):
    from app.core import knowledge_library, model_settings, wiki_practice, zim_library

    parser = argparse.ArgumentParser(description="Practice questions from your own wiki articles.")
    parser.add_argument("--count", type=int, default=wiki_practice.DEFAULT_COUNT)
    parser.add_argument("--topic", default="")
    parser.add_argument("--model")
    parser.add_argument("--port", type=int, default=11434, help="Ollama's port on 127.0.0.1")
    parser.add_argument("--show", action="store_true", help="show the kept results")
    parser.add_argument("--clear", action="store_true", help="remove the kept results")
    args = parser.parse_args(argv)
    if args.clear:
        say("Removed %d practice results." % wiki_practice.clear())
        return 0
    if args.show:
        say(wiki_practice.show())
        return 0
    # A proxy set on this computer must never see these requests.
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
    model = args.model or model_settings.load_model()

    def ask(instructions, question):
        try:
            response = requests.post(
                "http://127.0.0.1:%d/api/chat" % args.port,
                json={"model": model, "stream": False, "think": False,
                      "messages": [{"role": "system", "content": instructions},
                                   {"role": "user", "content": question}]},
                timeout=300)
            response.raise_for_status()
            return str(response.json()["message"]["content"])
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            raise RuntimeError("The model %s did not answer. Is Ollama running? (%s)" % (model, type(error).__name__))

    library = knowledge_library.KnowledgeLibrary()
    try:
        say(wiki_practice.run(ask, library, zim_library.archives(library), args.count, args.topic, say))
    except KeyboardInterrupt:
        say("Stopped. Finished questions are kept.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
