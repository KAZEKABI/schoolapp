from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, router, transaction
from django.utils import timezone


class Staff(models.Model):
    class Role(models.TextChoices):
        TEACHER = 'teacher', 'Teacher'
        HEADTEACHER = 'headteacher', 'Headteacher'
        DEPUTY_HEADTEACHER = 'deputy_headteacher', 'Deputy Headteacher'
        DIRECTOR_OF_STUDIES = 'director_of_studies', 'Director of Studies'
        HEAD_OF_DEPARTMENT = 'head_of_department', 'Head of Department'
        CLASS_TEACHER = 'class_teacher', 'Class Teacher'
        LABORATORY_ATTENDANT = 'laboratory_attendant', 'Laboratory Attendant'
        DIRECTOR = 'director', 'Director'
        BURSAR = 'bursar', 'Bursar'
        NURSE = 'nurse', 'Nurse'
        LIBRARIAN = 'librarian', 'Librarian'
        SECURITY_GUARD = 'security_guard', 'Security Guard'
        MATRON = 'matron', 'Matron'
        PATRON = 'patron', 'Patron'
        CATERER = 'caterer', 'Caterer'
        CLEANER = 'cleaner', 'Cleaner'
        DRIVER = 'driver', 'Driver'
        NON_TEACHING = 'non_teaching', 'Non-Teaching Staff'
        ADMIN = 'admin', 'Administrator'
        SUPPORT = 'support', 'Support Staff'

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        related_name='staff_profile',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    email = models.EmailField(blank=True)
    phone_number = models.CharField(max_length=20, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.TEACHER)
    joined_on = models.DateField(default=timezone.now)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['last_name', 'first_name']
        constraints = [
            models.UniqueConstraint(
                fields=['role'],
                condition=models.Q(
                    is_active=True,
                    role__in=[
                        'headteacher',
                        'deputy_headteacher',
                        'director_of_studies',
                        'director',
                    ],
                ),
                name='unique_active_leadership_staff_role',
            ),
        ]

    def full_name(self):
        return f'{self.first_name} {self.last_name}'

    @property
    def staff_category(self):
        return 'Teaching Staff' if self.role in TEACHING_STAFF_ROLES else 'Non-Teaching Staff'

    def __str__(self):
        return self.full_name()


TEACHING_STAFF_ROLES = (
    Staff.Role.TEACHER,
    Staff.Role.HEADTEACHER,
    Staff.Role.DEPUTY_HEADTEACHER,
    Staff.Role.DIRECTOR_OF_STUDIES,
    Staff.Role.DIRECTOR,
    Staff.Role.HEAD_OF_DEPARTMENT,
    Staff.Role.CLASS_TEACHER,
    Staff.Role.LIBRARIAN,
    Staff.Role.LABORATORY_ATTENDANT,
)
NON_TEACHING_STAFF_ROLES = tuple(
    role for role in Staff.Role.values if role not in TEACHING_STAFF_ROLES
)


def staff_role_choice_groups(roles=None):
    allowed_roles = set(roles) if roles is not None else set(Staff.Role.values)
    groups = [
        ('Teaching Staff', [choice for choice in Staff.Role.choices if choice[0] in TEACHING_STAFF_ROLES and choice[0] in allowed_roles]),
        ('Non-Teaching Staff', [choice for choice in Staff.Role.choices if choice[0] in NON_TEACHING_STAFF_ROLES and choice[0] in allowed_roles]),
    ]
    return [(label, choices) for label, choices in groups if choices]


