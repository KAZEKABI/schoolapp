from django.contrib.auth.models import AbstractUser
from django.db import models


class Staff(AbstractUser):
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

    phone_number = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.TEACHING)
    role = models.CharField(max_length=30, choices=Role.choices, default=Role.TEACHER)

    class Meta:
        ordering = ['last_name', 'first_name', 'username']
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
        return f'{self.first_name} {self.last_name}'.strip() or self.username

    @property
    def staff_category(self):
        return self.get_category_display()

    def __str__(self):
        return self.full_name()
