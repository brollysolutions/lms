import io
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from core.access import IsManager, visible_batches
from core.models import audit
from core.spreadsheets import parse_date, read_table, table_response
from courses.models import Batch, BatchMembership
from .models import BatchFee, FeePayment, PAYMENT_METHODS, StudentFee
from .services import (METHOD_LABELS, batch_summary, branch_summary, dashboard, filtered_batches, filtered_payments,
                       method_split, monthly_collections, student_ledger)

METHOD_ALIASES = {**{key: key for key, _ in PAYMENT_METHODS}, **{label.lower(): key for key, label in PAYMENT_METHODS},
                  'neft': 'bank', 'imps': 'bank', 'rtgs': 'bank', 'bank': 'bank', 'gpay': 'upi', 'phonepe': 'upi',
                  'paytm': 'upi', 'online': 'razorpay', 'debit card': 'card', 'credit card': 'card', 'loan': 'emi'}


class FinanceFilter(serializers.Serializer):
    course = serializers.IntegerField(required=False, min_value=1)
    batch = serializers.IntegerField(required=False, min_value=1)
    branch = serializers.IntegerField(required=False, min_value=-1)  # -1 = batches without a branch
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)


def filters_from(request):
    data = FinanceFilter(data={key: value for key, value in request.query_params.items() if value})
    data.is_valid(raise_exception=True)
    return data.validated_data


def parse_amount(value, label='amount'):
    try:
        amount = Decimal(str(value).replace(',', '').replace('₹', '').strip())
    except (InvalidOperation, ValueError):
        raise serializers.ValidationError(f'Enter a valid {label}.')
    if not amount.is_finite() or amount < 0 or amount > Decimal('99999999.99'):
        raise serializers.ValidationError(f'Enter a valid {label}.')
    return round(amount, 2)


class FinanceDashboardView(APIView):
    permission_classes = [IsManager]

    def get(self, request):
        return Response(dashboard(filters_from(request), request.user))


class BatchLedgerView(APIView):
    """Fee setting and student balances for one batch."""
    permission_classes = [IsManager]

    def get(self, request, pk):
        batch = get_object_or_404(visible_batches(request.user).select_related('course', 'trainer'), pk=pk)
        summary, ledger = batch_summary([batch])
        payments = (FeePayment.objects.filter(batch=batch).select_related('student', 'recorded_by')[:300])
        return Response({
            'batch': summary[0], 'students': ledger,
            'payments': [payment_data(payment) for payment in payments],
        })

    def patch(self, request, pk):
        batch = get_object_or_404(visible_batches(request.user), pk=pk)
        amount = parse_amount(request.data.get('fee', ''), 'fee')
        previous = getattr(BatchFee.objects.filter(batch=batch).first(), 'amount', None)
        BatchFee.objects.update_or_create(batch=batch, defaults={'amount': amount})
        audit(request.user, 'finance.batch_fee_set', batch, previous=str(previous), fee=str(amount))
        return self.get(request, pk)


class StudentFeeView(APIView):
    permission_classes = [IsManager]

    def post(self, request, pk):
        batch = get_object_or_404(visible_batches(request.user), pk=pk)
        student_id = request.data.get('student')
        if not BatchMembership.objects.filter(batch=batch, student_id=student_id, is_active=True).exists():
            raise serializers.ValidationError('Select a student of this batch.')
        if request.data.get('fee') in (None, ''):
            StudentFee.objects.filter(batch=batch, student_id=student_id).delete()
            audit(request.user, 'finance.student_fee_cleared', batch, student_id=student_id)
        else:
            amount = parse_amount(request.data['fee'], 'fee')
            StudentFee.objects.update_or_create(batch=batch, student_id=student_id, defaults={'amount': amount})
            audit(request.user, 'finance.student_fee_set', batch, student_id=student_id, fee=str(amount))
        return Response(status=204)


