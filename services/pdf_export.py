from io import BytesIO
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch, mm
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepTogether, Image
)

# ============================================================
# COLORS (matching MediHealth brand)
# ============================================================
MINT = colors.HexColor('#10b981')
MINT_DARK = colors.HexColor('#047857')
INK = colors.HexColor('#0a1f17')
GRAY = colors.HexColor('#666666')
LIGHT_GRAY = colors.HexColor('#e5e7eb')
BG_LIGHT = colors.HexColor('#f0fdf4')
ROSE = colors.HexColor('#ef4444')
AMBER = colors.HexColor('#f59e0b')
SAGE = colors.HexColor('#84cc16')


def _risk_color(score):
    if score is None:
        return GRAY
    if score < 30:
        return SAGE
    if score < 70:
        return AMBER
    return ROSE


def _risk_label(score):
    if score is None:
        return '—'
    if score < 30:
        return 'LOW'
    if score < 70:
        return 'MODERATE'
    return 'HIGH'


def _styles():
    s = getSampleStyleSheet()
    return {
        'title': ParagraphStyle(
            'Title', parent=s['Heading1'],
            fontSize=22, textColor=MINT_DARK, alignment=TA_CENTER,
            spaceAfter=6, fontName='Helvetica-Bold'),
        'subtitle': ParagraphStyle(
            'Subtitle', parent=s['Normal'],
            fontSize=11, textColor=GRAY, alignment=TA_CENTER,
            spaceAfter=18, fontName='Helvetica'),
        'h1': ParagraphStyle(
            'H1', parent=s['Heading1'],
            fontSize=15, textColor=MINT_DARK,
            spaceBefore=14, spaceAfter=8, fontName='Helvetica-Bold'),
        'h2': ParagraphStyle(
            'H2', parent=s['Heading2'],
            fontSize=12, textColor=INK,
            spaceBefore=10, spaceAfter=6, fontName='Helvetica-Bold'),
        'body': ParagraphStyle(
            'Body', parent=s['Normal'],
            fontSize=10, leading=14, fontName='Helvetica'),
        'small': ParagraphStyle(
            'Small', parent=s['Normal'],
            fontSize=9, textColor=GRAY, fontName='Helvetica'),
        'footer': ParagraphStyle(
            'Footer', parent=s['Normal'],
            fontSize=8, textColor=GRAY,
            alignment=TA_CENTER, fontName='Helvetica-Oblique'),
    }


def _header_footer(canvas, doc):
    """Page header + footer."""
    canvas.saveState()
    # Header
    canvas.setFillColor(MINT_DARK)
    canvas.setFont('Helvetica-Bold', 9)
    canvas.drawString(20*mm, A4[1] - 12*mm, 'MediHealth Predict')
    canvas.setFillColor(GRAY)
    canvas.setFont('Helvetica', 8)
    canvas.drawRightString(
        A4[0] - 20*mm, A4[1] - 12*mm,
        f'Generated: {datetime.now().strftime("%Y-%m-%d %H:%M")}')
    canvas.setStrokeColor(MINT)
    canvas.setLineWidth(0.5)
    canvas.line(20*mm, A4[1] - 14*mm, A4[0] - 20*mm, A4[1] - 14*mm)
    # Footer
    canvas.setFillColor(GRAY)
    canvas.setFont('Helvetica-Oblique', 8)
    page = f'Page {doc.page}'
    canvas.drawCentredString(A4[0]/2, 12*mm, page)
    canvas.drawString(20*mm, 12*mm, 'CONFIDENTIAL HEALTH RECORD')
    canvas.drawRightString(A4[0] - 20*mm, 12*mm, 'MediHealth Predict © 2026')
    canvas.restoreState()


def _patient_info_table(user):
    """Build a patient info summary table."""
    data = [
        ['Field', 'Value'],
        ['Patient ID', f'#{user.id}'],
        ['Full Name', f'{user.first_name or ""} {user.last_name or ""}'.strip() or '—'],
        ['Email', user.email or '—'],
        ['Phone', user.phone or '—'],
        ['Date of Birth', str(user.dob) if user.dob else '—'],
        ['Gender', (user.gender or '—').title()],
        ['Country', user.country or '—'],
        ['Member Since', user.created_at.strftime('%Y-%m-%d') if user.created_at else '—'],
    ]
    t = Table(data, colWidths=[55*mm, 110*mm])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), MINT),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTNAME', (0, 1), (0, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('GRID', (0, 0), (-1, -1), 0.5, LIGHT_GRAY),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, BG_LIGHT]),
    ]))
    return t


