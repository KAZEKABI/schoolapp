import calendar
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from functools import wraps

from django import forms
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models.deletion import ProtectedError
from django.http import Http404, HttpResponseNotAllowed
from django.db import transaction
from django.db.models import Count, Prefetch, Q, Value
from django.db.models.functions import Concat
from django.forms import modelform_factory
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.generic import TemplateView

from .forms import (
    AcademicYearManagementForm,
    AcademicYearWizardForm,
    AcademicTermDatesForm,
    ClassroomForm,
    ExamManagementForm,
    GuardianForm,
    GuardianManagementForm,
    StaffCategoryForm,
    StaffCredentialsForm,
    ClassTeacherAssignmentForm,
    StaffDetailsForm,
    FirstStaffPasswordForm,
    StaffIdentifierForm,
    StaffManagementForm,
    StaffRoleForm,
    StaffSignupForm,
    SubjectManagementForm,
    TermManagementForm,
    StudentCreationForm,
    StudentForm,
    TeacherSubjectsForm,
    TeacherExamMarksForm,
)
from .models import AcademicYear, Classroom, Exam, ExamResult, Guardian, NON_TEACHING_STAFF_ROLES, SchoolEvent, Staff, Student, Subject, TEACHING_STAFF_ROLES, Term


def grade_for_percentage(percentage: Decimal) -> str:
    if percentage >= Decimal('80'):
        return 'D1'
    if percentage >= Decimal('60'):
        return 'D2'
    if percentage >= Decimal('45'):
        return 'C1'
    if percentage >= Decimal('39'):
        return 'C2'
    return 'F'


def integer_grade_for_percentage(percentage: Decimal) -> int:
    if percentage >= Decimal('80'):
        return 1
    if percentage >= Decimal('70'):
        return 2
    if percentage >= Decimal('60'):
        return 3
    if percentage >= Decimal('50'):
        return 4
    if percentage >= Decimal('45'):
        return 5
    if percentage >= Decimal('40'):
        return 6
    if percentage >= Decimal('35'):
        return 7
    if percentage >= Decimal('30'):
        return 8
    return 9


def grade_for_aggregate_points(points: int | None) -> str | None:
    if points is None:
        return None
    if 7 <= points <= 30:
        return '1'
    if 31 <= points <= 42:
        return '2'
    if 43 <= points <= 52:
        return '3'
    if points >= 53:
        return 'FAILURE'
    return None


def aggregate_points_for_results(results) -> int:
    subject_totals = {}
    for result in results:
        totals = subject_totals.setdefault(
            result.subject_id,
            [Decimal('0'), Decimal('0')],
        )
        totals[0] += result.marks_obtained
        totals[1] += result.max_marks
    return sum(
        integer_grade_for_percentage(marks * Decimal('100') / maximum)
        for marks, maximum in subject_totals.values()
        if maximum
    )


def staff_profile_for_user(user, *, roles=None):
    if not user.is_authenticated:
        return None
    linked_staff = Staff.objects.filter(user=user, is_active=True).first()
    if linked_staff is not None:
        return linked_staff if roles is None or linked_staff.role in roles else None
    if not user.email:
        return None
    matching_staff = Staff.objects.filter(
        user__isnull=True,
        email__iexact=user.email,
        is_active=True,
    )
    if roles is not None:
        matching_staff = matching_staff.filter(role__in=roles)
    matches = list(matching_staff[:2])
    return matches[0] if len(matches) == 1 else None


EVENT_VISUALS: dict[str, dict[str, str]] = {
    SchoolEvent.EventType.VISITATION: {
        'image': 'tutor/images/projects.jpg',
        'alt': 'Students collaborating on a school project',
        'credit': 'Stephen Wanjau / CC BY-SA 3.0',
        'source': 'https://commons.wikimedia.org/wiki/File:Students_at_Karima_Boys_High_School_try_out_the_Wikipedia_for_schools.jpg',
    },
    SchoolEvent.EventType.OPEN_DAY: {
        'image': 'tutor/images/projects.jpg',
        'alt': 'Students working together on a school project',
        'credit': 'Stephen Wanjau / CC BY-SA 3.0',
        'source': 'https://commons.wikimedia.org/wiki/File:Students_at_Karima_Boys_High_School_try_out_the_Wikipedia_for_schools.jpg',
    },
    SchoolEvent.EventType.DEBATE: {
        'image': 'tutor/images/debate.jpg',
        'alt': 'Students sharing ideas during a debate',
        'credit': 'Joshua Olal Believer / CC BY-SA 4.0',
        'source': 'https://commons.wikimedia.org/wiki/File:Library_Debate_session.jpg',
    },
    SchoolEvent.EventType.CONFERENCE: {
        'image': 'tutor/images/laboratory.jpg',
        'alt': 'Students learning together with a teacher',
        'credit': 'U.S. Navy / Public domain',
        'source': 'https://commons.wikimedia.org/wiki/File:US_Navy_sailors_assist_Chinese_middle_school_science_students_with_laboratory_experiments._This_is_the_first_visit_by_US_Navy_ships_to_China_in_40_years_-_DPLA_-_589410bbef944bb4fafee7643db3f696.jpg',
    },
    SchoolEvent.EventType.SPORTS: {
        'image': 'tutor/images/sports.jpg',
        'alt': 'Students celebrating a school sports event',
        'credit': 'Hakamal / CC0 1.0',
        'source': 'https://commons.wikimedia.org/wiki/File:Inter-Houses_Sports_in_Schools_03.jpg',
    },
    SchoolEvent.EventType.OTHER: {
        'image': 'tutor/images/projects.jpg',
        'alt': 'Students collaborating on a school project',
        'credit': 'Stephen Wanjau / CC BY-SA 3.0',
        'source': 'https://commons.wikimedia.org/wiki/File:Students_at_Karima_Boys_High_School_try_out_the_Wikipedia_for_schools.jpg',
    },
}


def get_upcoming_events():
    today = timezone.localdate()
    return SchoolEvent.objects.filter(
        Q(end_date__gte=today) | Q(end_date__isnull=True, start_date__gte=today)
    ).order_by('start_date', 'title')


def get_current_term():
    selected = Term.objects.filter(is_current=True).select_related('academic_year').first()
    if selected is not None:
        return selected
    today = timezone.localdate()
    return Term.objects.filter(
        opening_date__lte=today,
        closing_date__gte=today,
    ).select_related('academic_year').order_by('opening_date').first()


def teacher_portal_required(view_func):
    @login_required(login_url='staff_login')
    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        teacher = staff_profile_for_user(
            request.user,
            roles=(Staff.Role.TEACHER, Staff.Role.CLASS_TEACHER),
        )
        if teacher is None:
            raise PermissionDenied('Your account is not linked to an active teacher profile.')
        return view_func(request, teacher=teacher, *args, **kwargs)
    return wrapped_view


def school_staff_portal_required(view_func):
    @login_required(login_url='staff_login')
    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        staff = staff_profile_for_user(
            request.user,
            roles=(*TEACHING_STAFF_ROLES, Staff.Role.DIRECTOR),
        )
        if staff is None and (request.user.is_staff or request.user.is_superuser):
            display_name = request.user.get_full_name().strip() or request.user.get_username()
            name_parts = display_name.split(' ', 1)
            staff = Staff(
                first_name=name_parts[0],
                last_name=name_parts[1] if len(name_parts) > 1 else '',
                role=Staff.Role.ADMIN,
            )
        if staff is None:
            raise PermissionDenied('Your account is not linked to an active school staff profile.')
        return view_func(request, staff=staff, *args, **kwargs)
    return wrapped_view


def parent_portal_required(view_func):
    @login_required(login_url='parent_login')
    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        if not request.user.email:
            raise PermissionDenied('Your account is not linked to a parent or guardian record.')
        guardians = Guardian.objects.filter(email__iexact=request.user.email).distinct()
        if not guardians.exists():
            raise PermissionDenied('Your account is not linked to a parent or guardian record.')
        return view_func(request, guardians=guardians, *args, **kwargs)
    return wrapped_view


class SchoolStaffRequiredMixin(LoginRequiredMixin):
    login_url = 'staff_login'

    def dispatch(self, request, *args, **kwargs):
        self.staff_profile = None
        if request.user.is_authenticated and not (request.user.is_superuser or request.user.is_staff):
            self.staff_profile = staff_profile_for_user(
                request.user,
                roles=(*TEACHING_STAFF_ROLES, Staff.Role.DIRECTOR),
            )
            if self.staff_profile is None:
                raise PermissionDenied('You do not have access to school reports.')
        return super().dispatch(request, *args, **kwargs)