def payment_data(payment):
    return {
        'id': payment.pk, 'receipt': f'RCPT-{payment.pk:06d}', 'batch': payment.batch_id, 'student': payment.student_id,
        'student_name': payment.student.name, 'amount': float(payment.amount), 'paid_on': payment.paid_on,
        'method': payment.method, 'method_label': METHOD_LABELS.get(payment.method, payment.method),
        'reference': payment.reference, 'note': payment.note, 'source': payment.source,
        'paid_to': payment.paid_to, 'screenshot_url': payment.screenshot_url,
        'recorded_by': payment.recorded_by.name if payment.recorded_by else None,
    }


class PaymentSerializer(serializers.Serializer):
    batch = serializers.IntegerField(min_value=1)
    student = serializers.IntegerField(min_value=1)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    paid_on = serializers.DateField()
    method = serializers.ChoiceField(choices=PAYMENT_METHODS)
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default='')
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')

    def validate(self, attrs):
        if not visible_batches(self.context['request'].user).filter(pk=attrs['batch']).exists():
            raise serializers.ValidationError('Select a batch of your courses.')
        if not BatchMembership.objects.filter(batch_id=attrs['batch'], student_id=attrs['student'], is_active=True).exists():
            raise serializers.ValidationError('The student is not an active member of this batch.')
        attrs['reference'] = attrs['reference'].strip()
        return attrs


class PaymentListView(APIView):
    permission_classes = [IsManager]

    def get(self, request):
        filters = filters_from(request)
        payments = filtered_payments(filtered_batches(filters, request.user), filters).select_related('student', 'recorded_by')
        return Response([payment_data(payment) for payment in payments[:500]])

    def post(self, request):
        data = PaymentSerializer(data=request.data, context={'request': request})
        data.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                payment = FeePayment.objects.create(**{key: value for key, value in data.validated_data.items()
                                                       if key not in ('batch', 'student')},
                                                    batch_id=data.validated_data['batch'],
                                                    student_id=data.validated_data['student'], recorded_by=request.user)
                audit(request.user, 'finance.payment_recorded', payment, amount=str(payment.amount))
        except IntegrityError as error:
            raise serializers.ValidationError({'reference': 'This reference is already recorded for the batch.'}) from error
        payment = FeePayment.objects.select_related('student', 'recorded_by').get(pk=payment.pk)
        return Response(payment_data(payment), status=201)


class PaymentDetailView(APIView):
    permission_classes = [IsManager]

    def delete(self, request, pk):
        if request.user.role != 'admin':
            raise PermissionDenied('Only the admin can delete payments.')
        payment = get_object_or_404(FeePayment, pk=pk)
        audit(request.user, 'finance.payment_deleted', payment, amount=str(payment.amount),
              student_id=payment.student_id, batch_id=payment.batch_id, reference=payment.reference)
        payment.delete()
        return Response(status=204)


