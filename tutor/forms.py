from decimal import Decimal
from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    AcademicYear,
    Classroom,
    Exam,
    Guardian,
    Staff,
    Student,
    Subject,
    Term,
    TEACHING_STAFF_ROLES,
    staff_role_choice_groups,
)


class StaffNameChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, staff):
        return staff.full_name()


class StaffSignupForm(forms.Form):
    full_name = StaffNameChoiceField(
        label='Full name',
        queryset=Staff.objects.none(),
        empty_label='Choose your name',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'username'}),
    )
    password = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}),
    )
    password_confirm = forms.CharField(
        label='Confirm password',
        strip=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['full_name'].queryset = Staff.objects.filter(
            role__in=TEACHING_STAFF_ROLES,
            is_active=True,
        ).order_by('first_name', 'last_name')

    def clean_username(self):
        username = self.cleaned_data['username']
        User = get_user_model()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('An account with this username already exists.')
        return username

    def clean(self):
        cleaned_data = super().clean()
        staff = cleaned_data.get('full_name')
        if staff is not None:
            if staff.role not in TEACHING_STAFF_ROLES:
                self.add_error('full_name', 'Only teaching staff can create a staff portal account.')
            elif not staff.email:
                self.add_error('full_name', 'Ask school management to add an email address to your staff profile before signing up.')
            elif staff.user_id or get_user_model().objects.filter(email__iexact=staff.email).exists():
                self.add_error('full_name', 'An account already exists for this staff profile. Please sign in instead.')
        password = cleaned_data.get('password')
        password_confirm = cleaned_data.get('password_confirm')
        if password and password_confirm and password != password_confirm:
            self.add_error('password_confirm', 'The passwords do not match.')
        if password and not self.errors:
            User = get_user_model()
            candidate = User(
                username=cleaned_data.get('username', ''),
                email=cleaned_data['full_name'].email if cleaned_data.get('full_name') else '',
            )
            try:
                validate_password(password, user=candidate)
            except ValidationError as error:
                self.add_error('password', error)
        return cleaned_data


class StaffIdentifierForm(forms.Form):
    identifier = forms.CharField(
        label='Email address or phone number',
        widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'username'}),
    )


class StaffCredentialsForm(forms.Form):
    username = forms.CharField(max_length=150, widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'username'}))
    password = forms.CharField(strip=False, widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'current-password'}))


class FirstStaffPasswordForm(forms.Form):
    username = forms.CharField(max_length=150, widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'username'}))
    password = forms.CharField(strip=False, widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}))
    password_confirm = forms.CharField(label='Confirm password', strip=False, widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}))

    def clean_username(self):
        username = self.cleaned_data['username']
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('That username is already in use.')
        return username

    def clean(self):
        data = super().clean()
        if data.get('password') and data.get('password_confirm') and data['password'] != data['password_confirm']:
            self.add_error('password_confirm', 'The passwords do not match.')
        if data.get('password') and not self.errors:
            try:
                validate_password(data['password'])
            except ValidationError as error:
                self.add_error('password', error)
        return data


STAFF_ROLE_OPTIONS_BY_CATEGORY = {
    'teaching': [
        (Staff.Role.TEACHER, 'Teacher'),
        (Staff.Role.DEPUTY_HEADTEACHER, 'Deputy Headteacher'),
        (Staff.Role.DIRECTOR_OF_STUDIES, 'Director of Studies'),
        (Staff.Role.HEAD_OF_DEPARTMENT, 'Head of Department'),
        (Staff.Role.CLASS_TEACHER, 'Class Teacher'),
        (Staff.Role.LIBRARIAN, 'Librarian'),
        (Staff.Role.LABORATORY_ATTENDANT, 'Laboratory Attendant'),
    ],
    'non_teaching': [
        (Staff.Role.CATERER, 'Caterer'),
        (Staff.Role.SECURITY_GUARD, 'Security Guard'),
        (Staff.Role.CLEANER, 'Cleaner'),
        (Staff.Role.BURSAR, 'Bursar'),
        (Staff.Role.NURSE, 'Nurse'),
        (Staff.Role.DRIVER, 'Driver'),
    ],
}


