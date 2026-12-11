import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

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
    def test_desk_code_requires_attestation_and_stores_only_digest(self):
        import hashlib
        from fastapi import Response
        from students import IdentityCheck, issue_activation_code
        db = MagicMock()
        db.get_bind.return_value.dialect.name = "postgresql"
        with self.assertRaises(HTTPException):
            issue_activation_code("TEST",IdentityCheck(verified_in_person=False),Response(),db)
        db.execute.assert_not_called()
        response = Response()
        code = issue_activation_code("TEST",IdentityCheck(verified_in_person=True),response,db)["code"]
        self.assertEqual(db.execute.call_args.args[1]["digest"],hashlib.sha256(code.encode()).hexdigest())
        self.assertEqual(response.headers["cache-control"],"no-store")

    def test_consumed_code_cannot_set_another_password(self):
        from auth import CodeRedemption, redeem_activation
        db = MagicMock()
        db.get_bind.return_value.dialect.name = "postgresql"
        db.scalar.side_effect = ["TEST", None]
        data=CodeRedemption(code="a"*43,password="isolated-new-password")
        self.assertTrue(redeem_activation(data,db)["activated"])
        with self.assertRaises(HTTPException): redeem_activation(data,db)
        db.commit.assert_called_once()

    def test_provision_retry_reuses_server_marked_identity(self):
        from students import provision_identities
        db=MagicMock()
        db.get_bind.return_value.dialect.name="postgresql"
        db.execute.return_value.mappings.return_value.first.side_effect=[
            {"registration_number":"TEST","email":"test@example.invalid"},
            {"id":"isolated-id","source":"roster_v1"},None]
        with patch.dict("os.environ",SUPABASE_URL="https://sqcecsrcxmjyqdrsgbpm.supabase.co",SUPABASE_SERVICE_ROLE_KEY="test"),patch("students.httpx.Client") as client:
            self.assertEqual(provision_identities(db),{"linked":1})
            client.return_value.__enter__.return_value.post.assert_not_called()
        db.commit.assert_called_once()

    async def test_registration_login_requires_verified_email_password_grant(self):
        from institutional_auth import institutional_account
        db = MagicMock()
        account = MagicMock(is_active=True, must_change_password=True)
        db.scalar.side_effect = ["student@example.edu", None]
        with patch("institutional_auth.verify_password", new_callable=AsyncMock) as grant:
            with self.assertRaises(HTTPException):
                await institutional_account(db,"test123","isolated-test-password")
            grant.assert_not_awaited()
        db.scalar.side_effect = ["test@pvpsit.ac.in", None, "TEST123", account]
        with patch("institutional_auth.verify_password",new=AsyncMock(return_value="isolated-id")) as grant:
            self.assertIs(await institutional_account(db,"test123","isolated-test-password"),account)
            grant.assert_awaited_once_with("test@pvpsit.ac.in","isolated-test-password")
            self.assertFalse(account.must_change_password)
            db.commit.assert_called_once()

    async def test_librarian_login_role_suspension_and_expiration(self):
        from auth import Credentials, login, require_operator, require_admin, librarian_sessions
        from fastapi import Response
        db = MagicMock()
        db.get_bind.return_value.dialect.name = "postgresql"
        db.scalar.return_value = "test-version"
        response = Response()
        with patch("institutional_auth.verify_password",new=AsyncMock(return_value="test-staff-id")):
            result = await login(Credentials(email="test@example.invalid",password="test-password"), response, db)
        self.assertEqual(result["role"], "librarian")
        from http.cookies import SimpleCookie
        cookie = SimpleCookie(response.headers["set-cookie"])["lv_admin"].value
        request = MagicMock(cookies={"lv_admin":cookie})
        try:
            self.assertEqual(require_operator(request,db),"librarian")
            with self.assertRaises(HTTPException): require_admin(request)
            db.scalar.return_value = None
            with self.assertRaises(HTTPException): require_operator(request,db)
            db.scalar.return_value = "test-version"
            with patch("auth.time.monotonic",return_value=float("inf")), self.assertRaises(HTTPException):
                require_operator(request,db)
        finally:
            librarian_sessions.pop(cookie,None)

    async def test_recovery_sends_only_for_eligible_identity(self):
        from institutional_auth import request_password_recovery
        db = MagicMock()
        db.get_bind.return_value.dialect.name = "postgresql"
        db.scalar.side_effect = [False, True]
        origin = "https://library.example"
        client = AsyncMock()
        with patch.dict("os.environ",SUPABASE_URL="https://sqcecsrcxmjyqdrsgbpm.supabase.co",
                        SUPABASE_PUBLISHABLE_KEY="test",CORS_ORIGINS=origin,
                        STUDENT_ACTIVATION_REDIRECT=origin+"/student/activate"), patch("institutional_auth.httpx.AsyncClient") as factory:
            factory.return_value.__aenter__.return_value = client
            first = await request_password_recovery(db,"test@example.invalid")
            client.post.assert_not_awaited()
            self.assertEqual(first,await request_password_recovery(db,"test@example.invalid"))
            client.post.assert_awaited_once()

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
                httpx.Response(200,json={"user":{"id":"isolated-id","email":"example@pvpsit.ac.in",
                    "invited_at": invited, "email_confirmed_at": confirmed}})))
            with patch.dict("os.environ",SUPABASE_URL="https://example.invalid",SUPABASE_PUBLISHABLE_KEY="test"), \
                 patch("institutional_auth.httpx.AsyncClient",return_value=client), self.assertRaises(HTTPException) as exc:
                await verify_password("example@pvpsit.ac.in", "isolated-test-password")
            self.assertEqual(exc.exception.status_code, 403)

    async def test_verified_password_grant_uses_provider_identity(self):
        from institutional_auth import verify_password
        def provider(request):
            self.assertEqual(request.url.params["grant_type"], "password")
            return httpx.Response(200,json={"user":{"id":"test-id","email":"student@example.invalid",
                "invited_at":"verified","email_confirmed_at":"verified"}})
        client = httpx.AsyncClient(transport=httpx.MockTransport(provider))
        with patch.dict("os.environ",SUPABASE_URL="https://example.invalid",SUPABASE_PUBLISHABLE_KEY="test"), \
             patch("institutional_auth.httpx.AsyncClient",return_value=client):
            self.assertEqual(await verify_password("student@example.invalid","isolated-test-password"),"test-id")

    async def test_short_classroom_password_rejected_before_provider(self):
        from institutional_auth import verify_password
        with patch("institutional_auth.httpx.AsyncClient") as provider, self.assertRaises(HTTPException):
            await verify_password("student@example.invalid","short")
        provider.assert_not_called()
