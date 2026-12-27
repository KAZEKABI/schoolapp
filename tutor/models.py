from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models


class User(AbstractUser):
    phone_number = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)


class Staff(User):
    class Category(models.TextChoices):
        TEACHING = 'teaching', 'Teaching Staff'
        NON_TEACHING = 'non_teaching', 'Non-Teaching Staff'

    class Role(models.TextChoices):
        HEADTEACHER = 'headteacher', 'Headteacher'
        DEPUTY_HEADTEACHER = 'deputy_headteacher', 'Deputy Headteacher'
        DIRECTOR = 'director', 'Director'
        DIRECTOR_OF_STUDIES = 'director_of_studies', 'Director of Studies'
        CLASS_TEACHER = 'class_teacher', 'Class Teacher'
        TEACHER = 'teacher', 'Teacher'
        CLEANER = 'cleaner', 'Cleaner'
        LIBRARIAN = 'librarian', 'Librarian'
        GATEKEEPER = 'gatekeeper', 'Gatekeeper'
        CATERER = 'caterer', 'Caterer'
        PATRON = 'patron', 'Patron'

    category = models.CharField(max_length=20, choices=Category.choices, default=Category.TEACHING)
    role = models.CharField(max_length=30, choices=Role.choices, default=Role.TEACHER)

    class Meta:
        ordering = ['last_name', 'first_name', 'username']
        constraints = [
            models.UniqueConstraint(
                fields=['role'],
                condition=models.Q(
                    role__in=['headteacher', 'deputy_headteacher', 'director_of_studies', 'director'],
                ),
                name='unique_active_leadership_staff_role',
            ),
        ]

    def full_name(self):
        return f'{self.first_name} {self.last_name}'.strip() or self.username

    @property
    def staff_category(self):
        return self.get_category_display()

    def __str__(self):
        return self.full_name()


class AcademicYear(models.Model):
    class Status(models.TextChoices):
        CURRENT = 'current', 'Current'
        UPCOMING = 'upcoming', 'Upcoming'

    name = models.CharField(max_length=20, unique=True)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.UPCOMING)

    class Meta:
        ordering = ['-start_date']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F('start_date')),
                name='academic_year_end_after_start',
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def is_current(self):
        return self.status == self.Status.CURRENT


class Term(models.Model):
    class Status(models.TextChoices):
        CURRENT = 'current', 'Current'
        UPCOMING = 'upcoming', 'Upcoming'

    name = models.CharField(max_length=50)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.UPCOMING)
    academic_year = models.ForeignKey(
        AcademicYear,
        related_name='terms',
        on_delete=models.PROTECT,
    )

    class Meta:
        ordering = ['start_date']
        constraints = [
            models.UniqueConstraint(
                fields=['academic_year', 'name'],
                name='unique_term_name_per_academic_year',
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F('start_date')),
                name='term_end_after_start',
            ),
        ]

    def __str__(self):
        return self.name


class Classroom(models.Model):
    name = models.CharField(max_length=50)
    stream = models.CharField(max_length=30, blank=True)
    academic_year = models.ForeignKey(
        AcademicYear,
        related_name='classrooms',
        on_delete=models.PROTECT,
    )
    term = models.ForeignKey(
        Term,
        related_name='classrooms',
        on_delete=models.PROTECT,
    )
    class_teacher = models.ForeignKey(
        Staff,
        related_name='classrooms_led',
        on_delete=models.PROTECT,
        limit_choices_to={'role': Staff.Role.CLASS_TEACHER},
    )

    class Meta:
        ordering = ['name', 'stream']
        constraints = [
            models.UniqueConstraint(
                fields=['name', 'stream', 'academic_year'],
                name='unique_classroom_stream_per_academic_year',
            ),
        ]

    def clean(self):
        super().clean()
        if self.term_id and self.academic_year_id and self.term.academic_year_id != self.academic_year_id:
            raise ValidationError({'term': 'The selected term must belong to the selected academic year.'})

    def __str__(self):
        return f'{self.name} · {self.stream}' if self.stream else self.name


class Subject(models.Model):
    class Level(models.TextChoices):
        O_LEVEL = 'O', 'O-Level'
        A_LEVEL = 'A', 'A-Level'

    name = models.CharField(max_length=100, unique=True)
    code = models.CharField('subject code', max_length=20, unique=True)
    level = models.CharField(max_length=1, choices=Level.choices)
    teacher = models.ForeignKey(
        Staff,
        related_name='subjects',
        on_delete=models.PROTECT,
        limit_choices_to={'role__in': [Staff.Role.TEACHER, Staff.Role.CLASS_TEACHER]},
    )

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.get_level_display()})' if self.level else self.name


