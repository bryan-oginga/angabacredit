from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login
from django.contrib import messages
from .forms import ClientLoginForm 


# def client_homepage(request):
#     tenant = request.tenant
#     print(f"Tenant: {tenant}")
#     print('Brand Color:', tenant.profile.brand_color)

#     # ✅ If user already logged in, skip login form
#     if request.user.is_authenticated:
#         return redirect("dashboard:dashboard")

#     form = ClientLoginForm(request.POST or None)

#     if request.method == "POST" and form.is_valid():
#         username = form.cleaned_data["username"]
#         password = form.cleaned_data["password"]
#         user = authenticate(request, username=username, password=password)

#         if user:
#             if user.is_active:
#                 login(request, user)
#                 return redirect("dashboard:dashboard")
#             else:
#                 messages.error(request, "Your account is inactive.")
#         else:
#             messages.error(request, "Invalid username or password.")

#     return render(request, "tenants/tenant_homepage.html", {
#         "tenant": tenant,
#         "form": form
#     })
