from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('tutor', '0002_exam_exam_time'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='term',
            name='is_current',
        ),
    ]