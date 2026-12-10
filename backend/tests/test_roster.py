import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
from fastapi import HTTPException
from roster import validate


class RosterTests(unittest.TestCase):
    def test_invalid_and_duplicate_rows_excluded(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "roster.csv"
            path.write_text("academic_year,registration_number,full_name,email\n"
                "II,TEST001,Test One,one@pvpsit.ac.in\n"
                "II,TEST002,Test Two,two@pvpsit.ac.in\n"
                "II,TEST002,Test Three,three@pvpsit.ac.in\n"
                "II,TEST003,Test Four,invalid\n", encoding="utf8")
            rows, invalid = validate(path)
            self.assertEqual((len(rows), invalid), (1, 3))


class InvitationTests(unittest.IsolatedAsyncioTestCase):
    def test_preview_allowed_and_delivery_held(self):
        from students import InvitationRequest, invite_student
        db = MagicMock()
        db.get_bind.return_value.dialect.name = "postgresql"
        rows = db.execute.return_value.mappings.return_value.one_or_none
        rows.side_effect = [{"active":True,"email":"test@example.invalid"}, None] * 2
        with patch.dict("os.environ", STUDENT_INVITATIONS_ENABLED="false"), patch("students.httpx.post") as send:
            self.assertEqual(invite_student("TEST", InvitationRequest(), db), {"state":"eligible"})
            with self.assertRaises(HTTPException) as denied:
                invite_student("TEST", InvitationRequest(confirm=True), db)
            self.assertEqual(denied.exception.status_code, 409)
            send.assert_not_called()

    async def test_uninvited_or_unverified_accounts_rejected(self):
        from institutional_auth import verify_password
        for invited, confirmed in [(None, "date"), ("date", None)]:
            client = httpx.AsyncClient(transport=httpx.MockTransport(lambda req:
                httpx.Response(200,json={"user":{"email":"example@pvpsit.ac.in",
                    "invited_at": invited, "email_confirmed_at": confirmed}})))
            with patch.dict("os.environ",SUPABASE_URL="https://example.invalid",SUPABASE_PUBLISHABLE_KEY="test"), \
                 patch("institutional_auth.httpx.AsyncClient",return_value=client), self.assertRaises(HTTPException) as exc:
                await verify_password("example@pvpsit.ac.in", "example")
            self.assertEqual(exc.exception.status_code, 403)
