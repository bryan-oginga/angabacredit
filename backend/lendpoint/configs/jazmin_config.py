JAZZMIN_SETTINGS = {
    "site_title": "LendPoint Admin",
    "site_header": "LendPoint Dashboard",
    "welcome_sign": "Welcome to LendPoint Admin",
    "copyright": "© 2025 LendPoint",
    "show_ui_builder": True,

    "topmenu_links": [
        {"name": "Home", "url": "/", "permissions": ["auth.view_user"]},
        {"model": "auth.User"},
        {"app": "accounts"},
        {"app": "loan"},  # ✅ Add loans to top menu
    ],

    "order_with_respect_to": [
        "accounts",
        "members",
        "clients",
        "loan",    # ✅ Add loans explicitly
    ],

    "icons": {
        "auth": "fas fa-users-cog",
        "accounts.globaluser": "fas fa-user",
        "clients.client": "fas fa-building",
        "loan.loanapplication": "fas fa-hand-holding-usd",  # ✅ Loan icon
        "loan.loanproduct": "fas fa-piggy-bank",
    },
}
