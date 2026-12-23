import unittest

from src.transform import _summarize_comment, latest_action, transform_issue


class TransformIssueTests(unittest.TestCase):
    def setUp(self):
        self.cfg = {
            "base_url": "https://jira.example",
            "incident_types": ["Incident"],
            "request_types": ["Demande", "Service Request", "Task"],
            "team": [],
        }

    def test_p1_request_is_classified_as_incident(self):
        issue = {
            "key": "JIRA-1",
            "fields": {
                "issuetype": {"name": "Task"},
                "priority": {"name": "P1"},
            },
        }

        ticket = transform_issue(issue, self.cfg)

        self.assertEqual(ticket.category, "Incident")

    def test_non_p1_request_keeps_request_category(self):
        issue = {
            "key": "JIRA-2",
            "fields": {
                "issuetype": {"name": "Task"},
                "priority": {"name": "P2"},
            },
        }

        ticket = transform_issue(issue, self.cfg)

        self.assertEqual(ticket.category, "Demande")

    def test_image_markup_is_omitted_from_comment_summary(self):
        comment = {
            "body": (
                "Analyse terminée. !capture-écran.png|thumbnail! "
                "![diagramme](https://jira.example/diagramme.png) "
                '<img src="https://jira.example/photo.jpg" alt="photo jointe">'
            )
        }

        summary = _summarize_comment(comment)

        self.assertEqual(summary, "Analyse terminée.")
        self.assertNotIn("capture-écran", summary)
        self.assertNotIn("diagramme", summary)
        self.assertNotIn("photo", summary)

    def test_jira_code_blocks_are_omitted_from_comment_summary(self):
        comment = {
            "body": (
                "Correctif déployé.\n"
                "{code:java}\n"
                "System.out.println(\"internal output\");\n"
                "{code}\n"
                "Validation terminée."
            )
        }

        summary = _summarize_comment(comment)

        self.assertIn("Correctif déployé.", summary)
        self.assertIn("Validation terminée.", summary)
        self.assertNotIn("{code:java}", summary)
        self.assertNotIn("System.out", summary)

    def test_unclosed_jira_code_block_does_not_leak_into_summary(self):
        comment = {"body": "Action effectuée.\n{code:java}\nsecret output"}

        summary = _summarize_comment(comment)

        self.assertEqual(summary, "Action effectuée.")

    def test_image_only_comment_is_skipped_for_previous_action(self):
        fields = {
            "comment": {
                "comments": [
                    {
                        "created": "2026-12-10T10:00:00Z",
                        "body": "!capture.png|thumbnail!",
                    },
                    {
                        "created": "2026-12-09T10:00:00Z",
                        "body": "Le correctif a été déployé.",
                    },
                ]
            }
        }

        self.assertEqual(
            latest_action(fields),
            "Le correctif a été déployé.",
        )

    def test_missing_action_returns_empty_string(self):
        self.assertEqual(latest_action({}), "")

    def test_comments_without_action_text_return_empty_string(self):
        fields = {
            "comment": {
                "comments": [
                    {
                        "created": "2026-12-10T10:00:00Z",
                        "body": "!capture.png|thumbnail!",
                    }
                ]
            }
        }

        self.assertEqual(latest_action(fields), "")

    def test_action_summary_omits_thanks_signoff_and_signature(self):
        comment = {
            "body": (
                "La relance a été effectuée avec succès.\n"
                "Merci beaucoup.\n"
                "Cordialement,\n"
                "Jean Dupont"
            )
        }

        self.assertEqual(
            _summarize_comment(comment),
            "La relance a été effectuée avec succès.",
        )

    def test_inline_crdt_and_signature_are_omitted(self):
        comment = {
            "body": "Le correctif est installé. Crdt, Jean Dupont"
        }

        self.assertEqual(
            _summarize_comment(comment),
            "Le correctif est installé.",
        )

    def test_auto_relaunch_comment_is_not_used_as_resolution_action(self):
        fields = {
            "comment": {
                "comments": [
                    {
                        "created": "2026-12-10T10:00:00Z",
                        "body": "c fait Cdt, Jean Dupont",
                    },
                    {
                        "created": "2026-12-09T10:00:00Z",
                        "body": "Le correctif a été déployé.",
                    },
                ]
            }
        }

        self.assertEqual(
            latest_action(fields, excluded_phrases=["c fait", "relance ok"]),
            "Le correctif a été déployé.",
        )

    def test_auto_relaunch_only_comment_leaves_action_blank(self):
        fields = {
            "comment": {
                "comments": [
                    {
                        "created": "2026-12-10T10:00:00Z",
                        "body": "Relance OK - c fait Cdt",
                    }
                ]
            }
        }

        self.assertEqual(
            latest_action(fields, excluded_phrases=["c fait", "relance ok"]),
            "",
        )

    def test_transform_issue_uses_description_exclusions_for_actions(self):
        issue = {
            "key": "JIRA-3",
            "fields": {
                "issuetype": {"name": "Incident"},
                "comment": {
                    "comments": [
                        {
                            "created": "2026-12-10T10:00:00Z",
                            "body": "Livraison auto PTA - c fait Cdt",
                        }
                    ]
                },
            },
        }
        cfg = {
            **self.cfg,
            "excluded_description_phrases": [
                "Livraison auto PTA",
                "c fait",
            ],
        }

        ticket = transform_issue(issue, cfg)

        self.assertEqual(ticket.actions, "")


if __name__ == "__main__":
    unittest.main()
