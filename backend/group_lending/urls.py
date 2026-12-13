from django.urls import path

from group_lending import views

urlpatterns = [
    path("",                                          views.GroupListCreateView.as_view(),  name="groups"),
    path("settings/",                                 views.GroupSettingsView.as_view(),    name="group-settings"),
    path("staff-options/",                            views.GroupStaffOptionsView.as_view(), name="group-staff-options"),
    path("eligibility/<int:member_id>/",              views.EligibilityView.as_view(),      name="group-eligibility"),
    path("savings/<int:member_id>/",                  views.MemberSavingsView.as_view(),    name="group-savings"),
    path("savings/<int:member_id>/deposit/",          views.SavingsMovementView.as_view(action="deposit"), name="group-savings-deposit"),
    path("savings/<int:member_id>/refund/",           views.SavingsMovementView.as_view(action="refund"),  name="group-savings-refund"),
    path("savings/<int:member_id>/apply/",            views.SavingsMovementView.as_view(action="apply"),   name="group-savings-apply"),
    path("<int:pk>/",                                 views.GroupDetailView.as_view(),      name="group-detail"),
    path("<int:pk>/members/",                         views.GroupMembersView.as_view(),     name="group-members"),
    path("<int:pk>/members/<int:membership_id>/",     views.GroupMembershipView.as_view(),  name="group-membership"),
    path("<int:pk>/collection/",                      views.GroupCollectionView.as_view(),  name="group-collection"),
]
