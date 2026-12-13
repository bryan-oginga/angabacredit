from django.apps import AppConfig


class UssdConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'ussd'
    
    def ready(self):
        pass
        # import ussd.tasks.send_member_registration_sms
        # import ussd.tasks.send_member_activation_sms
        # import ussd.tasks.process_member_registration
        # import ussd.tasks.record_loan_application
        # import ussd.tasks.generate_mini_statement