class Exam(models.Model):
    class Type(models.TextChoices):
        MID_TERM = 'mid_term', 'Mid-Term'
        END_OF_TERM = 'end_of_term', 'End-of-Term'

    name = models.CharField(max_length=100)
    exam_type = models.CharField(max_length=20, choices=Type.choices, default=Type.MID_TERM)
    academic_year = models.ForeignKey(
        AcademicYear,
        related_name='exams',
        on_delete=models.PROTECT,
    )
    term = models.ForeignKey(
        Term,
        related_name='exams',
        on_delete=models.PROTECT,
    )
    classroom = models.ForeignKey(
        Classroom,
        related_name='exams',
        on_delete=models.PROTECT,
    )

    class Meta:
        ordering = ['academic_year__start_date', 'term__start_date', 'classroom__name', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['classroom', 'term', 'exam_type'],
                name='unique_exam_type_per_class_term',
            ),
        ]

    def clean(self):
        super().clean()
        if self.term_id and self.academic_year_id and self.term.academic_year_id != self.academic_year_id:
            raise ValidationError({'term': 'The selected term must belong to the selected academic year.'})
        if self.classroom_id:
            if self.academic_year_id and self.classroom.academic_year_id != self.academic_year_id:
                raise ValidationError({'classroom': 'The classroom must belong to the selected academic year.'})
            if self.term_id and self.classroom.term_id != self.term_id:
                raise ValidationError({'classroom': 'The classroom must be assigned to the selected term.'})

    def __str__(self):
        return f'{self.name} — {self.classroom} — {self.get_exam_type_display()}'


class GradingReference(models.Model):
    class Scale(models.TextChoices):
        MARKS = 'marks', 'Subject marks'
        AGGREGATE_POINTS = 'aggregate_points', 'Aggregate points'

    scale = models.CharField(max_length=20, choices=Scale.choices)
    minimum = models.PositiveSmallIntegerField()
    maximum = models.PositiveSmallIntegerField()
    credit = models.CharField(max_length=5, blank=True)
    points = models.PositiveSmallIntegerField(null=True, blank=True)
    grade = models.CharField(max_length=10, blank=True)

    class Meta:
        ordering = ['scale', 'minimum']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(maximum__gte=models.F('minimum')),
                name='grading_reference_max_after_min',
            ),
            models.UniqueConstraint(
                fields=['scale', 'minimum', 'maximum'],
                name='unique_grading_reference_range',
            ),
        ]

    @classmethod
    def for_value(cls, scale, value):
        return cls.objects.filter(scale=scale, minimum__lte=value, maximum__gte=value).first()

    def clean(self):
        super().clean()
        if self.scale == self.Scale.MARKS and (not self.credit or self.points is None or self.grade):
            raise ValidationError('Subject-mark ranges require a credit and points only.')
        if self.scale == self.Scale.AGGREGATE_POINTS and (not self.grade or self.credit or self.points is not None):
            raise ValidationError('Aggregate-point ranges require a grade only.')

    def __str__(self):
        label = f'{self.minimum}–{self.maximum}'
        if self.scale == self.Scale.MARKS:
            return f'{label}: {self.credit} ({self.points} points)'
        return f'{label}: Grade {self.grade}'


