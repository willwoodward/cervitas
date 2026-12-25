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
    elif args.preview and args.frequency == "daily":
        subject, html, _ctx = digest.alerts_for_postcode(args.preview, radius_km=args.radius or 1)
        out = digest.config.OUTBOX_DIR / "alert-preview.html"
        out.write_text(html)
        print(subject, "->", out)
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


def cmd_bins(args) -> None:
    from . import bins

    if args.postcode:
        council = args.council
        if not council:
            from . import geo

            info = geo.lookup_postcode(args.postcode)
            council = geo.council_at(info["lat"], info["lng"]) if info and info.get("lat") else None
        if council not in bins.LOOKUPS:
            sys.exit(bins.UNSUPPORTED.get(council or "", f"No bin lookup for {council!r}"))
        for b in bins.lookup(council, args.postcode) or []:
            day = bins.DAYS[b.weekday] if b.weekday is not None else "?"
            print(f"{b.name:32} {day}  every {b.every or '?'} week(s)  next listed {b.anchor or '-'}")
        return
    if args.coverage:
        for r in bins.coverage():
            print(f"{r['council']:28} {r['status']:8} {r['n']}")
        return
    print(bins.run(args.budget))


def cmd_scheduler(args) -> None:
    from . import scheduler

    scheduler.run_forever()


def cmd_health(args) -> None:
    from . import health

    health.run(apply=args.apply)


def _changed_sources(since: str | None = None) -> list[str]:
    """Sources defined in modules that differ from the last commit, or from `since` (read-only git)."""
    import subprocess

    from .sources import REGISTRY

    try:
        out = subprocess.run(
            ["git", "diff", "--name-only", since, "--", "cervitas/sources", "cervitas/http.py", "cervitas/items.py"]
            if since
            else ["git", "status", "--porcelain", "--", "cervitas/sources", "cervitas/http.py", "cervitas/items.py"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        print("(not a git checkout: checking every source)")
        return list(REGISTRY)
    files = {(line if since else line[3:]).strip() for line in out.splitlines()}
    if any(f.endswith(("http.py", "items.py", "base.py")) for f in files):
        return list(REGISTRY)  # shared code changed: every source is affected
    mods = {f.rsplit("/", 1)[-1].removesuffix(".py") for f in files}
    return [s.id for s in REGISTRY.values() if s.fetch.__module__.rsplit(".", 1)[-1] in mods]


def cmd_check_sources(args) -> None:
    from . import db, health
    from .sources import REGISTRY
    from .sources.base import in_ci, looks_blocked

    ids = args.sources or (_changed_sources(args.since) if args.changed or args.since else list(REGISTRY))
    if not ids:
        print("No source code has changed since the last commit.")
        return
    worst = 0
    for sid in ids:
        src = REGISTRY[sid]
        if in_ci() and not src.ci_reachable:
            print(f"{sid:34}     -        skipped: its site doesn't answer GitHub's servers")
            continue
        try:
            n, ok, err = len(list(src.fetch())), True, None
        except Exception as e:
            n, ok, err = 0, False, f"{type(e).__name__}: {e}"
        now = health.Run(db.now_iso(), ok, n, err)
        st = health.assess(sid, src.name, [now, *health.runs_for(sid)], True)
        usual = f"usually ~{st.usual:g}" if st.usual is not None else "no history yet"
        msg = {
            "ok": "fine",
            "new": "fine (too new to judge)",
            "warning": "WARNING: one bad run; an issue opens if the next run is bad too",
            "failing": "WOULD RAISE AN ISSUE (the last run was bad too)",
        }[st.state]
        print(f"{sid:34} {n:5} items ({usual})  {msg}{': ' + st.reason if st.reason else ''}")
        worst = max(worst, {"ok": 0, "new": 0, "warning": 1, "failing": 2}[st.state])
        if args.strict and not ok and src.ci_blocked_sometimes and looks_blocked(err):
            print(
                f"{'':34}       note: refused this time; this site blocks some of GitHub's servers, so it's not a failure"
            )
        elif args.strict and (not ok or (n == 0 and not src.may_be_empty)):
            # A new source has no history, so health calls it "new" and fine; CI wants it to actually work.
            print(f"{'':34}       FAILED: {err or 'found nothing'}")
            worst = max(worst, 2)
    raise SystemExit(worst)


def cmd_record(args) -> None:
    from . import replay
    from .sources import REGISTRY

    for sid in args.sources or list(REGISTRY):
        try:
            print(replay.record(sid))
        except Exception as e:
            print({"source": sid, "error": f"{type(e).__name__}: {e}"})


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
    s.add_argument("--frequency", default="weekly", choices=["weekly", "monthly", "daily"])
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--radius", type=float, help="km, for --preview with --frequency daily (street alerts)")
    s.add_argument("--send-sample", metavar="EMAIL", help="send one sample digest to this address")
    s.add_argument("--postcode", help="postcode for --send-sample")
    s.set_defaults(func=cmd_digest)

    s = sub.add_parser("export", help="write the static JSON site data (for GitHub Pages)")
    s.add_argument("--out", default="../site/public/data")
    s.set_defaults(func=cmd_export)

    s = sub.add_parser("reps", help="refresh MPs, MLAs and councillors")
    s.set_defaults(func=cmd_reps)

    s = sub.add_parser("bins", help="sample bin collection days (a small polite slice per run)")
    s.add_argument("--budget", type=int, default=None, help="lookups this run (default CERVITAS_BIN_BUDGET or 40)")
    s.add_argument("--postcode", help="look up one postcode and print its pattern")
    s.add_argument("--council", help="council slug for --postcode (default: from the postcode)")
    s.add_argument("--coverage", action="store_true", help="show how far the sampling has got")
    s.set_defaults(func=cmd_bins)

    s = sub.add_parser("health", help="source health: what alerts would be raised (dry run by default)")
    s.add_argument("--apply", action="store_true", help="really open/comment/close GitHub issues")
    s.set_defaults(func=cmd_health)

    s = sub.add_parser("check-sources", help="run sources live and say whether they'd raise a health alert")
    s.add_argument("sources", nargs="*")
    s.add_argument("--changed", action="store_true", help="only sources whose code changed since the last commit")
    s.add_argument("--since", help="only sources whose code changed since this git ref (used in CI)")
    s.add_argument("--strict", action="store_true", help="fail if any source errors or finds nothing, even a new one")
    s.set_defaults(func=cmd_check_sources)

    s = sub.add_parser("record-fixtures", help="save sources' live responses for the offline parser tests")
    s.add_argument("sources", nargs="*")
    s.set_defaults(func=cmd_record)

    s = sub.add_parser("scheduler", help="run ingest + digests on a schedule (long-running)")
    s.set_defaults(func=cmd_scheduler)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
