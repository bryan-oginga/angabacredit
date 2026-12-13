from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from lendpoint.common.upload_guard import blocked_name, dangerous_content


class UploadGuardTests(SimpleTestCase):
    """2026-12-04: web-shell style uploads are dropped platform-wide."""

    def _files(self, *uploads):
        request = RequestFactory().post("/api/v1/members/", {f"f{i}": u for i, u in enumerate(uploads)})
        with patch("lendpoint.common.security_alerts.SecurityAlertService.alert") as alert:
            files = request.FILES
        return files, alert

    def test_shells_and_disguised_scripts_are_dropped(self):
        files, alert = self._files(
            SimpleUploadedFile("shell.php", b"<?php system($_GET['c']); ?>"),
            SimpleUploadedFile("id.php.jpg", b"\xff\xd8\xff\xe0 jpeg bytes"),
            SimpleUploadedFile("photo.jpg", b"<?php echo 1; ?>"),
            SimpleUploadedFile("statement.pdf", b"#!/bin/sh\nrm -rf /"),
            SimpleUploadedFile("logo.svg", b"<svg onload=alert(1)>"),
            SimpleUploadedFile("page.html", b"<html><script>x</script>"),
        )
        self.assertEqual(len(files), 0, list(files))
        self.assertTrue(alert.called)

    def test_real_documents_pass_untouched(self):
        pdf = b"%PDF-1.7\n..."
        png = b"\x89PNG\r\n\x1a\n...."
        xlsx = b"PK\x03\x04 spreadsheet"
        files, alert = self._files(
            SimpleUploadedFile("national-id.pdf", pdf),
            SimpleUploadedFile("Photo 2026.PNG", png),
            SimpleUploadedFile("mpesa statement.xlsx", xlsx),
            SimpleUploadedFile("payments.csv", b"date,amount\n2026-12-01,500\n"),
        )
        self.assertEqual(len(files), 4)
        self.assertEqual(files["f0"].read(), pdf)
        self.assertEqual(files["f2"].read(), xlsx)
        alert.assert_not_called()

    def test_name_and_content_rules(self):
        for name in ("a.php", "A.PhP", "x.php.pdf", ".htaccess", "run.sh", "a.exe", "x.jsp", "y.aspx"):
            self.assertTrue(blocked_name(name), name)
        for name in ("id.pdf", "photo.jpeg", "IMG_0001.HEIC", "data.xlsx", "notes.docx", "statement"):
            self.assertFalse(blocked_name(name), name)
        self.assertTrue(dangerous_content(b"  <?php phpinfo();"))
        self.assertFalse(dangerous_content(b"%PDF-1.4"))


class ServerIpNeverBannedTests(TestCase):

    @override_settings(SERVER_PUBLIC_IPS=["170.64.173.178"])
    def test_server_ip_is_protected(self):
        from publicaudit.services.ip_ban import ban, is_protected
        self.assertTrue(is_protected("170.64.173.178"))
        self.assertFalse(ban("170.64.173.178", "scanner", "GET /wp-login.php"))
