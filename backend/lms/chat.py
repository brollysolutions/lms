from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.http import content_disposition_header
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from .models import ChatMessage, DirectConversation
from .views import batches


class MessageInput(serializers.Serializer):
    text = serializers.CharField(max_length=4000, required=False, allow_blank=True, default='')
    attachment = serializers.FileField(required=False, max_length=255)

    def validate_attachment(self, file):
        if file.size > 2 * 1024 * 1024:
            raise serializers.ValidationError('Attach a file of 2 MB or less.')
        return file

    def validate(self, data):
        if not data['text'] and 'attachment' not in data:
            raise serializers.ValidationError('Enter a message or attach a file.')
        return data


def peers(user):
    return User.objects.filter(
        role='student', is_active=True,
        batchmembership__is_active=True, batchmembership__batch__in=batches(user),
    ).exclude(pk=user.pk).distinct()


def destination(user, kind, target, sending=False):
    if kind == 'batch':
        return {'batch': get_object_or_404(batches(user), pk=target)}
    if kind == 'moderation' and user.role == 'admin' and not sending:
        return {'direct': get_object_or_404(DirectConversation, pk=target)}
    if kind != 'direct' or user.role != 'student':
        raise PermissionDenied()
    peer = get_object_or_404(peers(user), pk=target)
    first, second = sorted([user.pk, peer.pk])
    pair = {'first_id': first, 'second_id': second}
    if sending:
        thread, _ = DirectConversation.objects.get_or_create(**pair)
    else:
        thread = DirectConversation.objects.filter(**pair).first()
    return {'direct': thread} if thread else None


def message_data(message):
    return {
        'id': message.pk, 'sender_id': message.sender_id,
        'sender': message.sender.name if message.sender else 'Former member',
        'text': message.text, 'created_at': message.created_at,
        'attachment': message.attachment_name,
    }


class ChatDirectory(APIView):
    def get(self, request):
        user = request.user
        rooms = [
            {'kind': 'batch', 'id': batch.pk, 'title': batch.title}
            for batch in batches(user).order_by('title', 'pk')
        ]
        if user.role == 'student':
            rooms += [
                {'kind': 'direct', 'id': peer.pk, 'title': peer.name}
                for peer in peers(user).order_by('name', 'pk')
            ]
        if user.role == 'admin':
            rooms += [
                {'kind': 'moderation', 'id': thread.pk, 'title': f'{thread.first.name} and {thread.second.name}'}
                for thread in DirectConversation.objects.filter(messages__isnull=False)
                .select_related('first', 'second').distinct().order_by('-pk')
            ]
        return Response(rooms, headers={'Cache-Control': 'no-store'})


class ChatMessages(APIView):
    def get(self, request, kind, target):
        room = destination(request.user, kind, target)
        if not room:
            return Response([], headers={'Cache-Control': 'no-store'})
        rows = ChatMessage.objects.filter(**room)
        before = request.query_params.get('before')
        if before is not None:
            try:
                cursor = int(before)
                if not 0 < cursor < 2 ** 63:
                    raise ValueError
            except ValueError:
                raise ValidationError({'before': 'Enter a valid message ID.'})
            rows = rows.filter(pk__lt=cursor)
        rows = rows.defer('attachment').select_related('sender').order_by('-pk')[:50]
        return Response([message_data(row) for row in reversed(rows)], headers={'Cache-Control': 'no-store'})

    def post(self, request, kind, target):
        payload = MessageInput(data=request.data)
        payload.is_valid(raise_exception=True)
        room = destination(request.user, kind, target, sending=True)
        file = payload.validated_data.get('attachment')
        message = ChatMessage.objects.create(
            **room, sender=request.user, text=payload.validated_data['text'],
            attachment_name=file.name if file else '', attachment=file.read() if file else None,
        )
        return Response(message_data(message), status=201)


class ChatAttachment(APIView):
    def get(self, request, kind, target, message):
        room = destination(request.user, kind, target)
        rows = ChatMessage.objects.filter(**room) if room else ChatMessage.objects.none()
        item = get_object_or_404(rows.exclude(attachment_name=''), pk=message)
        response = HttpResponse(item.attachment, content_type='application/octet-stream')
        response['Content-Disposition'] = content_disposition_header(True, item.attachment_name)
        response['Cache-Control'] = 'no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response
