"""
TransUnion Kenya — CRB web service (SOAP).

The lender's subscription gives a username, password and Infinity Code
(subscriber code). A report is one SOAP call to a "product" operation; product
103 is the consumer credit report with score.

UNVERIFIED until we have TransUnion's integration pack: the endpoint URLs,
the namespace, the operation name and the element names in the envelope
below. Confirm them against the sandbox WSDL and change only the constants
and _envelope().
"""
import logging
from xml.sax.saxutils import escape

import requests

from crb.providers.base import (
    CRBProvider, CreditReport, ENVIRONMENT_FIELD, Field, ProviderError, Subject,
    find_value, soap_fault, to_decimal, to_int, xml_to_dict,
)

logger = logging.getLogger("crb.transunion")

ENDPOINTS = {
    "sandbox": "https://testcrbws.transunion.co.ke/crbws/ws",
    "live": "https://crbws.transunion.co.ke/crbws/ws",
}
NAMESPACE = "http://ws.crbws.transunion.ke.co/"
REPORT_OPERATION = "getProduct103"
REPORT_SECTOR = "1"     # credit appraisal
REPORT_REASON = "1"     # new credit application
TIMEOUT = (10, 60)
NOT_FOUND_CODES = {"102", "103"}


class TransUnionProvider(CRBProvider):
    key = "transunion"
    name = "TransUnion"
    short_name = "TransUnion"
    description = "Credit reports, scores and listings."
    identity_types = ["national_id", "passport", "alien_id", "company_reg"]
    fields = [
        Field("username", "Web service username", help="From TransUnion's integration team"),
        Field("password", "Web service password", type="secret"),
        Field("infinity_code", "Infinity code", help="Your subscriber code at TransUnion"),
        ENVIRONMENT_FIELD,
    ]
    setup_steps = [
        "Subscribe with TransUnion.",
        "Get your username, password and Infinity code.",
        "Enter them, test on Sandbox.",
        "Switch to Live.",
    ]

    def _envelope(self, subject: Subject) -> str:
        c = self.creds
        id_tag = {"passport": "passportNo", "alien_id": "alienID", "company_reg": "registrationNo"}.get(
            subject.identity_type, "nationalID")
        names = (subject.full_name or "").split()
        return (
            '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
            f'xmlns:ws="{NAMESPACE}"><soapenv:Header/><soapenv:Body>'
            f"<ws:{REPORT_OPERATION}>"
            f"<username>{escape(c.get('username', ''))}</username>"
            f"<password>{escape(c.get('password', ''))}</password>"
            f"<code>{escape(c.get('infinity_code', ''))}</code>"
            f"<infinityCode>{escape(c.get('infinity_code', ''))}</infinityCode>"
            f"<name1>{escape(names[0] if names else '')}</name1>"
            f"<name2>{escape(' '.join(names[1:]))}</name2>"
            f"<{id_tag}>{escape(subject.identity_number)}</{id_tag}>"
            f"<reportSector>{REPORT_SECTOR}</reportSector>"
            f"<reportReason>{REPORT_REASON}</reportReason>"
            f"</ws:{REPORT_OPERATION}></soapenv:Body></soapenv:Envelope>"
        )

    def _call(self, envelope: str) -> dict:
        if not all(self.creds.get(k) for k in ("username", "password", "infinity_code")):
            raise ProviderError("Enter TransUnion's username, password and Infinity code first.")
        url = ENDPOINTS.get(self.environment, ENDPOINTS["sandbox"])
        try:
            resp = requests.post(url, data=envelope.encode(), timeout=TIMEOUT,
                                 headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": ""})
        except requests.RequestException as e:
            logger.warning("[TransUnion] call failed: %s", e)
            raise ProviderError("Couldn't reach TransUnion. Try again in a minute.")
        if resp.status_code in (401, 403):
            raise ProviderError("TransUnion refused the credentials.", code="auth")
        data = xml_to_dict(resp.text)
        fault = soap_fault(data)
        if fault:
            code = "auth" if "auth" in fault.lower() or "password" in fault.lower() else ""
            raise ProviderError(f"TransUnion: {fault}", code=code)
        return data

    def test_connection(self) -> str:
        data = self._call(self._envelope(Subject(identity_number="00000000", full_name="Test")))
        code = str(find_value(data, ["responseCode"]) or "")
        if code in ("101", "401"):
            raise ProviderError("TransUnion refused the credentials.", code="auth")
        return f"TransUnion accepted the credentials ({self.environment})."

    def fetch_report(self, subject: Subject) -> CreditReport:
        return self.parse(self._call(self._envelope(subject)))

    @staticmethod
    def parse(data: dict) -> CreditReport:
        code = str(find_value(data, ["responseCode"]) or "")
        if code in NOT_FOUND_CODES:
            return CreditReport(found=False, raw=data)
        if code and code not in ("200", "0"):
            msg = find_value(data, ["responseMessage", "message"]) or f"response code {code}"
            raise ProviderError(f"TransUnion: {msg}", code=code)
        npa = to_int(find_value(data, ["npaAccounts", "nonPerformingAccounts", "npaCount"]))
        listing = ""
        if to_int(find_value(data, ["negativeListings", "listedAccounts"])):
            listing = "negative"
        return CreditReport(
            score=to_int(find_value(data, ["positiveScore", "mobiScore", "creditScore", "score"])),
            grade=str(find_value(data, ["grade", "scoreGrade"]) or ""),
            listing=listing,
            open_accounts=to_int(find_value(data, ["openAccounts", "activeAccounts", "noOfAccounts"])),
            non_performing_accounts=npa,
            total_outstanding=to_decimal(find_value(data, ["totalOutstandingBalance", "outstandingBalance"])),
            total_arrears=to_decimal(find_value(data, ["totalArrears", "arrearsAmount"])),
            reference=str(find_value(data, ["crn", "reportId", "requestNo"]) or ""),
            raw=data,
        ).finalise()
