from django.urls import path
# from .views import client_homepage
from django.contrib.auth.views import LogoutView

app_name = 'client'

urlpatterns = [
    # path('', client_homepage, name='homepage'),
    path('logout/', LogoutView.as_view(next_page='client:homepage'), name='logout'),
]