class StudentReportAccessMixin(LoginRequiredMixin):
    login_url = 'parent_login'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            student = get_object_or_404(Student, pk=kwargs['student_id'])
            email = request.user.email
            parent_access = bool(email) and Guardian.objects.filter(
                email__iexact=email,
                students=student,
            ).exists()
            staff = staff_profile_for_user(
                request.user,
                roles=(*TEACHING_STAFF_ROLES, Staff.Role.DIRECTOR),
            )
            staff_access = request.user.is_superuser or request.user.is_staff or staff is not None
            if not (parent_access or staff_access):
                raise PermissionDenied('You do not have access to this student report.')
        return super().dispatch(request, *args, **kwargs)


@school_staff_portal_required
def staff_portal(request, *, staff):
    if staff.role in {Staff.Role.DIRECTOR_OF_STUDIES, Staff.Role.DIRECTOR}:
        return redirect('director')
    if staff.role not in {Staff.Role.TEACHER, Staff.Role.CLASS_TEACHER}:
        return _render_leadership_dashboard(request, staff)

    teacher = staff
    current_term = get_current_term()
    exams = Exam.objects.filter(
        subject__teacher=teacher,
    ).select_related('classroom', 'term', 'term__academic_year', 'subject')
    if current_term is not None:
        exams = exams.filter(term=current_term)
    exams = exams.order_by('classroom__name', 'subject__name')

    exam_cards = []
    for exam in exams:
        exam_cards.append({
            'exam': exam,
            'subject': exam.subject,
        })
    led_classrooms = Classroom.objects.filter(
        class_teacher=teacher,
    ).annotate(
        student_count=Count('students'),
    ).select_related(
        'academic_year',
    ).prefetch_related(
        Prefetch(
            'students',
            queryset=Student.objects.order_by('last_name', 'first_name'),
            to_attr='class_students',
        ),
    )

    return render(request, 'tutor/staff_portal.html', {
        'teacher': teacher,
        'current_term': current_term,
        'exam_cards': exam_cards,
        'led_classrooms': led_classrooms,
        'assigned_subject_count': teacher.subjects.count(),
        'assigned_class_count': led_classrooms.count(),
    })


def _render_leadership_dashboard(request, staff):
    is_director = staff.role in {Staff.Role.DIRECTOR_OF_STUDIES, Staff.Role.DIRECTOR}
    can_manage = (
        staff.role in {Staff.Role.HEADTEACHER, Staff.Role.DEPUTY_HEADTEACHER}
        or request.user.is_staff
        or request.user.is_superuser
    )
    can_add_staff = can_manage or staff.role in {Staff.Role.DIRECTOR_OF_STUDIES, Staff.Role.DIRECTOR}
    can_manage_curriculum = can_manage or is_director
    can_add_exam = can_manage or staff.role == Staff.Role.DIRECTOR_OF_STUDIES
    can_add_student = can_manage or staff.role == Staff.Role.DIRECTOR_OF_STUDIES
    current_term = get_current_term()
    today = timezone.localdate()
    current_academic_year = AcademicYear.objects.filter(is_current=True).first()
    if current_academic_year is None:
        current_academic_year = AcademicYear.objects.filter(start_date__lte=today, end_date__gte=today).first()
    dashboard_student_reports = []
    if current_term is not None:
        result_query = ExamResult.objects.filter(
            exam__term=current_term,
        ).select_related('subject', 'exam').order_by('subject__name', 'paper_number')
        students = Student.objects.filter(
            is_active=True,
        ).select_related(
            'classroom',
        ).prefetch_related(
            Prefetch('exam_results', queryset=result_query, to_attr='term_results'),
        ).order_by('classroom__name', 'last_name', 'first_name')
        for student in students:
            if not student.term_results:
                continue
            points = aggregate_points_for_results(student.term_results)
            dashboard_student_reports.append({
                'student': student,
                'points': points,
                'grade': grade_for_aggregate_points(points),
            })
    return render(request, 'tutor/leadership_dashboard.html', {
        'staff': staff,
        'can_manage': can_manage,
        'can_manage_records': can_manage or is_director,
        'can_add_staff': can_add_staff,
        'can_manage_curriculum': can_manage_curriculum,
        'can_add_exam': can_add_exam,
        'can_add_student': can_add_student,
        'current_term': current_term,
        'current_academic_year': current_academic_year,
        'active_student_count': Student.objects.filter(is_active=True).count(),
        'teaching_staff_count': Staff.objects.filter(is_active=True, role__in=TEACHING_STAFF_ROLES).count(),
        'non_teaching_staff_count': Staff.objects.filter(is_active=True, role__in=NON_TEACHING_STAFF_ROLES).count(),
        'classroom_count': Classroom.objects.count(),
        'subject_count': Subject.objects.count(),
        'upcoming_exam_count': Exam.objects.filter(term__closing_date__gte=timezone.localdate()).count(),
        'upcoming_events': get_upcoming_events()[:5],
        'dashboard_student_reports': dashboard_student_reports,
        'management_sections': [
            (key, value[0])
            for key, value in MANAGED_RECORDS.items()
            if can_manage or key in {
                'staff', 'students', 'exams', 'classrooms', 'subjects', 'academic-years', 'terms',
            }
        ],
    })


@school_staff_portal_required
def director_of_studies_dashboard(request, *, staff):
    if staff.role not in {Staff.Role.DIRECTOR_OF_STUDIES, Staff.Role.DIRECTOR} and not (
        request.user.is_staff or request.user.is_superuser
    ):
        raise PermissionDenied('Only a Director or a Django Admin user can open this dashboard.')
    return _render_leadership_dashboard(request, staff)


def school_management_required(view_func):
    @login_required(login_url='staff_login')
    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        management_staff = staff_profile_for_user(
            request.user,
            roles=(Staff.Role.HEADTEACHER, Staff.Role.DEPUTY_HEADTEACHER),
        )
        director = staff_profile_for_user(request.user, roles=(Staff.Role.DIRECTOR_OF_STUDIES,))
        director_or_studies = staff_profile_for_user(
            request.user,
            roles=(Staff.Role.DIRECTOR, Staff.Role.DIRECTOR_OF_STUDIES),
        )
        director_or_studies = staff_profile_for_user(
            request.user,
            roles=(Staff.Role.DIRECTOR, Staff.Role.DIRECTOR_OF_STUDIES),
        )
        director_curriculum_access = director_or_studies is not None and kwargs.get('section') in {
            'classrooms', 'subjects', 'academic-years', 'terms',
        }
        director_read_only_access = (
            director_or_studies is not None
            and kwargs.get('section') in {'staff', 'students', 'exams'}
            and request.resolver_match.url_name == 'staff_manage'
        )
        director_exam_management_access = (
            director is not None
            and kwargs.get('section') == 'exams'
            and request.resolver_match.url_name in {
                'staff_manage_new', 'staff_manage_edit',
            }
        )
        director_delete_access = (
            director_or_studies is not None
            and kwargs.get('section') in {
                'staff', 'students', 'exams', 'classrooms', 'subjects', 'academic-years', 'terms',
            }
            and request.resolver_match.url_name == 'staff_manage_delete'
        )
        director_student_wizard_access = (
            director_or_studies is not None
            and request.resolver_match.url_name in {
                'student_add', 'student_add_details',
            }
        )
        is_admin = request.user.is_staff or request.user.is_superuser
        if (
            not is_admin
            and management_staff is None
            and not director_curriculum_access
            and not director_read_only_access
            and not director_exam_management_access
            and not director_delete_access
            and not director_student_wizard_access
        ):
            raise PermissionDenied('Only the Headteacher, Deputy Headteacher, or a Django Admin user can manage school records.')
        return view_func(
            request,
            is_headteacher=management_staff is not None and not is_admin,
            *args,
            **kwargs,
        )
    return wrapped_view


def staff_creation_required(view_func):
    @login_required(login_url='staff_login')
    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        manager = staff_profile_for_user(
            request.user,
            roles=(
                Staff.Role.HEADTEACHER,
                Staff.Role.DEPUTY_HEADTEACHER,
                Staff.Role.DIRECTOR_OF_STUDIES,
                Staff.Role.DIRECTOR,
            ),
        )
        is_admin = request.user.is_staff or request.user.is_superuser
        if manager is None and not is_admin:
            raise PermissionDenied('Only school leadership or a Django Admin user can add staff.')
        return view_func(
            request,
            is_headteacher=manager is not None and manager.role in {Staff.Role.HEADTEACHER, Staff.Role.DEPUTY_HEADTEACHER},
            is_director=manager is not None and manager.role == Staff.Role.DIRECTOR_OF_STUDIES,
            *args,
            **kwargs,
        )
    return wrapped_view