def _assessment_history_table(assessments):
    """Build assessment history table."""
    if not assessments:
        return Paragraph('No assessments recorded.', _styles()['small'])

    rows = [['#', 'Date', 'BMI', 'Glucose', 'BP', 'Diabetes', 'Heart', 'Kidney', 'Overall']]
    style_cmds = [
        ('BACKGROUND', (0, 0), (-1, 0), MINT),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('GRID', (0, 0), (-1, -1), 0.4, LIGHT_GRAY),
        ('ALIGN', (2, 1), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]

    for idx, a in enumerate(assessments, 1):
        date_str = a.created_at.strftime('%Y-%m-%d') if a.created_at else '—'
        overall = a.overall_risk or 0
        rows.append([
            str(idx),
            date_str,
            f'{a.bmi:.1f}' if a.bmi else '—',
            f'{a.glucose:.0f}' if a.glucose else '—',
            f'{a.blood_pressure:.0f}' if a.blood_pressure else '—',
            f'{(a.diabetes_risk or 0):.0f}%',
            f'{(a.heart_risk or 0):.0f}%',
            f'{(a.kidney_risk or 0):.0f}%',
            f'{overall:.0f}%',
        ])
        # Colour the overall column
        style_cmds.append(('TEXTCOLOR', (-1, idx), (-1, idx), _risk_color(overall)))
        style_cmds.append(('FONTNAME', (-1, idx), (-1, idx), 'Helvetica-Bold'))

    t = Table(rows, colWidths=[10*mm, 22*mm, 14*mm, 18*mm, 14*mm, 22*mm, 18*mm, 20*mm, 20*mm])
    t.setStyle(TableStyle(style_cmds))
    return t


def _risk_summary_cards(assessment):
    """4-up risk score 'cards' as a Table."""
    if not assessment:
        return None
    cards = [[
        _risk_cell('Overall', assessment.overall_risk, big=True),
        _risk_cell('Diabetes', assessment.diabetes_risk),
        _risk_cell('Heart', assessment.heart_risk),
        _risk_cell('Kidney', assessment.kidney_risk),
    ]]
    t = Table(cards, colWidths=[42*mm]*4, rowHeights=[28*mm])
    t.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
    ]))
    return t


def _risk_cell(label, score, big=False):
    """A single risk 'card' as an inner table."""
    score = score or 0
    cat = _risk_label(score)
    clr = _risk_color(score)
    pct_size = 24 if big else 18
    inner = Table(
        [
            [Paragraph(f'<font size="{pct_size}" color="{clr.hexval()}"><b>{score:.0f}%</b></font>', _styles()['body'])],
            [Paragraph(f'<font size="8" color="#666666"><b>{label.upper()}</b></font>', _styles()['body'])],
            [Paragraph(f'<font size="7" color="{clr.hexval()}"><b>{cat}</b></font>', _styles()['body'])],
        ],
        colWidths=[40*mm],
        rowHeights=[15*mm, 5*mm, 5*mm]
    )
    inner.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.6, clr),
        ('BACKGROUND', (0, 0), (-1, -1), BG_LIGHT),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    return inner


# ============================================================
# REPORT 1: Patient's own report
# ============================================================

