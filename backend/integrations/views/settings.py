from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404,redirect,render
from rest_framework import status


@login_required
def SettingsView(request):
    context = {}
    return render(request, 'integrations/settings.html', context)