def staff_roles_allowed_for_manager(request, *, is_headteacher, is_director=False):
    if request.user.is_superuser:
        roles = [Staff.Role.HEADTEACHER, Staff.Role.DIRECTOR]
    elif is_director:
        roles = [
            Staff.Role.CLASS_TEACHER,
            Staff.Role.TEACHER,
            Staff.Role.LABORATORY_ATTENDANT,
            Staff.Role.LIBRARIAN,
        ]
    elif not is_headteacher:
        return None
    else:
        manager = staff_profile_for_user(
            request.user,
            roles=(Staff.Role.HEADTEACHER, Staff.Role.DEPUTY_HEADTEACHER),
        )
        if manager and manager.role == Staff.Role.DEPUTY_HEADTEACHER:
            roles = [Staff.Role.DIRECTOR_OF_STUDIES]
        else:
            roles = [
                Staff.Role.DEPUTY_HEADTEACHER,
                Staff.Role.DIRECTOR_OF_STUDIES,
                Staff.Role.TEACHER,
                Staff.Role.CLASS_TEACHER,
            ]
    single_assignment_roles = {
        Staff.Role.HEADTEACHER,
        Staff.Role.DEPUTY_HEADTEACHER,
        Staff.Role.DIRECTOR_OF_STUDIES,
        Staff.Role.DIRECTOR,
    }
    assigned_roles = set(
        Staff.objects.filter(is_active=True, role__in=roles)
        .filter(role__in=single_assignment_roles)
        .values_list('role', flat=True)
    )
    return [role for role in roles if role not in assigned_roles]


@staff_creation_required
def add_staff(request, *, is_headteacher, is_director=False):
    if request.user.is_superuser:
        request.session['staff_add_category'] = 'teaching'
        for key in ('staff_add_role', 'staff_add_subject_ids', 'staff_add_classroom_id'):
            request.session.pop(key, None)
        return redirect('staff_add_role')
    if is_director:
        request.session['staff_add_category'] = 'teaching'
        for key in ('staff_add_role', 'staff_add_subject_ids', 'staff_add_classroom_id'):
            request.session.pop(key, None)
        return redirect('staff_add_role')
    form = StaffCategoryForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        request.session['staff_add_category'] = form.cleaned_data['staff_category']
        for key in ('staff_add_role', 'staff_add_subject_ids', 'staff_add_classroom_id'):
            request.session.pop(key, None)
        return redirect('staff_add_role')
    return render(request, 'tutor/staff_wizard.html', {
        'form': form,
        'step': 1,
        'page_title': 'Choose a staff category',
        'page_description': 'First, choose whether this person is teaching or non-teaching staff.',
        'submit_label': 'Continue to roles',
        'back_url': reverse('staff_portal'),
        'total_steps': 3,
        'wizard_steps': ['Category', 'Role', 'Details'],
    })


@staff_creation_required
def add_staff_role(request, *, is_headteacher, is_director=False):
    superuser_role_restricted = request.user.is_superuser
    category = 'teaching' if superuser_role_restricted or is_director else request.session.get('staff_add_category')
    restrict_teaching_roles = (is_headteacher or is_director) and not superuser_role_restricted and category == 'teaching'
    if category not in {'teaching', 'non_teaching'}:
        return redirect('staff_add')
    restricted_roles = staff_roles_allowed_for_manager(request, is_headteacher=is_headteacher, is_director=is_director)
    form = StaffRoleForm(
        request.POST or None,
        category=category,
        roles=restricted_roles,
    )
    if request.method == 'POST' and form.is_valid():
        role = form.cleaned_data['role']
        for key in ('staff_add_subject_ids', 'staff_add_classroom_id'):
            request.session.pop(key, None)
        request.session['staff_add_role'] = role
        if role in {Staff.Role.TEACHER, Staff.Role.CLASS_TEACHER}:
            return redirect('staff_add_assignment')
        return redirect('staff_add_details')
    category_label = dict(StaffCategoryForm.CATEGORY_CHOICES)[category]
    return render(request, 'tutor/staff_wizard.html', {
        'form': form,
        'step': 1 if superuser_role_restricted or is_director else 2,
        'page_title': 'Choose a role' if superuser_role_restricted or is_director else f'Choose a {category_label.lower()} role',
        'page_description': (
            'Choose Headteacher or Director.' if superuser_role_restricted else
            'Choose a teaching role: Class Teacher, Teacher, Laboratory Attendant, or Librarian.' if is_director else
            'Choose Deputy Headteacher or Director of Studies.' if restrict_teaching_roles else
            'Choose the role this staff member will hold.'
        ),
        'category_label': category_label,
        'submit_label': 'Continue to staff details',
        'back_url': reverse('staff_portal') if superuser_role_restricted or is_director else reverse('staff_add'),
        'total_steps': 2 if superuser_role_restricted or is_director else 3,
        'wizard_steps': ['Role', 'Details'] if superuser_role_restricted or is_director else ['Category', 'Role', 'Details'],
    })


@staff_creation_required
def add_staff_assignment(request, *, is_headteacher, is_director=False):
    category = 'teaching' if is_director else request.session.get('staff_add_category')
    role = request.session.get('staff_add_role')
    if category not in {'teaching', 'non_teaching'}:
        return redirect('staff_add')
    role_choices = dict(StaffRoleForm(
        category=category,
        roles=staff_roles_allowed_for_manager(request, is_headteacher=is_headteacher, is_director=is_director),
    ).fields['role'].choices)
    if role not in role_choices:
        return redirect('staff_add_role')

    if role == Staff.Role.TEACHER:
        form = TeacherSubjectsForm(request.POST or None)
        prompt = 'Select the subject or subjects this teacher will teach.'
    elif role == Staff.Role.CLASS_TEACHER:
        form = ClassTeacherAssignmentForm(request.POST or None)
        prompt = 'Select the class this staff member will lead and the subjects they will teach.'
    else:
        return redirect('staff_add_details')

    if request.method == 'POST' and form.is_valid():
        request.session['staff_add_subject_ids'] = list(
            form.cleaned_data['subjects'].values_list('pk', flat=True),
        )
        if role == Staff.Role.CLASS_TEACHER:
            request.session['staff_add_classroom_id'] = form.cleaned_data['classroom'].pk
        return redirect('staff_add_details')

    category_label = dict(StaffCategoryForm.CATEGORY_CHOICES)[category]
    return render(request, 'tutor/staff_wizard.html', {
        'form': form,
        'step': 3,
        'total_steps': 4,
        'wizard_steps': ['Category', 'Role', 'Assignment', 'Details'],
        'page_title': 'Assign teaching responsibilities',
        'page_description': prompt,
        'category_label': category_label,
        'role_label': role_choices[role],
        'submit_label': 'Continue to staff details',
        'back_url': reverse('staff_add_role'),
    })


