from decimal import Decimal
import os
import logging
import traceback
from django.conf import settings
from django.template.loader import render_to_string
from weasyprint import HTML

logger = logging.getLogger(__name__)
base_url = getattr(settings, 'SITE_URL', 'http://localhost:8000')


def create_fallback_html(context: dict) -> str:
    """
    Minimal fallback HTML for invoices when template rendering fails.
    """
    return f"""
    <html>
        <head>
            <title>Invoice #{context.get('invoice_number', 'N/A')}</title>
            <style>
                body {{ font-family: Arial, sans-serif; margin: 20px; }}
                h1 {{ color: #333; }}
                .section {{ margin-bottom: 20px; }}
                .label {{ font-weight: bold; }}
            </style>
        </head>
        <body>
            <h1>{context.get('brand_name', '')} Invoice #{context.get('invoice_number', 'N/A')}</h1>
            <div class="section">
                <p><span class="label">Client:</span> {context.get('client_name', 'N/A')}</p>
                <p><span class="label">Organization:</span> {context.get('client_organization', 'N/A')}</p>
            </div>
            <div class="section">
                <p><span class="label">Invoice Date:</span> {context.get('invoice_date', 'N/A')}</p>
                <p><span class="label">Due Date:</span> {context.get('due_date', 'N/A')}</p>
                <p><span class="label">Amount:</span> {context.get('currency', 'KES')} {context.get('amount_due', '0.00')}</p>
                <p><span class="label">Status:</span> {'Paid' if context.get('is_paid') else 'Not paid'}</p>
            </div>
        </body>
    </html>
    """


def _billing_period(invoice):
    """
    The period this invoice pays for. Regular invoices are due on the first
    day of the period they cover (due_date = next_billing_date), so the
    period is due_date + billing_period_months. Anything else (trials, legacy
    rows without a due date) falls back to the subscription's own window.
    """
    from dateutil.relativedelta import relativedelta

    sub = invoice.subscription
    if invoice.invoice_type == 'Regular' and invoice.due_date:
        return invoice.due_date, invoice.due_date + relativedelta(months=invoice.billing_period_months or 1)
    if sub is not None:
        return sub.start_date, sub.end_date
    return None, None


def _portal_url(client):
    """The lender's own workspace, e.g. https://acme.lendpoint.africa."""
    domain = client.domains.filter(is_primary=True).values_list('domain', flat=True).first()         or client.domains.values_list('domain', flat=True).first()         or f"{client.schema_name}.{getattr(settings, 'BASE_DOMAIN', 'lendpoint.africa')}"
    return f"https://{domain}"


def invoice_pdf_context(invoice) -> dict:
    from django.utils import timezone
    from lendpoint.pdf import brand

    client = invoice.client
    fmt = lambda d: d.strftime('%d %b %Y') if d else 'N/A'  # noqa: E731
    start, end = _billing_period(invoice)
    plan_name = getattr(getattr(invoice.subscription, 'plan', None), 'name', 'N/A')
    amount = f"{invoice.amount_due:,.2f}" if invoice.amount_due else '0.00'
    is_overdue = not invoice.is_paid and bool(invoice.due_date) and invoice.due_date < timezone.localdate()

    portal = _portal_url(client)
    pay_url = f"{portal}/billing/invoices/{invoice.pk}/pay"
    view_url = f"{portal}/billing/invoices/{invoice.pk}"
    qr_url = view_url if invoice.is_paid else pay_url

    return {
        'lh': brand.platform_letterhead(),
        'brand_name': brand.PLATFORM_NAME,
        'brand_site': brand.platform_site(),
        'support_email': brand.platform_email(),
        'client_name': f"{client.first_name} {client.last_name}".strip() or 'N/A',
        'client_email': client.organization_email or 'N/A',
        'client_phone': client.phone_number or 'N/A',
        'client_organization': client.organization_name or 'N/A',
        'account': client.account_number or 'N/A',
        'invoice_number': invoice.invoice_number or 'N/A',
        'invoice_date': fmt(invoice.issue_date),
        'due_date': fmt(invoice.due_date),
        'amount_due': amount,
        'currency': invoice.currency or 'KES',
        'subscription_plan': plan_name,
        'description': invoice.invoice_description or f"{plan_name} subscription",
        # Breakdown rows (plan, fees, discount) when the invoice has them.
        'line_items': [
            {"description": li.get("description", ""), "detail": li.get("detail", ""),
             "amount": f"{Decimal(str(li.get('amount', 0))):,.2f}", "negative": Decimal(str(li.get("amount", 0))) < 0}
            for li in (invoice.line_items or [])
        ],
        'subtotal': f"{sum((Decimal(str(li.get('amount', 0))) for li in (invoice.line_items or []) if Decimal(str(li.get('amount', 0))) > 0), Decimal(0)):,.2f}",
        'start_date': fmt(start),
        'end_date': fmt(end),
        'months': invoice.billing_period_months or 1,
        'is_paid': invoice.is_paid,
        # Part payments: shown as "Paid so far" and a balance on an open invoice.
        'is_part_paid': invoice.is_part_paid,
        'amount_paid': f"{invoice.amount_paid or 0:,.2f}",
        'balance_due': f"{invoice.balance_due:,.2f}",
        'is_overdue': is_overdue,
        'payment_date': fmt(invoice.payment_date),
        'payment_method': invoice.payment_method or 'N/A',
        'payment_reference': invoice.payment_reference or '',
        'paybill': getattr(settings, 'PLATFORM_MPESA_SHORTCODE', ''),
        'pay_url': pay_url,
        'qr_url': qr_url,
        'qr_code': brand.qr_data_uri(qr_url),
    }


def render_invoice_pdf(invoice) -> bytes | None:
    """
    Render an invoice to PDF bytes in memory. Preferred over
    generate_invoice_pdf for email attachments and downloads — it needs no
    writable MEDIA_ROOT, which the production container doesn't have.
    """
    if not invoice:
        logger.error("No invoice provided for PDF generation.")
        return None

    try:
        context = invoice_pdf_context(invoice)
        try:
            html = render_to_string('invoice/invoice.html', context)
        except Exception as template_error:
            logger.error(f"Template rendering failed: {template_error}")
            html = create_fallback_html(context)
        return HTML(string=html, base_url=base_url).write_pdf()
    except Exception as e:
        logger.error(f"Error generating PDF for invoice {invoice.invoice_number}: {e}")
        logger.error(traceback.format_exc())
        return None


def generate_invoice_pdf(invoice) -> str | None:
    """
    Generate a PDF for an invoice and save it to MEDIA_ROOT/invoices/.

    Returns:
        pdf_path (str) if successful, or None if something failed.
    """
    pdf = render_invoice_pdf(invoice)
    if pdf is None:
        return None

    try:
        invoice_dir = os.path.join(settings.MEDIA_ROOT, 'invoices')
        os.makedirs(invoice_dir, exist_ok=True)
        pdf_path = os.path.join(invoice_dir, f"INVOICE-{invoice.invoice_number}.pdf")
        with open(pdf_path, 'wb') as f:
            f.write(pdf)
        logger.info(f"PDF created: {pdf_path} (Size: {len(pdf)} bytes)")
        return pdf_path
    except Exception as e:
        logger.error(f"Could not save PDF for invoice {invoice.invoice_number}: {e}")
        return None
