import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tutor', '0008_require_subject_code_and_level'),
    ]

    operations = [
        migrations.AlterField(
            model_name='classroom',
            name='class_teacher',
            field=models.ForeignKey(
                limit_choices_to={'role': 'class_teacher'},
                on_delete=django.db.models.deletion.PROTECT,
                related_name='classrooms_led',
                to='tutor.staff',
            ),
        ),
    ]