@staff_creation_required
def add_staff_details(request, *, is_headteacher, is_director=False):
    superuser_role_restricted = request.user.is_superuser
    category = 'teaching' if superuser_role_restricted or is_director else request.session.get('staff_add_category')
    restrict_teaching_roles = (is_headteacher or is_director) and not superuser_role_restricted and category == 'teaching'
    role = request.session.get('staff_add_role')
    restricted_roles = staff_roles_allowed_for_manager(request, is_headteacher=is_headteacher, is_director=is_director)
    allowed_roles = dict(StaffRoleForm(
        category=category,
        roles=restricted_roles,
    ).fields['role'].choices) if category in {'teaching', 'non_teaching'} else {}
    if not category or role not in allowed_roles:
        return redirect('staff_add')
    assignment_required = role in {Staff.Role.TEACHER, Staff.Role.CLASS_TEACHER}
    if assignment_required:
        required_keys = ('staff_add_subject_ids',) if role == Staff.Role.TEACHER else (
            'staff_add_subject_ids',
            'staff_add_classroom_id',
        )
        if any(key not in request.session for key in required_keys):
            return redirect('staff_add_assignment')
    actor = staff_profile_for_user(request.user)
    form = StaffDetailsForm(
        request.POST or None,
        actor=actor if actor and actor.role == Staff.Role.DEPUTY_HEADTEACHER else None,
    )
    if request.method == 'POST' and form.is_valid():
        subject_ids = request.session.get('staff_add_subject_ids', [])
        classroom_id = request.session.get('staff_add_classroom_id')
        if role in {Staff.Role.TEACHER, Staff.Role.CLASS_TEACHER} and Subject.objects.filter(
            pk__in=subject_ids,
            teacher__isnull=True,
        ).count() != len(subject_ids):
            messages.error(request, 'One of those subjects has just been assigned. Please select subjects again.')
            return redirect('staff_add_assignment')
        if role == Staff.Role.CLASS_TEACHER and not Classroom.objects.filter(pk=classroom_id).exists():
            messages.error(request, 'That class is no longer available. Please select a class again.')
            return redirect('staff_add_assignment')
        with transaction.atomic():
            staff = form.save(commit=False)
            staff.role = role
            staff.save()
            if role in {Staff.Role.TEACHER, Staff.Role.CLASS_TEACHER}:
                Subject.objects.filter(pk__in=subject_ids, teacher__isnull=True).update(teacher=staff)
            if role == Staff.Role.CLASS_TEACHER:
                Classroom.objects.filter(pk=classroom_id).update(class_teacher=staff)
        for key in ('staff_add_category', 'staff_add_role', 'staff_add_subject_ids', 'staff_add_classroom_id'):
            request.session.pop(key, None)
        messages.success(request, f'{staff.full_name()} was added as {staff.get_role_display()}.')
        return redirect('staff_portal')
    category_label = dict(StaffCategoryForm.CATEGORY_CHOICES)[category]
    role_label = allowed_roles[role]
    wizard_steps = ['Role', 'Details'] if superuser_role_restricted else (
        ['Role', 'Assignment', 'Details'] if is_director and assignment_required else
        ['Role', 'Details'] if is_director else
        ['Category', 'Role', 'Assignment', 'Details'] if assignment_required else ['Category', 'Role', 'Details']
    )
    current_step = 2 if superuser_role_restricted or (is_director and not assignment_required) else (
        3 if is_director else (4 if assignment_required else 3)
    )
    return render(request, 'tutor/staff_wizard.html', {
        'form': form,
        'step': current_step,
        'page_title': 'Enter staff details',
        'page_description': 'Add the name and contact details for this staff member.',
        'category_label': category_label,
        'role_label': role_label,
        'submit_label': 'Add staff member',
        'back_url': reverse('staff_add_assignment' if assignment_required else 'staff_add_role'),
        'total_steps': len(wizard_steps),
        'wizard_steps': wizard_steps,
    })


@school_management_required
def add_student(request, *, is_headteacher):
    form = GuardianForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        guardian = form.save()
        messages.success(request, 'Parent or guardian saved. Continue with the student details.')
        return redirect('student_add_details', guardian_id=guardian.pk)
    return render(request, 'tutor/school_record_form.html', {
        'form': form,
        'page_title': 'Add parent or guardian',
        'page_description': 'Start by entering the parent or guardian who will be linked to the student.',
        'submit_label': 'Continue to student details',
        'step': 1,
        'total_steps': 2,
        'wizard_steps': ['Parent or Guardian', 'Student'],
    })


@school_management_required
def add_student_details(request, guardian_id, *, is_headteacher):
    guardian = get_object_or_404(Guardian, pk=guardian_id)
    form = StudentCreationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        student = form.save()
        guardian.students.add(student)
        if request.POST.get('add_another'):
            messages.success(request, f'{student.full_name()} was added. Add another student for {guardian.full_name()}.')
            return redirect('student_add_details', guardian_id=guardian.pk)
        messages.success(request, f'{student.full_name()} was added and linked to {guardian.full_name()}.')
        return redirect('staff_portal')
    return render(request, 'tutor/school_record_form.html', {
        'form': form,
        'page_title': 'Add student',
        'page_description': f'Enter student details. This student will be linked to {guardian.full_name()}.',
        'submit_label': 'Save and finish',
        'allow_add_another': True,
        'parent_name': guardian.full_name(),
        'list_url': reverse('staff_portal'),
        'step': 2,
        'total_steps': 2,
        'wizard_steps': ['Parent or Guardian', 'Student'],
    })


MANAGED_RECORDS = {
    'staff': ('Staff', 'staff member', Staff),
    'students': ('Students', 'student', Student),
    'parents': ('Parents and guardians', 'parent or guardian', Guardian),
    'subjects': ('Subjects', 'subject', Subject),
    'classrooms': ('Classrooms', 'classroom', Classroom),
    'academic-years': ('Academic years', 'academic year', AcademicYear),
    'terms': ('Terms', 'term', Term),
    'exams': ('Exams', 'exam', Exam),
    'exam-results': ('Exam results', 'exam result', ExamResult),
    'events': ('School events', 'school event', SchoolEvent),
}


def management_form_for(model):
    if model is Staff:
        form_class = StaffManagementForm
    elif model is Student:
        form_class = StudentForm
    elif model is Guardian:
        form_class = GuardianManagementForm
    elif model is Classroom:
        form_class = ClassroomForm
    elif model is Subject:
        form_class = SubjectManagementForm
    elif model is AcademicYear:
        form_class = AcademicYearManagementForm
    elif model is Term:
        form_class = TermManagementForm
    elif model is Exam:
        form_class = ExamManagementForm
    else:
        form_class = modelform_factory(model, fields='__all__')
    return form_class


@school_management_required
def management_records(request, section, *, is_headteacher):
    try:
        title, singular, model = MANAGED_RECORDS[section]
    except KeyError as error:
        raise Http404('School record type not found.') from error
    fields = [
        field for field in model._meta.get_fields()
        if (
            (
                (field.many_to_many and not field.auto_created)
                or (field.concrete and not field.one_to_many)
            )
            and not (model is Subject and field.name in {
                'compulsory_for_s1_s2', 'compulsory_for_s3_s4', 'paper_count',
            })
            and not (model is Subject and field.name == 'teacher')
            and not (model is Classroom and field.name in {'class_teacher', 'subjects'})
        )
    ]
    if model is Exam:
        fields = []
        display_columns = ['ID', 'Student class', 'Students', 'Academic year', 'Term', 'Subject', 'Exam type']
    else:
        display_columns = [field.verbose_name for field in fields]
    if model in {AcademicYear, Term}:
        display_columns.append('Status')
    can_edit = (
        is_headteacher
        or request.user.is_staff
        or request.user.is_superuser
        or section in {'classrooms', 'subjects', 'academic-years', 'terms'}
    )
    is_director_of_studies = staff_profile_for_user(
        request.user, roles=(Staff.Role.DIRECTOR_OF_STUDIES,),
    ) is not None
    is_director = staff_profile_for_user(
        request.user, roles=(Staff.Role.DIRECTOR, Staff.Role.DIRECTOR_OF_STUDIES),
    ) is not None
    can_add_student = section == 'students' and (can_edit or is_director)
    can_delete_records = (
        is_headteacher
        or request.user.is_staff
        or request.user.is_superuser
        or (is_director and section in {
            'staff', 'students', 'exams', 'classrooms', 'subjects', 'academic-years', 'terms',
        })
    )
    can_add_exam = section == 'exams' and (can_edit or is_director_of_studies)
    can_edit_exam_records = section == 'exams' and (can_edit or is_director_of_studies)
    show_edit_column = can_edit or can_edit_exam_records
    if model is Staff:
        display_columns.insert(3, 'Staff category')
    rows = []
    records = model.objects.all()
    if model is Student:
        records = records.filter(is_active=True).prefetch_related('subjects')
    subject_column_index = None
    if model is Student:
        subject_column_index = next(
            (index for index, field in enumerate(fields) if field.name == 'subjects'),
            None,
        )
    if model is Exam:
        records = records.select_related('classroom', 'term__academic_year', 'subject').prefetch_related(
            Prefetch(
                'classroom__students',
                queryset=Student.objects.filter(is_active=True).prefetch_related('subjects'),
                to_attr='exam_students',
            ),
        )
    for record in records:
        cells = []
        subject_names = []
        student_names = []
        if model is Exam:
            student_names = [
                student.full_name()
                for student in record.classroom.exam_students
                if record.subject_id in {subject.pk for subject in student.subjects.all()}
            ]
            cells = [
                str(record.pk),
                f'{record.classroom.name} · {record.classroom.stream}',
                f'{len(student_names)} student(s)',
                record.term.academic_year.name,
                record.term.name,
                record.subject.name,
                record.get_exam_type_display(),
            ]
        else:
            for field in fields:
                value = getattr(record, field.name)
                if field.many_to_many:
                    subject_names = [str(item) for item in value.all()] if model is Student else subject_names
                    value = ', '.join(str(item) for item in value.all())
                cells.append(str(value) if value not in (None, '') else '—')
        if model is AcademicYear:
            cells.append(record.status)
        elif model is Term:
            cells.append(record.status)
        if model is Staff:
            cells.insert(3, record.staff_category)
        rows.append({
            'record': record,
            'cells': cells,
            'subject_names': subject_names,
            'subject_count': len(subject_names),
            'student_names': student_names,
            'edit_url': reverse('staff_manage_edit', kwargs={'section': section, 'object_id': record.pk}),
            'delete_url': reverse('staff_manage_delete', kwargs={'section': section, 'object_id': record.pk}),
            'delete_label': singular,
            'can_edit': can_edit or (
                can_edit_exam_records
                and (can_edit or record.term.closing_date >= timezone.localdate())
            ),
            'can_delete': can_delete_records,
        })
    return render(request, 'tutor/managed_records.html', {
        'section': section,
        'title': title,
        'columns': display_columns,
        'rows': rows,
        'can_edit': can_edit,
        'show_edit_column': show_edit_column,
        'show_delete_column': can_delete_records,
        'show_action_column': show_edit_column or can_delete_records,
        'new_label': (
            'Add upcoming exam' if section == 'exams' else
            'Add student' if section == 'students' else
            'Add record'
        ),
        'new_url': (
            reverse('student_add') if can_add_student else
            None if section in {'parents', 'terms'} or not (can_edit or can_add_exam) else
            reverse('staff_manage_new', kwargs={'section': section})
        ),
        'subject_column_index': subject_column_index,
    })


