from django.urls import path
from members.api.views.collateral_views import (
    CollateralUploadView, CollateralPhotoDeleteView, MemberCollateralListCreateView, MemberCollateralDetailView,
)
from members.api.views.add_member import AddMemberView
from members.api.views.bulk_import import MemberBulkImportTemplateView, MemberBulkImportView
from members.api.views.public_registration import PublicMemberRegistrationView
from members.api.views.list_members import MemberListView, MemberStatsView, MemberExportView
from members.api.views.update_member import UpdateMemberView
from members.api.views.member_detail import MemberDetailView, LoanScheduleView
from members.api.views.resend_loan_reminder import ResendLoanReminderView
from members.api.views.activate_member import ActivateMemberView
from members.api.views.bulk_activate import BulkActivateMembersView
from members.api.views.deactivate_member import DeactivateMemberView
from members.api.views.reactivate_member import ReactivateMemberView
from members.api.views.contact_change import RequestMemberContactChangeView, ConfirmMemberContactChangeView, AdminMemberContactChangeView
from members.api.views.member_branch import AssignMemberBranchAPIView
from members.api.views.gaurantor_views import (
    MemberGuarantorListCreateView,
    MemberGuarantorDetailView,
    SetPrimaryGuarantorView,
)
from members.api.views.next_of_kin_views import (
    MemberNextOfKinListCreateView,
    MemberNextOfKinDetailView,
    SetPrimaryNextOfKinView,
)
from members.api.views.secure_document import MemberDocumentView, MemberGuarantorDocumentView, NextOfKinPhotoView
from members.api.views.resend_credentials import ResendMemberCredentialsView
from members.api.views.account_manager import MemberAccountManagerView
from members.api.views.do_not_lend import MemberDoNotLendView
from members.api.views.registration_fee import MemberRegistrationFeeView, RegistrationFeeReceiptView
from members.api.views.limit_review import MemberLimitReviewView, ApplyMemberLimitReviewView
from loans.api.views.loan_records import MemberNoteListCreateView, MemberDocumentListCreateView

urlpatterns = [
    path("",                                                MemberListView.as_view(),         name="list-members"),
    path("stats/",                                          MemberStatsView.as_view(),        name="member-stats"),
    path("export/",                                         MemberExportView.as_view(),       name="member-export"),
    path("add/",                                            AddMemberView.as_view(),           name="add-member"),
    path("bulk-activate/", BulkActivateMembersView.as_view(), name="member-bulk-activate"),
    path("bulk-import/",                                    MemberBulkImportView.as_view(),    name="member-bulk-import"),
    path("bulk-import/template/",                           MemberBulkImportTemplateView.as_view(), name="member-bulk-import-template"),
    path("public-registration/",                            PublicMemberRegistrationView.as_view(), name="member-public-registration"),
    path("<int:id>/",                                       UpdateMemberView.as_view(),        name="member-update-delete"),
    path("<int:member_id>/detail/",                         MemberDetailView.as_view(),        name="member-full-detail"),
    path("<int:member_id>/activate/",                       ActivateMemberView.as_view(),      name="activate-member"),
    path("<int:member_id>/deactivate/",                     DeactivateMemberView.as_view(),    name="deactivate-member"),
    path("<int:member_id>/resend-credentials/",               ResendMemberCredentialsView.as_view(), name="resend-member-credentials"),
    path("<int:member_id>/reactivate/",                     ReactivateMemberView.as_view(),    name="reactivate-member"),
    path("<int:member_id>/contact-change/request/",         RequestMemberContactChangeView.as_view(), name="request-contact-change"),
    path("<int:member_id>/contact-change/confirm/",          ConfirmMemberContactChangeView.as_view(), name="confirm-contact-change"),
    path("<int:member_id>/contact-change/admin/",            AdminMemberContactChangeView.as_view(), name="admin-contact-change"),
    path("<int:member_id>/account-manager/",                MemberAccountManagerView.as_view(), name="member-account-manager"),
    path("<int:member_id>/do-not-lend/",                    MemberDoNotLendView.as_view(),     name="member-do-not-lend"),
    path("<int:member_id>/registration-fee/",               MemberRegistrationFeeView.as_view(), name="member-registration-fee"),
    path("<int:member_id>/registration-fee/receipts/<int:payment_id>/", RegistrationFeeReceiptView.as_view(),
         name="member-registration-fee-receipt"),
    path("<int:member_id>/limit-review/",                  MemberLimitReviewView.as_view(),   name="member-limit-review"),
    path("<int:member_id>/limit-review/apply/",             ApplyMemberLimitReviewView.as_view(), name="member-limit-review-apply"),
    path("<int:member_id>/branch/",                         AssignMemberBranchAPIView.as_view(), name="assign-member-branch"),
    path("<int:member_id>/loans/<int:loan_id>/loan-detail/", LoanScheduleView.as_view(),       name="loan-schedule"),
    path("<int:member_id>/loans/<int:loan_id>/schedule/<int:schedule_id>/resend-reminder/", ResendLoanReminderView.as_view(), name="resend-loan-reminder"),
    path("<int:member_id>/files/",                          MemberDocumentListCreateView.as_view(), name="member-files"),
    path("<int:member_id>/notes/",                          MemberNoteListCreateView.as_view(), name="member-notes"),
    path("<int:member_id>/collaterals/",                    CollateralUploadView.as_view(),    name="member-collaterals"),       # ← fixed
    path("<int:member_id>/collateral-items/",               MemberCollateralListCreateView.as_view(), name="member-collateral-items"),
    path("collateral-items/<int:item_id>/",                 MemberCollateralDetailView.as_view(), name="member-collateral-item"),
    path("collaterals/photos/<int:photo_id>/delete/",       CollateralPhotoDeleteView.as_view(), name="collateral-photo-delete"),
    path("<int:member_id>/guarantors/",                    MemberGuarantorListCreateView.as_view(), name="guarantor-list-create"),
    path("<int:member_id>/guarantors/<int:pk>/",          MemberGuarantorDetailView.as_view(), name="guarantor-detail"),
    path("<int:member_id>/guarantors/<int:pk>/set-primary/", SetPrimaryGuarantorView.as_view(), name="set-primary-guarantor"),
    path("<int:member_id>/next-of-kin/",                    MemberNextOfKinListCreateView.as_view(), name="next-of-kin-list-create"),
    path("<int:member_id>/next-of-kin/<int:pk>/",          MemberNextOfKinDetailView.as_view(), name="next-of-kin-detail"),
    path("<int:member_id>/next-of-kin/<int:pk>/set-primary/", SetPrimaryNextOfKinView.as_view(), name="set-primary-next-of-kin"),
    path("<int:member_id>/documents/<str:field_name>/",     MemberDocumentView.as_view(),      name="member-document"),
    path("next-of-kin/<int:kin_id>/photo/", NextOfKinPhotoView.as_view(), name="next-of-kin-photo"),
    path("guarantors/<int:guarantor_id>/documents/<str:field_name>/", MemberGuarantorDocumentView.as_view(), name="guarantor-document"),
]