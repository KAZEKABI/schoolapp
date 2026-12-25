from django import forms
from django.contrib import admin

from .forms import AcademicYearManagementForm, ClassroomForm, SubjectManagementForm, TermManagementForm
from .models import AcademicYear, Classroom, Exam, ExamResult, Guardian, SchoolEvent, Staff, Student, Subject, Term, staff_role_choice_groups


@admin.register(Staff)
class StaffAdmin(admin.ModelAdmin):
    class StaffAdminForm(forms.ModelForm):
        class Meta:
            model = Staff
            fields = '__all__'
            help_texts = {
                'email': 'For staff portal access, link a Django user account or ask the staff member to sign up.',
            }

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.fields['role'].choices = staff_role_choice_groups()

    form = StaffAdminForm
    list_display = ('first_name', 'last_name', 'staff_category', 'role', 'user', 'email', 'phone_number', 'is_active')
    list_filter = ('role', 'is_active')
    search_fields = ('first_name', 'last_name', 'email', 'phone_number')


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    form = SubjectManagementForm
    list_display = ('name', 'code', 'level', 'category')
    list_filter = ('level', 'category')
    search_fields = ('name', 'code')


@admin.register(Classroom)
class ClassroomAdmin(admin.ModelAdmin):
    form = ClassroomForm
    list_display = ('name', 'stream', 'academic_year')
    list_filter = ('academic_year',)
    search_fields = ('name', 'stream')


class StudentAdminForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['academic_year'].required = True
        level = self.data.get(self.add_prefix('level')) or self.instance.level
        classroom_id = self.data.get(self.add_prefix('classroom')) or self.instance.classroom_id
        try:
            classroom = Classroom.objects.filter(pk=classroom_id).first() if classroom_id else None
        except (TypeError, ValueError):
            classroom = None
        if classroom and classroom.name in {'S5', 'S6'}:
            level = Subject.Level.A_LEVEL
            self.fields['level'].initial = level
            self.fields['level'].disabled = True
        subjects_field = self.fields['subjects']
        if isinstance(subjects_field, forms.ModelMultipleChoiceField):
            subjects = Subject.objects.filter(level=level)
            if level == Subject.Level.A_LEVEL:
                subjects_field.initial = subjects
                subjects_field.disabled = True
                subjects_field.help_text = 'All A-Level subjects are compulsory and assigned automatically.'
            subjects_field.queryset = subjects

    def clean(self):
        cleaned_data = super().clean()
        subjects = cleaned_data.get('subjects')
        level = cleaned_data.get('level')
        classroom = cleaned_data.get('classroom')
        is_junior_class = classroom is not None and classroom.name in {'S1', 'S2'}
        if is_junior_class and level != Subject.Level.O_LEVEL:
            self.add_error('level', 'Students in S1 and S2 must be O-Level.')
        if subjects is not None:
            if is_junior_class:
                required = set(Subject.objects.filter(
                    classrooms__pk=classroom.pk,
                ).values_list('pk', flat=True))
                selected = set(subjects.values_list('pk', flat=True))
                if selected != required:
                    self.add_error('subjects', 'All subjects offered by this S1/S2 stream are assigned automatically.')
            elif classroom is not None and classroom.name in {'S3', 'S4'}:
                required = set(Subject.objects.filter(
                    level=Subject.Level.O_LEVEL,
                    compulsory_for_s3_s4=True,
                ).values_list('pk', flat=True))
                selected = set(subjects.values_list('pk', flat=True))
                if level != Subject.Level.O_LEVEL:
                    self.add_error('level', 'Students in S3 and S4 must be O-Level.')
                if not required.issubset(selected) or len(selected) != 3:
                    self.add_error('subjects', 'Select all seven compulsory subjects and exactly three optional subjects for S3 and S4.')
            elif level == Subject.Level.A_LEVEL:
                required = set(Subject.objects.filter(
                    level=Subject.Level.A_LEVEL,
                ).values_list('pk', flat=True))
                if selected != required:
                    self.add_error('subjects', 'All A-Level subjects are compulsory.')
            elif subjects.count() != 3:
                self.add_error('subjects', 'Select exactly three subjects.')
            elif any(subject.level != level for subject in subjects):
                self.add_error('subjects', 'All selected subjects must match the student level.')
        return cleaned_data


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    form = StudentAdminForm
    list_display = ('admission_number', 'first_name', 'last_name', 'level', 'classroom', 'academic_year', 'is_active')
    list_filter = ('level', 'classroom', 'academic_year', 'is_active')
    search_fields = ('admission_number', 'first_name', 'last_name')
    filter_horizontal = ('subjects',)


