from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tutor', '0004_remove_academicyear_is_current_academicyear_status'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='term',
            name='term_closing_after_opening',
        ),
        migrations.RenameField(
            model_name='term',
            old_name='opening_date',
            new_name='start_date',
        ),
        migrations.RenameField(
            model_name='term',
            old_name='closing_date',
            new_name='end_date',
        ),
        migrations.RemoveField(
            model_name='term',
            name='is_current',
        ),
        migrations.AlterModelOptions(
            name='term',
            options={'ordering': ['start_date']},
        ),
        migrations.AddConstraint(
            model_name='term',
            constraint=models.CheckConstraint(
                condition=models.Q(('end_date__gte', models.F('start_date'))),
                name='term_end_after_start',
            ),
        ),
    ]
