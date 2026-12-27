import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tutor', '0002_academicyear_term_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='classroom',
            name='academic_year',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='classrooms',
                to='tutor.academicyear',
            ),
        ),
        migrations.AlterField(
            model_name='classroom',
            name='term',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='classrooms',
                to='tutor.term',
            ),
        ),
    ]
