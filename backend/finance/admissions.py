"""Import the Digital Brolly admissions sheet.

Columns: Name, Email, Phone, Month, Batch, Reg Fee, Total Amount, Paid, Pending, Payment Date, Payment Mode,
Paid to, Payment Screenshots, Admission Number.

- The student's fee for the batch is Total Amount + Reg Fee (the registration fee is charged on top).
- Paid is the running total paid so far. Each upload records only the increase since the amounts already
  recorded, so the same sheet can be uploaded again every month without double counting.
- Month is the payment month; it dates the new payment when Payment Date is blank.
"""
import re
from calendar import month_abbr, month_name
from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.core.validators import URLValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from rest_framework import serializers

from accounts.models import User
from accounts.serializers import InviteSerializer, phone_field
from core.access import home_branch, visible_batches
from core.models import audit
from core.spreadsheets import parse_date, read_table
from courses.models import BatchMembership, CourseEnrollment
from .models import FeePayment, StudentFee

REQUIRED = ['name', 'email', 'batch', 'total_amount', 'paid']
OPTIONAL = ['branch', 'phone', 'month', 'reg_fee', 'pending', 'payment_date', 'payment_mode', 'paid_to',
            'payment_screenshots', 'admission_number']
TEMPLATE_HEADERS = ['Name', 'Email', 'Phone', 'Month', 'Branch', 'Batch', 'Reg Fee', 'Total Amount', 'Paid', 'Pending',
                    'Payment Date', 'Payment Mode', 'Paid to', 'Payment Screenshots', 'Admission Number']
MONTHS = {name.lower(): index for index, name in enumerate(month_name) if name}
MONTHS.update({name.lower(): index for index, name in enumerate(month_abbr) if name})
MONTHS['sept'] = 9
ZERO = Decimal('0')


def money(value, label):
    from .views import parse_amount
    if value in (None, ''):
        return ZERO
    return parse_amount(value, label)


def month_start(value, today):
    """First day of a month written as 'Jan', 'January 2027', '01-2027', '2027-01' or a full date."""
    text = str(value).strip().lower().replace(',', ' ')
    if not text:
        return None
    try:
        return parse_date(text).replace(day=1)
    except serializers.ValidationError:
        pass
    match = re.fullmatch(r"([a-z]+)[\s\-/']*(\d{2}|\d{4})?", text)
    if match and match.group(1) in MONTHS:
        year = match.group(2)
        year = int(year) + (2000 if year and len(year) == 2 else 0) if year else today.year
        return date(year, MONTHS[match.group(1)], 1)
    match = re.fullmatch(r'(\d{1,2})[\-/](\d{4})|(\d{4})[\-/](\d{1,2})', text)
    if match:
        month, year = (match.group(1), match.group(2)) if match.group(1) else (match.group(4), match.group(3))
        if 1 <= int(month) <= 12:
            return date(int(year), int(month), 1)
    raise serializers.ValidationError(f'Use a month like "Jan 2027" or "01-2027", not "{value}".')


def payment_method(value):
    from .views import METHOD_ALIASES
    raw = str(value or '').strip()
    key = raw.lower()
    if key in METHOD_ALIASES:
        return METHOD_ALIASES[key], ''
    for alias, method in METHOD_ALIASES.items():
        if alias in key.split() or (len(alias) > 3 and alias in key):
            return method, ''
    return ('other', f'Mode: {raw}') if raw else ('other', '')


def screenshot(value):
    url = str(value or '').strip()
    if not url:
        return ''
    try:
        URLValidator(schemes=['http', 'https'])(url)
    except DjangoValidationError as error:
        raise serializers.ValidationError('Payment Screenshots must be a link starting with https://.') from error
    if len(url) > 500:
        raise serializers.ValidationError('The screenshot link is too long.')
    return url


