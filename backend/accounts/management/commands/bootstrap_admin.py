from getpass import getpass
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from accounts.models import User


class Command(BaseCommand):
    help = 'Create the single platform administrator with a password.'

    def add_arguments(self, parser):
        parser.add_argument('email')
        parser.add_argument('--name', required=True)

    def handle(self, *args, **options):
        email = options['email'].strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            raise CommandError('Provide a valid email address.')
        if User.objects.filter(role='admin').exists():
            raise CommandError('An admin already exists. Only one admin is permitted.')
        if User.objects.filter(email=email).exists():
            raise CommandError('This email belongs to an existing account.')
        admin = User(email=email, name=options['name'], role='admin', is_staff=True, is_superuser=True)
        password = getpass('Admin password: ')
        if password != getpass('Confirm admin password: '):
            raise CommandError('Passwords do not match.')
        try:
            validate_password(password, admin)
        except ValidationError as error:
            raise CommandError(' '.join(error.messages))
        admin.set_password(password)
        admin.save()
        self.stdout.write(self.style.SUCCESS('Admin account created.'))
