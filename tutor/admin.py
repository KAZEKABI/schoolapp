from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import AcademicYear, Classroom, Exam, ExamResult, Guardian, Staff, Student, Subject, Term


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


@admin.register(Guardian)
class GuardianAdmin(ContactUserAdmin):
    list_display = ('username', 'first_name', 'last_name', 'relationship', 'email', 'phone_number', 'is_active')
    list_filter = ('relationship', 'is_active')
    search_fields = ('username', 'first_name', 'last_name', 'email', 'phone_number')


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ('first_name', 'last_name', 'gender', 'guardian', 'classroom', 'is_active')
    list_filter = ('gender', 'classroom', 'is_active')
    search_fields = ('first_name', 'last_name', 'guardian__username', 'guardian__email')
    filter_horizontal = ('subjects',)


@admin.register(Classroom)
class ClassroomAdmin(admin.ModelAdmin):
    list_display = ('name', 'stream', 'academic_year', 'term', 'class_teacher')
    list_filter = ('academic_year', 'term')
    search_fields = ('name', 'stream', 'class_teacher__first_name', 'class_teacher__last_name')


@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    list_display = ('name', 'start_date', 'end_date', 'status')
    list_filter = ('status',)
    search_fields = ('name',)


@admin.register(Term)
class TermAdmin(admin.ModelAdmin):
    list_display = ('name', 'academic_year', 'start_date', 'end_date', 'status')
    list_filter = ('academic_year', 'status')
    search_fields = ('name', 'academic_year__name')


@admin.register(Exam)
class ExamAdmin(admin.ModelAdmin):
    list_display = ('name', 'exam_type', 'academic_year', 'term', 'classroom')
    list_filter = ('exam_type', 'academic_year', 'term', 'classroom')
    search_fields = ('name', 'classroom__name', 'classroom__stream')


@admin.register(ExamResult)
class ExamResultAdmin(admin.ModelAdmin):
    list_display = (
        'exam', 'student', 'subject', 'mid_term_marks', 'end_term_marks', 'average_marks',
        'average_credit', 'average_mark_points', 'mid_term_points', 'end_term_points', 'average_points',
    )
    list_filter = ('exam__exam_type', 'exam__term', 'exam__classroom', 'subject')
    search_fields = ('student__first_name', 'student__last_name', 'subject__name', 'exam__name')


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'level', 'teacher')
    list_filter = ('level',)
    search_fields = ('name', 'code', 'teacher__username', 'teacher__first_name', 'teacher__last_name')
