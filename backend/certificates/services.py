import io
import re
from django.db.models import F, Q
from submissions.models import Submission


def passed_exam(student, course):
    """Best passing, evaluated and released result for the course, or None.

    A student passes when an evaluated attempt on a published or closed assessment of the course
    reaches that assessment's passing percentage and its results have been released. A certificate
    exam counts as soon as it is marked.
    """
    return (Submission.objects
            .filter(Q(assignment__results_released=True) | Q(assignment__certificate_exam=True),
                    student=student, status='evaluated', assignment__course=course,
                    assignment__status__in=['published', 'closed'],
                    percentage__gte=F('assignment__passing_percentage'))
            .select_related('assignment')
            .order_by('-percentage', '-submitted_at')
            .first())


def student_membership(student, course):
    from courses.models import BatchMembership
    return (BatchMembership.objects.filter(student=student, batch__course=course, is_active=True)
            .select_related('batch').order_by('-joined_on', '-created_at').first())


def student_batch(student, course):
    membership = student_membership(student, course)
    return membership.batch if membership else None


def course_duration(membership, issued_on):
    """From the student's batch join date to the batch end date (or the issue date if there is none)."""
    if membership is None:
        return None, None
    start = membership.joined_on
    end = membership.batch.ends_at or issued_on
    if start and end and start > end:
        end = issued_on
    return start, end


DESIGN_W, DESIGN_H = 1300, 924  # Layout grid taken from the Digital Brolly sample certificate.


def course_dates(certificate):
    start, end = certificate.course_start, certificate.course_end
    return (start.strftime('%d-%m-%Y'), end.strftime('%d-%m-%Y')) if start and end else (None, None)


def certificate_lines(template, certificate, organization):
    title = certificate.course_title.strip()
    if '{course} Course' in template.line1 and title.lower().endswith(' course'):
        title = title[:-7]
    start, end = course_dates(certificate)
    line2 = template.line2
    if not start:
        line2 = re.sub(r'from\s*\{start\}\s*to\s*\{end\}\s*', '', line2)
    values = {'course': title, 'start': start or '', 'end': end or '', 'organization': organization}
    fill = lambda text: ' '.join(_replace(text, values).split())
    return fill(template.line1), fill(line2)


def _replace(text, values):
    for key, value in values.items():
        text = text.replace('{' + key + '}', value)
    return text


