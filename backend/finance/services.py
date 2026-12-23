from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Count, Max, Sum
from django.db.models.functions import TruncMonth

from certificates.models import Certificate
from accounts.models import User
from courses.models import Batch, BatchMembership, Branch
from submissions.models import Submission
from .models import BatchFee, FeePayment, PAYMENT_METHODS, StudentFee

ZERO = Decimal('0')
METHOD_LABELS = dict(PAYMENT_METHODS)


def money(value):
    return float(round(value or ZERO, 2))


def filtered_batches(filters, user=None):
    """Batches matching the filters, limited to the user's courses (Admission Team members see their own)."""
    from core.access import visible_batches
    batches = (visible_batches(user) if user else Batch.objects.all())
    batches = batches.select_related('course', 'trainer', 'branch').order_by('-is_active', 'course__title', 'title')
    if filters.get('branch') == -1:
        batches = batches.filter(branch=None)
    elif filters.get('branch'):
        batches = batches.filter(branch_id=filters['branch'])
    if filters.get('course'):
        batches = batches.filter(course_id=filters['course'])
    if filters.get('batch'):
        batches = batches.filter(pk=filters['batch'])
    return list(batches)


def filtered_payments(batches, filters):
    payments = FeePayment.objects.filter(batch__in=batches)
    if filters.get('date_from'):
        payments = payments.filter(paid_on__gte=filters['date_from'])
    if filters.get('date_to'):
        payments = payments.filter(paid_on__lte=filters['date_to'])
    return payments


def student_ledger(batches, filters=None):
    """One row per active batch member: fee due, amount paid and pending balance."""
    filters = filters or {}
    batch_ids = [batch.pk for batch in batches]
    fees = dict(BatchFee.objects.filter(batch_id__in=batch_ids).values_list('batch_id', 'amount'))
    fee_rows = {(row.batch_id, row.student_id): row for row in StudentFee.objects.filter(batch_id__in=batch_ids)}
    overrides = {key: row.amount for key, row in fee_rows.items()}
    paid = defaultdict(lambda: ZERO)
    last = {}
    for row in (filtered_payments(batches, filters).values('batch_id', 'student_id')
                .annotate(total=Sum('amount'), last=Max('paid_on'))):
        paid[(row['batch_id'], row['student_id'])] = row['total']
        last[(row['batch_id'], row['student_id'])] = row['last']
    by_id = {batch.pk: batch for batch in batches}
    rows = []
    memberships = (BatchMembership.objects.filter(batch_id__in=batch_ids, is_active=True)
                   .select_related('student').order_by('student__name', 'student_id'))
    for member in memberships:
        key = (member.batch_id, member.student_id)
        due = overrides.get(key, fees.get(member.batch_id, ZERO))
        received = paid[key]
        pending = max(ZERO, due - received)
        batch = by_id[member.batch_id]
        rows.append({
            'batch': batch.pk, 'batch_title': batch.title, 'course_title': batch.course.title,
            'student': member.student_id, 'name': member.student.name, 'email': member.student.email,
            'phone': member.student.phone, 'admission_number': member.student.admission_number,
            'registration_fee': money(fee_rows[key].registration_fee) if key in fee_rows else 0, 'fee': money(due), 'paid': money(received), 'pending': money(pending),
            'custom_fee': key in overrides, 'last_payment': last.get(key),
            'status': 'paid' if due and pending == 0 else 'partial' if received > 0 else 'unpaid' if due else 'no_fee',
        })
    return rows, fees, paid