class ExamResult(models.Model):
    exam = models.ForeignKey(Exam, related_name='results', on_delete=models.CASCADE)
    student = models.ForeignKey('Student', related_name='exam_results', on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, related_name='exam_results', on_delete=models.PROTECT)
    marks = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        ordering = ['student__last_name', 'student__first_name', 'subject__name']
        constraints = [
            models.UniqueConstraint(
                fields=['exam', 'student', 'subject'],
                name='unique_student_subject_exam_result',
            ),
            models.CheckConstraint(
                condition=models.Q(marks__gte=0) & models.Q(marks__lte=100),
                name='exam_result_marks_between_zero_and_100',
            ),
        ]

    def clean(self):
        super().clean()
        if self.exam_id and self.student_id:
            exam = Exam.objects.select_related('classroom').get(pk=self.exam_id)
            if self.student.classroom_id != exam.classroom_id:
                raise ValidationError({'student': 'The student must belong to the exam classroom.'})
        if self.student_id and self.subject_id and not self.student.subjects.filter(pk=self.subject_id).exists():
            raise ValidationError({'subject': 'The student must be enrolled in this subject.'})

    def _paired_results(self):
        if not self.pk or not self.exam_id or not self.student_id or not self.subject_id:
            return [self] if self.marks is not None else []
        if not hasattr(self, '_paired_results_cache'):
            self._paired_results_cache = list(
                ExamResult.objects.filter(
                    student_id=self.student_id,
                    subject_id=self.subject_id,
                    exam__classroom_id=self.exam.classroom_id,
                    exam__term_id=self.exam.term_id,
                    exam__academic_year_id=self.exam.academic_year_id,
                    exam__exam_type__in=[Exam.Type.MID_TERM, Exam.Type.END_OF_TERM],
                ).select_related('exam')
            )
        return self._paired_results_cache

    def _result_for_type(self, exam_type):
        return next(
            (result for result in self._paired_results() if result.exam.exam_type == exam_type),
            None,
        )

    @property
    def mid_term_marks(self):
        result = self._result_for_type(Exam.Type.MID_TERM)
        return result.marks if result else None

    @property
    def end_term_marks(self):
        result = self._result_for_type(Exam.Type.END_OF_TERM)
        return result.marks if result else None

    @property
    def average_marks(self):
        values = (self.mid_term_marks, self.end_term_marks)
        if any(mark is None for mark in values):
            return None
        return sum(values, Decimal('0')) / Decimal('2')

    def _points_for_type(self, exam_type):
        result = self._result_for_type(exam_type)
        if result is None:
            return None
        reference = GradingReference.for_value(GradingReference.Scale.MARKS, result.marks)
        return reference.points if reference else None

    @property
    def mid_term_points(self):
        return self._points_for_type(Exam.Type.MID_TERM)

    @property
    def end_term_points(self):
        return self._points_for_type(Exam.Type.END_OF_TERM)

    @property
    def average_points(self):
        values = (self.mid_term_points, self.end_term_points)
        if any(point is None for point in values):
            return None
        return sum((Decimal(point) for point in values), Decimal('0')) / Decimal('2')

    @property
    def credit(self):
        reference = GradingReference.for_value(GradingReference.Scale.MARKS, self.marks)
        return reference.credit if reference else None

    @property
    def points(self):
        reference = GradingReference.for_value(GradingReference.Scale.MARKS, self.marks)
        return reference.points if reference else None

    @property
    def average_credit(self):
        average = self.average_marks
        reference = GradingReference.for_value(GradingReference.Scale.MARKS, average) if average is not None else None
        return reference.credit if reference else None

    @property
    def average_mark_points(self):
        average = self.average_marks
        reference = GradingReference.for_value(GradingReference.Scale.MARKS, average) if average is not None else None
        return reference.points if reference else None

    def __str__(self):
        return f'{self.student} — {self.subject} — {self.marks}'


class Student(models.Model):
    class Gender(models.TextChoices):
        FEMALE = 'female', 'Female'
        MALE = 'male', 'Male'

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=6, choices=Gender.choices, blank=True)
    guardian = models.ForeignKey(
        'Guardian',
        related_name='students',
        on_delete=models.PROTECT,
    )
    classroom = models.ForeignKey(
        Classroom,
        related_name='students',
        on_delete=models.PROTECT,
    )
    subjects = models.ManyToManyField(Subject, related_name='students', blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['last_name', 'first_name']

    def full_name(self):
        return f'{self.first_name} {self.last_name}'

    def __str__(self):
        return self.full_name()


class Guardian(User):
    class Relationship(models.TextChoices):
        MOTHER = 'mother', 'Mother'
        FATHER = 'father', 'Father'
        UNCLE = 'uncle', 'Uncle'
        AUNTIE = 'auntie', 'Auntie'
        BROTHER = 'brother', 'Brother'
        SISTER = 'sister', 'Sister'
        COUSIN = 'cousin', 'Cousin'

    relationship = models.CharField(max_length=20, choices=Relationship.choices)

    class Meta:
        ordering = ['last_name', 'first_name', 'username']

    def full_name(self):
        return f'{self.first_name} {self.last_name}'.strip() or self.username

    def __str__(self):
        return self.full_name()