class PaymentUploadView(APIView):
    """Import payments from a CSV or Excel file. Rows with an already-recorded reference are skipped."""
    permission_classes = [IsManager]
    parser_classes = [MultiPartParser]

    def post(self, request):
        default_batch = None
        if request.data.get('batch'):
            default_batch = visible_batches(request.user).filter(pk=request.data['batch']).first() if str(request.data['batch']).isdigit() else None
            if default_batch is None:
                raise serializers.ValidationError({'batch': 'Select a valid batch.'})
        rows = read_table(request.FILES.get('file'), ['email', 'amount'],
                          ['batch', 'paid_on', 'date', 'method', 'mode', 'reference', 'transaction_id', 'utr', 'note', 'fee'],
                          max_rows=2000)
        batches = {str(b.pk): b for b in visible_batches(request.user)}
        batches.update({b.title.strip().lower(): b for b in batches.values()})
        emails = {row.get('email', '').strip().lower() for _, row in rows}
        students = {u.email: u for u in User.objects.filter(email__in=emails, role='student')}
        members = set(BatchMembership.objects.filter(student__in=students.values(), is_active=True)
                      .values_list('batch_id', 'student_id'))
        member_batches = {}
        for batch_id, student_id in members:
            member_batches.setdefault(student_id, []).append(batch_id)
        prepared, seen = [], set()
        for number, row in rows:
            try:
                email = row['email'].strip().lower()
                student = students.get(email)
                if not student:
                    raise serializers.ValidationError(f'{email or "Email"} is not a student account.')
                batch_key = row.get('batch', '').strip().lower()
                batch = batches.get(batch_key) if batch_key else default_batch
                if batch is None and not batch_key and len(member_batches.get(student.pk, [])) == 1:
                    batch = batches[str(member_batches[student.pk][0])]
                if batch is None:
                    raise serializers.ValidationError('Select a batch, or add a batch column with the batch title or ID.')
                if (batch.pk, student.pk) not in members:
                    raise serializers.ValidationError(f'{email} is not an active member of {batch.title}.')
                amount = parse_amount(row['amount'])
                fee = parse_amount(row['fee'], 'fee') if row.get('fee') else None
                if amount <= 0 and fee is None:
                    raise serializers.ValidationError('Enter an amount greater than zero.')
                raw_date = row.get('paid_on') or row.get('date')
                paid_on = parse_date(raw_date) if raw_date else datetime.now().date()
                raw_method = (row.get('method') or row.get('mode') or 'other').strip().lower()
                method = METHOD_ALIASES.get(raw_method)
                if method is None:
                    raise serializers.ValidationError(f'Unknown payment method "{raw_method}".')
                reference = (row.get('reference') or row.get('transaction_id') or row.get('utr') or '').strip()[:80]
                if reference and (batch.pk, reference) in seen:
                    raise serializers.ValidationError(f'Reference {reference} appears twice in the file.')
                seen.add((batch.pk, reference))
            except serializers.ValidationError as error:
                detail = error.detail[0] if isinstance(error.detail, list) else error.detail
                raise serializers.ValidationError(f'Row {number}: {detail}')
            prepared.append({'batch': batch, 'student': student, 'amount': amount, 'paid_on': paid_on, 'method': method,
                             'reference': reference, 'note': (row.get('note') or '').strip()[:200], 'fee': fee})
        existing = set(FeePayment.objects.filter(batch__in={p['batch'] for p in prepared}, reference__in={
            p['reference'] for p in prepared if p['reference']}).values_list('batch_id', 'reference'))
        created = skipped = fees = 0
        total = Decimal('0')
        with transaction.atomic():
            for item in prepared:
                if item['fee'] is not None:
                    StudentFee.objects.update_or_create(batch=item['batch'], student=item['student'],
                                                        defaults={'amount': item['fee']})
                    fees += 1
                if item['amount'] <= 0:
                    continue
                if item['reference'] and (item['batch'].pk, item['reference']) in existing:
                    skipped += 1
                    continue
                FeePayment.objects.create(batch=item['batch'], student=item['student'], amount=item['amount'],
                                          paid_on=item['paid_on'], method=item['method'], reference=item['reference'],
                                          note=item['note'], source='upload', recorded_by=request.user)
                created += 1
                total += item['amount']
            audit(request.user, 'finance.payments_uploaded', request.user, created=created, skipped=skipped,
                  amount=str(total), file=request.FILES['file'].name[:120])
        return Response({'created': created, 'skipped': skipped, 'fees_updated': fees, 'amount': float(total),
                         'rows': len(prepared)}, status=201)


def gst_split(amount):
    taxable = round(amount / Decimal('1.18'), 2)
    gst = amount - taxable
    half = round(gst / 2, 2)
    return taxable, half, gst - half


REPORTS = {
    'branch-summary': 'Branch-wise summary',
    'batch-summary': 'Batch-wise collections and performance',
    'student-dues': 'Student dues (outstanding fees)',
    'payment-register': 'Payment register',
    'monthly-collections': 'Monthly collections',
    'method-summary': 'Collections by payment method',
    'gst-summary': 'GST summary (18% inclusive)',
}


