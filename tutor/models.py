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


class Classroom(models.Model):
    name = models.CharField(max_length=50)
    stream = models.CharField(max_length=30, blank=True)

    class Meta:
        ordering = ['name', 'stream']
        constraints = [
            models.UniqueConstraint(fields=['name', 'stream'], name='unique_classroom_name_stream'),
        ]

    def __str__(self):
        return f'{self.name} · {self.stream}' if self.stream else self.name


class Subject(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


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
