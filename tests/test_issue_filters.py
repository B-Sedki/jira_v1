import tempfile
import unittest
from pathlib import Path

from src.main import filter_automated_issues, load_exclusion_list


class FilterAutomatedIssuesTests(unittest.TestCase):
    def setUp(self):
        self.phrases = ["c fait", "relance ok", "Installation EDSN"]
        self.ticket_keys = []

    def _issue(
        self, key="JIRA-1", priority="P2", reporter="user", summary="", description=""
    ):
        return {
            "key": key,
            "fields": {
                "priority": {"name": priority},
                "reporter": {"name": reporter},
                "summary": summary,
                "description": description,
            },
        }

    def _filter(self, issues):
        return filter_automated_issues(
            issues,
            "Supervision_Open",
            "P1",
            self.phrases,
            self.ticket_keys,
        )

    def test_excludes_ticket_when_summary_contains_configured_phrase(self):
        issue = self._issue(summary="Relance OK, le ticket est terminé")

        included, excluded_count = self._filter([issue])

        self.assertEqual(included, [])
        self.assertEqual(excluded_count, 1)

    def test_keeps_p1_even_if_automated_and_description_matches(self):
        issue = self._issue(
            priority="P1",
            reporter="Supervision_Open",
            summary="Installation EDSN effectuée",
        )

        included, excluded_count = self._filter([issue])

        self.assertEqual(included, [issue])
        self.assertEqual(excluded_count, 0)

    def test_excludes_when_phrase_occurs_in_description_field(self):
        issue = self._issue(description="Le processus Installation EDSN est terminé")

        included, excluded_count = self._filter([issue])

        self.assertEqual(included, [])
        self.assertEqual(excluded_count, 1)

    def test_excludes_non_p1_automated_reporter(self):
        issue = self._issue(reporter="Supervision_Open")

        included, excluded_count = self._filter([issue])

        self.assertEqual(included, [])
        self.assertEqual(excluded_count, 1)

    def test_keeps_ticket_without_matching_phrase_or_automated_reporter(self):
        issue = self._issue(summary="Analyse toujours en cours")

        included, excluded_count = self._filter([issue])

        self.assertEqual(included, [issue])
        self.assertEqual(excluded_count, 0)

    def test_loads_editable_entries_ignoring_comments_and_blank_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            exclusion_file = Path(directory) / "excluded_descriptions.txt"
            exclusion_file.write_text(
                "# description à exclure\n\nInstallation EDSN\n  extension DSN  \n",
                encoding="utf-8",
            )

            entries = load_exclusion_list(exclusion_file)

        self.assertEqual(entries, ["Installation EDSN", "extension DSN"])

    def test_excludes_ticket_by_key(self):
        issue = self._issue(key="OPS-2480")
        self.ticket_keys = ["ops-2480"]

        included, excluded_count = self._filter([issue])

        self.assertEqual(included, [])
        self.assertEqual(excluded_count, 1)

    def test_p1_is_kept_even_if_ticket_key_is_listed_for_exclusion(self):
        issue = self._issue(key="OPS-2480", priority="P1")
        self.ticket_keys = ["OPS-2480"]

        included, excluded_count = self._filter([issue])

        self.assertEqual(included, [issue])
        self.assertEqual(excluded_count, 0)

    def test_excludes_automatic_followup_description_variants(self):
        issue = self._issue(
            summary="c fait Cdt, merci",
            description="Ticket généré après une relance automatique",
        )

        included, excluded_count = self._filter([issue])

        self.assertEqual(included, [])
        self.assertEqual(excluded_count, 1)


if __name__ == "__main__":
    unittest.main()
