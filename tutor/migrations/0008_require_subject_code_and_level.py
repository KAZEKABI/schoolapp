from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tutor', '0007_subject_code_subject_level'),
    ]

    operations = [
        migrations.AlterField(
            model_name='subject',
            name='code',
            field=models.CharField(max_length=20, unique=True, verbose_name='subject code'),
        ),
        migrations.AlterField(
            model_name='subject',
            name='level',
            field=models.CharField(
                choices=[('O', 'O-Level'), ('A', 'A-Level')],
                max_length=1,
            ),
        ),
    ]
