"""python -m jazai_raz [run | status | key | pair-pc ADDRESS | forget-pc]"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path


def _find_app():
    here = Path(__file__).resolve()
    for base in (here.parents[1], here.parents[2]):          # installed copy, or the repository
        if (base / "src" / "app" / "core" / "companion.py").is_file():
            sys.path.insert(0, str(base / "src"))
            return
    raise SystemExit("JazAI's source (src/app) is not next to Raz.")


_find_app()

from jazai_raz import DESCRIPTION, config  # noqa: E402

os.environ.setdefault("LOCALAPPDATA", str(config.data_dir()))     # where JazAI's own modules keep their files

from app.core import companion  # noqa: E402
from jazai_raz import brain, pclink, web  # noqa: E402


def run():
    settings = config.load()
    config.web_key(settings)
    mind = brain.Brain()
    linked = companion.load_settings()
    linked.update(enabled=True, network=True, remote=False)
    server = companion.CompanionServer(mind, settings=linked, port=settings["board_port"])
    if not server.start():
        print("Companions cannot connect: %s" % server.error, flush=True)
    print("JazAI Raz is running. Web page: http://<this Pi's address>:%d   (key: jazai-raz key)" % settings["web_port"], flush=True)
    try:
        asyncio.run(web.serve(web.Page(mind, server), settings["web_port"]))
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="jazai-raz", description=DESCRIPTION)
    sub = p.add_subparsers(dest="command")
    sub.add_parser("run", help="the station itself (the service runs this)")
    sub.add_parser("status", help="what is set up")
    sub.add_parser("key", help="show the key for the web page")
    pc = sub.add_parser("pair-pc", help="pair with JazAI on your PC, so it helps whenever it is on")
    pc.add_argument("address", help="the PC's address or name, for example 192.168.1.20")
    pc.add_argument("--port", type=int, default=3920)
    sub.add_parser("forget-pc", help="stop using the PC")
    args = p.parse_args(argv)
    if args.command in (None, "run"):
        return run()
    s = config.load()
    if args.command == "key":
        print(config.web_key(s))
    elif args.command == "status":
        print("Model on the Pi: %s" % s["model"])
        if s["pc_token"]:
            print("PC: %s:%d (%s)" % (s["pc_host"], s["pc_port"], "on" if asyncio.run(pclink.reachable(s["pc_host"], s["pc_port"])) else "not reachable"))
        else:
            print("PC: not paired (jazai-raz pair-pc ADDRESS)")
    elif args.command == "forget-pc":
        s.update(pc_host="", pc_token="")
        config.save(s)
        print("Forgotten. Also press 'Forget all devices' in JazAI on the PC if you want its side cleared.")
    elif args.command == "pair-pc":
        def show(code):
            print("On the PC open JazAI > Settings > Companion, type %s and press Pair. Waiting..." % code, flush=True)

        try:
            token = asyncio.run(pclink.pair(args.address, args.port, show))
        except (OSError, ValueError, asyncio.TimeoutError, pclink.PcError, pclink.aiohttp.ClientError) as error:
            print("Not paired: %s\nIs the companion link on, with 'Allow devices on my network'?" % (error or "no answer"))
            return 1
        s = config.load()
        s.update(pc_host=args.address, pc_port=args.port, pc_token=token)
        config.save(s)
        print("Paired with the PC.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
