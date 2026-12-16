"""
Custom fields, product templates and the per-product application form.

  GET/POST      /api/v1/loans/custom-fields/                 ?entity=loan|collateral|client|guarantor &product=<id>
  PATCH/DELETE  /api/v1/loans/custom-fields/<id>/
  GET/POST      /api/v1/loans/collateral-types/               types + their built-in fields; POST {label} adds one
  PATCH/DELETE  /api/v1/loans/collateral-types/<id>/
  GET/POST      /api/v1/loans/loan-products/<id>/categories/    item types (TV, Laptop…); POST {name} or {defaults: true}
  PATCH/DELETE  /api/v1/loans/product-categories/<id>/          {name, is_active, order}; in-use types are hidden, not deleted
  GET           /api/v1/loans/product-templates/
  POST          /api/v1/loans/loan-products/<id>/apply-template/      {"template": "logbook"}
  GET           /api/v1/loans/loan-products/<id>/form/               fields + collateral rules for the application form
  PATCH         /api/v1/loans/loan-applications/<pk>/custom-fields/  {"custom_fields": {key: value}}
"""
from decimal import Decimal
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile
from loans.models import (CollateralType, CustomField, LoanApplication, LoanAuditLog, LoanCollateral, LoanProduct,
                          LoanProductCategory)
from loans.services import custom_fields as cf
from tenant_accounts.permissions.base import can


class CustomFieldSerializer(serializers.ModelSerializer):
    products = serializers.PrimaryKeyRelatedField(many=True, queryset=LoanProduct.objects.all(), required=False)
    categories = serializers.PrimaryKeyRelatedField(many=True, queryset=LoanProductCategory.objects.all(),
                                                    required=False)
    key = serializers.SlugField(max_length=60, required=False)

    class Meta:
        model = CustomField
        fields = ["id", "entity", "key", "label", "field_type", "options", "required", "unique", "help_text",
                  "order", "is_active", "products", "categories", "collateral_type", "imported_from"]
        read_only_fields = ["id", "imported_from"]
        validators = []   # (entity, key) uniqueness is checked in validate(), so key can be generated

    def validate(self, data):
        entity = data.get("entity") or getattr(self.instance, "entity", None)
        if self.instance is None and not data.get("key"):
            data["key"] = cf.make_key(data.get("label", ""), entity)
        elif self.instance is None and CustomField.objects.filter(entity=entity, key=data["key"]).exists():
            raise ValidationError({"key": "There's already a field with this key."})
        if self.instance is not None and "key" in data and data["key"] != self.instance.key:
            raise ValidationError({"key": "A field's key can't change once values are stored under it."})
        field_type = data.get("field_type") or getattr(self.instance, "field_type", "text")
        options = data.get("options", getattr(self.instance, "options", []))
        if field_type == "dropdown" and not options:
            raise ValidationError({"options": "Add the dropdown choices."})
        if not isinstance(options, list) or not all(isinstance(o, str) and o.strip() for o in options):
            raise ValidationError({"options": "Choices must be a list of text."})
        data["options"] = [o.strip() for o in options]
        ctype = data.get("collateral_type")
        if ctype and not CollateralType.valid_key(ctype, allow_inactive=True):
            raise ValidationError({"collateral_type": "Unknown collateral type."})
        return data


def _require(request, *perms):
    """Any one of (module, action) — staff only."""
    me = getattr(request.user, "tenant_profile", None)
    if me is None or me.role == "member" or not any(me.has_module_perm(m, a) for m, a in perms):
        raise PermissionDenied()


class CustomFieldListCreateView(APIView):
    """Reading: anyone who can see loans or products (the application form needs it). Adding: product setup."""
    permission_classes = [IsAuthenticated, HasTenantProfile]

    def get(self, request):
        _require(request, ("loans", "view"), ("loan_products", "view"))
        qs = CustomField.objects.prefetch_related("products")
        if request.query_params.get("entity"):
            qs = qs.filter(entity=request.query_params["entity"])
        if request.query_params.get("product"):
            product = get_object_or_404(LoanProduct, pk=request.query_params["product"])
            return Response(CustomFieldSerializer(
                cf.definitions(request.query_params.get("entity", "loan"), product, None, cf.ANY_CATEGORY),
                many=True).data)
        return Response(CustomFieldSerializer(qs, many=True).data)

    def post(self, request):
        _require(request, ("loan_products", "change"))
        s = CustomFieldSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(CustomFieldSerializer(s.save()).data, status=status.HTTP_201_CREATED)


