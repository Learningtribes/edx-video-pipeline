from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('VEDA_OS01', '0007_auto_20180213_0746'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='course',
            name='review_proc',
        ),
        migrations.RemoveField(
            model_name='course',
            name='sg_projID',
        ),
    ]