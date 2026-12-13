# home/urls.py
from django.urls import path
from django.views.generic import RedirectView
from communications.services.context_service import APP_LINKS
from . import views
from .views import hello

app_name = "home"

urlpatterns = [
    path("", views.HomePageView.as_view(), name="home"),
    path("about/", views.AboutPageView.as_view(), name="about"),
    path("services/", views.ServicesPageView.as_view(), name="services"),
    path("contact/", views.ContactPageView.as_view(), name="contact"),
    path("contact/submit/", views.ContactSubmitView.as_view(), name="contact_submit"),
    path("support/", views.SupportPageView.as_view(), name="support"),
    path("privacy/", views.LegalPageView.as_view(page_key="privacy"), name="privacy"),
    path("terms/", views.LegalPageView.as_view(page_key="terms"), name="terms"),
    # Google Play: the web route for deleting an app account (linked from the
    # store listing's Data safety form and from the Privacy Policy).
    path("delete-account/", views.LegalPageView.as_view(page_key="delete-account"), name="delete_account"),
    # Store listing website link: what the app is, and that LendPoint is not a lender.
    path("mobile-app/", views.LegalPageView.as_view(page_key="mobile-app"), name="mobile_app"),
    # Short download link sent to members in their login SMS/email.
    path("app/", RedirectView.as_view(url=APP_LINKS["play_store_link"]), name="app_download"),
    path("features/", views.FeaturesPageView.as_view(), name="features"),
    path("faq/", views.FaqPageView.as_view(), name="faq"),
    path("security/", views.SecurityPageView.as_view(), name="security"),
    path("resources/", views.ResourcesPageView.as_view(), name="resources"),
    path("404/", views.Page404View.as_view(), name="404"),
    path("pricing/", views.PricingPageView.as_view(), name="pricing"),
    path("get-started/", views.TrialRegistrationView.as_view(), name="trial_registration"),

    # Public loan calculator removed (2026-10): a consumer-style "work out your
    # loan" page reads as loan promotion to Google Play reviewers following the
    # app's developer-website link. Permanent redirect keeps old links/SEO.
    path("loan-calculator/", RedirectView.as_view(pattern_name="home:home", permanent=True)),

    # Keyword landing pages — content in home/solution_pages.py
    path("sacco-loan-management-system/", views.SolutionPageView.as_view(page_key="sacco_loan_management"), name="sacco_loan_management"),
    path("microfinance-software-kenya/", views.SolutionPageView.as_view(page_key="microfinance_software"), name="microfinance_software"),
    path("digital-lending-software-kenya/", views.SolutionPageView.as_view(page_key="digital_lending_software"), name="digital_lending_software"),
    path("mpesa-loan-management-system/", views.SolutionPageView.as_view(page_key="mpesa_loan_management"), name="mpesa_loan_management"),
    path("loan-tracking-software/", views.SolutionPageView.as_view(page_key="loan_tracking_software"), name="loan_tracking_software"),
    path("loan-repayment-software/", views.SolutionPageView.as_view(page_key="loan_repayment_software"), name="loan_repayment_software"),
    # Location pages (Kenya hub + major cities)
    # Beyond Kenya: general pillar, Africa hub and country pages (USD pricing)
    path("loan-management-software/", views.SolutionPageView.as_view(page_key="loan_management_software"), name="loan_management_software"),
    path("loan-management-system-africa/", views.SolutionPageView.as_view(page_key="loan_management_africa"), name="loan_management_africa"),
    path("loan-management-system-uganda/", views.SolutionPageView.as_view(page_key="loan_management_uganda"), name="loan_management_uganda"),
    path("loan-management-system-tanzania/", views.SolutionPageView.as_view(page_key="loan_management_tanzania"), name="loan_management_tanzania"),
    path("loan-management-system-rwanda/", views.SolutionPageView.as_view(page_key="loan_management_rwanda"), name="loan_management_rwanda"),
    path("loan-management-system-zambia/", views.SolutionPageView.as_view(page_key="loan_management_zambia"), name="loan_management_zambia"),
    path("loan-management-system-nigeria/", views.SolutionPageView.as_view(page_key="loan_management_nigeria"), name="loan_management_nigeria"),
    path("loan-management-system-ghana/", views.SolutionPageView.as_view(page_key="loan_management_ghana"), name="loan_management_ghana"),
    path("loan-management-system-botswana/", views.SolutionPageView.as_view(page_key="loan_management_botswana"), name="loan_management_botswana"),
    path("loan-management-system-south-africa/", views.SolutionPageView.as_view(page_key="loan_management_south_africa"), name="loan_management_south_africa"),
    path("loan-management-system-cameroon/", views.SolutionPageView.as_view(page_key="loan_management_cameroon"), name="loan_management_cameroon"),
    path("loan-management-system-malawi/", views.SolutionPageView.as_view(page_key="loan_management_malawi"), name="loan_management_malawi"),
    path("loan-management-system-ethiopia/", views.SolutionPageView.as_view(page_key="loan_management_ethiopia"), name="loan_management_ethiopia"),
    path("loan-management-system-zimbabwe/", views.SolutionPageView.as_view(page_key="loan_management_zimbabwe"), name="loan_management_zimbabwe"),
    path("loan-management-system-lesotho/", views.SolutionPageView.as_view(page_key="loan_management_lesotho"), name="loan_management_lesotho"),
    path("loan-management-system-sierra-leone/", views.SolutionPageView.as_view(page_key="loan_management_sierra_leone"), name="loan_management_sierra_leone"),
    path("loan-management-system-namibia/", views.SolutionPageView.as_view(page_key="loan_management_namibia"), name="loan_management_namibia"),
    path("loan-management-system-kenya/", views.SolutionPageView.as_view(page_key="loan_management_kenya"), name="loan_management_kenya"),
    path("loan-management-system-nairobi/", views.SolutionPageView.as_view(page_key="loan_management_nairobi"), name="loan_management_nairobi"),
    path("loan-management-system-mombasa/", views.SolutionPageView.as_view(page_key="loan_management_mombasa"), name="loan_management_mombasa"),
    path("loan-management-system-kisumu/", views.SolutionPageView.as_view(page_key="loan_management_kisumu"), name="loan_management_kisumu"),
    path("loan-management-system-nakuru/", views.SolutionPageView.as_view(page_key="loan_management_nakuru"), name="loan_management_nakuru"),
    path("loan-management-system-eldoret/", views.SolutionPageView.as_view(page_key="loan_management_eldoret"), name="loan_management_eldoret"),
    path("loan-management-system-narok/", views.SolutionPageView.as_view(page_key="loan_management_narok"), name="loan_management_narok"),
    path("api/hello/", hello),

]