class Subject(models.Model):
    class Level(models.TextChoices):
        O_LEVEL = 'O', 'O-Level'
        A_LEVEL = 'A', 'A-Level'

    class Category(models.TextChoices):
        SCIENCE = 'science', 'Science'
        HUMANITIES = 'humanities', 'Humanities'

    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, blank=True)
    level = models.CharField(max_length=1, choices=Level.choices)
    category = models.CharField(max_length=20, choices=Category.choices)
    paper_count = models.PositiveSmallIntegerField(default=1)
    teacher = models.ForeignKey(
        Staff,
        related_name='subjects',
        on_delete=models.SET_NULL,
        limit_choices_to={'role__in': [Staff.Role.TEACHER, Staff.Role.CLASS_TEACHER]},
        null=True,
        blank=True,
    )
    compulsory_for_s1_s2 = models.BooleanField(default=False)
    compulsory_for_s3_s4 = models.BooleanField(default=False)

    class Meta:
        ordering = ['level', 'category', 'name']
        constraints = [
            models.UniqueConstraint(fields=['name', 'level'], name='unique_subject_name_per_level'),
            models.CheckConstraint(
                condition=models.Q(paper_count__gte=1),
                name='subject_paper_count_positive',
            ),
        ]

    def __str__(self):
        level_name = {'O': 'O-Level', 'A': 'A-Level'}.get(self.level, self.level)
        return f'{self.name} ({level_name})'

    def clean(self):
        super().clean()
        if self.compulsory_for_s1_s2 and self.level != self.Level.O_LEVEL:
            raise ValidationError({'compulsory_for_s1_s2': 'Only O-Level subjects can be compulsory for S1-S2.'})
        if self.compulsory_for_s3_s4 and self.level != self.Level.O_LEVEL:
            raise ValidationError({'compulsory_for_s3_s4': 'Only O-Level subjects can be compulsory for S3-S4.'})
        if self.paper_count < 1:
            raise ValidationError({'paper_count': 'A subject must have at least one paper.'})
        teacher = self.teacher
        if teacher is not None:
            assigned_subjects = Subject.objects.filter(teacher=teacher)
            if self.pk:
                assigned_subjects = assigned_subjects.exclude(pk=self.pk)
            if assigned_subjects.count() >= 2:
                raise ValidationError({'teacher': 'A teacher can be assigned no more than two subjects.'})


class Classroom(models.Model):
    name = models.CharField(max_length=50)
    stream = models.CharField(max_length=50, default='Main')
    academic_year = models.ForeignKey(
        'AcademicYear',
        related_name='classrooms',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    class_teacher = models.ForeignKey(
        Staff,
        related_name='classrooms_led',
        on_delete=models.SET_NULL,
        limit_choices_to={'role__in': [Staff.Role.TEACHER, Staff.Role.CLASS_TEACHER]},
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['name', 'stream', 'academic_year'],
                name='unique_classroom_stream_per_academic_year',
            ),
        ]

    def save(self, *args, **kwargs):
        using = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=using):
            previous_academic_year_id = None
            previous_teacher_id = None
            previous_name = None
            if self.pk:
                previous_values = Classroom.objects.using(using).filter(pk=self.pk).values(
                    'academic_year_id', 'class_teacher_id', 'name',
                ).first()
                if previous_values:
                    previous_academic_year_id = previous_values['academic_year_id']
                    previous_teacher_id = previous_values['class_teacher_id']
                    previous_name = previous_values['name']

            super().save(*args, **kwargs)

            if previous_academic_year_id != self.academic_year_id and self.academic_year_id is not None:
                Student.objects.using(using).filter(classroom_id=self.pk).update(
                    academic_year_id=self.academic_year_id,
                )

            if self.class_teacher_id is not None:
                Staff.objects.using(using).filter(
                    pk=self.class_teacher_id,
                    role=Staff.Role.TEACHER,
                ).update(role=Staff.Role.CLASS_TEACHER)

            if previous_teacher_id and previous_teacher_id != self.class_teacher_id:
                still_leads_class = Classroom.objects.using(using).filter(
                    class_teacher_id=previous_teacher_id,
                ).exists()
                if not still_leads_class:
                    Staff.objects.using(using).filter(
                        pk=previous_teacher_id,
                        role=Staff.Role.CLASS_TEACHER,
                    ).update(role=Staff.Role.TEACHER)

    def __str__(self):
        return f'{self.name} · {self.stream}'


