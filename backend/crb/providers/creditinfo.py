"""
Creditinfo Kenya — B2B report web service (SOAP).

The lender's subscription gives a web service username and password (HTTP
Basic Auth on every call). A report is one GetCustomReport call for an
individual (or company) by ID number.

UNVERIFIED until we have Creditinfo's integration pack: the endpoint URLs,
the namespace, the operation name, the report strategy code and the element
names below. Confirm them against the sandbox WSDL and change only the
constants and _envelope().
"""
import logging
from xml.sax.saxutils import escape

import requests

from crb.providers.base import (
    CRBProvider, CreditReport, ENVIRONMENT_FIELD, Field, ProviderError, Subject,
    find_value, soap_fault, to_decimal, to_int, xml_to_dict,
)

logger = logging.getLogger("crb.creditinfo")

ENDPOINTS = {
    "sandbox": "https://wstest.creditinfo.co.ke/WsReport/v5.53/service.svc",
    "live": "https://ws.creditinfo.co.ke/WsReport/v5.53/service.svc",
}
NAMESPACE = "http://creditinfo.com/CB5"
SOAP_ACTION = "http://creditinfo.com/CB5/IReportPublicServiceBase/GetCustomReport"
ID_TYPES = {"national_id": "NationalID", "passport": "PassportNumber", "alien_id": "AlienID",
            "company_reg": "RegistrationNumber"}
TIMEOUT = (10, 60)


class CreditinfoProvider(CRBProvider):
    key = "creditinfo"
    name = "Creditinfo"
    short_name = "Creditinfo"
    description = "Credit reports, CIP scores and risk grades."
    fields = [
        Field("username", "Web service username", help="From Creditinfo's integration team"),
        Field("password", "Web service password", type="secret"),
        Field("report_code", "Report code", required=False, default="CreditinfoReportPlus",
              help="The report product on your subscription. Leave as is unless Creditinfo gave you another."),
        ENVIRONMENT_FIELD,
    ]
    setup_steps = [
        "Subscribe with Creditinfo.",
        "Get your web service username and password.",
        "Enter them, test on Sandbox.",
        "Switch to Live.",
    ]

    def _envelope(self, subject: Subject) -> str:
        id_type = ID_TYPES.get(subject.identity_type, "NationalID")
        subject_type = "Company" if subject.identity_type == "company_reg" else "Individual"
        report = escape(self.creds.get("report_code") or "CreditinfoReportPlus")
        return (
            '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
            f'xmlns:cb5="{NAMESPACE}"><soapenv:Header/><soapenv:Body>'
            "<cb5:GetCustomReport><cb5:parameters>"
            f"<cb5:Consent>true</cb5:Consent>"
            f"<cb5:IDNumber>{escape(subject.identity_number)}</cb5:IDNumber>"
            f"<cb5:IDNumberType>{id_type}</cb5:IDNumberType>"
            f"<cb5:InquiryReason>ApplicationForCredit</cb5:InquiryReason>"
            f"<cb5:ReportName>{report}</cb5:ReportName>"
            f"<cb5:SubjectType>{subject_type}</cb5:SubjectType>"
            "</cb5:parameters></cb5:GetCustomReport></soapenv:Body></soapenv:Envelope>"
        )

    def _call(self, envelope: str) -> dict:
        user, pwd = self.creds.get("username"), self.creds.get("password")
        if not user or not pwd:
            raise ProviderError("Enter Creditinfo's username and password first.")
        url = ENDPOINTS.get(self.environment, ENDPOINTS["sandbox"])
        try:
            resp = requests.post(url, data=envelope.encode(), auth=(user, pwd), timeout=TIMEOUT,
                                 headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": SOAP_ACTION})
        except requests.RequestException as e:
            logger.warning("[Creditinfo] call failed: %s", e)
            raise ProviderError("Couldn't reach Creditinfo. Try again in a minute.")
        if resp.status_code in (401, 403):
            raise ProviderError("Creditinfo refused the username or password.", code="auth")
        data = xml_to_dict(resp.text)
        fault = soap_fault(data)
        if fault:
            if "not found" in fault.lower() or "no subject" in fault.lower():
                return {"_not_found": True, "fault": fault}
            raise ProviderError(f"Creditinfo: {fault}")
        return data

    def test_connection(self) -> str:
        self._call(self._envelope(Subject(identity_number="00000000")))
        return f"Creditinfo accepted the credentials ({self.environment})."

    def fetch_report(self, subject: Subject) -> CreditReport:
        return self.parse(self._call(self._envelope(subject)))

    @staticmethod
    def parse(data: dict) -> CreditReport:
        if data.get("_not_found"):
            return CreditReport(found=False, raw=data)
        npa = to_int(find_value(data, ["NonPerformingContracts", "NumberOfNonPerformingContracts", "NPA"]))
        listing = ""
        if to_int(find_value(data, ["NegativeStatusContracts", "AdverseListings"])):
            listing = "negative"
        return CreditReport(
            score=to_int(find_value(data, ["CIPScore", "Score", "Value"])),
            grade=str(find_value(data, ["Grade", "RiskGrade", "CIPRiskGrade"]) or ""),
            listing=listing,
            open_accounts=to_int(find_value(data, ["NumberOfOpenContracts", "OpenContracts"])),
            non_performing_accounts=npa,
            total_outstanding=to_decimal(find_value(data, ["TotalOutstandingAmount", "OutstandingAmount"])),
            total_arrears=to_decimal(find_value(data, ["TotalPastDueAmount", "PastDueAmount"])),
            reference=str(find_value(data, ["ReportId", "InquiryId"]) or ""),
            raw=data,
        ).finalise()