@school_management_required
def management_record_delete(request, section, object_id, *, is_headteacher):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    try:
        title, singular, model = MANAGED_RECORDS[section]
    except KeyError as error:
        raise Http404('School record type not found.') from error

    is_director = staff_profile_for_user(
        request.user, roles=(Staff.Role.DIRECTOR, Staff.Role.DIRECTOR_OF_STUDIES),
    ) is not None
    can_delete_records = (
        is_headteacher
        or request.user.is_staff
        or request.user.is_superuser
        or (is_director and section in {
            'staff', 'students', 'exams', 'classrooms', 'subjects', 'academic-years', 'terms',
        })
    )
    if not can_delete_records:
        raise PermissionDenied('You do not have permission to delete this record.')

    record = get_object_or_404(model, pk=object_id)
    try:
        record.delete()
    except ProtectedError:
        messages.error(request, f'This {singular} is still in use and cannot be deleted.')
    else:
        messages.success(request, f'{singular.capitalize()} deleted successfully.')
    return redirect('staff_manage', section=section)


ACADEMIC_YEAR_WIZARD_SESSION_KEY = 'academic_year_creation_wizard'


def academic_year_creation_wizard(request):
    wizard_url = reverse('staff_manage_new', kwargs={'section': 'academic-years'})
    list_url = reverse('staff_manage', kwargs={'section': 'academic-years'})
    if request.GET.get('reset') == '1':
        request.session.pop(ACADEMIC_YEAR_WIZARD_SESSION_KEY, None)
        return redirect(list_url)

    try:
        step = int(request.POST.get('step', request.GET.get('step', '1')))
    except (TypeError, ValueError):
        step = 1
    if step not in {1, 2, 3, 4}:
        step = 1

    wizard_data = request.session.get(ACADEMIC_YEAR_WIZARD_SESSION_KEY, {})
    form = None
    if step == 1:
        initial = wizard_data.get('academic_year') if request.method == 'GET' else None
        form = AcademicYearWizardForm(request.POST or None, initial=initial)
        if request.method == 'POST' and form.is_valid():
            year = form.cleaned_data
            request.session[ACADEMIC_YEAR_WIZARD_SESSION_KEY] = {
                'academic_year': {
                    'name': year['name'],
                    'start_date': year['start_date'].isoformat(),
                    'end_date': year['end_date'].isoformat(),
                },
                'terms': [],
            }
            return redirect(f'{wizard_url}?step=2')
    else:
        year_data = wizard_data.get('academic_year')
        if not year_data:
            return redirect(wizard_url)
        terms = wizard_data.get('terms', [])
        term_index = step - 2
        if len(terms) < term_index:
            return redirect(f'{wizard_url}?step={len(terms) + 2}')

        previous_closing_date = (
            date.fromisoformat(terms[term_index - 1]['closing_date'])
            if term_index else None
        )
        initial = terms[term_index] if term_index < len(terms) else None
        form = AcademicTermDatesForm(
            request.POST or None,
            term_number=term_index + 1,
            year_start=date.fromisoformat(year_data['start_date']),
            year_end=date.fromisoformat(year_data['end_date']),
            previous_closing_date=previous_closing_date,
            initial=initial,
        )
        if request.method == 'POST' and form.is_valid():
            term_data = {
                'opening_date': form.cleaned_data['opening_date'].isoformat(),
                'closing_date': form.cleaned_data['closing_date'].isoformat(),
            }
            terms = terms[:term_index] + [term_data]
            if step < 4:
                wizard_data['terms'] = terms
                request.session[ACADEMIC_YEAR_WIZARD_SESSION_KEY] = wizard_data
                return redirect(f'{wizard_url}?step={step + 1}')

            with transaction.atomic():
                academic_year = AcademicYear.objects.create(
                    name=year_data['name'],
                    start_date=date.fromisoformat(year_data['start_date']),
                    end_date=date.fromisoformat(year_data['end_date']),
                )
                for term_number, dates in enumerate(terms, start=1):
                    Term.objects.create(
                        academic_year=academic_year,
                        name=f'Term {term_number} - {academic_year.name}',
                        opening_date=date.fromisoformat(dates['opening_date']),
                        closing_date=date.fromisoformat(dates['closing_date']),
                    )
            request.session.pop(ACADEMIC_YEAR_WIZARD_SESSION_KEY, None)
            messages.success(request, f'{academic_year.name} and its three terms were added successfully.')
            return redirect(list_url)

    year_data = wizard_data.get('academic_year')
    wizard_steps = ['Academic year'] + [
        f'Term {term_number} - {year_data["name"]}' if year_data else f'Term {term_number}'
        for term_number in range(1, 4)
    ]
    term_name = f'Term {step - 1} - {year_data["name"]}' if step > 1 and year_data else None
    return render(request, 'tutor/academic_year_wizard.html', {
        'form': form,
        'step': step,
        'total_steps': len(wizard_steps),
        'wizard_steps': wizard_steps,
        'page_title': 'Academic year details' if step == 1 else f'{term_name} dates',
        'page_description': (
            'Set the name and date range for the academic year.' if step == 1 else
            f'Choose the opening and closing dates for {term_name}.'
        ),
        'back_url': f'{wizard_url}?step={step - 1}' if step > 1 else f'{wizard_url}?reset=1',
        'cancel_url': f'{wizard_url}?reset=1',
        'list_url': list_url,
    })


@school_management_required
def management_record_edit(request, section, *, is_headteacher, object_id=None):
    try:
        title, singular, model = MANAGED_RECORDS[section]
    except KeyError as error:
        raise Http404('School record type not found.') from error
    instance = get_object_or_404(model, pk=object_id) if object_id is not None else None
    if (
        model is Exam
        and instance is not None
        and not (request.user.is_staff or request.user.is_superuser or is_headteacher)
        and instance.term.closing_date < timezone.localdate()
    ):
        raise PermissionDenied('The Director of Studies can edit upcoming exams only.')
    if model is Staff and instance is None:
        return redirect('staff_add')
    if model is Guardian and instance is None:
        return redirect('staff_manage', section=section)
    if model is AcademicYear and instance is None:
        return academic_year_creation_wizard(request)
    form_class = management_form_for(model)
    form = form_class(request.POST or None, instance=instance)
    for field in form.fields.values():
        if isinstance(field.widget, forms.CheckboxInput):
            field.widget.attrs['class'] = 'form-check-input'
        elif isinstance(field.widget, forms.Select):
            field.widget.attrs['class'] = 'form-select'
        else:
            field.widget.attrs['class'] = 'form-control'
    if request.method == 'POST' and form.is_valid():
        assignments_removed = False
        if model is Staff:
            with transaction.atomic():
                previous_role = instance.role if instance is not None else None
                staff = form.save()
                if previous_role in {Staff.Role.TEACHER, Staff.Role.CLASS_TEACHER} and staff.role not in {
                    Staff.Role.TEACHER,
                    Staff.Role.CLASS_TEACHER,
                }:
                    assignments_removed = (
                        Subject.objects.filter(teacher=staff).exists()
                        or Classroom.objects.filter(class_teacher=staff).exists()
                    )
                    Subject.objects.filter(teacher=staff).update(teacher=None)
                    Classroom.objects.filter(class_teacher=staff).update(class_teacher=None)
        elif model is AcademicYear:
            with transaction.atomic():
                form.save()
        else:
            form.save()
        if assignments_removed:
            messages.success(
                request,
                f'{singular.capitalize()} saved. Teaching subjects and classroom assignments were cleared to match the new role.',
            )
        else:
            messages.success(request, f'{singular.capitalize()} saved successfully.')
        return redirect('staff_manage', section=section)
    return render(request, 'tutor/school_record_form.html', {
        'form': form,
        'page_title': f'Edit {singular}' if instance else f'Add {singular}',
        'page_description': f'View and update all available {title.lower()} information.',
        'submit_label': 'Save changes' if instance else 'Add record',
        'list_url': reverse('staff_manage', kwargs={'section': section}),
    })


