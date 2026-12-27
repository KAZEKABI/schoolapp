from django.contrib.auth.models import AbstractUser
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


class Student(models.Model):
    class Gender(models.TextChoices):
        FEMALE = 'female', 'Female'
        MALE = 'male', 'Male'

    admission_number = models.CharField(max_length=30, unique=True)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=6, choices=Gender.choices, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['last_name', 'first_name']

    def full_name(self):
        return f'{self.first_name} {self.last_name}'

    def __str__(self):
        return f'{self.full_name()} ({self.admission_number})'


class Guardian(User):
    students = models.ManyToManyField(
        Student,
        through='GuardianStudent',
        related_name='guardians',
        blank=True,
    )

    class Meta:
        ordering = ['last_name', 'first_name', 'username']

    def full_name(self):
        return f'{self.first_name} {self.last_name}'.strip() or self.username

    def __str__(self):
        return self.full_name()


class GuardianStudent(models.Model):
    class Relationship(models.TextChoices):
        MOTHER = 'mother', 'Mother'
        FATHER = 'father', 'Father'
        UNCLE = 'uncle', 'Uncle'
        AUNTIE = 'auntie', 'Auntie'
        BROTHER = 'brother', 'Brother'
        SISTER = 'sister', 'Sister'
        COUSIN = 'cousin', 'Cousin'

    guardian = models.ForeignKey(Guardian, related_name='student_relationships', on_delete=models.CASCADE)
    student = models.ForeignKey(Student, related_name='guardian_relationships', on_delete=models.CASCADE)
    relationship = models.CharField(max_length=20, choices=Relationship.choices)

    class Meta:
        ordering = ['student__last_name', 'student__first_name', 'guardian__last_name', 'guardian__first_name']
        constraints = [
            models.UniqueConstraint(fields=['guardian', 'student'], name='unique_guardian_student_relationship'),
        ]

    def __str__(self):
        return f'{self.guardian} — {self.get_relationship_display()} of {self.student}'
