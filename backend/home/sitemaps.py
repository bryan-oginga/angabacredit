from django.contrib.sitemaps import Sitemap
from django.urls import reverse


class StaticViewSitemap(Sitemap):
    priority = 0.5
    changefreq = "monthly"
    protocol = "https"

    def get_domain(self, site=None):
        return "www.lendpoint.africa"

    # (url name, priority, changefreq) — home and the blog index are the
    # highest-value crawl entry points and change most often.
    pages = {
        "home:home": (1.0, "weekly"),
        "home:features": (0.9, "monthly"),
        "home:pricing": (0.9, "monthly"),
        "home:sacco_loan_management": (0.9, "monthly"),
        "home:microfinance_software": (0.9, "monthly"),
        "home:digital_lending_software": (0.9, "monthly"),
        "home:mpesa_loan_management": (0.9, "monthly"),
        "home:loan_tracking_software": (0.8, "monthly"),
        "home:loan_repayment_software": (0.8, "monthly"),
        "home:loan_management_kenya": (0.9, "monthly"),
        "home:loan_management_botswana": (0.7, "monthly"),
        "home:loan_management_south_africa": (0.7, "monthly"),
        "home:loan_management_cameroon": (0.7, "monthly"),
        "home:loan_management_malawi": (0.7, "monthly"),
        "home:loan_management_ethiopia": (0.7, "monthly"),
        "home:loan_management_namibia": (0.7, "monthly"),
        "home:loan_management_zimbabwe": (0.7, "monthly"),
        "home:loan_management_lesotho": (0.7, "monthly"),
        "home:loan_management_sierra_leone": (0.7, "monthly"),
        "home:loan_management_software": (0.9, "monthly"),
        "home:loan_management_africa": (0.8, "monthly"),
        "home:loan_management_uganda": (0.7, "monthly"),
        "home:loan_management_tanzania": (0.7, "monthly"),
        "home:loan_management_rwanda": (0.7, "monthly"),
        "home:loan_management_zambia": (0.7, "monthly"),
        "home:loan_management_nigeria": (0.7, "monthly"),
        "home:loan_management_ghana": (0.7, "monthly"),
        "home:loan_management_nairobi": (0.7, "monthly"),
        "home:loan_management_mombasa": (0.7, "monthly"),
        "home:loan_management_kisumu": (0.7, "monthly"),
        "home:loan_management_nakuru": (0.7, "monthly"),
        "home:loan_management_eldoret": (0.7, "monthly"),
        "home:loan_management_narok": (0.7, "monthly"),
        "home:about": (0.8, "monthly"),
        "home:trial_registration": (0.7, "monthly"),
        "home:contact": (0.6, "monthly"),
        "home:services": (0.6, "monthly"),
        "home:faq": (0.5, "monthly"),
        "home:security": (0.5, "monthly"),
        "home:resources": (0.8, "weekly"),
        "home:support": (0.3, "monthly"),
        "home:privacy": (0.2, "monthly"),
        "home:terms": (0.2, "monthly"),
        "home:delete_account": (0.2, "monthly"),
        "home:mobile_app": (0.3, "monthly"),
        "blog:list": (0.8, "weekly"),
    }

    def items(self):
        return list(self.pages.keys())

    def location(self, item):
        return reverse(item)

    def priority(self, item):
        return self.pages[item][0]

    def changefreq(self, item):
        return self.pages[item][1]