class Student(models.Model):
    class Gender(models.TextChoices):
        FEMALE = 'female', 'Female'
        MALE = 'male', 'Male'

    admission_number = models.CharField(max_length=30, unique=True)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=6, choices=Gender.choices, blank=True)
    classroom = models.ForeignKey(
        Classroom,
        related_name='students',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    academic_year = models.ForeignKey(
        'AcademicYear',
        related_name='students',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    level = models.CharField(
        max_length=1,
        choices=Subject.Level.choices,
        default=Subject.Level.O_LEVEL,
    )
    subjects = models.ManyToManyField(Subject, related_name='students', blank=True)
    enrollment_date = models.DateField(default=timezone.now)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['last_name', 'first_name']

    def full_name(self):
        return f'{self.first_name} {self.last_name}'

    def __str__(self):
        return f'{self.full_name()} ({self.admission_number})'

    def clean(self):
        super().clean()
        classroom = self.classroom
        if classroom is not None and classroom.name in {'S1', 'S2', 'S3', 'S4'} and self.level != Subject.Level.O_LEVEL:
            raise ValidationError({'level': 'Students in S1-S4 must be O-Level.'})
        if classroom is not None and classroom.name in {'S5', 'S6'} and self.level != Subject.Level.A_LEVEL:
            raise ValidationError({'level': 'Students in S5-S6 must be A-Level.'})
        if classroom is not None and classroom.academic_year_id:
            if self.academic_year_id and self.academic_year_id != classroom.academic_year_id:
                raise ValidationError({'academic_year': 'A student must have the same academic year as their classroom.'})
            self.academic_year_id = classroom.academic_year_id

    def save(self, *args, **kwargs):
        if self.classroom_id:
            classroom_year_id = Classroom.objects.filter(pk=self.classroom_id).values_list(
                'academic_year_id', flat=True,
            ).first()
            if classroom_year_id is not None:
                self.academic_year_id = classroom_year_id
        super().save(*args, **kwargs)
        if self.level == Subject.Level.A_LEVEL:
            using = kwargs.get('using') or router.db_for_write(type(self), instance=self)
            self.subjects.set(Subject.objects.using(using).filter(level=Subject.Level.A_LEVEL))


class Guardian(models.Model):
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    relationship = models.CharField(max_length=50, blank=True)
    phone_number = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    students = models.ManyToManyField(Student, related_name='guardians', blank=True)

    class Meta:
        ordering = ['last_name', 'first_name']

    def full_name(self):
        return f'{self.first_name} {self.last_name}'

    def __str__(self):
        return self.full_name()


class AcademicYear(models.Model):
    name = models.CharField(max_length=20, unique=True)
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField(default=False, verbose_name='Current academic year')

    @property
    def status(self):
        if self.is_current:
            return 'Current'
        today = timezone.localdate()
        if self.start_date > today:
            return 'Upcoming'
        if self.end_date < today:
            return 'Inactive'
        return 'Current'

    class Meta:
        ordering = ['-start_date']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F('start_date')),
                name='academic_year_end_after_start',
            ),
            models.UniqueConstraint(fields=['start_date'], name='unique_academic_year_start_date'),
            models.UniqueConstraint(fields=['end_date'], name='unique_academic_year_end_date'),
        ]

    def __str__(self):
        return self.name


class Term(models.Model):
    name = models.CharField(max_length=50)
    opening_date = models.DateField()
    closing_date = models.DateField()
    academic_year = models.ForeignKey(
        AcademicYear,
        related_name='terms',
        on_delete=models.CASCADE,
    )
    is_current = models.BooleanField(default=False, verbose_name='Current term')

    @property
    def status(self):
        if self.is_current:
            return 'Current'
        today = timezone.localdate()
        if self.opening_date > today:
            return 'Upcoming'
        if self.closing_date < today:
            return 'Inactive'
        return 'Current'

    class Meta:
        ordering = ['opening_date']
        constraints = [
            models.UniqueConstraint(
                fields=['academic_year', 'name'],
                name='unique_term_name_per_academic_year',
            ),
            models.CheckConstraint(
                condition=models.Q(closing_date__gte=models.F('opening_date')),
                name='term_closing_after_opening',
            ),
        ]

    def clean(self):
        super().clean()
        if self.academic_year_id:
            terms = Term.objects.filter(academic_year_id=self.academic_year_id)
            if self.pk:
                terms = terms.exclude(pk=self.pk)
            if terms.count() >= 3:
                raise ValidationError({'academic_year': 'An academic year can have no more than three terms.'})

    def __str__(self):
        return self.name


