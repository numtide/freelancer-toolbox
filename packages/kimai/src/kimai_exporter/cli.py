#!/usr/bin/env python3

import argparse
import calendar
import json
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from fractions import Fraction

import kimai
import kimai.api
from kimai.data import JsonSerializable, ProjectInfo, TimeEntry, UserInfo
from kimai.jsonserializer import JsonEncoder
from transferwise import exchange_rate as get_exchange_rate

from . import ProjectReport


class Error(Exception):
    pass


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    # Credentials are resolved after parsing so ArgumentDefaultsHelpFormatter
    # does not leak secrets from the environment into --help output.
    parser.add_argument(
        "--kimai-api-key",
        default=None,
        help="Get one from your kimai account (env: KIMAI_API_KEY)",
    )
    parser.add_argument(
        "--api-url",
        default=None,
        help="Kimai API URL (env: KIMAI_API_URL)",
    )
    parser.add_argument(
        "--user",
        type=str,
        default=None,
        help="user to filter for (env: KIMAI_USER)",
    )
    parser.add_argument(
        "--start",
        type=lambda s: datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=UTC),
        help="Start date i.e. YYYY-MM-DD",
    )
    parser.add_argument(
        "--end",
        type=lambda s: datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=UTC),
        help="End date i.e. YYYY-MM-DD",
    )
    parser.add_argument(
        "--month",
        type=int,
        choices=range(1, 13),
        help="Month to generate report for (conflicts with `--start` and `--end`)",
    )
    parser.add_argument(
        "--year",
        type=int,
        help="Year to generate report for (conflicts with `--start` and `--end`)",
    )
    parser.add_argument(
        "--client",
        type=str,
        required=True,
        help="Export report for this client only",
    )
    parser.add_argument(
        "--agency",
        type=str,
        help="Agency name",
    )
    parser.add_argument(
        "--currency",
        default="EUR",
        type=str,
        help="Target currency to convert to, i.e EUR",
    )
    args = parser.parse_args()

    if args.kimai_api_key is None:
        args.kimai_api_key = os.environ.get("KIMAI_API_KEY")
    if args.api_url is None:
        args.api_url = os.environ.get("KIMAI_API_URL")
    if args.user is None:
        args.user = os.environ.get("KIMAI_USER")
    missing = [
        name
        for name, val in (
            ("KIMAI_API_KEY / --kimai-api-key", args.kimai_api_key),
            ("KIMAI_API_URL / --api-url", args.api_url),
            ("KIMAI_USER / --user", args.user),
        )
        if not val
    ]
    if missing:
        parser.error("Missing required configuration: " + ", ".join(missing))

    today = datetime.now().astimezone()
    if args.month and (args.start or args.end):
        print("--month flag conflicts with --start and --end", file=sys.stderr)
        sys.exit(1)
    if args.month:
        year = today.year
        if args.year:
            year = args.year
        _, last_day = calendar.monthrange(year, args.month)
        args.start = datetime(year, args.month, 1, 0, 0, 0, tzinfo=UTC)
        args.end = datetime(year, args.month, last_day, 23, 59, 59, tzinfo=UTC)
    elif (args.start and not args.end) or (args.end and not args.start):
        print("both --start and --end flag must be passed", file=sys.stderr)
        sys.exit(1)
    elif not args.start and not args.end:
        # Show the previous month by default
        start_of_month = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end_of_previous_month = start_of_month - timedelta(days=1)
        start_of_previous_month = end_of_previous_month.replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        args.start = start_of_previous_month
        args.end = end_of_previous_month.replace(
            hour=23, minute=59, second=59, microsecond=999999
        )

    return args


@dataclass
class ReportOptions(JsonSerializable):
    kimai_api_key: str
    api_url: str
    user: str
    start: datetime
    end: datetime
    client: str
    agency: str
    currency: str