class CustomFieldDetailView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loan_products", PATCH="change", DELETE="change")]

    def patch(self, request, pk):
        field = get_object_or_404(CustomField, pk=pk)
        s = CustomFieldSerializer(field, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        return Response(CustomFieldSerializer(s.save()).data)

    def delete(self, request, pk):
        # Values already stored stay on the records (and in exports); the field just stops showing.
        get_object_or_404(CustomField, pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProductTemplateListView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loan_products", "view")]

    def get(self, request):
        return Response([{"key": k, "label": t["label"], "collateral_type": t["collateral_type"],
                          "collateral_required": t["collateral_required"], "categories": t.get("categories", []),
                          **{flag: t[flag] for flag in ("checkoff", "affordability_check") if flag in t},
                          "fields": [{"entity": e, "label": f["label"], "field_type": f["field_type"],
                                      "required": f["required"], "for": f["for"]}
                                     for e in ("loan", "collateral") for f in t[e]],
                          "collateral_fields": cf.collateral_spec(t["collateral_type"])["fields"]
                          if t["collateral_type"] else []}
                         for k, t in cf.TEMPLATES.items()])


class ApplyTemplateView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loan_products", "change")]

    def post(self, request, id):
        product = get_object_or_404(LoanProduct, pk=id)
        name = request.data.get("template")
        if name not in cf.TEMPLATES:
            raise ValidationError({"template": f"Choose one of: {', '.join(cf.TEMPLATES)}."})
        fields = cf.apply_template(product, name)
        return Response({"collateral_type": product.collateral_type, "collateral_required": product.collateral_required,
                         "fields": CustomFieldSerializer(fields, many=True).data})


class ProductFormView(APIView):
    """What the application form shows for a product: loan fields, and collateral rules + fields."""
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request, id):
        product = get_object_or_404(LoanProduct, pk=id)
        return Response(product_form(product))


def _fields_for_form(entity, product, ctype=None):
    """Every field of the product; `categories` = the item types it's limited to here ([] = all types)."""
    fields = cf.definitions(entity, product, ctype, cf.ANY_CATEGORY)
    data = CustomFieldSerializer(fields, many=True).data
    for row, f in zip(data, fields):
        row["categories"] = cf.field_categories(f, product)
    return data


def product_form(product):
    """The application form for a product. With item types, show a field only when its
    `categories` is empty or holds the chosen type."""
    ctype = product.collateral_type
    return {
        "categories": [{"id": c.id, "name": c.name} for c in product.categories.filter(is_active=True)],
        "loan_fields": _fields_for_form("loan", product),
        "collateral_type": ctype,
        "collateral_required": product.collateral_required,
        "collateral_cap": product.collateral_cap,
        "payee_options": product.payee_options or ["borrower", "supplier", "individual"],
        "lending_pct": CollateralType.percentages().get(ctype, (None, None))[1],
        "collateral": {**cf.collateral_spec(ctype),
                       "custom_fields": _fields_for_form("collateral", product, ctype)} if ctype else None,
    }


# ── Item types (sub-categories) under a product ──────────────────────────────

class ProductCategoryListView(APIView):
    """Reading: anyone who sees loans or products. Adding: product setup."""
    permission_classes = [IsAuthenticated, HasTenantProfile]

    def get(self, request, id):
        _require(request, ("loans", "view"), ("loan_products", "view"))
        product = get_object_or_404(LoanProduct, pk=id)
        return Response(_category_rows(product))

    def post(self, request, id):
        _require(request, ("loan_products", "change"))
        product = get_object_or_404(LoanProduct, pk=id)
        if request.data.get("defaults"):
            # TV, Laptop, Tablet, Phone (+ their item fields on electronics-collateral products).
            cf.add_default_item_types(product)
            return Response(_category_rows(product), status=status.HTTP_201_CREATED)
        name = (request.data.get("name") or "").strip()[:60]
        if not name:
            raise ValidationError({"name": "Give the type a name, e.g. Woofer."})
        if product.categories.filter(name__iexact=name).exists():
            raise ValidationError({"name": f"{product.name} already has {name}."})
        last = product.categories.order_by("-order").values_list("order", flat=True).first() or 0
        LoanProductCategory.objects.create(product=product, name=name, order=last + 1)
        return Response(_category_rows(product), status=status.HTTP_201_CREATED)


def _category_rows(product):
    from django.db.models import Count
    return [{**c.as_dict(), "loans": c.n_loans}
            for c in product.categories.annotate(n_loans=Count("loans")).order_by("order", "id")]


class ProductCategoryDetailView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loan_products", PATCH="change", DELETE="change")]

    def patch(self, request, pk):
        c = get_object_or_404(LoanProductCategory, pk=pk)
        if "name" in request.data:
            name = (request.data.get("name") or "").strip()[:60]
            if not name:
                raise ValidationError({"name": "The name can't be blank."})
            if c.product.categories.filter(name__iexact=name).exclude(pk=c.pk).exists():
                raise ValidationError({"name": f"{c.product.name} already has {name}."})
            c.name = name
        if "is_active" in request.data:
            c.is_active = bool(request.data["is_active"])
        if "order" in request.data:
            c.order = int(request.data["order"] or 0)
        c.save()
        return Response(_category_rows(c.product))

    def delete(self, request, pk):
        """Loans keep their type: one in use is hidden from new applications instead."""
        c = get_object_or_404(LoanProductCategory, pk=pk)
        product = c.product
        if c.loans.exists() or c.collateral_items.exists():
            c.is_active = False
            c.save(update_fields=["is_active", "updated_at"])
            return Response({"hidden": True, "detail": f"{c.name} is on existing loans, so it's hidden instead.",
                             "categories": _category_rows(product)})
        # Fields made only for this type go with it (values already stored stay on loans).
        for f in list(c.custom_fields.all()):
            if set(f.categories.values_list("id", flat=True)) == {c.id} and set(
                    f.products.values_list("id", flat=True)) <= {product.id}:
                f.delete()
        c.delete()
        return Response({"hidden": False, "categories": _category_rows(product)})


class LoanPayeeView(APIView):
    """PATCH /api/v1/loans/loan-applications/<pk>/payee/  {payee: {...} | null} — before disbursement only."""
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "change")]

    def patch(self, request, pk):
        from loans.api.views.loan_records import _loan
        from loans.services.payee import FIELDS, clean_payee
        loan = _loan(request, self, pk)
        if loan.loan_status not in ("Pending", "Approved"):
            raise ValidationError({"payee": "The loan has already been paid out — the payee can't change now."})
        try:
            values = clean_payee(request.data.get("payee"), loan.loan_product)
        except ValueError as exc:
            raise ValidationError({"payee": str(exc)})
        LoanApplication.objects.filter(pk=loan.pk).update(**values)
        LoanAuditLog.record(loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                            description=("Payee set to " + LoanApplication(**values).payee_label())
                            if values["payee_type"] else "Payee set to the borrower.",
                            performed_by=getattr(request.user, "email", ""))
        return Response({f: values[f] for f in FIELDS})


