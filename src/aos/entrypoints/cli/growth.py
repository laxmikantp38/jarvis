"""`growth-report`: run Kabir's report once from the command line, without the service.

With --fixtures it reads saved Business API replies from a folder (no network, no key) and keeps
its files in a scratch folder, so a dry run never touches the real growth records. Without it, it
reads the real Business API with the key in the keychain; that is read-only. Nothing is sent to
Telegram: the text is printed.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from aos.adapters.persistence.growth_store import FileGrowthStore
from aos.adapters.system.settings import load_settings
from aos.adapters.web.business_api import FixtureBusinessApi
from aos.adapters.web.google_reporting import FixtureGoogleReporting
from aos.app.growth.merchant import check_merchant
from aos.app.growth.service import GrowthService
from aos.app.growth.web import check_google
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.entrypoints.service.growth_wiring import business_api, google_reporting, shop_host


def add_parsers(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    grow = sub.add_parser("growth-report", help="print the growth report once (reads only)")
    grow.add_argument(
        "--check-google",
        action="store_true",
        help="read-only check of GA4, Search Console and Merchant Center; prints OK/failed and counts only",
    )
    grow.add_argument("--kind", choices=("daily", "weekly"), default="daily")
    grow.add_argument("--fixtures", help="a folder of saved Business API replies; no network")
    grow.add_argument("--store", help="where to keep the run's files (default: a scratch folder)")


def dispatch(args: argparse.Namespace) -> int:
    settings = load_settings()
    if args.check_google:
        reporting = (
            FixtureGoogleReporting(Path(args.fixtures)) if args.fixtures else google_reporting(settings)
        )
        lines = check_google(reporting, utc_now().astimezone(settings.zone).date())
        lines += check_merchant(reporting)
        print("\n".join(lines))
        return 0 if all(line.split(":")[1].strip().startswith("OK") for line in lines) else 1
    api = FixtureBusinessApi(Path(args.fixtures)) if args.fixtures else business_api(settings)
    scratch = Path(args.store) if args.store else paths.data_dir(settings.environment) / "growth-dryrun"
    service = GrowthService(
        api=api,
        store=FileGrowthStore(scratch),
        now=utc_now,
        zone=settings.zone,
        tell=print,
        shop_host=shop_host(settings),
        reporting=(
            FixtureGoogleReporting(Path(args.fixtures)) if args.fixtures else google_reporting(settings)
        ),
    )
    report = service.run(args.kind, send=False)
    print(report["text"])
    return 0
