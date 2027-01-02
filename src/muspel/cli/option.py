"""Options that several commands share, their help texts, and the types that parse their values."""

import argparse
import datetime

from muspel.errors import MuspelError
from muspel.listing import SORTS
from muspel.model import EPIC, EVIDENCE, LIST_STATUSES, RANKED_TYPES, SUBTYPE_TO_TYPE, TYPES

REALM_HELP = (
    "the realm to use (default: MUSPEL_REALM, a muspel.toml above the working directory, then your realm; see "
    "`muspel realm which`)"
)
ISSUE_HELP = (
    "an id (<project>:<id>), a rank (<project>:<now|next|backlog|epics|drafts>:<n> or <now|next|epics>:<n>) or a "
    "note path"
)
TYPE_FILTERS = [*RANKED_TYPES, *(sub for kind in RANKED_TYPES for sub in TYPES[kind].subtypes), EPIC]
TYPE_FILTER_HELP = (
    "only issues of this type or subtype (repeatable): " + ", ".join(TYPE_FILTERS) + "; epic lists the epics alone"
)
STATUS_FILTER_HELP = (
    "only notes with this status; draft: an open issue without a type or full score; blocked: open with an open "
    "blocker. open includes both"
)
SORT_HELP = (
    "rank (default): the list's own order; priority: highest first; due: soonest first; created: oldest first; "
    "title. Any but rank sorts across projects, and notes without the value come last"
)
ALL_HELP = "add done and wontfix notes; open ones only by default"
SCORE_HELP = (
    "set a score input: business_value, risk_reduction, and job_size for any type but epic. Repeat for several. "
    "time_criticality comes from the due date"
)
DUE_HELP = "the date the work is due; it sets time_criticality, as does its epic's due date"
NEW_TYPES = [*RANKED_TYPES, *SUBTYPE_TO_TYPE, EPIC]
PARENT_HELP = "the epic: an id (<project>:<id>), a rank (<project>:epics:<n>) or a note path"
LOG_ALL_HELP = "show each snapshot; a run of the same change by one session is one entry by default"
AT_HELP = "a snapshot: its id or a prefix of one, or a date YYYY-MM-DD for the last snapshot of that day"
WRITTEN_HELP = "print the path and every file written and removed"

# The parent of every command's parser, so `--realm` works after the command too.
COMMON = argparse.ArgumentParser(add_help=False)
COMMON.add_argument("--realm", default=argparse.SUPPRESS, help=REALM_HELP)


def command(group, name, text):
    """A command's parser in group, with text as its help and, capitalized, its description."""
    return group.add_parser(name, help=text, description=text[0].upper() + text[1:] + ".", parents=[COMMON])


def actions(parser):
    """The subparsers of a command that takes an action, such as `project add`."""
    return parser.add_subparsers(dest="action", required=True, metavar="<action>")


def json(parser, text=None):
    parser.add_argument("--json", action="store_true", help=text)


def issue(parser, text=ISSUE_HELP):
    parser.add_argument("issue", help=text)


def list_filters(parser, sort_help=SORT_HELP, type_help=TYPE_FILTER_HELP):
    """The filters `list` and `issue list` share."""
    parser.add_argument("--status", choices=LIST_STATUSES, help=STATUS_FILTER_HELP)
    parser.add_argument("--all", action="store_true", help=ALL_HELP)
    parser.add_argument("--sort", choices=list(SORTS), default="rank", help=sort_help)
    parser.add_argument("--type", action="append", choices=TYPE_FILTERS, metavar="TYPE", help=type_help)


def score(parser, text=SCORE_HELP):
    parser.add_argument("--score", action="append", default=[], type=score_value, metavar="NAME=VALUE", help=text)


def evidence(parser, text):
    parser.add_argument("--evidence", action="append", type=evidence_value, metavar="E[,E]", help=text)


def score_value(text):
    name, sep, value = text.partition("=")
    if not sep or not name:
        raise argparse.ArgumentTypeError(f"'{text}' is not NAME=VALUE")
    if value == "":
        return name, ""
    if not value.isdigit():
        raise argparse.ArgumentTypeError(f"'{value}' for {name} is not a whole number")
    return name, int(value)


def evidence_value(text):
    values = [v.strip() for v in text.split(",") if v.strip()]
    bad = [v for v in values if v not in EVIDENCE]
    if bad:
        raise argparse.ArgumentTypeError(f"{bad} not in {EVIDENCE}")
    return values


def names(text):
    return [v.strip() for v in text.split(",") if v.strip()]


def date(text):
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise MuspelError(f"date '{text}' must be YYYY-MM-DD") from None
