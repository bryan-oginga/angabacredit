from django.urls import path, include
from billing.views.billing import billingListView

app_name = 'billing'

urlpatterns = [
    path('', billingListView, name='billing_list'),
]