def staff_signup(request):
    return redirect('staff_login')


def staff_login(request):
    User = get_user_model()
    if request.GET.get('reset'):
        for key in ('staff_login_stage', 'staff_login_staff_id', 'staff_login_user_id'):
            request.session.pop(key, None)
    stage = request.session.get('staff_login_stage', 'identify')
    staff = Staff.objects.filter(pk=request.session.get('staff_login_staff_id')).first()
    expected_user = User.objects.filter(pk=request.session.get('staff_login_user_id')).first()
    error = ''

    if request.method == 'POST' and request.POST.get('action') == 'identify':
        form = StaffIdentifierForm(request.POST)
        if form.is_valid():
            identifier = form.cleaned_data['identifier'].strip()
            if '@' in identifier:
                staff_matches = list(Staff.objects.filter(is_active=True, email__iexact=identifier)[:2])
            else:
                digits = ''.join(char for char in identifier if char.isdigit())
                staff_matches = [member for member in Staff.objects.filter(is_active=True) if digits and ''.join(c for c in member.phone_number if c.isdigit()) == digits]
            staff = staff_matches[0] if len(staff_matches) == 1 else None
            expected_user = (staff.user or User.objects.filter(email__iexact=identifier).first()) if staff else User.objects.filter(email__iexact=identifier, is_superuser=True).first()
            if len(staff_matches) > 1:
                error = 'More than one staff profile matches those details. Contact school management.'
            elif staff and staff.role not in TEACHING_STAFF_ROLES:
                error = 'This staff profile does not have staff portal access.'
            elif staff or expected_user:
                stage = 'credentials' if expected_user else 'setup'
                request.session['staff_login_stage'] = stage
                request.session['staff_login_staff_id'] = staff.pk if staff else None
                request.session['staff_login_user_id'] = expected_user.pk if expected_user else None
                return redirect('staff_login')
            else:
                error = 'No active staff profile or superuser account matches those details.'
    elif stage == 'credentials':
        form = StaffCredentialsForm(request.POST)
        if request.method == 'POST' and form.is_valid():
            user = authenticate(request, username=form.cleaned_data['username'], password=form.cleaned_data['password'])
            if user and expected_user and user.pk == expected_user.pk:
                if staff and staff.user_id is None:
                    staff.user = user
                    staff.save(update_fields=['user'])
                login(request, user)
                for key in ('staff_login_stage', 'staff_login_staff_id', 'staff_login_user_id'):
                    request.session.pop(key, None)
                return redirect('staff_portal')
            error = 'Those username and password details could not be verified.'
    elif stage == 'setup':
        form = FirstStaffPasswordForm(request.POST)
        if request.method == 'POST' and form.is_valid() and staff:
            with transaction.atomic():
                user = User.objects.create_user(username=form.cleaned_data['username'], email=staff.email, password=form.cleaned_data['password'])
                staff.user = user
                staff.save(update_fields=['user'])
            login(request, user)
            for key in ('staff_login_stage', 'staff_login_staff_id', 'staff_login_user_id'):
                request.session.pop(key, None)
            return redirect('staff_portal')
    else:
        stage = 'identify'
        form = StaffIdentifierForm(request.POST or None)
        if request.method == 'POST' and form.is_valid() and not error:
            error = 'Enter your staff email address or phone number.'

    if stage == 'credentials' and not isinstance(form, StaffCredentialsForm):
        form = StaffCredentialsForm(request.POST or None)
    elif stage == 'setup' and not isinstance(form, FirstStaffPasswordForm):
        form = FirstStaffPasswordForm(request.POST or None)
    elif stage == 'identify' and not isinstance(form, StaffIdentifierForm):
        form = StaffIdentifierForm(request.POST or None)
    return render(request, 'tutor/staff_login.html', {'form': form, 'stage': stage, 'error': error, 'staff': staff})


@teacher_portal_required
def staff_exam_marks(request, exam_id, subject_id, *, teacher):
    report_wizard = request.GET.get('report_wizard') == '1'
    exam = get_object_or_404(
        Exam.objects.select_related('classroom', 'term__academic_year', 'subject'),
        pk=exam_id,
    )
    subject = get_object_or_404(Subject.objects.filter(teacher=teacher), pk=subject_id, exams=exam)
    students = list(
        Student.objects.filter(
            classroom=exam.classroom,
            is_active=True,
            subjects=subject,
        ).distinct().order_by('last_name', 'first_name')
    )
    paper_count = 1 if exam.classroom.name in {'S1', 'S2'} else subject.paper_count
    paper_choices = [(str(number), f'Paper {number}') for number in range(1, paper_count + 1)]

    requested_paper = request.POST.get('paper_number') if request.method == 'POST' else request.GET.get('paper', '1')
    try:
        selected_paper = int(requested_paper)
    except (TypeError, ValueError):
        selected_paper = 1
    if not 1 <= selected_paper <= paper_count:
        selected_paper = 1

    existing_results = {
        result.student_id: result
        for result in ExamResult.objects.filter(
            exam=exam,
            subject=subject,
            paper_number=selected_paper,
            student__in=students,
        )
    }
    default_max_marks = next(
        (result.max_marks for result in existing_results.values()),
        Decimal('100.00'),
    )
    form = TeacherExamMarksForm(
        request.POST if request.method == 'POST' else None,
        students=students,
        paper_choices=paper_choices,
        existing_results=existing_results,
        initial={'paper_number': str(selected_paper), 'max_marks': default_max_marks},
    )

    if request.method == 'POST' and form.is_valid():
        saved_count = 0
        deleted_count = 0
        with transaction.atomic():
            for student in students:
                existing_result = existing_results.get(student.pk)
                if form.cleaned_data.get(f'delete_{student.pk}'):
                    if existing_result is not None:
                        existing_result.delete()
                        deleted_count += 1
                    continue
                marks = form.cleaned_data.get(f'marks_{student.pk}')
                if marks is None:
                    continue
                ExamResult.objects.update_or_create(
                    exam=exam,
                    student=student,
                    subject=subject,
                    paper_number=int(form.cleaned_data['paper_number']),
                    defaults={
                        'marks_obtained': marks,
                        'max_marks': form.cleaned_data['max_marks'],
                        'remarks': form.cleaned_data.get(f'remarks_{student.pk}', ''),
                    },
                )
                saved_count += 1
        if saved_count or deleted_count:
            messages.success(request, f'Saved {saved_count} result(s) and deleted {deleted_count} result(s).')
        else:
            messages.info(request, 'No marks were entered.')
        if report_wizard:
            reports_url = reverse('reports')
            report_query = f'term={exam.term_id}&classroom={exam.classroom_id}&exam_type={exam.exam_type}'
            return redirect(f'{reports_url}?{report_query}')
        marks_url = f'{reverse("staff_marks", kwargs={"exam_id": exam.pk, "subject_id": subject.pk})}?paper={selected_paper}'
        return redirect(marks_url)

    student_rows = [
        {
            'student': student,
            'existing_result': existing_results.get(student.pk),
            'delete_result': form[f'delete_{student.pk}'],
            'marks': form[f'marks_{student.pk}'],
            'remarks': form[f'remarks_{student.pk}'],
        }
        for student in students
    ]
    return render(request, 'tutor/staff_marks.html', {
        'teacher': teacher,
        'exam': exam,
        'subject': subject,
        'form': form,
        'student_rows': student_rows,
        'selected_paper': selected_paper,
        'report_wizard': report_wizard,
        'wizard_steps': ['Exam details', 'Exam results'],
        'wizard_step': 2,
        'wizard_back_url': reverse('reports'),
    })