class StaffCategoryForm(forms.Form):
    CATEGORY_CHOICES = (
        ('teaching', 'Teaching Staff'),
        ('non_teaching', 'Non-Teaching Staff'),
    )

    staff_category = forms.ChoiceField(
        label='Staff category',
        choices=CATEGORY_CHOICES,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )


class StaffRoleForm(forms.Form):
    role = forms.ChoiceField(
        label='Staff role',
        choices=(),
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )

    def __init__(self, *args, category, roles=None, **kwargs):
        super().__init__(*args, **kwargs)
        choices = STAFF_ROLE_OPTIONS_BY_CATEGORY[category]
        if roles is not None:
            labels = dict(Staff.Role.choices)
            choices = [(role, labels[role]) for role in roles]
        self.fields['role'].choices = choices


class TeacherSubjectsForm(forms.Form):
    subjects = forms.ModelMultipleChoiceField(
        label='Subjects',
        queryset=Subject.objects.none(),
        widget=forms.SelectMultiple(attrs={'class': 'form-select', 'size': 8}),
        help_text='Choose one or two subjects for this staff member.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['subjects'].queryset = Subject.objects.filter(teacher__isnull=True).order_by('level', 'name')

    def clean_subjects(self):
        subjects = self.cleaned_data['subjects']
        if subjects.count() > 2:
            raise forms.ValidationError('A teacher can be assigned no more than two subjects.')
        return subjects


class ClassTeacherAssignmentForm(TeacherSubjectsForm):
    classroom = forms.ModelChoiceField(
        label='Class',
        queryset=Classroom.objects.all(),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(['classroom', 'subjects'])


class StaffDetailsForm(forms.ModelForm):
    phone_number = forms.CharField(
        label='Phone number',
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'tel'}),
    )

    def __init__(self, *args, actor=None, **kwargs):
        self.actor = actor
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip()
        if not email:
            return email
        existing_staff = Staff.objects.filter(email__iexact=email)
        if self.instance.pk:
            existing_staff = existing_staff.exclude(pk=self.instance.pk)
        if existing_staff.exists():
            raise forms.ValidationError('A staff member with this email already exists.')
        return email

    def clean(self):
        cleaned_data = super().clean()
        actor = self.actor
        if actor is None or actor.role != Staff.Role.DEPUTY_HEADTEACHER:
            return cleaned_data

        same_name = (
            (cleaned_data.get('first_name') or '').strip().casefold() == actor.first_name.strip().casefold()
            and (cleaned_data.get('last_name') or '').strip().casefold() == actor.last_name.strip().casefold()
        )
        email = (cleaned_data.get('email') or '').strip().casefold()
        phone = ''.join(char for char in (cleaned_data.get('phone_number') or '') if char.isdigit())
        same_contact = (
            bool(email and actor.email and email == actor.email.strip().casefold())
            or bool(phone and actor.phone_number and phone == ''.join(char for char in actor.phone_number if char.isdigit()))
        )
        if same_name and same_contact:
            raise forms.ValidationError('You cannot add yourself as another staff member.')
        return cleaned_data

    class Meta:
        model = Staff
        fields = ('first_name', 'last_name', 'email', 'phone_number')
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'given-name'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'family-name'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'autocomplete': 'email'}),
        }

class StaffManagementForm(forms.ModelForm):
    class Meta:
        model = Staff
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['role'].choices = staff_role_choice_groups()


class SubjectManagementForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ('name', 'code', 'level', 'category')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'code': forms.TextInput(attrs={'class': 'form-control'}),
            'level': forms.Select(attrs={'class': 'form-select'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
        }


class AcademicYearDateValidationMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        minimum_date = timezone.localdate().isoformat()
        for field_name in ('start_date', 'end_date'):
            self.fields[field_name].widget.attrs['min'] = minimum_date

    def _clean_academic_year_date(self, field_name):
        value = self.cleaned_data[field_name]
        if value < timezone.localdate():
            raise ValidationError('Past dates are not allowed.')
        existing_years = AcademicYear.objects.filter(**{field_name: value})
        if self.instance.pk:
            existing_years = existing_years.exclude(pk=self.instance.pk)
        if existing_years.exists():
            label = 'start' if field_name == 'start_date' else 'end'
            raise ValidationError(f'Another academic year already uses this {label} date.')
        return value

    def clean_start_date(self):
        return self._clean_academic_year_date('start_date')

    def clean_end_date(self):
        return self._clean_academic_year_date('end_date')


class AcademicYearWizardForm(AcademicYearDateValidationMixin, forms.ModelForm):
    class Meta:
        model = AcademicYear
        fields = ('name', 'start_date', 'end_date', 'is_current')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'start_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'end_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        }

    def save(self, commit=True):
        academic_year = super().save(commit=commit)
        if commit and academic_year.is_current:
            AcademicYear.objects.exclude(pk=academic_year.pk).update(is_current=False)
        return academic_year


