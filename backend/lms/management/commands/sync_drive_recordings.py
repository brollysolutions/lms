import time
from django.core.management.base import BaseCommand
from lms.models import DriveSource
from lms.drive import sync_source

class Command(BaseCommand):
    help = 'Synchronize active batch Drive folders once, or continuously with --watch.'
    def add_arguments(self, parser):
        parser.add_argument('--watch',action='store_true')
        parser.add_argument('--interval',type=int,default=300)
    def handle(self,*args,**options):
        while True:
            for source in DriveSource.objects.filter(batch__is_active=True,batch__course__is_active=True).exclude(folder_id="").iterator():
                ok = sync_source(source)
                self.stdout.write(f'Batch {source.batch_id}: {"synced" if ok else "failed"}')
            if not options['watch']: return
            time.sleep(max(60,options['interval']))
