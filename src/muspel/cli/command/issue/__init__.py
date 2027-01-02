"""`muspel issue`: create, change and find issues. Its actions live in four modules by subject: write (new, edit,
close, reopen), move (delete, merge, transfer), read (show, list, search) and history (log, diff, restore)."""

from muspel.cli.command.issue import history, move, read, write
from muspel.cli.option import actions, command


def register(top):
    sub = actions(command(top, "issue", "create, change and find issues"))
    for module in (write, move, read, history):
        module.register(sub)
