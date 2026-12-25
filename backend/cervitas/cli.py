"""Command line: `uv run cervitas <command>`."""

from __future__ import annotations

import argparse
import json
import logging
import sys


def cmd_setup(args) -> None:
    from . import geo

    geo.download_raw(force=args.force)
    geo.build_boundaries()
    print("Boundaries and gazetteer built in", geo.BOUNDARIES_OUT)


def cmd_sources(args) -> None:
    from .sources import REGISTRY

    for s in REGISTRY.values():
        print(f"{s.id:34} {s.group:14} {s.kind:16} every {s.every_hours:>4}h  {s.name}")


def cmd_ingest(args) -> None:
    from . import pipeline
    from .sources import REGISTRY

    ids = args.sources or [s.id for s in REGISTRY.values() if not args.group or s.group in args.group]
    unknown = [i for i in ids if i not in REGISTRY]
    if unknown:
        sys.exit(f"Unknown source(s): {', '.join(unknown)}  (see `cervitas sources`)")
    results = pipeline.ingest(ids, workers=args.workers)
    for r in results:
        flag = "ok " if r["ok"] else "ERR"
        print(f"{flag} {r['id']:34} {r['count']:>5} items  {r['seconds']:>6}s  {r['error'] or ''}")
    if not args.no_post:
        print(json.dumps(pipeline.post_process(enrich=not args.no_llm), indent=1))


def cmd_relocate(args) -> None:
    from . import items

    print(f"re-placed {items.relocate()} notices")


def cmd_enrich(args) -> None:
    from . import enrich

    print(enrich.run(limit=args.limit))


def cmd_serve(args) -> None:
    import uvicorn

    uvicorn.run("cervitas.api:app", host=args.host, port=args.port, reload=args.reload)


def cmd_digest(args) -> None:
    from . import digest

    if args.send_sample:
        if not args.postcode:
            sys.exit("--send-sample needs --postcode")
        print(digest.send_sample(args.send_sample, args.postcode))
    elif args.preview:
        html = digest.render_for_postcode(args.preview)
        out = digest.config.OUTBOX_DIR / "preview.html"
        out.write_text(html)
        print("Wrote", out)
    else:
        print(digest.send_due(frequency=args.frequency, dry_run=args.dry_run))


def cmd_export(args) -> None:
    from pathlib import Path

    from . import export

    print(json.dumps(export.run(Path(args.out)), indent=1))


def cmd_reps(args) -> None:
    from . import representatives

    print(representatives.refresh())


def cmd_scheduler(args) -> None:
    from . import scheduler

    scheduler.run_forever()


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    p = argparse.ArgumentParser(prog="cervitas", description="Cervitas NI backend")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("setup", help="download boundaries + gazetteer")
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_setup)

    s = sub.add_parser("sources", help="list data sources")
    s.set_defaults(func=cmd_sources)

    s = sub.add_parser("ingest", help="run sources (all by default)")
    s.add_argument("sources", nargs="*")
    s.add_argument("--group", action="append")
    s.add_argument("--workers", type=int, default=6)
    s.add_argument("--no-llm", action="store_true", help="skip the LLM enrichment pass")
    s.add_argument("--no-post", action="store_true", help="skip dedupe/enrichment after ingest")
    s.set_defaults(func=cmd_ingest)

    s = sub.add_parser("relocate", help="re-place notices whose location was a town-centre guess")
    s.set_defaults(func=cmd_relocate)

    s = sub.add_parser("enrich", help="LLM plain-English summaries + topics for new items")
    s.add_argument("--limit", type=int, default=None, help="default: CERVITAS_ENRICH_LIMIT or 300")
    s.set_defaults(func=cmd_enrich)

    s = sub.add_parser("serve", help="run the API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--reload", action="store_true")
    s.set_defaults(func=cmd_serve)

    s = sub.add_parser("digest", help="send (or preview) email digests")
    s.add_argument("--preview", metavar="POSTCODE")
    s.add_argument("--frequency", default="weekly", choices=["weekly", "monthly"])
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--send-sample", metavar="EMAIL", help="send one sample digest to this address")
    s.add_argument("--postcode", help="postcode for --send-sample")
    s.set_defaults(func=cmd_digest)

    s = sub.add_parser("export", help="write the static JSON site data (for GitHub Pages)")
    s.add_argument("--out", default="../site/public/data")
    s.set_defaults(func=cmd_export)

    s = sub.add_parser("reps", help="refresh MPs, MLAs and councillors")
    s.set_defaults(func=cmd_reps)

    s = sub.add_parser("scheduler", help="run ingest + digests on a schedule (long-running)")
    s.set_defaults(func=cmd_scheduler)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
