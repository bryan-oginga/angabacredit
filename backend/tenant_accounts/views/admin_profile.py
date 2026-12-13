from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404,render
from rest_framework import status
from django.views.decorators.csrf import csrf_exempt
from rest_framework.response import Response
from django.views.generic import TemplateView


@login_required
def admin_profile(request):
    return render(request, 'tenants/admin_profile.html')

