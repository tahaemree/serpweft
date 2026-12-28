"""Cross-check schedule transitions and crawler scopes at exact boundaries."""

import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from gsc_deployment import deadlines
from gsc_live import watch

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


class WatchTransitions(unittest.TestCase):
    def transition(self, point, error, outcome):
        page = dict(
            url="https://example.org/",
            canonical=None,
            indexable=True,
            checkpoints=[point],
        )
        data = dict(
            commit="a" * 40, published_at=NOW.isoformat(), budget=1, pages=[page]
        )

        def tick(offset):
            data["previous"] = watch(data, NOW + timedelta(minutes=point + offset))
            return data["previous"]

        with (
            patch.dict("os.environ", SERPWEFT_WATCH_HOSTS="example.org"),
            patch("gsc_live.observe", return_value=[error]) as request,
        ):
            self.assertEqual(tick(-1)["requests"], 0)
            self.assertEqual(tick(0)["new_alerts"], ["0:" + error])
            self.assertEqual(tick(4)["requests"], 0)
            self.assertEqual(tick(5)["new_alerts"], [])
            self.assertEqual(tick(19)["requests"], 0)
            request.return_value = {
                "recovered": [],
                "drift": ["title"],
                "exhausted": [error],
            }[outcome]
            final = tick(20)
            self.assertEqual(
                final["states"][0]["status"],
                {
                    "recovered": "verified",
                    "drift": "drift_detected",
                    "exhausted": "unreachable",
                }[outcome],
            )
            self.assertEqual(
                final["completed"], [] if outcome == "exhausted" else [point]
            )
            self.assertEqual(
                final["resolved"], [] if outcome == "exhausted" else ["0:" + error]
            )
            self.assertEqual(tick(21)["requests"], 0)
            self.assertEqual(request.call_count, 3)

    def expiry(self, scope, stamp, suffix, expected):
        value = scope + "noindex, unavailable_after: " + stamp + suffix
        self.assertEqual(
            list(deadlines(value, NOW)),
            [expected] if expected and scope != "bingbot: " else [],
        )


def bind(name, method, *args):
    def test(self):
        method(self, *args)

    setattr(WatchTransitions, "test_" + name, test)


for point in (5, 15, 60, 1440, 10080, 20160, 40320):
    for failure in ("unobserved", "http_429", "http_500", "http_503", "http_504"):
        for outcome in ("recovered", "drift", "exhausted"):
            bind(
                f"watch_{point}_{failure}_{outcome}",
                WatchTransitions.transition,
                point,
                failure,
                outcome,
            )

for scope in ("", "googlebot: ", "*: ", "bingbot: "):
    for name, stamp, expected in (
        ("expired", "2025-12-31", "unavailable_after_expired"),
        ("offset", "2026-01-01T01:00:00+01:00", "unavailable_after_expired"),
        ("future", "2026-01-01T00:00:01Z", None),
        ("rfc", "Thu, 01 Jan 2026 00:00:00 GMT", "unavailable_after_expired"),
        ("invalid", "not-a-date", "unavailable_after_invalid"),
    ):
        for directive in ("", "nofollow", "max-snippet:-1", "max-image-preview:large"):
            bind(
                "expiry_"
                + (scope.split(":")[0].replace("*", "all") or "plain")
                + "_"
                + name
                + "_"
                + directive.split(":")[0].replace("-", "_"),
                WatchTransitions.expiry,
                scope,
                stamp,
                ", " + directive if directive else "",
                expected,
            )
