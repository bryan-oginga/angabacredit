import logging
from celery import shared_task

logger = logging.getLogger("insights.tasks.analyse_statement")


@shared_task(
    bind=True,
    name="insights.tasks.analyse_statement",
    max_retries=2,
    # M-Pesa statements parse in seconds even at 500 pages; this headroom is
    # for long bank statements that Claude reads three pages per call.
    time_limit=30 * 60,
    soft_time_limit=28 * 60,
)
def analyse_statement(
    self,
    file_bytes_hex: str,
    content_type: str,
    password: str | None,
    member_id: str | None,
    tenant_schema: str,
):
    from django_tenants.utils import schema_context
    from insights.services.mpesa_parser_service import MpesaParserService
    from insights.services.credit_score_service import CreditScoreService
    from insights.services.claude_service import ClaudeService
    from insights.models import FinancialAnalysis

    file_bytes = bytes.fromhex(file_bytes_hex)

    with schema_context(tenant_schema):
        # Create a pending record immediately.
        # The poll endpoint queries by task_id — set it right away so
        # the frontend can start polling before analysis is done.
        analysis = FinancialAnalysis.objects.create(
            member_id=member_id,
            mobile_number=None,
            raw_text="",
            transactions=[],
            credit_score=None,
            decision=None,
            ai_result={"status": "processing"},
            task_id=self.request.id,  # links this record to the Celery task
        )
        analysis_id = analysis.id

        # The workspace's own currency and country (Settings → Localization):
        # what the report falls back to when the statement doesn't say.
        from settings.models.localization_settings import DEFAULT_COUNTRY, LocalizationSettings
        loc = LocalizationSettings.objects.values("country_code", "currency_code").first() or {}
        country      = loc.get("country_code") or DEFAULT_COUNTRY
        home_ccy     = loc.get("currency_code") or "KES"

        try:
            transactions = []
            raw_text     = ""
            # Our own regex parser only reads Safaricom M-Pesa statements,
            # which are always in KES; anything else goes through Claude.
            bank_name    = "M-Pesa"
            currency     = "KES"
            holder       = {}

            if content_type == "application/pdf":
                parser       = MpesaParserService()
                data         = parser.extract_statement_data_from_bytes(file_bytes, password or None)
                raw_text     = data.get("raw_text", "")
                transactions = data.get("transactions", [])
                holder       = data.get("holder") or {}

                if not transactions and raw_text and len(raw_text.strip()) > 200:
                    claude       = ClaudeService()
                    parsed       = claude.parse_statement_from_text(raw_text)
                    transactions = parsed.get("transactions", [])
                    bank_name    = parsed.get("bank_name", "Unknown Bank")
                    currency     = (parsed.get("currency") or home_ccy)
                    holder       = {"name": parsed.get("account_holder")}
                elif not transactions:
                    # Formats our regex doesn't know (e.g. the M-Pesa app's
                    # mini statement) — send Claude the *decrypted* PDF.
                    claude       = ClaudeService()
                    parsed       = claude.parse_statement(data.get("pdf_bytes") or file_bytes, content_type)
                    transactions = parsed.get("transactions", [])
                    bank_name    = parsed.get("bank_name", "Unknown Bank")
                    currency     = (parsed.get("currency") or home_ccy)
                    holder       = {**holder, "name": parsed.get("account_holder") or holder.get("name")}
            else:
                claude       = ClaudeService()
                parsed       = claude.parse_statement(file_bytes, content_type)
                transactions = parsed.get("transactions", [])
                bank_name    = parsed.get("bank_name", "Unknown Bank")
                currency     = (parsed.get("currency") or home_ccy)
                holder       = {"name": parsed.get("account_holder")}

            if not transactions:
                analysis.ai_result = {
                    "status": "error",
                    "error":  "No transactions could be extracted.",
                }
                analysis.save(update_fields=["ai_result"])
                return

            # The tenant's own first-loan cap and interest rate (Settings → Governance).
            from settings.models.governance_settings import GovernanceSettings
            governance = GovernanceSettings.objects.first()
            from insights.services.credit_score_service import statement_source
            score_data = CreditScoreService.calculate_score(
                transactions,
                currency=currency,
                source=statement_source(bank_name),
                first_loan_cap=float(governance.insights_first_loan_cap) if governance else None,
                monthly_interest_rate=float(governance.insights_monthly_interest_rate) / 100 if governance else None,
            )
            from insights.services.credit_score_service import statement_turnover
            claude     = ClaudeService()
            result     = claude.generate_financial_summary(transactions, score_data, currency=currency, country=country)

            # Figures straight from the statement — never the model's echo of them.
            total_in = float(score_data.get("total_in") or 0)
            total_out = float(score_data.get("total_out") or 0)
            result["totals"] = {
                "totalIncome":      round(total_in, 2),
                "totalExpenses":    round(total_out, 2),
                "netFlow":          round(total_in - total_out, 2),
                "transactionCount": score_data.get("tx_count") or 0,
            }
            result["turnover"] = statement_turnover(score_data)
            result["bank_name"]              = bank_name
            result["currency"]               = currency
            result["credit_score"]           = score_data.get("clamped_score", 0)
            result["decision"]               = score_data.get("decision", "")
            result["loan_amount"]            = score_data.get("loan_amount", "")
            result["recommended_loan_limit"] = score_data.get("recommended_loan_limit") or 0.0
            result["limit_basis"]            = score_data.get("limit_basis", "")
            result["status"]                 = "complete"
            result["analysis_id"]            = analysis_id
            # Shown on the PDF report until the analysis is assigned to a member.
            result["statement_holder"]       = {k: v for k, v in holder.items() if v}

            analysis.raw_text     = raw_text[:10000] if raw_text else ""
            analysis.transactions = transactions[:200]
            analysis.credit_score = score_data.get("clamped_score")
            analysis.decision     = score_data.get("decision")
            analysis.ai_result    = result
            analysis.mobile_number = (holder.get("phone") or "")[:50] or None
            analysis.save(update_fields=[
                "raw_text", "transactions", "credit_score", "decision", "ai_result",
                "mobile_number",
            ])

            logger.info(
                "[AnalyseStatement] Complete: analysis_id=%s transactions=%s",
                analysis_id, len(transactions),
            )

        except Exception as exc:
            logger.exception("[AnalyseStatement] Failed: analysis_id=%s", analysis_id)
            analysis.ai_result = {"status": "error", "error": str(exc)}
            analysis.save(update_fields=["ai_result"])
            raise