class LoanCustomFieldsView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "change")]

    def patch(self, request, pk):
        from loans.api.views.loan_records import _loan
        loan = _loan(request, self, pk)
        given = request.data.get("custom_fields") or {}
        if not isinstance(given, dict):
            raise ValidationError({"custom_fields": "Send {key: value}."})
        cleaned, errors = cf.clean_values("loan", given, cf.definitions("loan", loan.loan_product, None,
                                                                        loan.product_category),
                                          exclude_loan_id=loan.pk, partial=True)
        if errors:
            raise ValidationError({"custom_fields": errors})
        before = dict(loan.custom_fields or {})
        merged = {**before, **cleaned}
        merged = {k: v for k, v in merged.items() if not (k in given and given[k] in (None, ""))}
        LoanApplication.objects.filter(pk=loan.pk).update(custom_fields=merged)
        changed = {k: [before.get(k), merged.get(k)] for k in set(before) | set(merged) if before.get(k) != merged.get(k)}
        if changed:
            LoanAuditLog.record(loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                                description="Loan details changed: " + "; ".join(
                                    f"{k}: {a or '—'} → {b or '—'}" for k, (a, b) in changed.items()),
                                performed_by=getattr(request.user, "email", ""),
                                metadata={"custom_fields": changed})
        return Response({"custom_fields": merged})


