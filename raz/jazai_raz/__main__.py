"""python -m jazai_raz [run | status | key | use ... | pair-pc [ADDRESS] | forget-pc]"""
from __future__ import annotations

import argparse
import asyncio
import json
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
from jazai_raz import brain, find_pc, held, link, pclink, purpose, web  # noqa: E402


def run():
    settings = config.load()
    config.web_key(settings)
    mind = brain.Brain()
    linked = companion.load_settings()
    linked.update(enabled=True, network=True, remote=False)
    server = companion.CompanionServer(mind, settings=linked, port=settings["board_port"])
    if "home" not in settings["uses"]:
        server = None
    elif not server.start():
        print("Companions cannot connect: %s" % server.error, flush=True)
    print("JazAI Raz is running. Web page: http://<this Pi's address>:%d   (key: jazai-raz key)" % settings["web_port"], flush=True)
    try:
        asyncio.run(_everything(mind, server, settings["web_port"]))
    except KeyboardInterrupt:
        pass
    finally:
        if server is not None:
            server.stop()
    return 0


async def _everything(mind, server, port):
    line = link.Line(mind, server)
    talking = asyncio.create_task(line.run())
    try:
        await web.serve(web.Page(mind, server, line=line), port)
    finally:
        talking.cancel()


def main(argv=None):
    p = argparse.ArgumentParser(prog="jazai-raz", description=DESCRIPTION)
    sub = p.add_subparsers(dest="command")
    sub.add_parser("run", help="the station itself (the service runs this)")
    sub.add_parser("status", help="what is set up")
    sub.add_parser("key", help="show the key for the web page")
    pc = sub.add_parser("pair-pc", help="pair with JazAI on your PC, so it helps whenever it is on")
    pc.add_argument("address", nargs="?", default="", help="the PC's address, for example 192.168.1.20; leave it out to look for the PC")
    pc.add_argument("--port", type=int, default=3920)
    sub.add_parser("forget-pc", help="stop using the PC")
    use = sub.add_parser("use", help="choose what this Raz does: " + ", ".join(purpose.working(purpose.USES, list(purpose.USES))))
    use.add_argument("what", nargs="*")
    sub.add_parser("forget-memories", help="delete what is waiting for the PC's memory")
    sub.add_parser("needs-model", help=argparse.SUPPRESS)
    setup = sub.add_parser("import-setup", help=argparse.SUPPRESS)       # used once, by the first start of an Imager card
    setup.add_argument("file")
    args = p.parse_args(argv)
    if args.command in (None, "run"):
        return run()
    s = config.load()
    if args.command == "key":
        print(config.web_key(s))
    elif args.command == "status":
        print("Name: %s" % s["name"])
        print("Does: %s" % (", ".join(purpose.USES[u][0] for u in s["uses"]) or "nothing yet (jazai-raz use ...)"))
        print("Model on the Pi: %s" % s["model"])
        print("Waiting for the PC's memory: %d" % held.count())
        if s["pc_token"] and not s["pc_host"]:
            print("PC: paired, not found on the network yet")
        elif s["pc_token"]:
            print("PC: %s:%d (%s)" % (s["pc_host"], s["pc_port"], "on" if asyncio.run(pclink.reachable(s["pc_host"], s["pc_port"])) else "not reachable"))
        else:
            print("PC: not paired (jazai-raz pair-pc ADDRESS)")
    elif args.command == "use":
        known = purpose.working(purpose.USES, args.what)
        wrong = [w for w in args.what if w not in known]
        if wrong:
            print("Not possible: %s. Choose from: %s" % (", ".join(wrong), ", ".join(purpose.working(purpose.USES, list(purpose.USES)))))
            return 1
        s["uses"] = known
        config.save(s)
        print("Saved. Restart it once: sudo systemctl restart jazai-raz")
    elif args.command == "forget-memories":
        held.clear()
        print("Deleted.")
    elif args.command == "needs-model":
        print(s["model"] if purpose.needs_model(s["uses"]) else "")
    elif args.command == "import-setup":
        try:
            config.take_setup(json.loads(Path(args.file).read_text(encoding="utf-8")))
        except (OSError, ValueError) as error:
            print("The Imager's choices could not be read: %s" % error)
            return 1
        print("The Imager's choices are in place.")
    elif args.command == "forget-pc":
        s.update(pc_host="", pc_token="")
        config.save(s)
        print("Forgotten. Also press 'Forget all devices' in JazAI on the PC if you want its side cleared.")
    elif args.command == "pair-pc":
        def show(code):
            print("On the PC open JazAI > Settings > Companion, type %s and press Pair. Waiting..." % code, flush=True)

        if not args.address:
            found = asyncio.run(find_pc.look())
            if not found:
                print("No JazAI was found. Is its companion link on, with 'Allow devices on my network'?")
                return 1
            args.address, args.port = found[0]
            print("Found JazAI at %s." % args.address)
        try:
            token = asyncio.run(pclink.pair(args.address, args.port, show, s["name"]))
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
