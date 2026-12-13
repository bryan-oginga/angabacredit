from tenant_accounts.permissions.base import can

# Organization documents (T&Cs, employee contracts, registration form
# templates, policies) — the "documents" module in PERMISSION_CATALOG.
# Every staff role gets "view" by default; uploading/editing ("add") and
# deleting ("delete") are business_admin's unless granted per staff member.

CanViewOrgDocuments = can("documents", "view")
CanManageOrgDocuments = can("documents", POST="add", PUT="add", PATCH="add", DELETE="delete")