def generate_report(options: ReportOptions) -> None:
    api = kimai.api.KimaiAPI(options.kimai_api_key, options.api_url)
    projects = api.get_visible_projects()

    # Get user info
    users_data = api.get_visible_users()
    users_data = list(
        filter(
            lambda user: (
                user["username"] == options.user or user["alias"] == options.user
            ),
            users_data,
        )
    )
    if len(users_data) < 1:
        msg = f"User {options.user} not found"
        raise Error(msg)
    if len(users_data) > 1:
        msg = f"Multiple users found for {options.user}"
        raise Error(msg)
    user = UserInfo.from_json(users_data[0])

    all_reports: list[ProjectReport] = []
    for project_data in projects:
        project = ProjectInfo.from_json(project_data)
        customer = api.get_customer(project.customer)
        print(
            f"Project name: {project.name}. Customer name: {customer.name}",
            file=sys.stderr,
        )
        if customer.name != options.client:
            continue

        # Group entries by (activity, date) so we can round each day's
        # hours up to the nearest 30-minute block before summing.
        # Maps each activity id to the seconds and rate of every date.
        per_activity: dict[int, dict[str, dict[str, Fraction]]] = {}
        for entry_data in api.get_time_entries(
            options.start, options.end, user.id, customer.id, project_id=project.id
        ):
            entry = TimeEntry.from_json(entry_data)
            day = entry.begin[:10]  # "YYYY-MM-DD"
            by_day = per_activity.setdefault(entry.activity, {})
            bucket = by_day.setdefault(
                day, {"seconds": Fraction(0), "rate": Fraction(0)}
            )
            bucket["seconds"] += entry.duration
            bucket["rate"] += entry.rate

        if not per_activity:
            continue

        exchange_rate = get_exchange_rate(customer.currency, options.currency)

        for activity_id, days in per_activity.items():
            # Sum seconds/rate across all days (unrounded) for hourly
            # rate derivation, then sum per-day rounded hours for billing.
            total_seconds = sum(d["seconds"] for d in days.values())
            total_rate = sum(d["rate"] for d in days.values())
            if total_seconds == 0:
                continue
            activity = api.get_activity(activity_id)

            # Derive the effective hourly rate from the entries we just
            # summed. Kimai's per-timesheet `rate` already reflects the
            # user/activity/project-specific rate; the user endpoint does
            # not expose a single hourly rate.
            hourly_rate = total_rate / (Fraction(total_seconds) / 3600)

            # Round each day's hours up to nearest 0.5h, then sum.
            orig_hours = Fraction(total_seconds) / 3600
            rounded_hours = Fraction(0)
            for day, bucket in sorted(days.items()):
                day_hours = Fraction(bucket["seconds"]) / 3600
                half = day_hours * 2
                ceiled = -(-half // 1)  # ceiling division for Fraction
                day_rounded = Fraction(ceiled, 2)
                if day_rounded > day_hours:
                    print(
                        f"{project.name}/{activity.name} {day}: {float(day_hours):.4f}h → {float(day_rounded)}h",
                        file=sys.stderr,
                    )
                rounded_hours += day_rounded
            time_diff = float(rounded_hours - orig_hours)
            if time_diff > 0:
                print(
                    f"{project.name}/{activity.name}: Total rounded {float(orig_hours):.4f}h → {float(rounded_hours)}h (+{time_diff:.4f}h)",
                    file=sys.stderr,
                )

            target_hourly_rate = hourly_rate * exchange_rate
            if project.name in customer.name or customer.name in project.name:
                task = activity.name
            else:
                task = f"{project.name}: {activity.name}"

            all_reports.append(
                ProjectReport(
                    agency=options.agency,
                    client=customer.name,
                    end_date=options.end.strftime("%Y%m%d"),
                    exchange_rate=float(exchange_rate),
                    rounded_hours=rounded_hours,
                    source_cost=rounded_hours * hourly_rate,
                    source_currency=customer.currency,
                    source_hourly_rate=hourly_rate,
                    start_date=options.start.strftime("%Y%m%d"),
                    target_cost=rounded_hours * target_hourly_rate,
                    target_currency=options.currency,
                    target_hourly_rate=target_hourly_rate,
                    task=task,
                    user=user.alias,
                )
            )

    print(json.dumps(all_reports, indent=2, cls=JsonEncoder))


def main() -> None:
    args = parse_args()
    options = ReportOptions(
        kimai_api_key=args.kimai_api_key,
        api_url=args.api_url,
        user=args.user,
        start=args.start,
        end=args.end,
        client=args.client,
        agency=args.agency,
        currency=args.currency,
    )
    try:
        generate_report(options)
    except Exception:
        print(f"Failed to generate report for {options.client}", file=sys.stderr)
        # Dump the options to aid debugging, but never the API key.
        redacted = options.to_dict()
        redacted["kimai_api_key"] = "***"
        print(json.dumps(redacted, indent=2), file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
