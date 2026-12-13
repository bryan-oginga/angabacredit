from urllib import request
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django_tenants.utils import get_tenant
from members.models.member import Member
from members.forms.add_member import AddMemberForm
from members.forms.update_member import UpdateMemberForm
from django.db import connection




@login_required
def members_list(request):
    tenant = connection.tenant   

    members = Member.objects.all()
    add_form = AddMemberForm()  
    update_form = UpdateMemberForm()

    return render(request, "tenants/members_list.html", {
        "tenant": tenant,
        "members": members,
        "add_form": add_form,
        "update_form": update_form,
    })

@login_required
def inactive_members(request):
    tenant = connection.tenant  

    inactive_members = Member.objects.filter(is_active=False)

    return render(request, "tenants/inactive_members.html", {
        "tenant": tenant,
        "inactive_members": inactive_members,
    })