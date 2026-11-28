import re
from urllib.parse import urlparse, parse_qs
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from .models import DriveSource, Recording

ID = re.compile(r'[A-Za-z0-9_-]{1,200}\Z')

def folder_id(value):
    value = value.strip()
    if ID.fullmatch(value): return value
    url = urlparse(value)
    match = re.fullmatch(r'/(?:drive/(?:u/\d+/)?folders)/([A-Za-z0-9_-]{1,200})/?', url.path)
    if url.scheme == 'https' and url.netloc == 'drive.google.com' and match: return match.group(1)
    raise ValueError('Enter a Google Drive folder URL or folder ID.')

def video_id(value):
    url = urlparse(value.strip())
    if url.scheme != 'https' or url.netloc != 'drive.google.com':
        raise ValueError('Enter a valid HTTPS Google Drive video link.')
    if parse_qs(url.query).get('resourcekey'):
        raise ValueError('Resource-key links are not supported. Share the file directly with viewers and use a regular Drive link.')
    match = re.fullmatch(r'/file/d/([A-Za-z0-9_-]{1,200})(?:/(?:view|preview|edit))?/?', url.path)
    if match: return match.group(1)
    ids = parse_qs(url.query).get('id', [])
    if url.path == '/open' and len(ids) == 1 and ID.fullmatch(ids[0]): return ids[0]
    raise ValueError('Enter a Google Drive file link, not a folder link.')

def list_videos(folder):
    import google.auth
    from google.auth.transport.requests import AuthorizedSession
    credentials, _ = google.auth.default(scopes=['https://www.googleapis.com/auth/drive.readonly'])
    with AuthorizedSession(credentials) as session:
        endpoint = 'https://www.googleapis.com/drive/v3/files'
        response = session.get(f'{endpoint}/{folder}', params={'fields':'id,mimeType,trashed','supportsAllDrives':'true'}, timeout=30)
        response.raise_for_status()
        meta = response.json()
        if meta.get('mimeType') != 'application/vnd.google-apps.folder' or meta.get('trashed'):
            raise ValueError('Drive source is not an active folder.')
        token = None
        while True:
            params = {'q':f"'{folder}' in parents and trashed = false and mimeType contains 'video/'", 'fields':'nextPageToken,incompleteSearch,files(id,name,createdTime,mimeType)', 'pageSize':1000,'supportsAllDrives':'true','includeItemsFromAllDrives':'true'}
            if token: params['pageToken'] = token
            response = session.get(endpoint, params=params, timeout=30)
            response.raise_for_status()
            data = response.json()
            if data.get('incompleteSearch'): raise ValueError('Drive returned an incomplete search.')
            for item in data['files']:
                if not ID.fullmatch(item['id']): raise ValueError('Invalid Drive file ID.')
                if item['mimeType'].startswith('video/'): yield item
            token = data.get('nextPageToken')
            if not token: break

def sync_source(source):
    original_folder = source.folder_id
    started = timezone.now()
    try:
        files = list(list_videos(original_folder))
        with transaction.atomic():
            current = DriveSource.objects.select_for_update().get(pk=source.pk)
            if current.folder_id != original_folder: return False
            if current.last_synced and current.last_synced > started: return True
            seen = []
            for item in files:
                seen.append(item['id'])
                if current.recordings.filter(file_id=item['id'],manual=True).exists(): continue
                Recording.objects.update_or_create(source=current,file_id=item['id'],defaults={'title':item['name'][:500], 'recorded_at':parse_datetime(item.get('createdTime','')) if item.get('createdTime') else None,'available':True})
            current.recordings.filter(manual=False).exclude(file_id__in=seen).update(available=False)
            current.last_synced = timezone.now()
            current.sync_error = ''
            current.save(update_fields=['last_synced','sync_error'])
        return True
    except Exception as exc:
        # Never expose credential contents or upstream response bodies.
        DriveSource.objects.filter(pk=source.pk,folder_id=original_folder).update(sync_error=f'Sync failed ({type(exc).__name__}). Check credentials, folder access and Drive API.')
        return False