def import_admissions(upload, actor, default_batch=None, branch=None, batch_only=False):
    """`branch` limits the sheet to one branch's batches (the upload made from a branch).

    `batch_only` (the upload made from one batch): only Name and Email are required, every row goes into
    `default_batch`, and fees or payments are set only when their columns are filled in.
    """
    if batch_only:
        required = ['name', 'email']
        optional = [column for column in REQUIRED + OPTIONAL if column not in required]
    else:
        required, optional = REQUIRED, OPTIONAL
    rows = read_table(upload, required, optional, max_rows=3000)
    today = date.today()
    batches, branch_batches = {}, defaultdict(dict)
    scope = visible_batches(actor).select_related('course', 'branch')
    if branch is not None:
        scope = scope.filter(branch=branch)
    for batch in scope:
        batches[str(batch.pk)] = batch
        batches.setdefault(batch.title.strip().lower(), batch)
        if batch.branch:
            # The same batch title can run at several branches; the Branch column picks one.
            for name in (str(batch.branch_id), batch.branch.name.strip().lower()):
                branch_batches[name][str(batch.pk)] = batch
                branch_batches[name].setdefault(batch.title.strip().lower(), batch)
    emails = {row['email'].strip().lower() for _, row in rows}
    existing = {user.email: user for user in User.objects.filter(email__in=emails)}
    numbers = {row.get('admission_number', '').strip() for _, row in rows} - {''}
    taken = dict(User.objects.filter(admission_number__in=numbers).values_list('admission_number', 'email'))

    errors, prepared, seen_numbers = [], [], {}
    for number, row in rows:
        try:
            email = row['email'].strip().lower()
            user = existing.get(email)
            if user and user.role != 'student':
                raise serializers.ValidationError(f'{email} belongs to a staff account.')
            profile = None
            if user is None:
                data = InviteSerializer(data={key: value for key, value in
                                              {'name': row['name'], 'email': email, 'phone': row.get('phone', '')}.items() if value})
                if not data.is_valid():
                    raise serializers.ValidationError('; '.join(f'{k}: {" ".join(map(str, v))}' for k, v in data.errors.items()))
                profile = data.validated_data
            phone = row.get('phone', '').strip()
            if phone and user is not None:
                phone = phone_field().run_validation(phone)
            key = row.get('batch', '').strip().lower()
            named_branch = row.get('branch', '').strip().lower()
            if batch_only:
                batch = default_batch
                if key and key not in (str(batch.pk), batch.title.strip().lower()):
                    raise serializers.ValidationError(
                        f'Batch "{row["batch"]}" is not {batch.title}. Leave Batch empty or upload the row from its own batch.')
            elif named_branch:
                if named_branch not in branch_batches:
                    raise serializers.ValidationError(f'Branch "{row["branch"]}" has none of your batches.')
                batch = branch_batches[named_branch].get(key) if key else default_batch
                if batch is not None and batch.branch_id is not None and named_branch not in (str(batch.branch_id), batch.branch.name.lower()):
                    raise serializers.ValidationError(f'Batch {batch.title} is not at branch {row["branch"]}.')
                if batch is None:
                    raise serializers.ValidationError(f'Batch "{row["batch"]}" was not found at branch {row["branch"]}.')
            else:
                batch = batches.get(key) if key else default_batch
            if batch is None:
                raise serializers.ValidationError(f'Batch "{row["batch"]}" was not found among your batches.')
            admission = row.get('admission_number', '').strip()[:40]
            if admission:
                if taken.get(admission, email) != email or seen_numbers.get(admission, email) != email:
                    raise serializers.ValidationError(f'Admission Number {admission} already belongs to another student.')
                seen_numbers[admission] = email
            has_fee = not batch_only or row.get('total_amount', '') != ''
            if not has_fee and row.get('reg_fee', '') != '':
                raise serializers.ValidationError('Reg Fee needs a Total Amount on the same row.')
            has_paid = not batch_only or row.get('paid', '') != ''
            total, reg = money(row.get('total_amount'), 'Total Amount'), money(row.get('reg_fee'), 'Reg Fee')
            paid = money(row.get('paid'), 'Paid')
            pending = money(row.get('pending'), 'Pending') if row.get('pending', '') != '' else None
            month = month_start(row.get('month'), today) if row.get('month') else None
            paid_on = parse_date(row['payment_date']) if row.get('payment_date') else (month or today)
            method, method_note = payment_method(row.get('payment_mode'))
            prepared.append({
                'row': number, 'email': email, 'name': row['name'].strip(), 'phone': phone,
                'profile': profile, 'batch': batch, 'admission': admission, 'fee': total + reg, 'reg': reg,
                'paid': paid, 'pending': pending, 'has_fee': has_fee, 'has_paid': has_paid, 'paid_on': paid_on, 'method': method, 'note': method_note,
                'paid_to': row.get('paid_to', '').strip()[:80], 'screenshot': screenshot(row.get('payment_screenshots')),
            })
        except serializers.ValidationError as error:
            detail = error.detail
            while isinstance(detail, (list, dict)):
                detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
            errors.append(f'Row {number}: {detail}')
    if errors:
        raise serializers.ValidationError({'errors': errors[:50], 'count': len(errors)})

    # Amounts already recorded per (batch, student), so Paid is applied as a running total.
    recorded = defaultdict(lambda: ZERO)
    for row in (FeePayment.objects.filter(batch__in={p['batch'] for p in prepared}, student__email__in=emails)
                .values('batch_id', 'student__email').annotate(total=Sum('amount'))):
        recorded[(row['batch_id'], row['student__email'])] = row['total']

    summary = {'rows': len(prepared), 'students_created': 0, 'enrolled': 0, 'payments': 0, 'amount': ZERO,
               'fees_updated': 0, 'unchanged': 0, 'warnings': []}
    try:
        with transaction.atomic():
            students = dict(existing)
            for item in sorted(prepared, key=lambda p: (p['paid_on'], p['row'])):
                student = students.get(item['email'])
                if student is None:
                    student = User.objects.create_user(**item['profile'], role='student', branch_id=item['batch'].branch_id or getattr(branch, 'pk', None) or home_branch(actor))
                    students[item['email']] = student
                    summary['students_created'] += 1
                    audit(actor, 'student.imported', student, source='admissions_sheet')
                changed = []
                if item['phone'] and not student.phone:
                    student.phone, changed = item['phone'][:24], changed + ['phone']
                if item['admission'] and student.admission_number != item['admission']:
                    student.admission_number, changed = item['admission'], changed + ['admission_number']
                if changed:
                    student.save(update_fields=changed)
                batch = item['batch']
                _, created = BatchMembership.objects.get_or_create(
                    batch=batch, student=student, defaults={'joined_on': item['paid_on'] if item['paid_on'] <= today else today})
                BatchMembership.objects.filter(batch=batch, student=student, is_active=False).update(is_active=True)
                CourseEnrollment.objects.update_or_create(course=batch.course, student=student, defaults={'is_active': True})
                summary['enrolled'] += created
                if not item['has_fee'] and not item['has_paid']:
                    summary['unchanged'] += 1
                    continue
                if item['has_fee']:
                    fee, fee_created = StudentFee.objects.get_or_create(
                        batch=batch, student=student, defaults={'amount': item['fee'], 'registration_fee': item['reg']})
                    if not fee_created and (fee.amount, fee.registration_fee) != (item['fee'], item['reg']):
                        fee.amount, fee.registration_fee = item['fee'], item['reg']
                        fee.save(update_fields=['amount', 'registration_fee', 'updated_at'])
                        summary['fees_updated'] += 1
                    elif fee_created:
                        summary['fees_updated'] += 1
                key = (batch.pk, item['email'])
                increase = item['paid'] - recorded[key] if item['has_paid'] else ZERO
                if increase > 0:
                    FeePayment.objects.create(
                        batch=batch, student=student, amount=increase, paid_on=item['paid_on'], method=item['method'],
                        note=item['note'][:200], paid_to=item['paid_to'], screenshot_url=item['screenshot'],
                        source='upload', recorded_by=actor)
                    recorded[key] = item['paid']
                    summary['payments'] += 1
                    summary['amount'] += increase
                elif increase < 0:
                    summary['warnings'].append(
                        f"Row {item['row']}: Paid {item['paid']} is less than the {recorded[key]} already recorded for "
                        f"{item['name']} in {batch.title}. No payment was removed; correct it in the fee ledger.")
                else:
                    summary['unchanged'] += 1
                expected = max(ZERO, item['fee'] - max(item['paid'], recorded[key]))
                if item['has_fee'] and item['pending'] is not None and item['pending'] != expected:
                    summary['warnings'].append(
                        f"Row {item['row']}: Pending in the sheet is {item['pending']}, but Total + Reg Fee − Paid is {expected}.")
            audit(actor, 'finance.admissions_uploaded', actor, rows=len(prepared), payments=summary['payments'],
                  amount=str(summary['amount']), file=upload.name[:120])
    except IntegrityError as error:
        raise serializers.ValidationError('An account or admission number changed during the upload. Try again.') from error
    summary['amount'] = float(summary['amount'])
    summary['warnings'] = summary['warnings'][:100]
    return summary