# ── Collateral types ─────────────────────────────────────────────────────────

class CollateralTypeListView(APIView):
    """Reading: any staff (Register Client, loan forms). Adding a type: product setup."""
    permission_classes = [IsAuthenticated, HasTenantProfile]

    def get(self, request):
        me = getattr(request.user, "tenant_profile", None)
        if me is None or me.role == "member":
            raise PermissionDenied()
        all_types = request.query_params.get("all") in ("1", "true")
        types = cf.collateral_types(include_inactive=all_types)
        ids = {i for t in types for i in t["custom_field_ids"]}
        fields = CustomFieldSerializer(CustomField.objects.filter(id__in=ids).prefetch_related("products")
                                       .order_by("order", "id"), many=True).data
        return Response({"types": types, "custom_fields": fields,
                         "standard_fields": cf.STANDARD_FIELDS,
                         "statuses": LoanCollateral.Custody.choices})

    def post(self, request):
        _require(request, ("loan_products", "change"))
        label = (request.data.get("label") or "").strip()[:60]
        if not label:
            raise ValidationError({"label": "Give the type a name, e.g. Livestock."})
        if CollateralType.objects.filter(label__iexact=label).exists():
            raise ValidationError({"label": "There's already a type with this name."})
        from django.utils.text import slugify
        base = slugify(label).replace("-", "_")[:CollateralType.KEY_MAX - 3] or "type"
        key, n = base, 1
        while CollateralType.objects.filter(key=key).exists() or key in dict(CollateralType.BUILTIN):
            n += 1
            key = f"{base}_{n}"
        last = CollateralType.objects.order_by("-order").values_list("order", flat=True).first() or 0
        CollateralType.objects.create(key=key, label=label, order=last + 1)
        return Response(_type_payload(key), status=status.HTTP_201_CREATED)


def _type_payload(key):
    return next(t for t in cf.collateral_types(include_inactive=True) if t["key"] == key)


class CollateralTypeDetailView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loan_products", PATCH="change", DELETE="change")]

    def patch(self, request, pk):
        t = get_object_or_404(CollateralType, pk=pk)
        if "label" in request.data:
            label = (request.data.get("label") or "").strip()[:60]
            if not label:
                raise ValidationError({"label": "The name can't be blank."})
            if CollateralType.objects.filter(label__iexact=label).exclude(pk=t.pk).exists():
                raise ValidationError({"label": "There's already a type with this name."})
            t.label = label
        if "is_active" in request.data:
            if t.key == "other" and not request.data["is_active"]:
                raise ValidationError({"is_active": "Other is always available."})
            t.is_active = bool(request.data["is_active"])
        if "order" in request.data:
            t.order = int(request.data["order"] or 0)
        for field in ("forced_sale_pct", "lending_pct"):
            if field in request.data:
                raw = request.data.get(field)
                if raw in (None, ""):
                    setattr(t, field, None)
                    continue
                try:
                    value = Decimal(str(raw))
                except Exception:
                    raise ValidationError({field: "Enter a percentage, e.g. 30."})
                if not (0 < value <= 100):
                    raise ValidationError({field: "Use a percentage between 0 and 100."})
                setattr(t, field, value)
        t.save()
        return Response(_type_payload(t.key))

    def delete(self, request, pk):
        from members.models import MemberCollateral
        t = get_object_or_404(CollateralType, pk=pk)
        if t.is_builtin:
            raise ValidationError({"detail": "Built-in types can be hidden but not deleted."})
        in_use = (LoanCollateral.objects.filter(type=t.key).exists()
                  or MemberCollateral.objects.filter(type=t.key).exists()
                  or LoanProduct.objects.filter(collateral_type=t.key).exists())
        if in_use:
            raise ValidationError({"detail": f"{t.label} is on existing collateral or a product — hide it instead."})
        CustomField.objects.filter(entity="collateral", collateral_type=t.key).delete()
        t.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
