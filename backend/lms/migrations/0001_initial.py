from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    initial = True
    dependencies = [('courses','0002_batch_batchmembership'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name='DriveSource', fields=[('id',models.BigAutoField(primary_key=True,serialize=False,auto_created=True,verbose_name='ID')),('folder_id',models.CharField(max_length=200)),('last_synced',models.DateTimeField(null=True,blank=True)),('sync_error',models.CharField(max_length=300,blank=True)),('batch',models.OneToOneField(to='courses.batch',on_delete=deletion.CASCADE,related_name='drive_source'))]),
        migrations.CreateModel(name='Recording', fields=[('id',models.BigAutoField(primary_key=True,serialize=False,auto_created=True,verbose_name='ID')),('file_id',models.CharField(max_length=200)),('title',models.CharField(max_length=500)),('recorded_at',models.DateTimeField(null=True,blank=True)),('available',models.BooleanField(default=True)),('source',models.ForeignKey(to='lms.drivesource',on_delete=deletion.CASCADE,related_name='recordings'))]),
        migrations.CreateModel(name='Completion', fields=[('id',models.BigAutoField(primary_key=True,serialize=False,auto_created=True,verbose_name='ID')),('recording',models.ForeignKey(to='lms.recording',on_delete=deletion.CASCADE)),('student',models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=deletion.CASCADE))]),
        migrations.AddConstraint(model_name='recording',constraint=models.UniqueConstraint(fields=['source','file_id'],name='unique_drive_recording')),
        migrations.AddConstraint(model_name='completion',constraint=models.UniqueConstraint(fields=['recording','student'],name='unique_recording_completion')),
    ]