def build_report(kind, filters, user=None):
    batches = filtered_batches(filters, user)
    if kind == 'branch-summary':
        summary, ledger = batch_summary(batches, filters)
        headers = ['Branch', 'Admission Team', 'Trainers', 'Batches', 'Active batches', 'Students', 'Admissions this month',
                   'Total billed', 'Received', 'Pending', 'Collection %', 'Average score %', 'Pass rate %', 'Certificates']
        blank = lambda value: '' if value is None else value
        rows = [[r['name'], r['sales_team'], r['trainers'], r['batches'], r['active_batches'], r['students'],
                 r['admissions_this_month'], r['billed'], r['received'], r['pending'], blank(r['collection_rate']),
                 blank(r['average_score']), blank(r['pass_rate']), r['certificates']]
                for r in branch_summary(summary, ledger, user)]
    elif kind == 'batch-summary':
        summary, _ = batch_summary(batches, filters)
        headers = ['Batch', 'Branch', 'Course', 'Trainer', 'Status', 'Students', 'Fee per student', 'Total billed', 'Received',
                   'Pending', 'Collection %', 'Fully paid', 'Unpaid', 'Average score %', 'Pass rate %', 'Certificates']
        rows = [[r['title'], r['branch_name'] or '', r['course_title'], r['trainer_name'], 'Active' if r['is_active'] else 'Archived', r['students'],
                 r['fee'], r['billed'], r['received'], r['pending'], r['collection_rate'] if r['collection_rate'] is not None else '',
                 r['paid_students'], r['unpaid_students'], r['average_score'] if r['average_score'] is not None else '',
                 r['pass_rate'] if r['pass_rate'] is not None else '', r['certificates']] for r in summary]
        if summary:
            rows.append(['TOTAL', '', '', '', '', sum(r['students'] for r in summary), '', round(sum(r['billed'] for r in summary), 2),
                         round(sum(r['received'] for r in summary), 2), round(sum(r['pending'] for r in summary), 2),
                         '', sum(r['paid_students'] for r in summary), sum(r['unpaid_students'] for r in summary), '', '',
                         sum(r['certificates'] for r in summary)])
    elif kind == 'student-dues':
        ledger, _, _ = student_ledger(batches, filters)
        headers = ['Admission No.', 'Student', 'Email', 'Phone', 'Batch', 'Course', 'Reg fee', 'Fee', 'Paid', 'Pending', 'Status', 'Last payment']
        rows = [[r['admission_number'], r['name'], r['email'], r['phone'], r['batch_title'], r['course_title'], r['registration_fee'],
                 r['fee'], r['paid'], r['pending'],
                 r['status'].replace('_', ' ').title(), r['last_payment'].isoformat() if r['last_payment'] else '']
                for r in sorted(ledger, key=lambda r: -r['pending'])]
    elif kind == 'payment-register':
        payments = filtered_payments(batches, filters).select_related('student', 'batch__course', 'recorded_by').order_by('paid_on', 'id')
        headers = ['Date', 'Receipt', 'Admission No.', 'Student', 'Email', 'Batch', 'Course', 'Method', 'Reference', 'Amount',
                   'Paid to', 'Screenshot', 'Source', 'Recorded by', 'Note']
        rows = [[p.paid_on.isoformat(), f'RCPT-{p.pk:06d}', p.student.admission_number, p.student.name, p.student.email,
                 p.batch.title, p.batch.course.title, METHOD_LABELS.get(p.method, p.method), p.reference, float(p.amount),
                 p.paid_to, p.screenshot_url, p.get_source_display(), p.recorded_by.name if p.recorded_by else '', p.note]
                for p in payments]
    elif kind == 'monthly-collections':
        headers = ['Month', 'Payments', 'Amount']
        rows = [[r['label'], r['payments'], r['amount']] for r in monthly_collections(batches, filters, months=0)]
    elif kind == 'method-summary':
        headers = ['Method', 'Payments', 'Amount']
        rows = [[r['label'], r['payments'], r['amount']] for r in method_split(batches, filters)]
    elif kind == 'gst-summary':
        headers = ['Month', 'Gross collections', 'Taxable value', 'CGST 9%', 'SGST 9%', 'Total GST']
        rows = []
        for r in monthly_collections(batches, filters, months=0):
            gross = Decimal(str(r['amount']))
            taxable, cgst, sgst = gst_split(gross)
            rows.append([r['label'], float(gross), float(taxable), float(cgst), float(sgst), float(cgst + sgst)])
    else:
        raise NotFound('Unknown report.')
    return headers, rows


