from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from courses.models import Batch, BatchMembership, Course


class ChatAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for name, role in [('trainer', 'trainer'), ('admin', 'admin'), ('first', 'student'),
                           ('second', 'student'), ('outsider', 'student')]:
            setattr(cls, name, User.objects.create(email=f'{name}@example.com', name=name, role=role))
        course = Course.objects.create(title='Demo', trainer=cls.trainer)
        cls.batch = Batch.objects.create(title='Batch A', trainer=cls.trainer, course=course)
        for student in [cls.first, cls.second]:
            BatchMembership.objects.create(batch=cls.batch, student=student)

    def test_direct_messages_attachment_and_moderation(self):
        client = APIClient()
        peer_path = f'/api/chat/direct/{self.second.pk}/'
        reverse_path = f'/api/chat/direct/{self.first.pk}/'
        client.force_authenticate(self.first)
        response = client.post(peer_path, {
            'text': 'Hello',
            'attachment': SimpleUploadedFile('notes.txt', b'hello'),
        }, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        message_id = response.data['id']

        client.force_authenticate(self.second)
        self.assertEqual(client.get(reverse_path).data[0]['text'], 'Hello')
        attachment_path = f'{reverse_path}attachments/{message_id}/'
        download = client.get(attachment_path)
        self.assertEqual(download.content, b'hello')
        self.assertIn('attachment', download['Content-Disposition'])

        client.force_authenticate(self.outsider)
        self.assertEqual(client.get(attachment_path).status_code, 404)
        self.assertEqual(client.post(reverse_path, {'text': 'Hello'}, format='json').status_code, 404)

        client.force_authenticate(self.admin)
        room = next(room for room in client.get('/api/chat/').data if room['kind'] == 'moderation')
        moderation_path = f"/api/chat/moderation/{room['id']}/"
        self.assertEqual(client.get(moderation_path).data[0]['id'], message_id)
        self.assertEqual(client.post(moderation_path, {'text': 'Hello'}, format='json').status_code, 403)

        BatchMembership.objects.filter(batch=self.batch, student=self.second).update(is_active=False)
        client.force_authenticate(self.second)
        self.assertEqual(client.get(reverse_path).status_code, 404)

    def test_batch_chat_is_scoped_to_the_batch(self):
        client = APIClient()
        path = f'/api/chat/batch/{self.batch.pk}/'
        client.force_authenticate(self.trainer)
        self.assertEqual(client.post(path, {'text': 'Welcome'}, format='json').status_code, 201)
        client.force_authenticate(self.first)
        self.assertEqual(client.get(path).data[0]['text'], 'Welcome')
        client.force_authenticate(self.outsider)
        self.assertEqual(client.get(path).status_code, 404)
        self.assertEqual(client.post(path, {'text': 'Hello'}, format='json').status_code, 404)