@parent_portal_required
def parents_portal(request, *, guardians):
    children = list(
        Student.objects.filter(guardians__in=guardians)
        .select_related('classroom')
        .distinct()
        .order_by('last_name', 'first_name')
    )
    terms = list(Term.objects.select_related('academic_year').order_by('-opening_date'))
    current_term = next((term for term in terms if term.is_current), terms[0] if terms else None)
    child_cards = []
    for student in children:
        available_terms = [
            term for term in terms
            if ExamResult.objects.filter(student=student, exam__term=term).exists()
        ]
        child_cards.append({
            'student': student,
            'available_terms': available_terms,
        })
    return render(request, 'tutor/parents_portal.html', {
        'guardians': guardians,
        'guardian_names': [guardian.full_name() for guardian in guardians],
        'child_cards': child_cards,
        'current_term': current_term,
    })

class IndexView(TemplateView):
    template_name = 'tutor/index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_student_count'] = Student.objects.filter(is_active=True).count()
        context['classrooms'] = Classroom.objects.annotate(
            student_count=Count('students'),
        ).select_related('class_teacher')
        context['terms'] = Term.objects.all()
        context['upcoming_events'] = get_upcoming_events()[:3]
        return context


class LearningView(TemplateView):
    template_name = 'tutor/learning.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['teachers'] = Staff.objects.filter(
            role=Staff.Role.TEACHER,
            is_active=True,
        ).prefetch_related('subjects')
        return context


class TermReportIndexView(SchoolStaffRequiredMixin, TemplateView):
    template_name = 'tutor/reports.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        terms = Term.objects.select_related('academic_year')
        classrooms = Classroom.objects.all()
        if self.staff_profile is not None and self.staff_profile.role == Staff.Role.CLASS_TEACHER:
            classrooms = classrooms.filter(class_teacher=self.staff_profile).distinct()
        elif self.staff_profile is not None and self.staff_profile.role == Staff.Role.TEACHER:
            classrooms = classrooms.filter(
                Q(class_teacher=self.staff_profile)
                | Q(students__subjects__teacher=self.staff_profile)
            ).distinct()
        selected_term = None
        term_id = self.request.GET.get('term')
        if term_id:
            try:
                selected_term = terms.filter(pk=term_id).first()
            except (TypeError, ValueError):
                selected_term = None
        if selected_term is None:
            today = timezone.localdate()
            selected_term = terms.filter(is_current=True).order_by('opening_date').first()
            if selected_term is None:
                selected_term = terms.filter(
                    opening_date__lte=today,
                    closing_date__gte=today,
                ).order_by('opening_date').first()
            selected_term = selected_term or terms.order_by('-opening_date').first()

        classroom_id = self.request.GET.get('classroom', '').strip()
        try:
            selected_classroom = classrooms.filter(pk=classroom_id).first() if classroom_id else None
        except (TypeError, ValueError):
            selected_classroom = None
        if (
            self.staff_profile is not None
            and self.staff_profile.role == Staff.Role.CLASS_TEACHER
        ):
            selected_classroom = selected_classroom or classrooms.order_by('name', 'stream', 'pk').first()

        student_name = self.request.GET.get('student_name', '').strip()
        admission_number = self.request.GET.get('admission_number', '').strip()
        exam_type = self.request.GET.get('exam_type', '').strip()
        if exam_type not in dict(Exam.ExamType.choices):
            exam_type = ''

        report_filter_query = self.request.GET.copy()
        report_filter_query.pop('term', None)
        return_query = report_filter_query.urlencode()
        reports_url = reverse('reports')

        context['terms'] = terms
        context['selected_term'] = selected_term
        context['classrooms'] = classrooms
        context['selected_classroom'] = selected_classroom
        context['student_name_filter'] = student_name
        context['admission_number_filter'] = admission_number
        context['report_filter_query'] = report_filter_query.urlencode()
        context['exam_types'] = Exam.ExamType.choices
        context['selected_exam_type'] = exam_type
        if selected_term is None:
            context['student_reports'] = []
        else:
            result_query = ExamResult.objects.filter(
                exam__term=selected_term,
            ).select_related('subject', 'exam').order_by('subject__name', 'paper_number')
            if exam_type:
                result_query = result_query.filter(exam__exam_type=exam_type)
            if self.staff_profile is not None:
                result_query = result_query.filter(subject__teacher=self.staff_profile)
            students = Student.objects.filter(is_active=True).select_related(
                'classroom',
            )
            if self.staff_profile is not None and self.staff_profile.role in {
                Staff.Role.TEACHER,
                Staff.Role.CLASS_TEACHER,
            }:
                students = students.filter(classroom__in=classrooms)
            if selected_classroom is not None:
                students = students.filter(classroom=selected_classroom)
            if student_name:
                students = students.annotate(
                    report_name=Concat('first_name', Value(' '), 'last_name'),
                ).filter(report_name__icontains=student_name)
            if admission_number:
                students = students.filter(admission_number__icontains=admission_number)
            students = students.prefetch_related(
                Prefetch('exam_results', queryset=result_query, to_attr='term_results'),
            )
            student_reports = []
            for student in students:
                results = student.term_results
                aggregate_points = aggregate_points_for_results(results)
                mid_term_results = [result for result in results if result.exam.exam_type == Exam.ExamType.MID_TERM]
                end_term_results = [result for result in results if result.exam.exam_type == Exam.ExamType.END_OF_TERM]

                mid_term_marks = sum((result.marks_obtained for result in mid_term_results), Decimal('0'))
                mid_term_max_marks = sum((result.max_marks for result in mid_term_results), Decimal('0'))
                mid_term_percentage = mid_term_marks * Decimal('100') / mid_term_max_marks if mid_term_max_marks else None

                end_term_marks = sum((result.marks_obtained for result in end_term_results), Decimal('0'))
                end_term_max_marks = sum((result.max_marks for result in end_term_results), Decimal('0'))
                end_term_percentage = end_term_marks * Decimal('100') / end_term_max_marks if end_term_max_marks else None

                available_percentages = [
                    percentage for percentage in (mid_term_percentage, end_term_percentage)
                    if percentage is not None
                ]
                total_percentage = (
                    sum(available_percentages, Decimal('0')) / Decimal(len(available_percentages))
                    if available_percentages else None
                )
                student_reports.append({
                    'student': student,
                    'mid_term_percentage': mid_term_percentage,
                    'end_term_percentage': end_term_percentage,
                    'total_percentage': total_percentage,
                    'average_percentage': total_percentage,
                    'points': aggregate_points if results else None,
                    'grade': grade_for_aggregate_points(aggregate_points) if results else None,
                })
            context['student_reports'] = student_reports
        return context


