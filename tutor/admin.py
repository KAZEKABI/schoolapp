from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Guardian, GuardianStudent, Staff, Student


class ContactUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ('Contact details', {'fields': ('phone_number', 'address')}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ('Contact details', {'fields': ('phone_number', 'address')}),
    )


@admin.register(Staff)
class StaffAdmin(ContactUserAdmin):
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
    fieldsets = ContactUserAdmin.fieldsets + (
        ('Staff details', {'fields': ('category', 'role')}),
    )
    add_fieldsets = ContactUserAdmin.add_fieldsets + (
        ('Staff details', {'fields': ('category', 'role')}),
    )


class GuardianStudentInline(admin.TabularInline):
    model = GuardianStudent
    extra = 1


@admin.register(Guardian)
class GuardianAdmin(ContactUserAdmin):
    inlines = (GuardianStudentInline,)
    list_display = ('username', 'first_name', 'last_name', 'email', 'phone_number', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('username', 'first_name', 'last_name', 'email', 'phone_number')


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ('admission_number', 'first_name', 'last_name', 'gender', 'is_active')
    list_filter = ('gender', 'is_active')
    search_fields = ('admission_number', 'first_name', 'last_name')