def pdf_table(title, subtitle, headers, rows):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape
    buffer = io.BytesIO()
    styles = getSampleStyleSheet()
    cell = styles['BodyText'].clone('cell', fontSize=7.5, leading=9)
    data = [[Paragraph(f'<b>{escape(str(h))}</b>', cell) for h in headers]]
    data += [[Paragraph(escape(str(v)), cell) for v in row] for row in rows] or [[Paragraph('No records', cell)] + [''] * (len(headers) - 1)]
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#facc15')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f7f8fa')]),
        ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#dfe2e7')), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story = [Paragraph(escape(title), styles['Title']), Paragraph(escape(subtitle), styles['Normal']), Spacer(1, 12), table]
    SimpleDocTemplate(buffer, pagesize=landscape(A4), title=title, leftMargin=24, rightMargin=24).build(story)
    buffer.seek(0)
    return buffer


class AdmissionsUploadView(APIView):
    """Upload the admissions sheet: creates students, enrols them, sets fees and records new payments."""
    permission_classes = [IsManager]
    parser_classes = [MultiPartParser]

    def post(self, request):
        from .admissions import import_admissions
        batch = None
        if request.data.get('batch'):
            batch = visible_batches(request.user).filter(pk=request.data['batch']).first() if str(request.data['batch']).isdigit() else None
            if batch is None:
                raise serializers.ValidationError({'batch': 'Select a valid batch.'})
        branch = None
        if request.data.get('branch'):
            from core.access import head_branches
            from courses.models import Branch
            value = str(request.data['branch'])
            branch = Branch.objects.filter(pk=value).first() if value.isdigit() else None
            if branch is None or (request.user.role != 'admin' and branch.pk not in head_branches(request.user)):
                raise serializers.ValidationError({'branch': 'Select your branch.'})
            if batch is not None and batch.branch_id != branch.pk:
                raise serializers.ValidationError({'batch': 'Select a batch of this branch.'})
        batch_only = str(request.data.get('batch_only', '')).lower() in ('1', 'true')
        if batch_only and batch is None:
            raise serializers.ValidationError({'batch': 'Select the batch to upload into.'})
        if batch_only and not batch.is_active:
            raise serializers.ValidationError({'batch': 'This batch is archived. Reactivate it first.'})
        return Response(import_admissions(request.FILES.get('file'), request.user, batch, branch, batch_only=batch_only),
                        status=201)


class FinanceReportView(APIView):
    permission_classes = [IsManager]

    def get(self, request, kind):
        if kind == 'catalog':
            return Response([{'id': key, 'title': title} for key, title in REPORTS.items()])
        if kind not in REPORTS:
            raise NotFound('Unknown report.')
        filters = filters_from(request)
        headers, rows = build_report(kind, filters, request.user)
        file_format = request.query_params.get('format', 'json')
        stamp = datetime.now().strftime('%Y%m%d')
        if file_format in ('csv', 'xlsx'):
            return table_response(f'{kind}-{stamp}', headers, rows, file_format, title=REPORTS[kind])
        if file_format == 'pdf':
            scope = ', '.join(f'{key}: {value}' for key, value in filters.items()) or 'All batches'
            return FileResponse(pdf_table(REPORTS[kind], f'Generated {datetime.now():%d %b %Y %H:%M} · {scope}', headers, rows),
                                as_attachment=True, filename=f'{kind}-{stamp}.pdf', content_type='application/pdf')
        return Response({'title': REPORTS[kind], 'headers': headers, 'rows': rows})
