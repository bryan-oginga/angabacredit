import os
from pathlib import Path

SETTINGS_DIR = Path(__file__).resolve().parent        # backend/settings
BASE_PROJECT_DIR = SETTINGS_DIR.parent.parent         # lendpoint/
LOG_DIR = BASE_PROJECT_DIR / "logs"                   # lendpoint/logs

os.makedirs(LOG_DIR, exist_ok=True)  # Ensure logs folder exists at runtime

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,

    # --- Formatters ---
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname} {message}',
            'style': '{',
        },
        'ussd_format': {
            'format': '[{asctime}] {levelname} USSD: {message}',
            'style': '{',
        },
    },

    # --- Handlers ---
    'handlers': {
        # General Django log
        'file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'django.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 5,
            'formatter': 'verbose',
        },

        # Console logs (for dev)
        'console': {
            'level': 'DEBUG',
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },

        # USSD logs
        'ussd_file': {
            'level': 'DEBUG',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'ussd_debug.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 5,
            'formatter': 'ussd_format',
        },

        # Payment logs
        'payments_file': {
            'level': 'INFO',
            'class': 'logging.FileHandler',
            'filename': str(LOG_DIR / 'payments.log'),
            'formatter': 'verbose',
        },

        # Client onboarding logs
        'client_onboarding_file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'client_onboarding.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
        },

        # Disbursement logs
        'loan_disbursement_file': {
            'level': 'INFO',
            'class': 'logging.FileHandler',
            'filename': str(LOG_DIR / 'disbursement.log'),
            'formatter': 'verbose',
        },
        
        'loan_approval_file':{
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'loan_approval.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
            
        },
        
        'accounts_password_file':{
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'accounts_password.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
            
        },
        
        'record_statement_file':{
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'record_statement.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
            
        },

        'configure_settings_file':{
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'configure_settings.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
            
        },
        
        # Member registration logs
        'member_registration_file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'member_registration.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
        },
         # Member registration logs
        'tenant_mpesa_file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'tenant_mpesa.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
        },
        
        'mpesa_disbursement_callback_file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'disbursement_callback.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
        },
         
        'loan_schedule_update_file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'update_loan_schedule.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
        },

         'notifications_file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'notifications.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
        },
        
        'mpesa_repayment_callback_file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'repayment_callback.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
        },
        'member_statements_file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'member_statements.log'),
            'maxBytes': 1024 * 1024,
            'backupCount': 3,
            'formatter': 'verbose',
        },

         
    },  

    # --- Loggers ---
    'loggers': {
        
        'django': {
            'handlers': ['file', 'console'],
            'level': 'INFO',
            'propagate': True,
        },
        
        'django.request': {
            'handlers': ['file'],
            'level': 'INFO',
            'propagate': False,
        },

        # App-specific loggers
        'ussd': {
            'handlers': ['ussd_file', 'console'],
            'level': 'DEBUG',
            'propagate': False,
        },
        
        'accounts': {
            'handlers': ['ussd_file', 'console', 'member_registration_file','accounts_password_file'],
            'level': 'DEBUG',
            'propagate': False,
        },

        'settings': {
            'handlers': ['configure_settings_file', 'console'],
            'level': 'DEBUG',
            'propagate': False,
        },
        
        'members': {
            'handlers': ['ussd_file', 'console', 'member_registration_file'],
            'level': 'DEBUG',
            'propagate': False,
        },
        
        'registration': {
            'handlers': ['ussd_file', 'console'],
            'level': 'DEBUG',
            'propagate': False,
        },
        
        'integrations': {
            'handlers': ['tenant_mpesa_file', 'console'],
            'level': 'DEBUG',
            'propagate': False,
        },
        
        'loans.approval_service': {
            'handlers': ['loan_approval_file', 'console'],
            'level': 'DEBUG',
            'propagate': False,
        },

        # Everything else under notifications (dispatcher, email_service…):
        # delivery results — and in dev the "[DEV EMAIL/SMS — not sent]"
        # lines carrying codes and passwords — show in docker logs.
        'notifications': {
            'handlers': ['notifications_file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
        'notifications.sms_service': {
            'handlers': ['notifications_file', 'console'],
            'level': 'DEBUG',
            'propagate': False,
        },
        
        'integrations.disbursement_callback': {
            'handlers': ['mpesa_disbursement_callback_file', 'console'],
            'level': 'DEBUG',
            'propagate': False,
        },

         
        'integrations.repayment_callback': {
            'handlers': ['mpesa_repayment_callback_file', 'console'],
            'level': 'DEBUG',
            'propagate': False,
        },
        
        'finance.record_statement': {
            'handlers': ['record_statement_file', 'console'],
            'level': 'DEBUG',
            'propagate': False,
        },

        'payments': {
            'handlers': ['payments_file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
        
        'loans.disbursement_service': {
            'handlers': ['loan_disbursement_file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
        
        'loans.update_loan_schedule': {
            'handlers': ['loan_schedule_update_file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },

        'portal.statements': {
            'handlers': ['member_statements_file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
        
        'clients': {
            'handlers': ['client_onboarding_file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },

    },

    # Root logger
    'root': {
        'handlers': ['file'],
        'level': 'INFO',
    },
}
