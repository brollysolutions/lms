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

class DirectConversation(models.Model):
    first = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    second = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['first', 'second'], name='unique_direct_chat_pair'),
            models.CheckConstraint(condition=models.Q(first__lt=models.F('second')), name='ordered_direct_chat_pair'),
        ]


class ChatMessage(models.Model):
    direct = models.ForeignKey(DirectConversation, null=True, on_delete=models.CASCADE, related_name='messages')
    batch = models.ForeignKey('courses.Batch', null=True, on_delete=models.CASCADE, related_name='chat_messages')
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    text = models.TextField(blank=True)
    attachment_name = models.CharField(max_length=255, blank=True)
    attachment = models.BinaryField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=(models.Q(direct__isnull=False, batch__isnull=True) |
                       models.Q(direct__isnull=True, batch__isnull=False)),
            name='chat_message_has_one_destination',
        )]