def batch_performance(batches):
    """Average best score, pass rate and certificate count for each batch's members."""
    result = {}
    members = defaultdict(set)
    for batch_id, student_id in BatchMembership.objects.filter(batch__in=batches, is_active=True).values_list('batch_id', 'student_id'):
        members[batch_id].add(student_id)
    submissions = (Submission.objects.filter(status='evaluated', student_id__in={s for ids in members.values() for s in ids},
                                             assignment__course__in={batch.course_id for batch in batches})
                   .values('student_id', 'assignment_id', 'assignment__course_id', 'assignment__batch_id',
                           'assignment__passing_percentage', 'percentage'))
    best = {}
    for row in submissions:
        key = (row['student_id'], row['assignment_id'])
        if key not in best or row['percentage'] > best[key]['percentage']:
            best[key] = row
    certificates = defaultdict(int)
    for row in (Certificate.objects.filter(revoked_at=None, course__in={b.course_id for b in batches})
                .values('course_id', 'student_id')):
        for batch in batches:
            if batch.course_id == row['course_id'] and row['student_id'] in members[batch.pk]:
                certificates[batch.pk] += 1
    for batch in batches:
        scores = [row for row in best.values()
                  if row['student_id'] in members[batch.pk] and row['assignment__course_id'] == batch.course_id
                  and row['assignment__batch_id'] in (None, batch.pk)]
        passed = sum(row['percentage'] >= row['assignment__passing_percentage'] for row in scores)
        result[batch.pk] = {
            'average_score': round(float(sum(row['percentage'] for row in scores)) / len(scores), 1) if scores else None,
            'pass_rate': round(passed * 100 / len(scores), 1) if scores else None,
            'results': len(scores), 'assessed_students': len({row['student_id'] for row in scores}),
            'certificates': certificates[batch.pk],
        }
    return result


def batch_summary(batches, filters=None):
    filters = filters or {}
    ledger, fees, _ = student_ledger(batches, filters)
    performance = batch_performance(batches)
    received = defaultdict(lambda: ZERO)
    for row in filtered_payments(batches, filters).values('batch_id').annotate(total=Sum('amount')):
        received[row['batch_id']] = row['total']
    totals = defaultdict(lambda: {'students': 0, 'billed': ZERO, 'pending': ZERO, 'paid_students': 0, 'unpaid': 0})
    for row in ledger:
        entry = totals[row['batch']]
        entry['students'] += 1
        entry['billed'] += Decimal(str(row['fee']))
        entry['pending'] += Decimal(str(row['pending']))
        entry['paid_students'] += row['status'] == 'paid'
        entry['unpaid'] += row['status'] == 'unpaid'
    summary = []
    for batch in batches:
        entry = totals[batch.pk]
        collected = received[batch.pk]
        summary.append({
            'id': batch.pk, 'title': batch.title, 'course': batch.course_id, 'course_title': batch.course.title,
            'branch': batch.branch_id, 'branch_name': batch.branch.name if batch.branch else None,
            'trainer_name': batch.trainer.name, 'is_active': batch.is_active, 'starts_at': batch.starts_at,
            'fee': money(fees.get(batch.pk)), 'students': entry['students'], 'billed': money(entry['billed']),
            'received': money(collected), 'pending': money(entry['pending']),
            'collection_rate': round(float(collected) * 100 / float(entry['billed']), 1) if entry['billed'] else None,
            'paid_students': entry['paid_students'], 'unpaid_students': entry['unpaid'],
            **performance[batch.pk],
        })
    return summary, ledger


def monthly_collections(batches, filters=None, months=12):
    rows = (filtered_payments(batches, filters or {}).annotate(month=TruncMonth('paid_on')).values('month')
            .annotate(amount=Sum('amount'), payments=Count('id')).order_by('month'))
    data = [{'month': row['month'].strftime('%Y-%m'), 'label': row['month'].strftime('%b %Y'),
             'amount': money(row['amount']), 'payments': row['payments']} for row in rows]
    return data[-months:] if months else data


def method_split(batches, filters=None):
    rows = (filtered_payments(batches, filters or {}).values('method')
            .annotate(amount=Sum('amount'), payments=Count('id')).order_by('-amount'))
    return [{'method': row['method'], 'label': METHOD_LABELS.get(row['method'], row['method']),
             'amount': money(row['amount']), 'payments': row['payments']} for row in rows]


