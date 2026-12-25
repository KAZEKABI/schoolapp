from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('tutor', '0003_remove_term_is_current'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='academicyear',
            name='is_current',
        ),
    ]