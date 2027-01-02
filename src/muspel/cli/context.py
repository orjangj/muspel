"""What a command runs with: the realm, where and when it runs, and the record of the files it touches."""

import datetime
from dataclasses import dataclass
from pathlib import Path

from muspel.files import Touched
from muspel.tree import Tree

# The Claude Code session a command runs in; its snapshots carry it as a `Session:` trailer.
SESSION_ENV = "CLAUDE_CODE_SESSION_ID"


@dataclass
class Context:
    """tree and touched are None for the commands that run without a realm, `realm` and `hook`."""

    cwd: Path
    today: datetime.date
    env: dict
    config_home: Path
    stdin: object  # for `hook`, the event's JSON
    tree: Tree | None = None
    touched: Touched | None = None

    @property
    def session(self):
        return self.env.get(SESSION_ENV)