def generate_patient_report(user, assessments):
    """Patient downloads their own health report."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=20*mm, rightMargin=20*mm,
        topMargin=22*mm, bottomMargin=18*mm,
        title=f'Health Report — {user.first_name} {user.last_name}',
        author='MediHealth Predict',
    )
    st = _styles()
    story = []

    story.append(Paragraph('Personal Health Report', st['title']))
    story.append(Paragraph(
        f'Prepared for {user.first_name} {user.last_name} '
        f'&middot; {datetime.now().strftime("%B %d, %Y")}', st['subtitle']))

    # Personal info section
    story.append(Paragraph('1. Patient Information', st['h1']))
    story.append(_patient_info_table(user))
    story.append(Spacer(1, 14))

    # Latest assessment summary
    if assessments:
        latest = assessments[0]
        story.append(Paragraph('2. Latest Assessment Summary', st['h1']))
        story.append(Paragraph(
            f'Date: <b>{latest.created_at.strftime("%B %d, %Y at %H:%M")}</b>',
            st['body']))
        story.append(Spacer(1, 8))
        cards = _risk_summary_cards(latest)
        if cards:
            story.append(cards)
        story.append(Spacer(1, 10))

        # Vitals
        vitals_data = [
            ['BMI', 'Glucose', 'Blood Pressure', 'Creatinine', 'Cholesterol'],
            [
                f'{latest.bmi:.1f}' if latest.bmi else '—',
                f'{latest.glucose:.0f} mg/dL' if latest.glucose else '—',
                f'{latest.blood_pressure:.0f} mmHg' if latest.blood_pressure else '—',
                f'{latest.creatinine:.2f} mg/dL' if latest.creatinine else '—',
                f'{latest.cholesterol:.0f} mg/dL' if latest.cholesterol else '—',
            ],
        ]
        vt = Table(vitals_data, colWidths=[33*mm]*5)
        vt.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), INK),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.4, LIGHT_GRAY),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('TOPPADDING', (0, 0), (-1, -1), 7),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ]))
        story.append(vt)
        story.append(Spacer(1, 14))

    # Full history
    story.append(Paragraph('3. Complete Assessment History', st['h1']))
    story.append(Paragraph(
        f'Total assessments: <b>{len(assessments)}</b>', st['body']))
    story.append(Spacer(1, 6))
    story.append(_assessment_history_table(assessments))
    story.append(Spacer(1, 14))

    # Disclaimer
    story.append(Paragraph('4. Important Notice', st['h1']))
    story.append(Paragraph(
        '<i>This report is generated by the MediHealth Predict system based on machine-'
        'learning predictions. It is intended as a screening aid and does NOT constitute '
        'a medical diagnosis. Please consult a qualified healthcare professional for '
        'medical advice, diagnosis, or treatment decisions.</i>',
        st['small']))

    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    buf.seek(0)
    return buf


# ============================================================
# REPORT 2: Doctor viewing one patient (clinical)
# ============================================================

def generate_clinical_patient_report(patient, assessments, notes, doctor_name, hospital_name=None):
    """Doctor downloads a specific patient's clinical report."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=20*mm, rightMargin=20*mm,
        topMargin=22*mm, bottomMargin=18*mm,
        title=f'Clinical Report — Patient #{patient.id}',
        author='MediHealth Predict',
    )
    st = _styles()
    story = []

    story.append(Paragraph('Clinical Patient Report', st['title']))
    story.append(Paragraph(
        f'Patient #{patient.id} &middot; Prepared by {doctor_name}'
        f'{(" &middot; " + hospital_name) if hospital_name else ""}',
        st['subtitle']))

    # Patient info
    story.append(Paragraph('1. Patient Information', st['h1']))
    story.append(_patient_info_table(patient))
    story.append(Spacer(1, 14))

    # Risk summary
    if assessments:
        latest = assessments[0]
        story.append(Paragraph('2. Latest Risk Assessment', st['h1']))
        story.append(Paragraph(
            f'Most recent assessment: <b>{latest.created_at.strftime("%B %d, %Y")}</b>',
            st['body']))
        story.append(Spacer(1, 8))
        cards = _risk_summary_cards(latest)
        if cards:
            story.append(cards)
        story.append(Spacer(1, 14))

    # Assessment history
    story.append(Paragraph('3. Assessment History', st['h1']))
    story.append(Paragraph(
        f'Total assessments recorded: <b>{len(assessments)}</b>', st['body']))
    story.append(Spacer(1, 6))
    story.append(_assessment_history_table(assessments))
    story.append(Spacer(1, 14))

    # Clinical notes
    if notes:
        story.append(Paragraph('4. Clinical Notes', st['h1']))
        for note in notes:
            date_str = note.created_at.strftime('%Y-%m-%d %H:%M') if note.created_at else '—'
            author = 'Staff'  # Note: caller may provide richer info
            story.append(Paragraph(
                f'<b>{date_str}</b> &middot; <i>by {author}</i>',
                st['small']))
            story.append(Paragraph(
                note.note_text or '(empty)', st['body']))
            story.append(Spacer(1, 8))

    story.append(Spacer(1, 10))
    story.append(Paragraph(
        '<i>This report contains confidential patient health information. '
        'Unauthorised access, use, or disclosure is prohibited.</i>',
        st['small']))

    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    buf.seek(0)
    return buf


