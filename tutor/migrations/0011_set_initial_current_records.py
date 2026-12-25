from django.db import migrations
from django.utils import timezone


def set_initial_current_records(apps, schema_editor):
    AcademicYear = apps.get_model('tutor', 'AcademicYear')
    Term = apps.get_model('tutor', 'Term')
    today = timezone.localdate()

    academic_year = AcademicYear.objects.filter(
        start_date__lte=today,
        end_date__gte=today,
    ).first()
    if academic_year is not None:
        AcademicYear.objects.update(is_current=False)
        AcademicYear.objects.filter(pk=academic_year.pk).update(is_current=True)

    term = Term.objects.filter(
        opening_date__lte=today,
        closing_date__gte=today,
    ).first()
    if term is not None:
        Term.objects.update(is_current=False)
        Term.objects.filter(pk=term.pk).update(is_current=True)


class Migration(migrations.Migration):
    dependencies = [
        ('tutor', '0010_academicyear_is_current_term_is_current'),
    ]

    operations = [
        migrations.RunPython(set_initial_current_records, migrations.RunPython.noop),
    ]