class Exam(models.Model):
    class ExamType(models.TextChoices):
        MID_TERM = 'mid_term', 'Mid-Term Exam'
        END_OF_TERM = 'end_of_term', 'End-of-Term Exam'

    classroom = models.ForeignKey(Classroom, related_name='exams', on_delete=models.CASCADE)
    term = models.ForeignKey(Term, related_name='exams', on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, related_name='exams', on_delete=models.PROTECT)
    exam_type = models.CharField(max_length=20, choices=ExamType.choices, default=ExamType.MID_TERM)

    class Meta:
        ordering = ['classroom__name', 'subject__name']
        constraints = [
            models.UniqueConstraint(
                fields=['classroom', 'term', 'subject', 'exam_type'],
                name='unique_exam_class_term_subject_type',
            ),
        ]

    def clean(self):
        super().clean()

    def __str__(self):
        return f'{self.subject} - {self.classroom} - {self.term} - {self.get_exam_type_display()}'


class ExamResult(models.Model):
    exam = models.ForeignKey(Exam, related_name='results', on_delete=models.CASCADE)
    student = models.ForeignKey(Student, related_name='exam_results', on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, related_name='exam_results', on_delete=models.PROTECT)
    paper_number = models.PositiveSmallIntegerField(default=1)
    marks_obtained = models.DecimalField(max_digits=6, decimal_places=2)
    max_marks = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('100.00'))
    remarks = models.TextField(blank=True)

    class Meta:
        ordering = ['student__last_name', 'student__first_name', 'subject__name']
        constraints = [
            models.UniqueConstraint(
                fields=['exam', 'student', 'subject', 'paper_number'],
                name='unique_exam_result_per_student_subject_paper',
            ),
            models.CheckConstraint(
                condition=models.Q(paper_number__gte=1),
                name='exam_result_paper_number_positive',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(marks_obtained__gte=0)
                    & models.Q(max_marks__gt=0)
                    & models.Q(marks_obtained__lte=models.F('max_marks'))
                ),
                name='exam_result_marks_in_range',
            ),
        ]

    def clean(self):
        super().clean()
        exam_id = self.__dict__.get('exam_id')
        student_id = self.__dict__.get('student_id')
        subject_id = self.__dict__.get('subject_id')
        exam = Exam.objects.filter(pk=exam_id).first() if exam_id else None
        student = Student.objects.filter(pk=student_id).first() if student_id else None
        subject = Subject.objects.filter(pk=subject_id).first() if subject_id else None
        if exam is not None and student is not None:
            if student.classroom != exam.classroom:
                raise ValidationError({'student': 'The student must belong to the exam classroom.'})
        if exam is not None and subject is not None and exam.subject_id != subject.pk:
            raise ValidationError({'subject': 'The subject must be linked to the selected exam.'})
        if student is not None and subject is not None and student.level != subject.level:
            raise ValidationError({'subject': 'The subject level must match the student level.'})
        if student is not None and subject is not None and not student.subjects.filter(pk=subject.pk).exists():
            raise ValidationError({'subject': 'The student must be enrolled in this subject.'})
        paper_number = self.__dict__.get('paper_number')
        if exam is not None and exam.classroom.name in {'S1', 'S2'} and paper_number and paper_number > 1:
            raise ValidationError({'paper_number': 'S1 and S2 subjects have only one paper.'})
        if subject is not None and paper_number and paper_number > subject.paper_count:
            raise ValidationError({'paper_number': 'This subject does not have that many papers.'})

    @property
    def percentage(self):
        if not self.max_marks:
            return 0
        return self.marks_obtained * 100 / self.max_marks

    def __str__(self):
        return f'{self.student} - {self.subject} - {self.marks_obtained}/{self.max_marks}'


class SchoolEvent(models.Model):
    class EventType(models.TextChoices):
        VISITATION = 'visitation', 'Visitation Day'
        OPEN_DAY = 'open_day', 'Open Day'
        DEBATE = 'debate', 'Debate'
        CONFERENCE = 'conference', 'Conference'
        SPORTS = 'sports', 'Sports Event'
        OTHER = 'other', 'Other'

    title = models.CharField(max_length=200)
    event_type = models.CharField(max_length=30, choices=EventType.choices, default=EventType.OTHER)
    description = models.TextField(blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    venue = models.CharField(max_length=200, blank=True)
    is_public = models.BooleanField(default=True)

    class Meta:
        ordering = ['start_date', 'title']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True) | models.Q(end_date__gte=models.F('start_date')),
                name='event_end_date_valid',
            ),
        ]

    def __str__(self):
        return self.title

