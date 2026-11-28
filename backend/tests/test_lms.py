from unittest.mock import patch
from django.test import TestCase
from rest_framework.test import APIClient
from accounts.models import User
from courses.models import Course, Batch, BatchMembership
from lms.models import DriveSource, Recording, Completion
from lms.drive import folder_id, sync_source

class LMSTests(TestCase):
    def setUp(self):
        self.admin=User.objects.create_user('admin@example.com',name='Admin',role='admin')
        self.trainer=User.objects.create_user('trainer@example.com',name='Trainer',role='trainer')
        self.other=User.objects.create_user('other@example.com',name='Other',role='trainer')
        self.student=User.objects.create_user('student@example.com',name='Student',role='student')
        self.outsider=User.objects.create_user('outsider@example.com',name='Outsider',role='student')
        self.course=Course.objects.create(title='AI',trainer=self.trainer)
        self.batch=Batch.objects.create(title='Batch A',course=self.course,trainer=self.trainer)
        BatchMembership.objects.create(batch=self.batch,student=self.student)
        self.source=DriveSource.objects.create(batch=self.batch,folder_id='folder123')
        self.client=APIClient()
    def login(self,user): self.client.force_authenticate(user=user)
    def videos(self): return [{'id':'video1','name':'Class 01.mp4','createdTime':'2026-11-01T10:00:00Z','mimeType':'video/mp4'}]
    def test_folder_validation(self):
        self.assertEqual(folder_id('https://drive.google.com/drive/u/0/folders/abc_123?usp=sharing'),'abc_123')
        with self.assertRaises(ValueError): folder_id('https://evil.example/drive/folders/abc')
    @patch('lms.drive.list_videos')
    def test_sync_idempotent_removal_and_failure(self, mock):
        mock.return_value=self.videos()
        self.assertTrue(sync_source(self.source)); self.assertTrue(sync_source(self.source))
        self.assertEqual(Recording.objects.count(),1)
        mock.side_effect=RuntimeError('secret')
        self.assertFalse(sync_source(self.source)); self.assertTrue(Recording.objects.get().available)
        self.source.refresh_from_db(); self.assertNotIn('secret',self.source.sync_error)
        mock.side_effect=None; mock.return_value=[]
        self.assertTrue(sync_source(self.source)); self.assertFalse(Recording.objects.get().available)
    def test_batch_access_and_completion(self):
        recording=Recording.objects.create(source=self.source,file_id='video1',title='Class 01')
        endpoint=f'/api/lms/recordings/{recording.pk}/completion/'
        self.login(self.outsider)
        self.assertEqual(self.client.get('/api/lms/classroom/').json(),[])
        self.assertEqual(self.client.post(endpoint,{'completed':True},format='json').status_code,404)
        self.login(self.student)
        data=self.client.get('/api/lms/classroom/').json()[0]
        self.assertNotIn('folder_id',data); self.assertEqual(len(data['recordings']),1)
        self.assertEqual(self.client.post(endpoint,{'completed':True},format='json').status_code,200)
        self.assertTrue(Completion.objects.filter(student=self.student,recording=recording).exists())
        self.assertEqual(self.client.post(endpoint,{'completed':False},format='json').status_code,200)
        BatchMembership.objects.filter(batch=self.batch,student=self.student).update(is_active=False)
        self.assertEqual(self.client.get('/api/lms/classroom/').json(),[])
    def test_source_roles_and_replacement(self):
        endpoint=f'/api/lms/sources/{self.batch.pk}/'
        recording=Recording.objects.create(source=self.source,file_id='video1',title='Class 01')
        self.login(self.student); self.assertEqual(self.client.put(endpoint,{'folder':'new'},format='json').status_code,403)
        self.login(self.other); self.assertEqual(self.client.put(endpoint,{'folder':'new'},format='json').status_code,404)
        self.login(self.admin); self.assertEqual(self.client.put(endpoint,{'folder':'new'},format='json').status_code,200)
        recording.refresh_from_db(); self.assertFalse(recording.available)
    @patch('lms.drive.list_videos')
    def test_manual_and_folder_coexist(self, mock):
        endpoint=f'/api/lms/batches/{self.batch.pk}/recordings/'
        self.login(self.other)
        payload={'url':'https://drive.google.com/file/d/video1/view','title':'Manual class'}
        self.assertEqual(self.client.post(endpoint,payload,format='json').status_code,404)
        self.login(self.admin)
        self.assertEqual(self.client.post(endpoint,payload,format='json').status_code,200)
        mock.return_value=self.videos()
        self.assertTrue(sync_source(self.source))
        self.assertEqual(Recording.objects.count(),1)
        mock.return_value=[]
        self.assertTrue(sync_source(self.source))
        self.assertTrue(Recording.objects.get().available)
        self.client.delete(f'/api/lms/sources/{self.batch.pk}/')
        self.assertTrue(Recording.objects.get().manual)
        self.login(self.student)
        self.assertEqual(len(self.client.get('/api/lms/classroom/').json()[0]['recordings']),1)
    def test_manual_without_folder(self):
        self.source.delete()
        self.login(self.admin)
        endpoint=f'/api/lms/batches/{self.batch.pk}/recordings/'
        self.assertEqual(self.client.post(endpoint,{'url':'https://evil.example/file/d/x/view','title':'X'},format='json').status_code,400)
        self.assertEqual(self.client.post(endpoint,{'url':'https://drive.google.com/file/d/abc/view','title':'X'},format='json').status_code,200)
        self.assertEqual(DriveSource.objects.get().folder_id,'')

    def test_new_manual_recording_preserves_batch_history(self):
        endpoint = f'/api/lms/batches/{self.batch.pk}/recordings/'
        self.login(self.admin)
        first = self.client.post(endpoint, {
            'url': 'https://drive.google.com/file/d/video1/view', 'title': 'First class',
        }, format='json')
        self.assertEqual(first.status_code, 200)
        self.login(self.student)
        self.assertEqual(self.client.post(
            f"/api/lms/recordings/{first.json()['id']}/completion/",
            {'completed': True}, format='json',
        ).status_code, 200)
        self.login(self.admin)
        duplicate = self.client.post(endpoint, {
            'url': 'https://drive.google.com/open?id=video1', 'title': 'Replacement title',
        }, format='json')
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn('already in this batch', duplicate.json()['detail'])
        self.assertEqual(self.client.post(endpoint, {
            'url': 'https://drive.google.com/file/d/video2/view', 'title': 'Second class',
        }, format='json').status_code, 200)

        for user in (self.admin, self.student):
            self.login(user)
            recordings = self.client.get('/api/lms/classroom/').json()[0]['recordings']
            self.assertEqual([recording['title'] for recording in recordings], ['First class', 'Second class'])
            self.assertEqual(recordings[0]['completed'], user == self.student)