@admin.register(Guardian)
class GuardianAdmin(admin.ModelAdmin):
    class GuardianAdminForm(forms.ModelForm):
        class Meta:
            model = Guardian
            fields = '__all__'
            help_texts = {
                'email': 'For parent portal access, create a Django user account with this same email address.',
                'students': 'Add or remove students linked to this parent or guardian.',
            }

    form = GuardianAdminForm
    list_display = ('first_name', 'last_name', 'relationship', 'phone_number')
    list_filter = ()
    search_fields = ('first_name', 'last_name', 'email', 'phone_number')


@admin.register(Term)
class TermAdmin(admin.ModelAdmin):
    form = TermManagementForm
    list_display = ('name', 'academic_year', 'opening_date', 'closing_date', 'status')
    list_filter = ('academic_year',)
    search_fields = ('name',)


@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    form = AcademicYearManagementForm
    list_display = ('name', 'start_date', 'end_date', 'status')
    list_filter = ('start_date', 'end_date')
    search_fields = ('name',)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        form.save_terms(obj)


class ExamAdminForm(forms.ModelForm):
    class Meta:
        model = Exam
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        classroom_id = self.data.get(self.add_prefix('classroom')) or self.instance.classroom_id
        try:
            classroom = Classroom.objects.filter(pk=classroom_id).first() if classroom_id else None
        except (TypeError, ValueError):
            classroom = None
        if classroom and classroom.name in {'S1', 'S2'}:
            subject_field = self.fields['subject']
            if isinstance(subject_field, forms.ModelChoiceField):
                subject_field.queryset = Subject.objects.filter(
                    level=Subject.Level.O_LEVEL,
                )
        elif classroom and classroom.name in {'S3', 'S4'}:
            subject_field = self.fields['subject']
            if isinstance(subject_field, forms.ModelChoiceField):
                subject_field.queryset = Subject.objects.filter(
                    level=Subject.Level.O_LEVEL,
                )


@admin.register(Exam)
class ExamAdmin(admin.ModelAdmin):
    form = ExamAdminForm
    list_display = ('classroom', 'term', 'subject', 'exam_type')
    list_filter = ('exam_type', 'term__academic_year', 'term', 'classroom')
    search_fields = ('subject__name', 'classroom__name', 'term__name')


class ExamResultAdminForm(forms.ModelForm):
    class Meta:
        model = ExamResult
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        exam_id = self.data.get(self.add_prefix('exam'))
        try:
            exam = Exam.objects.filter(pk=exam_id).first() if exam_id else None
        except (TypeError, ValueError):
            exam = None
        if not exam and self.instance.pk:
            exam = self.instance.exam

        if exam and exam.classroom.name in {'S1', 'S2'}:
            self.fields['paper_number'].widget.attrs['max'] = 1

        subject_field = self.fields['subject']
        if isinstance(subject_field, forms.ModelChoiceField):
            student_id = self.data.get(self.add_prefix('student')) or self.instance.student_id
            try:
                student = Student.objects.filter(pk=student_id).first() if student_id else None
            except (TypeError, ValueError):
                student = None
            subjects = Subject.objects.filter(pk=exam.subject_id) if exam else Subject.objects.none()
            subject_field.queryset = subjects.filter(students=student) if student else subjects


@admin.register(ExamResult)
class ExamResultAdmin(admin.ModelAdmin):
    form = ExamResultAdminForm
    list_display = ('student', 'subject', 'exam', 'paper_number', 'marks_obtained', 'max_marks', 'percentage')
    list_filter = ('exam__term__academic_year', 'exam__term', 'exam__classroom', 'subject')
    search_fields = ('student__admission_number', 'student__first_name', 'student__last_name', 'subject__name', 'exam__title')

    @admin.display(description='Percentage')
    def percentage(self, result):
        return f'{result.percentage:.2f}%'


@admin.register(SchoolEvent)
class SchoolEventAdmin(admin.ModelAdmin):
    list_display = ('title', 'event_type', 'start_date', 'end_date', 'is_public')
    list_filter = ('event_type', 'is_public')
    search_fields = ('title', 'description', 'venue')
