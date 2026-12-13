"""
Platform-wide filter on every uploaded file (FILE_UPLOAD_HANDLERS, first in
the chain, so it covers Django forms and DRF parsers alike).

Web-shell attacks upload a script disguised as a document and get the server
to run it. LendPoint can't run uploads — no PHP/CGI, and files go straight to
Cloudinary — but there's no reason to accept them either (2026-12-04 review,
after the 2026-11-19 / 2026-12-03 attacks). Legitimate uploads are PDFs,
images, Excel/CSV and the odd Word file, so this blocks by type instead of
allow-listing, which can't break any of those:

  * dangerous extensions anywhere in the name ("id.php.jpg" too): scripts,
    executables, and web pages/SVG (they can carry JavaScript);
  * contents that start like a script or web page, whatever the extension
    ("<?php", "#!/bin/sh", "<script", "<html", "<svg").

A blocked file is skipped (the view sees no file), logged, and the operator
gets an SMS (SecurityAlertService, one per IP per 15 min).
"""
import logging
import re

from django.core.files.uploadhandler import FileUploadHandler, SkipFile

logger = logging.getLogger("security.uploads")

BLOCKED_EXTENSIONS = frozenset({
    # server-side scripts / web shells
    "php", "php3", "php4", "php5", "php7", "php8", "phtml", "phar", "pht", "phps", "inc",
    "jsp", "jspx", "jsw", "jsv", "asp", "aspx", "ashx", "asmx", "ascx", "cer", "cfm", "cgi", "pl",
    "py", "pyc", "pyo", "rb", "sh", "bash", "zsh", "ksh", "csh", "lua", "war", "jar",
    # web pages / active content
    "html", "htm", "xhtml", "shtml", "shtm", "svg", "svgz", "js", "mjs", "swf", "xsl", "xslt",
    "htaccess", "htpasswd",
    # Windows executables / scripts
    "exe", "dll", "com", "bat", "cmd", "msi", "scr", "ps1", "psm1", "vbs", "vbe", "wsf", "hta",
    "lnk", "reg", "cpl",
})

_DANGEROUS_START = re.compile(
    rb"^\s*(<\?php|<\?=|#!\s*/|<%@?|<script\b|<html\b|<!doctype\s+html|<svg\b|<\?xml[^>]*>\s*<svg)",
    re.IGNORECASE,
)


def blocked_name(name: str) -> bool:
    parts = (name or "").lower().strip().strip(".").split(".")
    if (name or "").lower().strip() in {".htaccess", ".htpasswd"}:
        return True
    # Every extension, not just the last: "invoice.php.pdf" is still refused.
    return any(p in BLOCKED_EXTENSIONS for p in parts[1:])


def dangerous_content(first_bytes: bytes) -> bool:
    return bool(_DANGEROUS_START.match(first_bytes[:512]))


class BlockDangerousUploadsHandler(FileUploadHandler):
    """Skips dangerous files; passes everything else to the next handler."""

    def new_file(self, field_name, file_name, *args, **kwargs):
        super().new_file(field_name, file_name, *args, **kwargs)
        if blocked_name(file_name):
            self._refuse("blocked file type")
            raise SkipFile()

    def receive_data_chunk(self, raw_data, start):
        if start == 0 and dangerous_content(raw_data):
            self._refuse("script/web page content")
            raise SkipFile()
        return raw_data

    def file_complete(self, file_size):
        return None  # the next handler (memory/temp file) builds the file

    def _refuse(self, why):
        ip = ""
        try:
            from lendpoint.common.client_ip import get_client_ip
            ip = get_client_ip(self.request) if self.request is not None else ""
        except Exception:
            pass
        path = getattr(self.request, "path", "?")
        logger.warning("[UploadGuard] Refused %r (%s) field=%s path=%s ip=%s",
                       self.file_name, why, self.field_name, path, ip)
        try:
            from lendpoint.common.security_alerts import SecurityAlertService
            SecurityAlertService.alert(
                "Dangerous upload blocked",
                f"file={str(self.file_name)[:80]} ({why}) path={path} ip={ip}",
                key=ip or str(self.file_name),
            )
        except Exception:
            logger.exception("[UploadGuard] alert failed")
