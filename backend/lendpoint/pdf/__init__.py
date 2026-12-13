"""
One look for every PDF LendPoint produces.

    brand.py          colours, LendPoint's own letterhead, a lender's
                      letterhead, QR codes and the logo as data URIs.
    reportlab_kit.py  the same letterhead, brand rule, tables and
                      "Page X of Y" footer for the reportlab documents.
    templates/pdf/base.html
                      the WeasyPrint base every HTML-rendered PDF extends.

Documents LendPoint sends a lender (invoices, receipts) carry LendPoint's
letterhead. Documents a lender hands its own members, auditors or board
(statements, loan reports, the compliance report) carry the lender's name,
in the same layout and colours.
"""
