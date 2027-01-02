"""GitHub release lookups with synthetic responses only."""

import json
import unittest
from threading import Event
from unittest.mock import Mock, patch

from dashboard.git_status import github_slug
from dashboard.releases import Paused, latest


def response(data, status=200, more=False):
    result = Mock(status=status)
    result.read.return_value = json.dumps(data).encode()
    result.getheader.side_effect = lambda name, default=None: (
        'rel="next"' if more and name == "Link" else default
    )
    return result


class ReleaseTests(unittest.TestCase):
    def test_remote_validation(self):
        for base in ("git@github.com:", "https://github.com/", "ssh://git@github.com/"):
            self.assertEqual(github_slug(base + "Example/Maps.git"), "example/maps")
        for remote in (
            "https://github.com.invalid/x/y",
            "https://user@github.com/x/y",
            "https://github.com/x/..",
            "https://github.com/x/y?foo",
            "https://git.example.com/x/y",
        ):
            self.assertFalse(github_slug(remote))

    @patch("dashboard.releases.HTTPSConnection")
    def test_latest_publication_including_prerelease_and_pagination(self, connection):
        connection.return_value.getresponse.side_effect = [
            response(
                [
                    {"published_at": "2022-10-10T00:00:00Z", "created_at": "2025-01-01T01:00:00Z"},
                    {"published_at": "2025-01-01T00:00:00Z", "draft": True},
                ],
                more=True,
            ),
            response([{"published_at": "2023-11-14T22:13:20Z", "prerelease": True}]),
        ]
        self.assertEqual(latest("example/maps", "", Event()), 1700000000)
        self.assertEqual(connection.call_count, 2)
        self.assertNotIn("Authorization", connection.return_value.request.call_args.kwargs["headers"])

    @patch("dashboard.releases.HTTPSConnection")
    def test_no_releases_private_redirect_rate_limit_and_cancel(self, connection):
        connection.return_value.getresponse.side_effect = [
            response([]),
            response([], 404),
            response([], 302),
            response([], 429),
        ]
        self.assertEqual(latest("example/maps", "", Event()), 0)
        self.assertIsNone(latest("example/maps", "", Event()))
        self.assertIsNone(latest("example/maps", "sample", Event()))
        with self.assertRaises(Paused):
            latest("example/maps", "", Event())
        stop = Event()
        stop.set()
        self.assertIsNone(latest("example/maps", "", stop))
        self.assertEqual(connection.call_count, 4)