def render_certificate_pdf(certificate, organization='Digital Brolly', template=None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas
    from .models import CertificateTemplate

    template = template or CertificateTemplate.for_course(certificate.course_id and certificate.course)
    width, height = landscape(A4)
    kx, ky = width / DESIGN_W, height / DESIGN_H
    X = lambda x: x * kx
    Y = lambda y: height - y * ky
    accent, dark = colors.HexColor(template.accent_color), colors.HexColor(template.dark_color)
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(width, height))
    pdf.setTitle(f'Certificate {certificate.number}')
    pdf.setAuthor(organization)

    def polygon(points, color):
        path = pdf.beginPath()
        path.moveTo(X(points[0][0]), Y(points[0][1]))
        for x, y in points[1:]:
            path.lineTo(X(x), Y(y))
        path.close()
        pdf.setFillColor(color)
        pdf.drawPath(path, stroke=0, fill=1)

    def image(data, x0, y0, x1, y1):
        if not data:
            return False
        reader = ImageReader(io.BytesIO(bytes(data)))
        iw, ih = reader.getSize()
        bw, bh = X(x1) - X(x0), Y(y0) - Y(y1)
        scale = min(bw / iw, bh / ih)
        w, h = iw * scale, ih * scale
        pdf.drawImage(reader, X(x0) + (bw - w) / 2, Y(y1) + (bh - h) / 2, w, h, mask='auto')
        return True

    def text(value, cx, y, font, size, color=dark, max_width=None, spacing=0):
        size = size * kx
        if max_width:
            while size > 8 and stringWidth(value, font, size) + spacing * (len(value) - 1) > max_width * kx:
                size -= .5
        w = stringWidth(value, font, size) + spacing * max(len(value) - 1, 0)
        obj = pdf.beginText(X(cx) - w / 2, Y(y))
        obj.setFont(font, size)
        obj.setCharSpace(spacing)
        obj.setFillColor(color)
        obj.textLine(value)
        pdf.drawText(obj)
        return w

    def line(x0, x1, y, weight=.8):
        pdf.setStrokeColor(dark)
        pdf.setLineWidth(weight)
        pdf.line(X(x0), Y(y), X(x1), Y(y))

    pdf.setFillColor(colors.white)
    pdf.rect(0, 0, width, height, stroke=0, fill=1)
    has_background = image(template.background, 0, 0, DESIGN_W, DESIGN_H)
    full = not (has_background and template.background_complete)

    if full and not has_background:
        # Left chevrons and stripes.
        polygon([(245, 0), (305, 0), (165, 140), (135, 108)], dark)
        polygon([(55, 0), (215, 160), (0, 375), (0, 315), (155, 160), (-5, 0)], accent)
        polygon([(0, 245), (215, 460), (0, 675)], dark)
        polygon([(0, 540), (230, 770), (76, 924), (16, 924), (170, 770), (0, 600)], accent)
        polygon([(140, 790), (190, 790), (324, 924), (274, 924)], dark)
        # Right bands.
        pdf.setFillColor(accent)
        pdf.rect(X(1093), Y(300), X(132), 300 * ky, stroke=0, fill=1)
        pdf.rect(X(1103), 0, X(134), 218 * ky, stroke=0, fill=1)

    if full:
        if not image(template.logo, 1072, 32, 1248, 208):
            pdf.setFillColor(dark)
            pdf.circle(X(1160), Y(120), 88 * kx, stroke=0, fill=1)
            text('Brolly', 1160, 152, 'Times-BoldItalic', 44, accent)
            # Small umbrella mark above the wordmark.
            ux, uy, r = X(1182), Y(84), 16 * kx
            pdf.setStrokeColor(accent)
            pdf.setFillColor(accent)
            pdf.setLineWidth(1.6)
            path = pdf.beginPath()
            path.arc(ux - r, uy - r, ux + r, uy + r, 0, 180)
            path.close()
            pdf.drawPath(path, stroke=1, fill=1)
            pdf.line(ux, uy, ux, uy - 11 * kx)
            pdf.arc(ux - 5 * kx, uy - 15 * kx, ux + 1 * kx, uy - 8 * kx, 180, 180)
        if template.show_seal:
            import math
            cx, cy = X(1160), Y(392)
            points = []
            for index in range(72):
                radius = (125 if index % 2 == 0 else 113) * kx
                angle = math.pi * index / 36
                points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
            path = pdf.beginPath()
            path.moveTo(*points[0])
            for point in points[1:]:
                path.lineTo(*point)
            path.close()
            pdf.setFillColor(colors.HexColor('#D9822B'))
            pdf.drawPath(path, stroke=0, fill=1)
            for radius, color in [(106, '#F6C451'), (98, '#8A4B14'), (95, '#E9A23B'), (84, '#F2B544')]:
                pdf.setFillColor(colors.HexColor(color))
                pdf.circle(cx, cy, radius * kx, stroke=0, fill=1)
            star = []
            for index in range(10):
                radius = (64 if index % 2 == 0 else 26) * kx
                angle = math.pi / 2 + math.pi * index / 5
                star.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
            path = pdf.beginPath()
            path.moveTo(*star[0])
            for point in star[1:]:
                path.lineTo(*point)
            path.close()
            pdf.setFillColor(colors.HexColor('#FBE08A'))
            pdf.setStrokeColor(colors.HexColor('#B7791F'))
            pdf.setLineWidth(1)
            pdf.drawPath(path, stroke=1, fill=1)
        text(template.heading.upper(), 655, 175, 'Helvetica-Bold', 92, max_width=760, spacing=9)
        text(template.subheading.upper(), 658, 252, 'Helvetica-Bold', 46, max_width=760)
        text(template.presented_text, 625, 318, 'Times-Italic', 38, max_width=780)
        image(template.signature, 250, 720, 560, 812)
        line(300, 455, 818)
        text(template.signatory, 385, 862, 'Times-BoldItalic', 36, max_width=260)
        image(template.stamp, 606, 698, 794, 886)
        line(875, 1020, 822)
        text('Issued Date', 962, 862, 'Times-BoldItalic', 34)

    name = certificate.student_name.upper()
    w = text(name, 630, 474, 'Times-Bold', 36, max_width=640)
    pdf.setStrokeColor(dark)
    pdf.setLineWidth(1.2)
    pdf.line(X(630) - w / 2, Y(481), X(630) + w / 2, Y(481))
    line(372, 887, 507, .6)
    line1, line2 = certificate_lines(template, certificate, organization)
    text(line1, 650, 562, 'Times-BoldItalic', 36, max_width=900)
    if line2:
        text(line2, 650, 613, 'Times-BoldItalic', 36, max_width=900)
    text(f'{certificate.issued_at:%d.%m.%Y}', 955, 797, 'Helvetica-Bold', 34)
    text(f'Certificate No. {certificate.number}  ·  Verify at {certificate.public_url}', 650, 914, 'Helvetica', 12,
         colors.HexColor('#444444'), max_width=760)

    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    pdf.setFillColor(colors.white)
    pdf.rect(X(1118), Y(890), X(104), 104 * ky, stroke=0, fill=1)
    qr = QrCodeWidget(certificate.public_url)
    bx0, by0, bx1, by1 = qr.getBounds()
    size = 96 * kx
    drawing = Drawing(size, size, transform=[size / (bx1 - bx0), 0, 0, size / (by1 - by0), 0, 0])
    drawing.add(qr)
    renderPDF.draw(drawing, pdf, X(1122), Y(886))

    if not certificate.is_valid:
        pdf.saveState()
        pdf.translate(width / 2, height / 2)
        pdf.rotate(28)
        pdf.setFillColor(colors.Color(.66, .2, .18, alpha=.35))
        pdf.setFont('Helvetica-Bold', 96)
        pdf.drawCentredString(0, 0, 'REVOKED')
        pdf.restoreState()
    pdf.showPage()
    pdf.save()
    buffer.seek(0)
    return buffer


def render_certificate_png(certificate, organization='Digital Brolly', template=None, dpi=110):
    import pymupdf
    pdf = render_certificate_pdf(certificate, organization, template).getvalue()
    with pymupdf.open(stream=pdf, filetype='pdf') as document:
        return document[0].get_pixmap(dpi=dpi).tobytes('png')
