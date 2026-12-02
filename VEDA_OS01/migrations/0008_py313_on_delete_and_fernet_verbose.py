# Generated for Python 3.13 / Django 5.2 port.
# Additive only: on_delete=CASCADE (Django 1.9 default) and str verbose_name on
# EncryptedTextField (historical migration stored bytes). No column type changes.

from django.db import migrations, models
import django.db.models.deletion
import fernet_fields.fields


class Migration(migrations.Migration):

    dependencies = [
        ('VEDA_OS01', '0007_auto_20180213_0746'),
    ]

    operations = [
        migrations.AlterField(
            model_name='encode',
            name='encode_destination',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                to='VEDA_OS01.Destination',
            ),
        ),
        migrations.AlterField(
            model_name='transcriptcredentials',
            name='api_key',
            field=fernet_fields.fields.EncryptedTextField(
                max_length=255,
                verbose_name='API key',
            ),
        ),
        migrations.AlterField(
            model_name='transcriptcredentials',
            name='api_secret',
            field=fernet_fields.fields.EncryptedTextField(
                max_length=255,
                verbose_name='API secret',
            ),
        ),
        migrations.AlterField(
            model_name='transcriptprocessmetadata',
            name='video',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='transcript_processes',
                to='VEDA_OS01.Video',
            ),
        ),
        migrations.AlterField(
            model_name='url',
            name='encode_profile',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                to='VEDA_OS01.Encode',
            ),
        ),
        migrations.AlterField(
            model_name='url',
            name='videoID',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                to='VEDA_OS01.Video',
            ),
        ),
        migrations.AlterField(
            model_name='video',
            name='inst_class',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                to='VEDA_OS01.Course',
            ),
        ),
    ]
