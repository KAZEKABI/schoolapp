from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Staff


@admin.register(Staff)
class StaffAdmin(UserAdmin):
    list_display = (
        'username',
        'first_name',
        'last_name',
        'category',
        'role',
        'email',
        'phone_number',
        'is_active',
    )
    list_filter = ('category', 'role', 'is_active', 'is_staff')
    search_fields = ('username', 'first_name', 'last_name', 'email', 'phone_number')
    fieldsets = UserAdmin.fieldsets + (
        ('Staff details', {'fields': ('phone_number', 'address', 'category', 'role')}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ('Staff details', {'fields': ('first_name', 'last_name', 'email', 'phone_number', 'address', 'category', 'role')}),
    )