def branch_summary(summary, ledger, user=None):
    """Branch-wise totals: Admission Team size, batches, students, admissions, money and results."""
    today = date.today()
    groups = {}
    for row in summary:
        key = row['branch'] or 0
        entry = groups.setdefault(key, {
            'id': row['branch'], 'name': row['branch_name'] or 'No branch', 'batches': 0, 'active_batches': 0,
            'students': set(), 'billed': ZERO, 'received': ZERO, 'pending': ZERO, 'certificates': 0,
            'score_total': 0.0, 'pass_total': 0.0, 'results': 0, 'admissions_this_month': 0})
        entry['batches'] += 1
        entry['active_batches'] += row['is_active']
        entry['billed'] += Decimal(str(row['billed']))
        entry['received'] += Decimal(str(row['received']))
        entry['pending'] += Decimal(str(row['pending']))
        entry['certificates'] += row['certificates']
        if row['average_score'] is not None:
            entry['score_total'] += row['average_score'] * row['results']
            entry['pass_total'] += row['pass_rate'] * row['results']
            entry['results'] += row['results']
    batch_branch = {row['id']: row['branch'] or 0 for row in summary}
    for row in ledger:
        groups[batch_branch[row['batch']]]['students'].add(row['student'])
    joined = (BatchMembership.objects.filter(batch_id__in=batch_branch, is_active=True,
                                             joined_on__year=today.year, joined_on__month=today.month)
              .values_list('batch_id', flat=True))
    for batch_id in joined:
        groups[batch_branch[batch_id]]['admissions_this_month'] += 1
    staff = User.objects.filter(is_active=True, role__in=['sales', 'trainer'], branch_id__in=[k for k in groups if k])
    counts = {}
    for member in staff.values('branch_id', 'role'):
        counts.setdefault(member['branch_id'], {'sales': 0, 'trainer': 0})[member['role']] += 1
    result = []
    for key, entry in groups.items():
        results = entry.pop('results')
        score_total, pass_total = entry.pop('score_total'), entry.pop('pass_total')
        billed = entry['billed']
        result.append({
            **entry, 'students': len(entry['students']),
            'sales_team': counts.get(key, {}).get('sales', 0), 'trainers': counts.get(key, {}).get('trainer', 0),
            'billed': money(billed), 'received': money(entry['received']), 'pending': money(entry['pending']),
            'collection_rate': round(float(entry['received']) * 100 / float(billed), 1) if billed else None,
            'average_score': round(score_total / results, 1) if results else None,
            'pass_rate': round(pass_total / results, 1) if results else None,
        })
    return sorted(result, key=lambda row: (row['id'] is None, -row['received']))


def dashboard(filters, user=None):
    batches = filtered_batches(filters, user)
    every = filtered_batches({}, user)
    branches = Branch.objects.filter(is_active=True).order_by('name')
    if user is not None and user.role != 'admin':
        branches = branches.filter(pk__in={b.branch_id for b in every})
    summary, ledger = batch_summary(batches, filters)
    billed = sum(Decimal(str(row['billed'])) for row in summary)
    received = sum(Decimal(str(row['received'])) for row in summary)
    pending = sum(Decimal(str(row['pending'])) for row in summary)
    scored = [row for row in summary if row['average_score'] is not None]
    results = sum(row['results'] for row in scored)
    today = date.today()
    this_month = sum(row['amount'] for row in monthly_collections(batches, filters, months=0)
                     if row['month'] == today.strftime('%Y-%m'))
    return {
        'kpis': {
            'billed': money(billed), 'received': money(received), 'pending': money(pending),
            'collection_rate': round(float(received) * 100 / float(billed), 1) if billed else None,
            'this_month': this_month, 'students': len({row['student'] for row in ledger}),
            'batches': len(summary), 'active_batches': sum(row['is_active'] for row in summary),
            'defaulters': sum(row['status'] == 'unpaid' for row in ledger),
            'average_score': round(sum(row['average_score'] * row['results'] for row in scored) / results, 1) if results else None,
            'pass_rate': round(sum(row['pass_rate'] * row['results'] for row in scored) / results, 1) if results else None,
            'certificates': sum(row['certificates'] for row in summary),
        },
        'batches': summary,
        'branches': branch_summary(summary, ledger, user),
        'monthly': monthly_collections(batches, filters),
        'methods': method_split(batches, filters),
        'top_pending': sorted((row for row in ledger if row['pending'] > 0), key=lambda row: -row['pending'])[:10],
        'filters': {
            'courses': sorted({(b.course_id, b.course.title) for b in every}, key=lambda c: c[1]),
            'batches': [{'id': b.pk, 'title': b.title, 'course': b.course_id, 'branch': b.branch_id} for b in every],
            'branches': list(branches.values('id', 'name')),
        },
    }
