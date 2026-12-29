from datetime import date, datetime
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch
import sys
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import main
from services.spreadsheet import Spreadsheet


def make_sheets_service(rows):
    service = MagicMock()
    service.spreadsheets.return_value.values.return_value.get.return_value.execute.return_value = {
        "values": rows
    }
    return service


def sample_rows(pause_until=None, presences=(1, 1)):
    header = ["NOMES", "STATUS", "EMAIL", "PRESENCA", "HORARIO", "DIA", "CONDUTOR", "PAUSAR ATE"]
    row_1 = ["Ana", "0", "ana@example.com", str(presences[0]), "14:50", "terca-feira", "0"]
    if pause_until is not None:
        row_1.append(pause_until)
    row_2 = ["Bruno", "0", "bruno@example.com", str(presences[1]), "", "", "0"]
    return [header, row_1, row_2]


class TestRunJob(unittest.TestCase):
    def _run_with(self, rows, now):
        service = make_sheets_service(rows)
        spreadsheet = Spreadsheet(service, "sheet-id", main.RANGE)
        drive = MagicMock()
        drive.copy_weekly_ata.return_value = "https://docs.google.com/ata"
        fake_datetime = MagicMock(wraps=datetime)
        fake_datetime.now.return_value = now

        with (
            patch.object(main, "spreadsheet", spreadsheet),
            patch.object(main, "drive", drive),
            patch.object(main, "send_emails") as send_emails,
            patch.object(main, "datetime", fake_datetime),
            patch("sys.stdout", new=StringIO()) as stdout,
        ):
            main.run_job()

        return service, drive, send_emails, stdout.getvalue()

    def test_range_reads_through_column_h(self):
        self.assertEqual(main.RANGE, "A1:H20")

    def test_skips_before_copying_ata_when_today_is_before_pause_until(self):
        service, drive, send_emails, output = self._run_with(
            sample_rows(pause_until="15/01/2027"),
            now=datetime(2027, 1, 10, 14, 50),
        )

        drive.copy_weekly_ata.assert_not_called()
        send_emails.assert_not_called()
        service.spreadsheets.return_value.values.return_value.update.assert_not_called()
        self.assertIn("15/01/2027", output)

    def test_skips_before_copying_ata_when_today_equals_pause_until(self):
        service, drive, send_emails, output = self._run_with(
            sample_rows(pause_until="15/01/2027"),
            now=datetime(2027, 1, 15, 14, 50),
        )

        drive.copy_weekly_ata.assert_not_called()
        send_emails.assert_not_called()
        service.spreadsheets.return_value.values.return_value.update.assert_not_called()
        self.assertIn("15/01/2027", output)

    def test_executes_when_today_is_after_pause_until(self):
        service, drive, send_emails, _ = self._run_with(
            sample_rows(pause_until="15/01/2027"),
            now=datetime(2027, 1, 16, 14, 50),
        )

        drive.copy_weekly_ata.assert_called_once()
        send_emails.assert_called_once()
        self.assertEqual(
            service.spreadsheets.return_value.values.return_value.update.call_count,
            2,
        )

    def test_executes_when_pause_cell_is_empty(self):
        _, drive, send_emails, _ = self._run_with(
            sample_rows(pause_until=None),
            now=datetime(2027, 1, 10, 14, 50),
        )

        drive.copy_weekly_ata.assert_called_once()
        send_emails.assert_called_once()

    def test_executes_and_logs_warning_when_pause_date_is_invalid(self):
        _, drive, send_emails, output = self._run_with(
            sample_rows(pause_until="2027-01-15"),
            now=datetime(2027, 1, 10, 14, 50),
        )

        drive.copy_weekly_ata.assert_called_once()
        send_emails.assert_called_once()
        self.assertIn("DD/MM/AAAA", output)

    def test_skips_before_copying_ata_when_fewer_than_two_present(self):
        service, drive, send_emails, _ = self._run_with(
            sample_rows(pause_until=None, presences=(1, 0)),
            now=datetime(2027, 1, 10, 14, 50),
        )

        drive.copy_weekly_ata.assert_not_called()
        send_emails.assert_not_called()
        service.spreadsheets.return_value.values.return_value.update.assert_not_called()

    def test_does_not_update_status_if_drive_copy_fails(self):
        service = make_sheets_service(sample_rows(pause_until=None))
        spreadsheet = Spreadsheet(service, "sheet-id", main.RANGE)
        drive = MagicMock()
        drive.copy_weekly_ata.side_effect = RuntimeError("drive unavailable")

        with (
            patch.object(main, "spreadsheet", spreadsheet),
            patch.object(main, "drive", drive),
            patch.object(main, "send_emails") as send_emails,
        ):
            with self.assertRaises(RuntimeError):
                main.run_job()

        send_emails.assert_not_called()
        service.spreadsheets.return_value.values.return_value.update.assert_not_called()

    def test_refresh_reads_pause_added_after_startup(self):
        service = MagicMock()
        service.spreadsheets.return_value.values.return_value.get.return_value.execute.side_effect = [
            {"values": sample_rows(pause_until=None)},
            {"values": sample_rows(pause_until="15/01/2027")},
        ]
        spreadsheet = Spreadsheet(service, "sheet-id", main.RANGE)
        drive = MagicMock()
        fake_datetime = MagicMock(wraps=datetime)
        fake_datetime.now.return_value = datetime(2027, 1, 10, 14, 50)

        with (
            patch.object(main, "spreadsheet", spreadsheet),
            patch.object(main, "drive", drive),
            patch.object(main, "send_emails") as send_emails,
            patch.object(main, "datetime", fake_datetime),
            patch("sys.stdout", new=StringIO()),
        ):
            main.run_job()

        drive.copy_weekly_ata.assert_not_called()
        send_emails.assert_not_called()


class TestSpreadsheetPauseAndPresence(unittest.TestCase):
    def test_get_pause_until_parses_valid_date_with_whitespace(self):
        spreadsheet = Spreadsheet(
            make_sheets_service(sample_rows(pause_until=" 05/01/2027 ")),
            "sheet-id",
            "A1:H20",
        )
        self.assertEqual(spreadsheet.get_pause_until(), date(2027, 1, 5))

    def test_get_pause_until_returns_none_for_missing_or_blank_cell(self):
        for rows in (
            [],
            [["NOMES"]],
            sample_rows(pause_until=None),
            sample_rows(pause_until="   "),
        ):
            spreadsheet = Spreadsheet(make_sheets_service(rows), "sheet-id", "A1:H20")
            self.assertIsNone(spreadsheet.get_pause_until())

    def test_get_pause_until_returns_none_for_invalid_dates(self):
        for bad_value in ("2027-01-15", "31/02/2027", "15/01/27", "ferias"):
            spreadsheet = Spreadsheet(
                make_sheets_service(sample_rows(pause_until=bad_value)),
                "sheet-id",
                "A1:H20",
            )
            with patch("sys.stdout", new=StringIO()) as stdout:
                self.assertIsNone(spreadsheet.get_pause_until())
            self.assertIn(bad_value, stdout.getvalue())

    def test_has_enough_present(self):
        few = Spreadsheet(
            make_sheets_service(sample_rows(presences=(1, 0))),
            "sheet-id",
            "A1:H20",
        )
        enough = Spreadsheet(
            make_sheets_service(sample_rows(presences=(1, 1))),
            "sheet-id",
            "A1:H20",
        )
        self.assertFalse(few.has_enough_present())
        self.assertTrue(enough.has_enough_present())


if __name__ == "__main__":
    unittest.main()
