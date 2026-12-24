"""Read a question-and-answer sheet (CSV or .xlsx) into assignment questions.

Columns: Question and Answer (required); Type, Option A to Option F, Marks, Explanation, Title (optional).

- Type is mcq (the default), multiple_select or fill_blank. Common spellings such as "MCQ", "Multi select",
  "Checkbox" and "Fill in the blank" are accepted.
- MCQ answer: the option letter (B) or the option text. Multiple select: letters separated by commas (B,D).
- Fill in the blank: the accepted answer; separate several accepted answers with | (New Delhi|Delhi).
- Marks defaults to 1.

The questions are returned for the assignment builder, which saves them through the normal assignment checks.
"""
import re
from decimal import Decimal, InvalidOperation

from rest_framework import serializers

from core.spreadsheets import read_table
from .serializers import MAX_AUTO_GRADED_QUESTIONS, QuestionSerializer

LETTERS = 'abcdef'
OPTION_COLUMNS = [f'option_{letter}' for letter in LETTERS]
REQUIRED = ['question', 'answer']
OPTIONAL = ['type', 'marks', 'explanation', 'title', *OPTION_COLUMNS]
TYPE_ALIASES = {
    'mcq': 'mcq', 'single': 'mcq', 'single choice': 'mcq', 'multiple choice': 'mcq', 'choice': 'mcq',
    'multiple_select': 'multiple_select', 'multiple select': 'multiple_select', 'multi select': 'multiple_select',
    'multi-select': 'multiple_select', 'multiselect': 'multiple_select', 'checkbox': 'multiple_select',
    'msq': 'multiple_select',
    'fill_blank': 'fill_blank', 'fill blank': 'fill_blank', 'fill in the blank': 'fill_blank',
    'fill in the blanks': 'fill_blank', 'fill': 'fill_blank', 'blank': 'fill_blank',
}


def _choices(answer, options, many):
    """Turn "B", "B,D" or option text into the matching option texts."""
    parts = [part.strip() for part in re.split(r'[,;|]', answer)] if many else [answer.strip()]
    chosen = []
    for part in filter(None, parts):
        letter = part.lower().rstrip(').').removeprefix('option').strip()
        if len(letter) == 1 and letter in LETTERS[:len(options)]:
            chosen.append(options[LETTERS.index(letter)])
            continue
        match = next((option for option in options if option.strip().lower() == part.lower()), None)
        if match is None:
            raise serializers.ValidationError(
                f'Answer "{part}" is not an option letter (A–{LETTERS[len(options) - 1].upper()}) or option text.')
        chosen.append(match)
    if not chosen:
        raise serializers.ValidationError('Fill in the Answer.')
    if len(chosen) != len(set(chosen)):
        raise serializers.ValidationError('The Answer repeats an option.')
    return chosen


def parse_question_sheet(upload):
    rows = read_table(upload, REQUIRED, OPTIONAL, max_rows=MAX_AUTO_GRADED_QUESTIONS)
    questions, errors, titles = [], [], set()
    for number, row in rows:
        try:
            kind = TYPE_ALIASES.get(row.get('type', '').strip().lower() or 'mcq')
            if kind is None:
                raise serializers.ValidationError(
                    f'Type "{row["type"]}" is not mcq, multiple_select or fill_blank.')
            prompt = row['question'].strip()
            if not prompt:
                raise serializers.ValidationError('Fill in the Question.')
            answer = row['answer'].strip()
            # Options are read up to the last filled column; a gap in between is a mistake in the sheet.
            raw = [row.get(column, '').strip() for column in OPTION_COLUMNS]
            while raw and not raw[-1]:
                raw.pop()
            if '' in raw:
                raise serializers.ValidationError('Fill the options in order, without an empty option in between.')
            if kind == 'fill_blank':
                if raw:
                    raise serializers.ValidationError('A fill in the blank question has no options.')
                correct = [value.strip() for value in answer.split('|') if value.strip()]
                if not correct:
                    raise serializers.ValidationError('Fill in the Answer.')
            else:
                if len(raw) < 2:
                    raise serializers.ValidationError('Give at least two options (Option A and Option B).')
                correct = _choices(answer, raw, many=kind == 'multiple_select')
                if kind == 'mcq' and len(correct) != 1:
                    raise serializers.ValidationError('An MCQ has exactly one answer.')
            try:
                marks = Decimal(row.get('marks', '').strip() or '1')
            except InvalidOperation:
                raise serializers.ValidationError(f'Marks "{row["marks"]}" is not a number.')
            title = (row.get('title', '').strip() or f'Question {len(questions) + 1}')[:200]
            if title.lower() in titles:
                title = f'{title[:190]} ({number})'
            titles.add(title.lower())
            data = {'type': kind, 'title': title, 'prompt': prompt, 'marks': str(marks), 'options': raw,
                    'correct_answer': correct, 'explanation': row.get('explanation', '').strip(),
                    'difficulty': 'medium', 'marking_policy': 'exact'}
            checked = QuestionSerializer(data=data)
            if not checked.is_valid():
                detail = checked.errors
                while isinstance(detail, (list, dict)):
                    detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
                raise serializers.ValidationError(str(detail))
            questions.append(data)
        except serializers.ValidationError as error:
            detail = error.detail
            while isinstance(detail, (list, dict)):
                detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
            errors.append(f'Row {number}: {detail}')
    if errors:
        raise serializers.ValidationError({'errors': errors[:50], 'count': len(errors)})
    return questions
