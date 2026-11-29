from django.db import transaction
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, ValidationError
from core.access import visible_courses
from courses.models import Batch
from .models import DriveSource, Recording, Completion
from .drive import folder_id, video_id, sync_source


def batches(user):
    qs = Batch.objects.filter(is_active=True,course__is_active=True)
    if user.role == 'admin': return qs
    if user.role == 'trainer': return qs.filter(trainer=user)
    if user.role == 'student': return qs.filter(memberships__student=user,memberships__is_active=True)
    return qs.none()


def manager(user):
    if user.role not in ('admin','trainer'): raise PermissionDenied()

class ClassroomView(APIView):
    def get(self, request):
        result = []
        for batch in batches(request.user).select_related('course'):
            source = DriveSource.objects.filter(batch=batch).first()
            item = {'id':batch.pk,'title':batch.title,'course':batch.course.title,'recordings':[]}
            if source:
                if request.user.role in ('admin','trainer'):
                    item.update(folder_id=source.folder_id,last_synced=source.last_synced,sync_error=source.sync_error)
                recordings = source.recordings.filter(available=True).annotate(completed=Exists(Completion.objects.filter(recording_id=OuterRef('pk'),student=request.user))).order_by('recorded_at','title','pk')
                item['recordings'] = [{'id':r.pk,'title':r.title,'recorded_at':r.recorded_at,'completed':r.completed,'manual':r.manual,'preview_url':f'https://drive.google.com/file/d/{r.file_id}/preview'} for r in recordings]
            result.append(item)
        return Response(result,headers={'Cache-Control':'no-store'})

class ClassroomCoursesView(APIView):
    def get(self, request):
        if request.user.role != 'student':
            raise PermissionDenied()
        courses = visible_courses(request.user).filter(is_active=True).prefetch_related('topics').order_by('title')
        return Response([
            {
                'id': course.pk,
                'title': course.title,
                'description': course.description,
                'topics': [
                    {'id': topic.pk, 'title': topic.title, 'description': topic.description,
                     'learning_objectives': topic.learning_objectives}
                    for topic in course.topics.all()
                ],
            }
            for course in courses
        ], headers={'Cache-Control': 'no-store'})


class SourceView(APIView):
    def put(self, request, pk):
        manager(request.user)
        batch = get_object_or_404(batches(request.user),pk=pk)
        raw = request.data.get('folder','')
        if not isinstance(raw,str): raise ValidationError('Invalid folder.')
        try: fid = folder_id(raw)
        except ValueError as e: raise ValidationError(str(e))
        with transaction.atomic():
            source, created = DriveSource.objects.get_or_create(batch=batch,defaults={'folder_id':fid})
            if not created and source.folder_id != fid:
                source.recordings.filter(manual=False).update(available=False)
                source.folder_id = fid
                source.last_synced = None
                source.sync_error = ''
                source.save()
        return Response({'detail':'Folder saved. Automatic synchronization will import videos.'})
    def delete(self, request, pk):
        manager(request.user)
        batch = get_object_or_404(batches(request.user),pk=pk)
        with transaction.atomic():
            source = DriveSource.objects.select_for_update().filter(batch=batch).first()
            if source:
                source.recordings.filter(manual=False).delete()
                source.folder_id = ''
                source.last_synced = None
                source.sync_error = ''
                source.save()
        return Response(status=204)
    def post(self, request, pk):
        manager(request.user)
        source = get_object_or_404(DriveSource,batch__in=batches(request.user),batch_id=pk)
        if not source.folder_id: raise ValidationError('Connect a folder first.')
        if not sync_source(source): return Response({'detail':'Sync failed. Check Drive configuration and permissions.'},status=502)
        return Response({'detail':'Synchronization complete.'})

class CompletionView(APIView):
    def post(self, request, pk):
        if request.user.role != 'student': raise PermissionDenied()
        recording = get_object_or_404(Recording,pk=pk,available=True,source__batch__in=batches(request.user))
        done = request.data.get('completed')
        if type(done) is not bool: raise ValidationError('completed must be a boolean.')
        if done: Completion.objects.get_or_create(recording=recording,student=request.user)
        else: Completion.objects.filter(recording=recording,student=request.user).delete()
        return Response({'completed':done})

class ManualRecordingView(APIView):
    def post(self, request, pk):
        manager(request.user)
        batch = get_object_or_404(batches(request.user), pk=pk)
        raw = request.data.get('url')
        title = request.data.get('title')
        if not isinstance(raw, str) or not isinstance(title, str) or not title.strip() or len(title.strip()) > 500:
            raise ValidationError('Provide a video URL and title (1–500 characters).')
        try: fid = video_id(raw)
        except ValueError as exc: raise ValidationError(str(exc))
        with transaction.atomic():
            source, _ = DriveSource.objects.get_or_create(batch=batch, defaults={'folder_id':''})
            source = DriveSource.objects.select_for_update().get(pk=source.pk)
            if Recording.objects.filter(source=source, file_id=fid, manual=True).exists():
                raise ValidationError({
                    'detail': 'This Google Drive video is already in this batch. Use a link to a different video to add another recording.',
                })
            recording, _ = Recording.objects.update_or_create(source=source, file_id=fid, defaults={'title':title.strip(),'manual':True,'available':True})
        return Response({'id':recording.pk,'detail':'Recording saved.'})

class ManualRecordingDeleteView(APIView):
    def delete(self, request, pk):
        manager(request.user)
        recording = get_object_or_404(Recording, pk=pk, manual=True, source__batch__in=batches(request.user))
        recording.delete()
        return Response(status=204)
