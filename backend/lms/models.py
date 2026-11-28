from django.conf import settings
from django.db import models

class DriveSource(models.Model):
    batch = models.OneToOneField('courses.Batch', on_delete=models.CASCADE, related_name='drive_source')
    folder_id = models.CharField(max_length=200)
    last_synced = models.DateTimeField(null=True, blank=True)
    sync_error = models.CharField(max_length=300, blank=True)

class Recording(models.Model):
    source = models.ForeignKey(DriveSource, on_delete=models.CASCADE, related_name='recordings')
    file_id = models.CharField(max_length=200)
    title = models.CharField(max_length=500)
    recorded_at = models.DateTimeField(null=True, blank=True)
    available = models.BooleanField(default=True)
    manual = models.BooleanField(default=False)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['source','file_id'], name='unique_drive_recording')]

class Completion(models.Model):
    recording = models.ForeignKey(Recording, on_delete=models.CASCADE)
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['recording','student'], name='unique_recording_completion')]
