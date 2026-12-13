from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "blog"

# Retired posts -> the page that replaced them (301, so rankings and links carry over).
# Values are site paths. Must come before the detail route.
RETIRED_POSTS = {
    # Thin duplicate of the Kenya page; it competed for "loan management system in kenya".
    "loan-management-system-in-kenya-2026-lendpoint": "/loan-management-system-kenya/",
}

urlpatterns = [
    path("", views.BlogListView.as_view(), name="list"),
    *[
        path(f"{old}/", RedirectView.as_view(url=new, permanent=True))
        for old, new in RETIRED_POSTS.items()
    ],
    path("<slug:slug>/", views.BlogDetailView.as_view(), name="detail"),
]
