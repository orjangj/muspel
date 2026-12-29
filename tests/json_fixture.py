"""The realm the examples in docs/json.md run against."""

import contextlib
import datetime
import io

from muspel.cli import main

TODAY = datetime.date(2026, 12, 17)


def run(env, root, *args, today=TODAY):
    """(exit code, stdout, stderr) of `muspel args` run in root."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(args), env=env, cwd=root, today=today)
    return code, out.getvalue(), err.getvalue()


def fill(path, old, new):
    """Replace the first old in the note at path with new."""
    text = path.read_text()
    assert old in text, path
    path.write_text(text.replace(old, new, 1))


def build(env, root):
    """A realm with projects shop and web: an epic due 2027-02-01, three open issues (one blocked), one closed this
    month and one closed over a year ago, and a task with a due date; shop provides the `checkout` boundary to web
    and the shared participant end-users. Its roadmaps are not forged yet."""

    def ok(*args, today=TODAY):
        code, out, err = run(env, root, *args, today=today)
        assert code == 0, err
        return out.strip()

    ok("realm", "init", "--no-snapshots", str(root))  # the examples need no snapshots
    ok("project", "add", "shop", "Web shop")
    ok("project", "add", "web", "Public website")
    ok("issue", "new", "Checkout rework", "--type", "epic", "-p", "shop", "--due", "2027-02-01")
    score = ["--score", "business_value=8", "--score", "risk_reduction=3", "--due", "2027-01-10"]
    ok(
        "issue",
        "new",
        "Cart total ignores discounts",
        "--type",
        "bug",
        "-p",
        "shop",
        "--parent",
        "shop:1",
        *score,
        "--score",
        "job_size=2",
        "--evidence",
        "reproduced",
    )
    ok("issue", "edit", "shop:2", "--plan", "now")
    ok(
        "issue",
        "new",
        "Pay by invoice",
        "--type",
        "feature",
        "-p",
        "shop",
        "--blocked-by",
        "shop:2",
        "--score",
        "business_value=5",
        "--score",
        "risk_reduction=1",
        "--score",
        "job_size=5",
    )
    small = ["--score", "business_value=2", "--score", "risk_reduction=1", "--score", "job_size=1"]
    ok("issue", "new", "Renew the TLS certificate", "--type", "task", "-p", "shop", "--due", "2027-01-15", *small)
    ok("issue", "new", "Upgrade the database driver", "--type", "task", "-p", "shop", today=datetime.date(2026, 12, 1))
    path = ok("issue", "close", "shop:5", today=datetime.date(2026, 12, 10))
    with open(path, "a") as note:
        note.write("Driver 4.2 in production; connection errors gone.\n")
    ok("issue", "new", "Drop the old export", "--type", "task", "-p", "shop", today=datetime.date(2025, 6, 1))
    ok("issue", "close", "shop:6", "--wontfix", today=datetime.date(2025, 7, 1))
    ok("issue", "new", "Slow product page", "--type", "task", "-p", "web")
    ok("issue", "new", "Gift cards", "-p", "shop")
    # Say what is true when each open note is done, so check warns only about the unscored issue in web.
    shop = root / "projects" / "shop"
    fill(shop / "issues" / "1-checkout-rework.md", "## Done when\n", "## Done when\n\nCheckout takes two steps.\n")
    bug = "## Symptom\n\n- Observed: the total ignores discounts.\n- Expected: discounts lower the total.\n"
    fill(shop / "issues" / "2-cart-total-ignores-discounts.md", "## Symptom\n", bug)
    fill(shop / "issues" / "2-cart-total-ignores-discounts.md", "## Trigger\n", "## Trigger\n\n1. Add a discount.\n")
    done_when = "## Done when\n"
    fill(shop / "issues" / "3-pay-by-invoice.md", done_when, done_when + "\nAn order can be paid by invoice.\n")
    fill(shop / "issues" / "4-renew-the-tls-certificate.md", done_when, done_when + "\nThe new certificate is live.\n")
    shared = root / "projects" / "shared"
    (shared / "boundaries").mkdir()
    (shared / "participants").mkdir()
    (shared / "boundaries" / "checkout.md").write_text(
        "---\nclass: service\nproviders: [shop]\nconsumers: [web, end-users]\n---\n\n# Checkout API\n"
    )
    (shared / "participants" / "end-users.md").write_text("# End users\n\nPeople who buy in the shop.\n")
