from django.urls import path
from .views.activate_member import member_activation_view
from .views.add_member import  AddMemberView
from .views.update_member import UpdateMemberView
from .views.delete_member import delete_member_view

app_name = "members"

urlpatterns = [
    path("add/",AddMemberView.as_view(), name="add-member"),
    path("activate/<int:member_id>/",member_activation_view, name="activate-member"),
    path("update/<int:member_id>/", UpdateMemberView.as_view(), name="update-member"),
    path("delete/<int:member_id>/", delete_member_view, name="delete-member"),
]