class StudentTermReportView(StudentReportAccessMixin, TemplateView):
    template_name = 'tutor/student_report.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        student = get_object_or_404(Student, pk=kwargs['student_id'])
        term = get_object_or_404(Term.objects.select_related('academic_year'), pk=kwargs['term_id'])
        exam_type = self.request.GET.get('exam_type', '').strip()
        if exam_type not in dict(Exam.ExamType.choices):
            exam_type = ''
        result_queryset = ExamResult.objects.filter(student=student, exam__term=term)
        if exam_type:
            result_queryset = result_queryset.filter(exam__exam_type=exam_type)
        staff = staff_profile_for_user(
            self.request.user,
            roles=(*TEACHING_STAFF_ROLES, Staff.Role.DIRECTOR),
        )
        if staff is not None and staff.role in {Staff.Role.TEACHER, Staff.Role.CLASS_TEACHER}:
            result_queryset = result_queryset.filter(subject__teacher=staff)
        results = list(
            result_queryset.select_related('subject', 'exam__classroom').order_by('subject__name', 'paper_number')
        )
        subject_reports_by_id = {}
        for result in results:
            result.paper_count = 1 if result.exam.classroom.name in {'S1', 'S2'} else result.subject.paper_count
            subject_report = subject_reports_by_id.setdefault(result.subject_id, {
                'subject': result.subject,
                'paper_count': result.paper_count,
                'papers': [],
                'marks_obtained': Decimal('0'),
                'max_marks': Decimal('0'),
                'mid_term_marks': Decimal('0'),
                'mid_term_max_marks': Decimal('0'),
                'end_term_marks': Decimal('0'),
                'end_term_max_marks': Decimal('0'),
            })
            subject_report['papers'].append(result)
            subject_report['marks_obtained'] += result.marks_obtained
            subject_report['max_marks'] += result.max_marks
            if result.exam.exam_type == Exam.ExamType.MID_TERM:
                subject_report['mid_term_marks'] += result.marks_obtained
                subject_report['mid_term_max_marks'] += result.max_marks
            elif result.exam.exam_type == Exam.ExamType.END_OF_TERM:
                subject_report['end_term_marks'] += result.marks_obtained
                subject_report['end_term_max_marks'] += result.max_marks
        subject_reports = []
        total_marks = Decimal('0')
        max_marks = Decimal('0')
        for subject_report in subject_reports_by_id.values():
            mid_term_percentage = (
                subject_report['mid_term_marks'] * Decimal('100') / subject_report['mid_term_max_marks']
                if subject_report['mid_term_max_marks'] else None
            )
            end_term_percentage = (
                subject_report['end_term_marks'] * Decimal('100') / subject_report['end_term_max_marks']
                if subject_report['end_term_max_marks'] else None
            )
            exam_totals = [
                (subject_report['mid_term_marks'], subject_report['mid_term_max_marks']),
                (subject_report['end_term_marks'], subject_report['end_term_max_marks']),
            ]
            exam_totals = [(marks, maximum) for marks, maximum in exam_totals if maximum]
            subject_report['total_marks'] = (
                sum((marks for marks, _ in exam_totals), Decimal('0')) / Decimal(len(exam_totals))
            )
            subject_report['total_max_marks'] = (
                sum((maximum for _, maximum in exam_totals), Decimal('0')) / Decimal(len(exam_totals))
            )
            percentage = subject_report['total_marks'] * Decimal('100') / subject_report['total_max_marks']
            subject_report['percentage'] = percentage
            subject_report['credits'] = grade_for_percentage(percentage)
            subject_report['points'] = integer_grade_for_percentage(percentage)
            subject_report['mid_term_percentage'] = mid_term_percentage
            subject_report['end_term_percentage'] = end_term_percentage
            total_marks += subject_report['total_marks']
            max_marks += subject_report['total_max_marks']
            subject_reports.append(subject_report)
        total_points = sum((subject_report['points'] for subject_report in subject_reports), 0)
        overall_grade = grade_for_aggregate_points(total_points) if subject_reports else None
        overall_percentage = total_marks * Decimal('100') / max_marks if max_marks else None
        report_filter_query = self.request.GET.copy()
        report_filter_query.pop('term', None)
        return_query = report_filter_query.urlencode()
        reports_url = reverse('reports')
        if return_query:
            reports_url = f"{reports_url}?term={term.pk}&{return_query}"
        else:
            reports_url = f"{reports_url}?term={term.pk}"
        parent_access = bool(self.request.user.email) and Guardian.objects.filter(
            email__iexact=self.request.user.email,
            students=student,
        ).exists()
        context.update({
            'student': student,
            'term': term,
            'report_filter_query': report_filter_query.urlencode(),
            'results': results,
            'subject_reports': subject_reports,
            'total_marks': total_marks,
            'max_marks': max_marks,
            'overall_percentage': overall_percentage,
            'overall_points': total_points,
            'total_points': total_points,
            'overall_grade': overall_grade,
            'report_back_url': reverse('parents_portal') if parent_access else reports_url,
            'report_back_label': 'My children' if parent_access else 'Back to termly reports',
        })
        return context


class EventsView(TemplateView):
    template_name = 'tutor/events.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        current_term = get_current_term()
        term_start = current_term.opening_date if current_term else today
        term_end = current_term.closing_date if current_term else today
        first_month = date(term_start.year, term_start.month, 1)
        last_month = date(term_end.year, term_end.month, 1)
        event_dates = {}
        month_events = SchoolEvent.objects.filter(
            start_date__gte=term_start,
            start_date__lte=term_end,
            is_public=True,
        ).order_by('start_date', 'title')
        for event in month_events:
            event_dates.setdefault(event.start_date, []).append(event)

        calendar_builder = calendar.Calendar(firstweekday=calendar.SUNDAY)
        months = []
        month_cursor = first_month
        while month_cursor <= last_month:
            def calendar_day(day_number):
                if not day_number:
                    return {
                        'date': None,
                        'is_current_month': False,
                        'is_in_term': False,
                        'is_today': False,
                        'events': [],
                    }
                day = date(month_cursor.year, month_cursor.month, day_number)
                return {
                    'date': day,
                    'is_current_month': True,
                    'is_in_term': term_start <= day <= term_end,
                    'is_today': day == today,
                    'events': event_dates.get(day, []) if term_start <= day <= term_end else [],
                }

            month_weeks = [
                [calendar_day(day_number) for day_number in week]
                for week in calendar_builder.monthdayscalendar(month_cursor.year, month_cursor.month)
            ]
            months.append({
                'id': f'{month_cursor.year}-{month_cursor.month:02d}',
                'label': month_cursor.strftime('%B %Y'),
                'weeks': month_weeks,
            })
            month_cursor = date(month_cursor.year + (month_cursor.month == 12), month_cursor.month % 12 + 1, 1)

        for index, month in enumerate(months):
            month['previous_id'] = months[index - 1]['id'] if index else None
            month['next_id'] = months[index + 1]['id'] if index + 1 < len(months) else None

        context['calendar_term'] = (
            current_term.name
            if current_term else today.strftime('%B %Y')
        )
        context['calendar_weekdays'] = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        context['calendar_months'] = months
        context['upcoming_events'] = [
            {
                'event': event,
                'visual': EVENT_VISUALS.get(
                    event.event_type,
                    EVENT_VISUALS[SchoolEvent.EventType.OTHER],
                ),
            }
            for event in get_upcoming_events()
        ]
        return context


@teacher_portal_required
def student_report_wizard(request, *, teacher):
    form = ExamManagementForm(request.POST or None)
    classrooms = Classroom.objects.all()
    if teacher.role == Staff.Role.CLASS_TEACHER:
        classrooms = classrooms.filter(class_teacher=teacher)
    else:
        classrooms = classrooms.filter(
            Q(class_teacher=teacher)
            | Q(students__subjects__teacher=teacher)
        ).distinct()
    form.fields['classroom'].queryset = classrooms
    form.fields['term'].queryset = Term.objects.select_related('academic_year').order_by('-opening_date')
    form.fields['subject'].queryset = Subject.objects.filter(teacher=teacher).order_by('name')

    current_term = get_current_term()
    if request.method == 'GET' and current_term is not None:
        form.initial['term'] = current_term.pk

    classroom_id = request.POST.get('classroom') if request.method == 'POST' else None
    selected_classroom = classrooms.filter(pk=classroom_id).first() if classroom_id else None
    if selected_classroom is not None:
        if selected_classroom.name in {'S1', 'S2', 'S3', 'S4'}:
            form.fields['subject'].queryset = form.fields['subject'].queryset.filter(level=Subject.Level.O_LEVEL)
        elif selected_classroom.name in {'S5', 'S6'}:
            form.fields['subject'].queryset = form.fields['subject'].queryset.filter(level=Subject.Level.A_LEVEL)

    if request.method == 'POST':
        if form.is_valid():
            exam = form.save()
            return redirect(
                f'{reverse("staff_marks", kwargs={"exam_id": exam.pk, "subject_id": exam.subject_id})}?report_wizard=1'
            )
        if set(form.errors) == {'__all__'}:
            cleaned = form.cleaned_data
            existing_exam = Exam.objects.filter(
                classroom=cleaned.get('classroom'),
                term=cleaned.get('term'),
                subject=cleaned.get('subject'),
                exam_type=cleaned.get('exam_type'),
            ).first()
            if existing_exam is not None:
                messages.info(request, 'This exam already exists. Edit or delete its saved results below.')
                return redirect(
                    f'{reverse("staff_marks", kwargs={"exam_id": existing_exam.pk, "subject_id": existing_exam.subject_id})}?report_wizard=1'
                )

    return render(request, 'tutor/report_wizard.html', {
        'form': form,
        'step': 1,
        'total_steps': 2,
        'wizard_steps': ['Exam details', 'Exam results'],
        'page_title': 'Create exam details',
        'page_description': 'Choose the class, term, one of your taught subjects, and the exam type.',
        'back_url': reverse('reports'),
    })
