"""Exercise the opt-in identity policy and real SQLite preview writer offline."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import case_release
from examples.preview_workload_identity import (
    FixtureIdentity, PREVIEW_PUBLISHER, StageEvent, stage_as_fixture,
)
import import_job
from worker import LabError, SourcePage


FIRST_RUN = "a" * 32
SECOND_RUN = "b" * 32
FIRST_SNAPSHOT = import_job.SNAPSHOT
SECOND_SNAPSHOT = "case-fixture-identity-test-only"
FIRST_ROWS = import_job.RECONCILIATION_FIXTURES[FIRST_SNAPSHOT]
SECOND_ROWS = tuple((key, f"Revised fixture case {i}") for i, (key, _) in enumerate(FIRST_ROWS))
SAME_ROLE_OTHER_WORKLOAD = FixtureIdentity(PREVIEW_PUBLISHER.role, "fixture-other-publisher")


class PreviewWorkloadIdentityTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(import_job, "STATE_ROOT", root / "state"))
        self.store, _ = import_job.store_paths("staff", create=True)
        with closing(import_job.open_state(self.store)) as db:
            db.executescript(import_job.SCHEMA)
        self.events = []

    def complete_run(self, run_id, rows):
        with closing(import_job.open_state(self.store)) as db:
            with import_job.transaction(db):
                db.execute("INSERT INTO staff_requests VALUES (?, ?, ?)", (run_id, "local-fixture", "key-" + run_id))
                state = import_job.claim_staff_request(db, run_id)
            for n, cursor in enumerate(("after-002", "after-004", None)):
                state = import_job.apply_page(db, state, SourcePage(rows[2*n:2*n+2], cursor))
        self.assertEqual((state.status, state.committed_pages), ("complete", 3))

    def stage(self, run_id, caller):
        return stage_as_fixture(run_id, verified_caller=caller, audit=self.events.append)

    def test_same_role_is_denied_then_approved_workload_replaces_copy(self):
        self.complete_run(FIRST_RUN, FIRST_ROWS)
        first = self.stage(FIRST_RUN, PREVIEW_PUBLISHER)
        self.assertTrue(first["changed"])
        previous = case_release.current()
        with (
            patch.object(import_job, "SNAPSHOT", SECOND_SNAPSHOT),
            patch.object(case_release, "SNAPSHOT", SECOND_SNAPSHOT),
            patch.dict(import_job.RECONCILIATION_FIXTURES, {SECOND_SNAPSHOT: SECOND_ROWS}),
        ):
            self.complete_run(SECOND_RUN, SECOND_ROWS)
            before_denial = self.store.read_bytes()
            with patch.object(case_release, "stage", wraps=case_release.stage) as writer:
                with self.assertRaises(LabError) as error:
                    self.stage(SECOND_RUN, SAME_ROLE_OTHER_WORKLOAD)
                self.assertEqual(error.exception.code, "fixture_identity_denied")
                writer.assert_not_called()
                self.assertEqual(self.store.read_bytes(), before_denial)
                self.assertEqual(case_release.current(), previous)
                self.assertTrue(case_release.verify(FIRST_RUN)["verified"])

                self.assertTrue(self.stage(SECOND_RUN, PREVIEW_PUBLISHER)["changed"])
                writer.assert_called_once_with(SECOND_RUN)
            self.assertEqual(case_release.current()["records"], [
                {"id": key, "title": title} for key, title in sorted(SECOND_ROWS)
            ])
            self.assertTrue(case_release.verify(SECOND_RUN)["verified"])
            with self.assertRaises(LabError) as old:
                case_release.verify(FIRST_RUN)
            self.assertEqual(old.exception.code, "preview_run_mismatch")

        self.assertEqual(self.events, [
            StageEvent(FIRST_RUN, PREVIEW_PUBLISHER.role, PREVIEW_PUBLISHER.workload, "staged"),
            StageEvent(SECOND_RUN, PREVIEW_PUBLISHER.role, SAME_ROLE_OTHER_WORKLOAD.workload, "denied"),
            StageEvent(SECOND_RUN, PREVIEW_PUBLISHER.role, PREVIEW_PUBLISHER.workload, "staged"),
        ])

    def test_missing_identity_and_wrong_role_do_not_stage(self):
        self.complete_run(FIRST_RUN, FIRST_ROWS)
        wrong_role = FixtureIdentity("read-preview", PREVIEW_PUBLISHER.workload)
        with patch.object(case_release, "stage", wraps=case_release.stage) as writer:
            for caller in (None, wrong_role):
                with self.subTest(caller=caller), self.assertRaises(LabError) as error:
                    self.stage(FIRST_RUN, caller)
                self.assertEqual(error.exception.code, "fixture_identity_denied")
            writer.assert_not_called()
        self.assertFalse(case_release.current()["staged"])
        self.assertEqual(self.events, [
            StageEvent(FIRST_RUN, None, None, "denied"),
            StageEvent(FIRST_RUN, wrong_role.role, wrong_role.workload, "denied"),
        ])

    def test_allow_does_not_override_existing_checks_and_retry_is_unchanged(self):
        self.complete_run(FIRST_RUN, FIRST_ROWS)
        with self.assertRaises(LabError):
            self.stage(SECOND_RUN, PREVIEW_PUBLISHER)
        self.assertFalse(case_release.current()["staged"])
        self.assertTrue(self.stage(FIRST_RUN, PREVIEW_PUBLISHER)["changed"])
        self.assertFalse(self.stage(FIRST_RUN, PREVIEW_PUBLISHER)["changed"])
        self.assertEqual([event.outcome for event in self.events], ["stage_rejected", "staged", "unchanged"])
