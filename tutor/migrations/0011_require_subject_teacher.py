import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tutor', '0010_subject_teacher'),
    ]

    operations = [
        migrations.AlterField(
            model_name='subject',
            name='teacher',
            field=models.ForeignKey(
                limit_choices_to={'role__in': ['teacher', 'class_teacher']},
                on_delete=django.db.models.deletion.PROTECT,
                related_name='subjects',
                to='tutor.staff',
            ),
        ),
    ]