class AcademicTermDatesForm(forms.Form):
    opening_date = forms.DateField(
        label='Opening date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    closing_date = forms.DateField(
        label='Closing date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )

    def __init__(self, *args, term_number, year_start, year_end, previous_closing_date=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.term_number = term_number
        self.year_start = year_start
        self.year_end = year_end
        self.previous_closing_date = previous_closing_date
        today = timezone.localdate()
        opening_minimum = max(today, year_start)
        if previous_closing_date:
            opening_minimum = max(opening_minimum, previous_closing_date + timedelta(days=1))
        closing_minimum = max(today, year_start)
        self.fields['opening_date'].widget.attrs.update({
            'min': opening_minimum.isoformat(),
            'max': year_end.isoformat(),
        })
        self.fields['closing_date'].widget.attrs.update({
            'min': closing_minimum.isoformat(),
            'max': year_end.isoformat(),
        })
        if term_number == 1:
            self.initial['opening_date'] = year_start
            self.fields['opening_date'].disabled = True
            self.fields['opening_date'].help_text = 'Automatically set to the academic-year start date.'
        if term_number == 3:
            self.initial['closing_date'] = year_end
            self.fields['closing_date'].disabled = True
            self.fields['closing_date'].help_text = 'Automatically set to the academic-year end date.'

    def clean(self):
        cleaned_data = super().clean()
        opening_date = cleaned_data.get('opening_date')
        closing_date = cleaned_data.get('closing_date')
        if opening_date is None or closing_date is None:
            return cleaned_data
        today = timezone.localdate()
        if opening_date < today:
            self.add_error('opening_date', 'Past dates are not allowed.')
        if closing_date < today:
            self.add_error('closing_date', 'Past dates are not allowed.')
        if opening_date > closing_date:
            self.add_error('closing_date', 'The closing date must be on or after the opening date.')
        if opening_date < self.year_start:
            self.add_error('opening_date', 'A term must start within the academic year.')
        if closing_date > self.year_end:
            self.add_error('closing_date', 'A term must end within the academic year.')
        if self.previous_closing_date and opening_date <= self.previous_closing_date:
            self.add_error('opening_date', 'Each term must start after the previous term ends.')
        return cleaned_data


class AcademicYearManagementForm(AcademicYearDateValidationMixin, forms.ModelForm):
    term_1_opening_date = forms.DateField(
        label='Term 1 opening date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    term_1_closing_date = forms.DateField(
        label='Term 1 closing date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    term_2_opening_date = forms.DateField(
        label='Term 2 opening date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    term_2_closing_date = forms.DateField(
        label='Term 2 closing date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    term_3_opening_date = forms.DateField(
        label='Term 3 opening date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    term_3_closing_date = forms.DateField(
        label='Term 3 closing date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )

    class Meta:
        model = AcademicYear
        fields = ('name', 'start_date', 'end_date', 'is_current')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'start_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'end_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        minimum_date = timezone.localdate().isoformat()
        for term_number in range(1, 4):
            for date_part in ('opening_date', 'closing_date'):
                self.fields[f'term_{term_number}_{date_part}'].widget.attrs['min'] = minimum_date
        if self.instance.pk:
            terms_by_name = {}
            for term in self.instance.terms.all():
                terms_by_name[term.name.split(' - ', 1)[0]] = term
            for term_number in range(1, 4):
                term = terms_by_name.get(f'Term {term_number}')
                if term is not None:
                    self.initial[f'term_{term_number}_opening_date'] = term.opening_date
                    self.initial[f'term_{term_number}_closing_date'] = term.closing_date

    def clean(self):
        cleaned_data = super().clean()
        year_start = cleaned_data.get('start_date')
        year_end = cleaned_data.get('end_date')
        today = timezone.localdate()
        previous_closing_date = None

        for term_number in range(1, 4):
            opening_field = f'term_{term_number}_opening_date'
            closing_field = f'term_{term_number}_closing_date'
            opening_date = cleaned_data.get(opening_field)
            closing_date = cleaned_data.get(closing_field)
            if opening_date is None or closing_date is None:
                continue
            if opening_date < today:
                self.add_error(opening_field, 'Past dates are not allowed.')
            if closing_date < today:
                self.add_error(closing_field, 'Past dates are not allowed.')
            if opening_date > closing_date:
                self.add_error(closing_field, 'The closing date must be on or after the opening date.')
            if year_start and opening_date < year_start:
                self.add_error(opening_field, 'A term must start within the academic year.')
            if year_end and closing_date > year_end:
                self.add_error(closing_field, 'A term must end within the academic year.')
            if previous_closing_date and opening_date <= previous_closing_date:
                self.add_error(opening_field, 'Each term must start after the previous term ends.')
            previous_closing_date = closing_date

        return cleaned_data

    def save(self, commit=True):
        academic_year = super().save(commit=commit)
        if commit:
            if academic_year.is_current:
                AcademicYear.objects.exclude(pk=academic_year.pk).update(is_current=False)
            self.save_terms(academic_year)
        return academic_year

    def save_terms(self, academic_year):
        for term_number in range(1, 4):
            term_name = f'Term {term_number} - {academic_year.name}'
            term = academic_year.terms.filter(name__startswith=f'Term {term_number}').first()
            if term is None:
                term = Term(academic_year=academic_year)
            term.name = term_name
            term.opening_date = self.cleaned_data[f'term_{term_number}_opening_date']
            term.closing_date = self.cleaned_data[f'term_{term_number}_closing_date']
            term.save()


class TermManagementForm(forms.ModelForm):
    class Meta:
        model = Term
        fields = ('academic_year', 'name', 'opening_date', 'closing_date', 'is_current')
        widgets = {
            'academic_year': forms.Select(attrs={'class': 'form-select'}),
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'opening_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'closing_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        minimum_date = timezone.localdate().isoformat()
        self.fields['opening_date'].widget.attrs['min'] = minimum_date
        self.fields['closing_date'].widget.attrs['min'] = minimum_date

    def clean(self):
        cleaned_data = super().clean()
        today = timezone.localdate()
        for field_name in ('opening_date', 'closing_date'):
            value = cleaned_data.get(field_name)
            if value and value < today:
                self.add_error(field_name, 'Past dates are not allowed.')
        return cleaned_data

    def save(self, commit=True):
        previous_year_name = None
        if self.instance.pk and self.instance.academic_year_id:
            previous_year_name = self.instance.academic_year.name
        term = super().save(commit=False)
        term_name = term.name.strip()
        current_suffix = f' - {term.academic_year.name}'
        if not term_name.endswith(current_suffix):
            previous_suffix = f' - {previous_year_name}' if previous_year_name else ''
            if previous_suffix and term_name.endswith(previous_suffix):
                term_name = term_name[:-len(previous_suffix)]
            term.name = f'{term_name}{current_suffix}'
        if commit:
            term.save()
            if term.is_current:
                Term.objects.exclude(pk=term.pk).update(is_current=False)
            self.save_m2m()
        return term


class ExamManagementForm(forms.ModelForm):
    class Meta:
        model = Exam
        fields = ('classroom', 'term', 'subject', 'exam_type')
        widgets = {
            'classroom': forms.Select(attrs={'class': 'form-select'}),
            'term': forms.Select(attrs={'class': 'form-select'}),
            'subject': forms.Select(attrs={'class': 'form-select'}),
            'exam_type': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        classroom_id = self.data.get(self.add_prefix('classroom')) or self.instance.classroom_id
        classroom = Classroom.objects.filter(pk=classroom_id).first() if classroom_id else None
        if classroom and classroom.name in {'S1', 'S2', 'S3', 'S4'}:
            self.fields['subject'].queryset = Subject.objects.filter(level=Subject.Level.O_LEVEL)
        elif classroom and classroom.name in {'S5', 'S6'}:
            self.fields['subject'].queryset = Subject.objects.filter(level=Subject.Level.A_LEVEL)

    def clean(self):
        cleaned_data = super().clean()
        classroom = cleaned_data.get('classroom')
        term = cleaned_data.get('term')
        subject = cleaned_data.get('subject')
        exam_type = cleaned_data.get('exam_type')
        if classroom and term and subject and exam_type:
            duplicate_exams = Exam.objects.filter(
                classroom=classroom,
                term=term,
                subject=subject,
                exam_type=exam_type,
            )
            if self.instance.pk:
                duplicate_exams = duplicate_exams.exclude(pk=self.instance.pk)
            if duplicate_exams.exists():
                self.add_error(None, 'This exam already exists. Open it to edit or delete its student results.')
        return cleaned_data


class GuardianForm(forms.ModelForm):
    class Meta:
        model = Guardian
        fields = ('first_name', 'last_name', 'relationship', 'phone_number', 'email', 'address')
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'relationship': forms.TextInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }


class GuardianManagementForm(forms.ModelForm):
    class Meta:
        model = Guardian
        fields = '__all__'
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'relationship': forms.TextInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'students': forms.SelectMultiple(attrs={'class': 'form-select', 'size': 7}),
        }


class ClassroomForm(forms.ModelForm):
    class Meta:
        model = Classroom
        fields = ('name', 'stream', 'academic_year')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'stream': forms.TextInput(attrs={'class': 'form-control'}),
            'academic_year': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['academic_year'].required = True


class StudentForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = (
            'admission_number', 'first_name', 'last_name', 'date_of_birth', 'gender',
            'classroom', 'academic_year', 'level', 'subjects', 'enrollment_date', 'is_active',
        )
        widgets = {
            'admission_number': forms.TextInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'date_of_birth': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'gender': forms.Select(attrs={'class': 'form-select'}),
            'classroom': forms.Select(attrs={'class': 'form-select'}),
            'academic_year': forms.Select(attrs={'class': 'form-select'}),
            'level': forms.Select(attrs={'class': 'form-select'}),
            'subjects': forms.SelectMultiple(attrs={'class': 'form-select', 'size': 8}),
            'enrollment_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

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
        if classroom and classroom.academic_year_id:
            self.fields['academic_year'].queryset = self.fields['academic_year'].queryset.filter(
                pk=classroom.academic_year_id,
            )
            self.fields['academic_year'].initial = classroom.academic_year_id
        if 'subjects' in self.fields:
            if level == Subject.Level.A_LEVEL:
                subjects = Subject.objects.filter(level=Subject.Level.A_LEVEL)
                self.fields['subjects'].queryset = subjects
                self.fields['subjects'].initial = subjects
                self.fields['subjects'].disabled = True
                self.fields['subjects'].help_text = 'All A-Level subjects are compulsory and assigned automatically.'
            else:
                self.fields['subjects'].queryset = Subject.objects.filter(level=Subject.Level.O_LEVEL)

    def clean(self):
        cleaned_data = super().clean()
        subjects = cleaned_data.get('subjects')
        level = cleaned_data.get('level')
        classroom = cleaned_data.get('classroom')
        if subjects is None:
            return cleaned_data
        selected = set(subjects.values_list('pk', flat=True))
        if classroom and classroom.name in {'S1', 'S2'}:
            if level != Subject.Level.O_LEVEL:
                self.add_error('level', 'Students in S1 and S2 must be O-Level.')
            if len(selected) < 3:
                self.add_error('subjects', 'Select at least three subjects.')
        elif classroom and classroom.name in {'S3', 'S4'}:
            required = set(Subject.objects.filter(
                level=Subject.Level.O_LEVEL,
                compulsory_for_s3_s4=True,
            ).values_list('pk', flat=True))
            if level != Subject.Level.O_LEVEL:
                self.add_error('level', 'Students in S3 and S4 must be O-Level.')
            if not required.issubset(selected) or len(selected) < 3:
                self.add_error('subjects', 'Select all compulsory subjects and at least three subjects in total for S3 and S4.')
        elif level == Subject.Level.A_LEVEL:
            required = set(Subject.objects.filter(level=Subject.Level.A_LEVEL).values_list('pk', flat=True))
            if selected != required:
                self.add_error('subjects', 'All A-Level subjects are compulsory.')
        elif len(selected) < 3:
            self.add_error('subjects', 'Select at least three subjects.')
        elif any(subject.level != level for subject in subjects):
            self.add_error('subjects', 'All selected subjects must match the student level.')
        return cleaned_data


class StudentCreationForm(StudentForm):
    class Meta(StudentForm.Meta):
        fields = tuple(field for field in StudentForm.Meta.fields if field != 'subjects')

    def save(self, commit=True):
        student = super().save(commit=commit)
        if commit:
            student.subjects.clear()
        return student


class TeacherExamMarksForm(forms.Form):
    paper_number = forms.ChoiceField(label='Paper', widget=forms.Select(attrs={'class': 'form-select'}))
    max_marks = forms.DecimalField(
        label='Out of',
        min_value=Decimal('0.01'),
        max_digits=6,
        decimal_places=2,
        initial=Decimal('100.00'),
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': '0.01', 'step': '0.01'}),
    )

    def __init__(self, *args, students, paper_choices, existing_results=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.students = students
        existing_results = existing_results or {}
        self.fields['paper_number'].choices = paper_choices
        for student in students:
            result = existing_results.get(student.pk)
            self.fields[f'delete_{student.pk}'] = forms.BooleanField(
                label='Delete saved result',
                required=False,
                widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            )
            self.fields[f'marks_{student.pk}'] = forms.DecimalField(
                label='Marks',
                required=False,
                min_value=Decimal('0'),
                max_digits=6,
                decimal_places=2,
                initial=result.marks_obtained if result else None,
                widget=forms.NumberInput(attrs={
                    'class': 'form-control marks-input',
                    'min': '0',
                    'step': '0.01',
                    'placeholder': 'Enter mark',
                }),
            )
            self.fields[f'remarks_{student.pk}'] = forms.CharField(
                label='Remarks',
                required=False,
                initial=result.remarks if result else '',
                widget=forms.TextInput(attrs={
                    'class': 'form-control',
                    'placeholder': 'Optional note',
                }),
            )

    def clean(self):
        cleaned_data = super().clean()
        max_marks = cleaned_data.get('max_marks')
        if max_marks is not None:
            for student in self.students:
                field_name = f'marks_{student.pk}'
                marks = cleaned_data.get(field_name)
                if marks is not None and marks > max_marks:
                    self.add_error(field_name, f'Marks cannot exceed {max_marks}.')
        return cleaned_data