# ============================================================
# REPORT 3: All patients summary (for doctor/admin)
# ============================================================

def generate_all_patients_summary(patients_data, generated_by):
    """Doctor/admin downloads a summary of all patients."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=15*mm, rightMargin=15*mm,
        topMargin=22*mm, bottomMargin=18*mm,
        title='All Patients Summary',
        author='MediHealth Predict',
    )
    st = _styles()
    story = []

    story.append(Paragraph('All Patients Summary Report', st['title']))
    story.append(Paragraph(
        f'Generated by {generated_by} &middot; '
        f'{datetime.now().strftime("%B %d, %Y")} &middot; '
        f'Total patients: {len(patients_data)}',
        st['subtitle']))

    # Stats summary
    total = len(patients_data)
    assessed = sum(1 for p in patients_data if p.get('total_assessments', 0) > 0)
    high_risk = sum(1 for p in patients_data if (p.get('latest_overall') or 0) >= 70)
    moderate_risk = sum(1 for p in patients_data if 30 <= (p.get('latest_overall') or 0) < 70)
    low_risk = sum(1 for p in patients_data if 0 < (p.get('latest_overall') or 0) < 30)

    stats_data = [
        ['Total', 'Assessed', 'High Risk', 'Moderate', 'Low Risk'],
        [str(total), str(assessed), str(high_risk), str(moderate_risk), str(low_risk)],
    ]
    stt = Table(stats_data, colWidths=[36*mm]*5)
    stt.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), INK),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTNAME', (0, 1), (-1, 1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 9),
        ('FONTSIZE', (0, 1), (-1, 1), 16),
        ('TEXTCOLOR', (2, 1), (2, 1), ROSE),
        ('TEXTCOLOR', (3, 1), (3, 1), AMBER),
        ('TEXTCOLOR', (4, 1), (4, 1), SAGE),
        ('GRID', (0, 0), (-1, -1), 0.4, LIGHT_GRAY),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(stt)
    story.append(Spacer(1, 16))

    # Patient table
    story.append(Paragraph('Patient List', st['h1']))

    rows = [['#', 'Patient ID', 'Name', 'Email', 'Assessments', 'Latest Risk', 'Last Visit']]
    style_cmds = [
        ('BACKGROUND', (0, 0), (-1, 0), MINT),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('GRID', (0, 0), (-1, -1), 0.4, LIGHT_GRAY),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('ALIGN', (0, 1), (0, -1), 'CENTER'),
        ('ALIGN', (4, 1), (5, -1), 'CENTER'),
    ]

    for idx, p in enumerate(patients_data, 1):
        risk = p.get('latest_overall')
        risk_str = f'{risk:.0f}%' if risk is not None and risk > 0 else '—'
        rows.append([
            str(idx),
            f"#{p['id']}",
            p.get('name', '—'),
            p.get('email', '—'),
            str(p.get('total_assessments', 0)),
            risk_str,
            p.get('last_visit', '—'),
        ])
        if risk is not None and risk > 0:
            style_cmds.append(
                ('TEXTCOLOR', (5, idx), (5, idx), _risk_color(risk)))
            style_cmds.append(
                ('FONTNAME', (5, idx), (5, idx), 'Helvetica-Bold'))

    pt = Table(rows, colWidths=[10*mm, 18*mm, 38*mm, 50*mm, 20*mm, 20*mm, 24*mm])
    pt.setStyle(TableStyle(style_cmds))
    story.append(pt)

    story.append(Spacer(1, 14))
    story.append(Paragraph(
        '<i>This report contains confidential patient information for authorised '
        'medical personnel only. Distribution outside the institution is prohibited.</i>',
        st['small']))

    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    buf.seek(0)
    return buf