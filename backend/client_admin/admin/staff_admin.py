# from staff.models import Staff
# from django.contrib import admin
# from django.utils.translation import gettext_lazy as _

# @admin.register(Staff)
# class StaffAdmin(admin.ModelAdmin):
#     list_display = ('email',  'employee_id', )
#     search_fields = ('first_name', 'last_name', 'employee_id')
#     # ordering = ('-date_hired',)
#     fieldsets = (
#         (None, {
#             'fields': ('first_name', 'last_name', 'phone_number')
#         }),
       
#         # (_('Important dates'), {
#         #     'fields': ('date_hired',)
#         # }),
#     )
#     readonly_fields = ('employee_id',)