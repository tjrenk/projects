from pyexpat.errors import messages # buat notif warning, error, dll

from django.db import transaction, IntegrityError
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.urls import reverse
from django.http import HttpResponseRedirect, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, FileResponse, JsonResponse
import re
from formtools.wizard.views import SessionWizardView
from .forms import *
from .models import *
from .signals import calc_letter_grade
from admission.models import Class, ClassMember, Teacher, Student, User
from django.db.models import Sum, Avg, Count, Max, Min, Q
from django.db.models import F, OuterRef, Subquery, Exists
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter, GOV_LEGAL, landscape
from reportlab.lib.units import inch, cm
from reportlab.platypus import Table, TableStyle, SimpleDocTemplate, Frame, Paragraph, Spacer, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib import colors
from reportlab.graphics.shapes import Drawing, Line
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import KeepTogether
from slick_reporting.views import ReportView, SlickReportView
from slick_reporting.fields import ComputationField, SlickReportField
from slick_reporting.generator import ReportGenerator
import io
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.forms import modelformset_factory, formset_factory
from django.core.paginator import Paginator
from django import forms, template
from django.template.loader import render_to_string
from django.contrib.auth import logout
from django.db.models.functions import Ceil
from datetime import timedelta
from django.utils import timezone
from django_htmx.http import retarget
from django.contrib.admin.models import LogEntry, ADDITION, CHANGE, DELETION
from django.contrib.contenttypes.models import ContentType
from django.utils.encoding import force_str
import os
from django.conf import settings
from reportlab.pdfgen import canvas as pdfcanvas
from functools import partial, wraps
from django.contrib.auth.views import redirect_to_login
from collections import defaultdict
import math
from django.utils.decorators import method_decorator
from django.utils.html import escape
from django.utils.http import url_has_allowed_host_and_scheme



INDONESIAN_MONTHS = {
    1: "Januari", 2: "Februari", 3: "Maret", 4: "April",
    5: "Mei", 6: "Juni", 7: "Juli", 8: "Agustus",
    9: "September", 10: "Oktober", 11: "November", 12: "Desember",
}

register = template.Library()
now = datetime.now()
signing_date = f"{now.day} {INDONESIAN_MONTHS[now.month]} {now.year}"


####### REUSABLES #######
# BUAT LOG AKTIVITAS CRUD DARI SEMUA USER
def log_activity(user, obj, action, message=""):
    """
    Reusable logger for frontend CRUD actions, mirrors what the admin
    panel does automatically for admin-based changes.

    action: 'add', 'change', or 'delete'
    """
    action_map = {
        'add': ADDITION,
        'change': CHANGE,
        'delete': DELETION,
    }

    LogEntry.objects.log_action(
        user_id=user.id,
        content_type_id=ContentType.objects.get_for_model(obj).pk,
        object_id=obj.pk,
        object_repr=force_str(obj),
        action_flag=action_map.get(action, CHANGE),
        change_message=message or f"{action.capitalize()}d via frontend",
    )

# VIEW / PAGE ROLE GATEKEEP BY PERMS
def role_required(*groups, denied_url='home'):
    """Allow users in ANY of the given Groups (superusers and staff/admins always pass).
    Logged out -> login page. Wrong role -> back to their own home ('home' routes each role) with a message, no error page."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            user = request.user

            if not user.is_authenticated:
                return redirect_to_login(request.get_full_path())

            if user.is_superuser or user.is_staff or user.groups.filter(name__in=groups).exists():
                return view_func(request, *args, **kwargs)

            messages.error(request, "You don't have access to that page.")
            return redirect(denied_url)
        return _wrapped_view
    return decorator

# BUAT SORTING TABEL
def get_sort_params(request, sort_map, default_sort='id', default_dir='desc'):
    sort_by = request.GET.get('sort', default_sort)
    sort_dir = request.GET.get('dir', default_dir)
    order_field = sort_map.get(sort_by, sort_map.get(default_sort, 'id'))
    if sort_dir == 'desc':
        order_field = f'-{order_field}'

    return order_field, sort_by, sort_dir

# FILTERING TABEL
def apply_filters(queryset, request, filter_map):
    for param, lookup in filter_map.items():
        value = request.GET.get(param)
        if value:
            queryset = queryset.filter(**{lookup: value}).distinct()
    return queryset


# styling isi dokumen PDF

# register custom fonts
def register_pdf_fonts():
    """
    Registers all custom fonts used across PDF generation, guarded so
    each font only gets registered once even if called multiple times.
    """
    if 'arial-narrow-regular' not in pdfmetrics.getRegisteredFontNames():
        FONT_PATH_REG = os.path.join(settings.BASE_DIR, 'static_files', 'fonts', 'arial-narrow', 'arialnarrow.ttf')
        FONT_PATH_BOLD = os.path.join(settings.BASE_DIR, 'static_files', 'fonts', 'arial-narrow', 'arialnarrow_bold.ttf')
        FONT_PATH_ITALIC = os.path.join(settings.BASE_DIR, 'static_files', 'fonts', 'arial-narrow', 'arialnarrow_bolditalic.ttf')
        pdfmetrics.registerFont(TTFont('arial-narrow', FONT_PATH_REG))
        pdfmetrics.registerFont(TTFont('arial-narrow-bold', FONT_PATH_BOLD))
        pdfmetrics.registerFont(TTFont('arial-narrow-italic', FONT_PATH_ITALIC))

    if 'Montserrat-Regular' not in pdfmetrics.getRegisteredFontNames():
        FONT_PATH_REG = os.path.join(settings.BASE_DIR, 'static_files', 'fonts', 'montserrat', 'Montserrat-Regular.ttf')
        FONT_PATH_SEMIB = os.path.join(settings.BASE_DIR, 'static_files', 'fonts', 'montserrat', 'Montserrat-SemiBold.ttf')
        FONT_PATH_BOLD = os.path.join(settings.BASE_DIR, 'static_files', 'fonts', 'montserrat', 'Montserrat-Bold.ttf')
        pdfmetrics.registerFont(TTFont('Montserrat-Regular', FONT_PATH_REG))
        pdfmetrics.registerFont(TTFont('Montserrat-SemiBold', FONT_PATH_SEMIB))
        pdfmetrics.registerFont(TTFont('Montserrat-Bold', FONT_PATH_BOLD))

# styling untuk dokumen2 PDF
def get_pdf_styles():
    """
    Returns a dict of reusable ParagraphStyles and a standard TableStyle
    for use across all PDF generation views.
    """
    base_styles = getSampleStyleSheet()
    register_pdf_fonts()

    styles = {
        'title': ParagraphStyle(
            'Title', parent=base_styles['Normal'],
            fontSize=13, fontName='arial-narrow-bold',
            # alignment=TA_CENTER, spaceAfter=4,
            alignment=TA_CENTER, spaceAfter=1.5,
        ),
        'title2': ParagraphStyle(
            'Title', parent=base_styles['Normal'],
            fontSize=11, fontName='arial-narrow-italic',
            alignment=TA_CENTER, spaceAfter=4,
        ),
        'subtitle': ParagraphStyle(
            'Subtitle', parent=base_styles['Normal'],
            fontSize=9, fontName='arial-narrow',
            alignment=TA_CENTER, spaceAfter=4,
        ),
        'group': ParagraphStyle(
            'Group', parent=base_styles['Normal'],
            fontSize=9, fontName='arial-narrow',
            spaceAfter=2, spaceBefore=2,
        ),
        'label': ParagraphStyle(
            'Label', parent=base_styles['Normal'],
            fontSize=7, fontName='arial-narrow',
            alignment=TA_LEFT, spaceAfter=2,
        ),
        'content': ParagraphStyle(
            'Content', parent=base_styles['Normal'],
            fontSize=7,
            alignment=TA_LEFT,
            fontName='arial-narrow'
            # spaceAfter=2, leading=10
        ),
        'grading': ParagraphStyle(
            'Grading', parent=base_styles['Normal'],
            fontSize=7,
            alignment=TA_CENTER,
            fontName='arial-narrow'
            # spaceAfter=2, leading=10
        ),
        'footer': ParagraphStyle(
            'Footer', parent=base_styles['Normal'],
            fontSize=4, fontName='arial-narrow',
            alignment=TA_LEFT, textColor=colors.HexColor('#ffffee'),
        ),

    }

    table_style = TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.transparent),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.black),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.transparent, colors.transparent]),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('BOX', (0, 0), (-1, -1), 1, colors.black),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
    ])

    reportc_table_style = TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.transparent),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.black),
        ('FONTNAME', (0, 0), (-1, 0), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.transparent, colors.transparent]),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('BOX', (0, 0), (-1, -1), 1, colors.black),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
    ])

    return styles, table_style, reportc_table_style

def section_header(text):
    """Same pattern as rb_pdf's label_table — keeps section titles aligned
    with the rest of the tables instead of drifting per Paragraph's own margins."""
    t = Table([[text]], colWidths=[19.8 * cm])
    t.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow-bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
    ]))
    return t


# konten kop surat
# def build_pdf_header_table():
def build_pdf_header_table(overrides=None):
    """
    Pure builder — constructs and returns the header Table object without
    drawing anything. Used both for measuring height and for drawing.
    """
    overrides = overrides or {}
    LOGO_PATH = os.path.join(settings.BASE_DIR, 'static_files', 'images', 'logo_ecs1.png')
    register_pdf_fonts()

    header_text_styles = {
        'line1': ParagraphStyle('HeaderLine1', fontName='Montserrat-SemiBold', fontSize=10, textColor=colors.darkblue, spaceAfter=1),
        'line2': ParagraphStyle('HeaderLine2', fontName='Montserrat-Bold', fontSize=15, textColor=colors.darkblue, spaceBefore=1, spaceAfter=5),
        'line3': ParagraphStyle('HeaderLine3', fontName='Montserrat-Regular', fontSize=9, textColor=colors.darkblue, spaceAfter=1),
        'addr': ParagraphStyle('HeaderLine3', fontName='Montserrat-Regular', fontSize=8.1, textColor=colors.darkblue, spaceAfter=1, leading=9),
        'contact': ParagraphStyle('HeaderLine3', fontName='Montserrat-Regular', fontSize=9, textColor=colors.darkblue,
                                spaceBefore=5),
    }
    for style_key, attrs in overrides.get('styles', {}).items():
        for attr, value in attrs.items():
            setattr(header_text_styles[style_key], attr, value)

    if os.path.exists(LOGO_PATH):
        logo = Image(LOGO_PATH, width=4.0 * cm, height=2.0 * cm)
    else:
        logo = Paragraph(
            "LOGO",
            ParagraphStyle('LogoFallback', fontName='Helvetica-Bold', fontSize=18, textColor=colors.black, alignment=TA_CENTER)
        )

    location_icon = Image(
        os.path.join(settings.BASE_DIR, 'static_files', 'images', 'location.png'),
        width=0.3 * cm, height=0.3 * cm
    )
    phone_icon = Image(
        os.path.join(settings.BASE_DIR, 'static_files', 'images', 'phone.png'),
        width=0.3 * cm, height=0.3 * cm
    )
    email_icon = Image(
        os.path.join(settings.BASE_DIR, 'static_files', 'images', 'mail.png'),
        width=0.3 * cm, height=0.3 * cm
    )
    contact_row = Table(
        [[
          phone_icon, Paragraph("0813-9948-8499", header_text_styles['contact']),
          email_icon, Paragraph("info@ekumene.sch.id", header_text_styles['contact']
                                )
        ]
        ],
        colWidths=[0.4 * cm, 2.8 * cm, 0.4 * cm, 5 * cm]
    )

    address_row = Table(
        [[
            location_icon, Paragraph(overrides.get('address', "Pertokoan Jl. Gading Kirana Utara No.1-2 Blok A10, Klp. Gading Bar., Kec. Klp. Gading, Jakarta Utara, 14240"),header_text_styles['addr'])]],
        colWidths=[0.4 * cm, 15 * cm]
    )

    contact_row.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
    ]))

    address_row.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
    ]))

    # info_block = [
    #     Paragraph(overrides.get('foundation', "YAYASAN REHOBOT JAKARTA"), header_text_styles['line1']),
    #     Paragraph(overrides.get('school', "SMAK EKUMENE"), header_text_styles['line2']),
    #     Paragraph(overrides.get('npsn', "NPSN: 700040251"), header_text_styles['line1']),
    #     address_row,
    #     contact_row,
    # ]

    foundation = overrides.get('foundation', "YAYASAN REHOBOT JAKARTA")
    school     = overrides.get('school',     "SMAK EKUMENE")
    npsn       = overrides.get('npsn',       "NPSN: 700040251")

    info_block = []
    if foundation:
        info_block.append(Paragraph(foundation, header_text_styles['line1']))
    if school:
        info_block.append(Paragraph(school, header_text_styles['line2']))
    if npsn:
        info_block.append(Paragraph(npsn, header_text_styles['line1']))
    info_block += [address_row, contact_row]

    header_table = Table([[logo, info_block]], colWidths=[2.9 * cm, 13 * cm])
    header_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.white),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (0, 0), (0, 0), 'CENTER'),
        ('LEFTPADDING', (1, 0), (1, 0), 24),
        ('TOPPADDING', (0, 0), (-1, -1), 0.01 + 1 * cm),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (0, 0), -2 + 1 * cm),
        ('BOTTOMPADDING', (0, 0), (0, 0), 18),
    ]))
    return header_table


def get_pdf_header_height(page_width, overrides=None):
    """
    Measures the header's rendered height without needing a real canvas.
    Used to dynamically size topMargin so body content never overlaps it.
    """
    scratch_buf = io.BytesIO()
    scratch_canvas = pdfcanvas.Canvas(scratch_buf, pagesize=(page_width, 1000))
    table = build_pdf_header_table(overrides)
    _, height = table.wrapOn(scratch_canvas, page_width, 1000)
    return height


def get_pdf_header(canvas, doc):
    """
    Draws the reusable dark banner header (logo + school info) directly onto
    the canvas — called automatically by SimpleDocTemplate for every page via
    onFirstPage/onLaterPages.
    """
    canvas.saveState()
    # WATERMARK_PATH = os.path.join(settings.BASE_DIR, 'static_files', 'images', 'logo_ecs1.png')
    # if os.path.exists(WATERMARK_PATH):
    #     canvas.setFillAlpha(0.08)
    #     page_width, page_height = doc.pagesize
    #     img_width, img_height = 12*cm, 12*cm
    #     canvas.drawImage(
    #         WATERMARK_PATH,
    #         x=(page_width - img_width) / 2,
    #         y=(page_height - img_height) / 2,
    #         width=img_width,
    #         height=img_height,
    #         preserveAspectRatio=True,
    #         mask='auto',
    #     )
    #     canvas.setFillAlpha(1)
    header_table = build_pdf_header_table(getattr(doc, 'header_overrides', None))
    header_width, header_height = header_table.wrapOn(canvas, doc.width, doc.topMargin)
    header_table.drawOn(canvas, doc.leftMargin - 1.5*cm, doc.pagesize[1] - header_height)
    canvas.restoreState()

# konten dan styling footer dokumen (tulisan kasat mata / watermark terletak dibawah kiri tiap halaman dokumen)
def get_pdf_footer(canvas, doc, user=None, date=None):
    styles, _, _ = get_pdf_styles()
    footer_style = styles['footer']

    canvas.saveState()
    canvas.setFont(footer_style.fontName, footer_style.fontSize)
    canvas.setFillColor(footer_style.textColor)
    footer_text = f"Printed by {user} on {date}" if user and date else ""
    canvas.drawString(2*cm, 1*cm, footer_text)
    canvas.restoreState()

# styling watermark dokumen
def get_pdf_watermark(canvas, doc):
    canvas.saveState()

    WATERMARK_PATH = os.path.join(settings.BASE_DIR, 'static_files', 'images', 'logo_ecs1.png')

    if os.path.exists(WATERMARK_PATH):
        canvas.setFillAlpha(0.08)  # low opacity — adjust to taste (0.0 = invisible, 1.0 = fully opaque)

        page_width, page_height = doc.pagesize
        img_width, img_height = 12*cm, 12*cm  # adjust to your image's aspect ratio

        canvas.drawImage(
            WATERMARK_PATH,
            x=(page_width - img_width) / 2,
            y=(page_height - img_height) / 2,
            width=img_width,
            height=img_height,
            preserveAspectRatio=True,
            mask='auto',
        )

    canvas.restoreState()

# paging numbers (EXPERIMENTAL)
class NumberedCanvas(canvas.Canvas):
    """
    A canvas that enables "Page X of Y" footers by intercepting
    the drawing process to track total pages before saving.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        # Save the current page state for the second pass
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_number(num_pages)
            super().showPage()
        super().save()

    def draw_page_number(self, page_count):
        self.saveState()
        self.setFont("arial-narrow", 8)

        # Format the page number string
        page_text = f"Hal {self._pageNumber} dari {page_count}"

        # Position the text (0.75 inch from right margin, 0.5 inch from bottom)
        # letter width is 612 points
        self.drawRightString(612 - 54, 36, page_text)
        self.restoreState()

# decorator / combiner, karena onFirstPage & onLastPage cuma bisa terima 1 value, atau canvas & doc
def get_pdf_page_decorations(canvas, doc, user=None, date=None):
    get_pdf_header(canvas, doc)
    # get_pdf_watermark(canvas, doc)
    get_pdf_footer(canvas, doc, user=user, date=date)





####### MAIN FUNCTIONS #######
def gb_index(request):
    user = request.user

    # shared across all roles
    announcements = Announcement.objects.filter(
        is_active=True,
    ).filter(
        Q(valid_until__isnull=True) | Q(valid_until__gte=timezone.now().date())
    ).select_related('author').order_by('-is_pinned', '-created_at')

    context = {
        'request': request,
        'announcements': announcements,
    }

    if user.is_authenticated:
        teacher = Teacher.objects.filter(user=user).select_related('user').first()
    else:
        teacher = None

    context = {
        'request': request,
        # other shared context
    }

    # if teacher:
    #     # teacher-specific context
    #     pass
    # elif user.is_authenticated and (user.is_staff or user.is_superuser):
    #     # admin context
    #     pass
    # else:
    #     # student / anonymous context
    #     pass

    if user.is_staff or user.is_superuser:
        # admin view — summary counts only, no heavy querysets


        context.update({
            'rpcard': ReportcardGrade.objects.select_related(
            'reportcard__student__registration_data', 'subject'
        ).order_by('-final_score').distinct()[:10],
            'student_count': Student.objects.filter(is_active=True).count(),
            'teacher_count': Teacher.objects.count(),
            'attendance_recent': StudentAttendance.objects.select_related('student__registration_data').order_by('-attendance_date')[:10],
        })

        context['announcements'] = Announcement.objects.filter(
            is_active=True,
        ).filter(
            Q(valid_until__isnull=True) | Q(valid_until__gte=timezone.now().date())
        ).select_related('author').order_by('-is_pinned', '-created_at')

    elif teacher:
        # teacher view
        context['teacher'] = teacher
        # context['is_homeroom'] = is_homeroom
        #
        # if is_homeroom:
        #     homeroom = Class.objects.filter(
        #         teacher=teacher, is_home_class=True
        #     ).prefetch_related('classmember_set__student').first()
        #     context['homeroom_class'] = homeroom

        # only fetch recent attendance for their students
        context['attendance_recent'] = StudentAttendance.objects.select_related('student__registration_data').order_by('-attendance_date').distinct()[:10]
        context['announcements'] = Announcement.objects.filter(
            is_active=True,
        ).filter(
            Q(valid_until__isnull=True) | Q(valid_until__gte=timezone.now().date())
        ).select_related('author').order_by('-is_pinned', '-created_at')

        # recent grades for their courses
        context['rpcard'] = ReportcardGrade.objects.filter(
            reportcard__student__coursemember__course__teacher=teacher
        ).select_related(
            'reportcard__student__registration_data', 'subject'
        ).order_by('-final_score').distinct()[:10]

    else:
        context['rpcard'] = ReportcardGrade.objects.select_related(
            'reportcard__student__registration_data', 'subject'
        ).prefetch_related(
            'reportcard__student__classmember_set__kelas'
        ).order_by('-final_score').distinct()[:10]

        context['announcements'] = Announcement.objects.filter(
        is_active=True,
    ).filter(
        Q(valid_until__isnull=True) | Q(valid_until__gte=timezone.now().date())
    ).select_related('author').order_by('-is_pinned', '-created_at')

    return render(request, "partials/gradebook/index.html", context)


def logout_view(request):
    logout(request)


@login_required
def get_courses(request):
    subject_id = request.GET.get('subject_id')
    if subject_id:
        courses = Course.objects.filter(subject_id=subject_id).values('id', 'name')
        return JsonResponse(list(courses), safe=False)
    return JsonResponse([], safe=False)


def teacher_list(request):
    return HttpResponse("pass")


def course_list(request):
    return HttpResponse("pass")


@login_required
def grade_entry(request):
    entry = GradeEntry.objects.get(pk=3)
    form = GradeEntryForm(instance=entry, user=request.user)
    context = {'form': form}
    return render(request, "partials/gradebook/entry.html", context)


def get_period(request):
    pass


def logout_view(request):
    logout(request)


@login_required
@role_required('Teachers', 'Leaders')
def attendance(request):  # musti di cek ini kefilter berdasarkan guru apa kgk list siswany
    # cannot unpack non-iterable ForwardManyToOneDescriptor object
    # current_teacher = get_object_or_404(Teacher, user=request.user)
    # filtered_students = Teacher.objects.filter(current_teacher)

    if request.method == 'POST':
        user = request.user
        # homeroom_check = Class.objects.filter(teacher__user=user, is_home_class=True).first()
        # if a user has a teacher relationship / if in the teacher model the logged in user matches with a data in the Teacher model
        # if homeroom_check:
        form = AttendanceForm(request.POST, user=request.user)
        # teach_form = TeacherForm(request.POST)

        if form.is_valid():
            form.save()
            messages.success(request, f"Data absensi sudah tersimpan!")

    # if not hasattr(request.user, 'teacher'):
    #     return redirect('gb-index')

    form = AttendanceForm(user=request.user)
    # teach_form = TeacherForm()

    # if 'student' in form.fields:
    #     form.fields['student'].queryset = filtered_students

    context = {
        'form': form,
        # 'classes': filtered_students
    }

    return render(request, 'partials/gradebook/attendance.html', context)


# @register.inclusion_tag('partials/gradebook/attendance_list.html', takes_context=True)
# def attendance_list(request):
#     attendance = StudentAttendance.objects.select_related('student')
#
#     pnation = Paginator(attendance, 15)  # Show 10 aktivitas per page
#     page = request.GET.get('page')
#     pnation_attend = pnation.get_page(page)
#
#     context = {
#         'attendance': attendance,
#         'pnation_attend': pnation_attend
#     }
#
#     return render(request, 'partials/gradebook/attendance_list.html', context)

def get_period_attend(request):
    acayear_id = request.GET.get('academic_year')
    selected_period = request.GET.get('period')
    periods = LearningPeriod.objects.filter(
        academic_year_id=acayear_id,
        period_name__icontains='semester'
    ) if acayear_id else LearningPeriod.objects.none()

    html = '<option value="">All</option>'
    for p in periods:
        selected = 'selected' if selected_period == str(p.id) else ''
        html += f'<option value="{p.id}" {selected}>{p.period_name}</option>'

    return HttpResponse(html)

def get_level_attend(request):
    period_id = request.GET.get('period')
    selected_level = request.GET.get('level')
    levels = GradeLevel.objects.all() if period_id else GradeLevel.objects.none()

    html = ''
    for l in levels:
        checked = 'checked' if selected_level == str(l.id) else ''
        html += f'''
        <div class="form-check">
            <input class="form-check-input" type="radio" name="level"
                   id="id_level_{l.id}" value="{l.id}" {checked}
                   hx-get="/gradebook/get-kelas-attend"
                   hx-trigger="change"
                   hx-target="#kelas-select-attend"
                   hx-swap="innerHTML">
            <label class="form-check-label" for="id_level_{l.id}">
                {l}
            </label>
        </div>'''

    return HttpResponse(html)


def get_kelas_attend(request):
    user = request.user
    level_id = request.GET.get('level')
    selected_kelas = request.GET.get('kelas')
    classes = Class.objects.filter(level_id=level_id) if level_id else Class.objects.none()
    if not (user.is_staff or user.is_superuser):
        classes = classes.filter(teacher__user=user)

    html = '<option value="">---------</option>'
    for c in classes:
        html += f'<option value="{c.id}">{c}</option>'
    return HttpResponse(html)

@login_required
def get_students_attend(request):
    user = request.user
    kelas_id = request.GET.get('kelas')

    classes = Class.objects.all()
    if not (user.is_staff or user.is_superuser):
        classes = classes.filter(teacher__user=user)

    students = Student.objects.none()
    if kelas_id:
        students = Student.objects.filter(
            classmember__kelas__in=classes.filter(pk=kelas_id),
            classmember__is_active=True,
        ).select_related('registration_data').distinct()

    html = '<option value="">---------</option>'
    for s in students:
        html += f'<option value="{s.id}">{s}</option>'
    return HttpResponse(html)


def attendance_list_admin(request):
    attendance = StudentAttendance.objects.select_related('student')

    pnation = Paginator(attendance, 9)  # Show 10 aktivitas per page
    page = request.GET.get('page')
    pnation_attend = pnation.get_page(page)

    context = {
        'attendance': attendance,
        'pnation_attend': pnation_attend
    }

    return render(request, 'admin/attendance_list_homepage.html', context)

@method_decorator(role_required('Teachers', 'Leaders'), name='dispatch')
class GradeEntryForm(LoginRequiredMixin, SessionWizardView):
    # set the template
    template_name = "partials/gradebook/grade_entry.html"

    # set the forms from forms.py
    form_list = [
        ("0", GradeEntryForm),
        ("1", AssignmentHeadForm),
        ("2", AssignmentDetailFormSet),
    ]

    # get the definition of the logged in homeroom teacher's class (if the one who logged in is a homeroom teacher)
    def _get_homeroom_class(self):
        return Class.objects.filter(
            teacher__user=self.request.user,
        ).first()

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '2':
            step0_data = self.get_cleaned_data_for_step('0')
            if not step0_data or 'course' not in step0_data:
                return initial

            # select_related here prevents N+1 when building initial_list
            members = CourseMember.objects.filter(
                course=step0_data['course'],
                is_active=True
            ).select_related('student').only(
                'student__id', 'is_active'  # only fetch what we actually use
            )

            return [
                {'student': m.student.id, 'is_active': m.is_active}
                for m in members
            ]

        return initial

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)

        if step == '0':
            kwargs['user'] = self.request.user

        if step == '2':
            step1_data = self.get_cleaned_data_for_step('1')
            if step1_data and 'max_score' in step1_data:
                kwargs['max_score'] = step1_data['max_score']

            initial = self.get_form_initial(step)
            kwargs['form_kwargs_list'] = [{'form_index': i} for i in range(len(initial))]

        return kwargs

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)
        locked = LockDataEntry.objects.filter(lock_start__lte=now, lock_end__gte=now)
        context['locked'] = locked
        if locked:
            messages.error(self.request, "Grade entry is now currently locked by admin.")

        # only query homeroom once and only on steps that need it
        if self.steps.current in ('0', '1'):
            context['is_homeroom'] = self._get_homeroom_class()

        step0_data = self.get_cleaned_data_for_step('0')
        if step0_data:
            cpmp_targets = step0_data.get('cpmp_target')
            is_activity = step0_data.get('is_activity')
            if is_activity:
                context.update({
                    'selected_academic_year': step0_data.get('academic_year'),
                    'selected_period': step0_data.get('period'),
                    'selected_level': step0_data.get('level'),
                    'selected_subject': step0_data.get('subject'),
                    'selected_teacher': step0_data.get('teacher'),
                    'selected_course': step0_data.get('course'),
                    'selected_is_mid': step0_data.get('is_mid'),
                    'selected_assignment_type': 'ACT' if is_activity else step0_data.get('assignment_type'),
                    'selected_assignment_category': 'Activity' if is_activity else dict(ASSIGNMENT_CAT_CHOICES).get(
                        step0_data.get('assignment_category')),
                    'selected_cpmp_target': ['Activity'] if is_activity else (
                        [t.text for t in cpmp_targets] if cpmp_targets else []),
                })
            else:
                context.update({
                    'selected_academic_year': step0_data.get('academic_year'),
                    'selected_period':        step0_data.get('period'),
                    'selected_level':         step0_data.get('level'),
                    'selected_subject':       step0_data.get('subject'),
                    'selected_teacher':       step0_data.get('teacher'),
                    'selected_course':       step0_data.get('course'),
                    'selected_is_mid':        step0_data.get('is_mid'),
                    'selected_assignment_type': step0_data.get('assignment_type'),
                    'selected_assignment_category': dict(ASSIGNMENT_CAT_CHOICES).get(step0_data.get('assignment_category')),
                    'selected_cpmp_target': [t.text for t in cpmp_targets] if cpmp_targets else [],
                })

        step1_data = self.get_cleaned_data_for_step('1')
        if step1_data:
            context.update({
                'selected_topic': step1_data.get('topic'),
                'selected_date':  step1_data.get('date'),
            })

        return context

    def post(self, *args, **kwargs):
        wizard_goto_step = self.request.POST.get('wizard_goto_step')
        if wizard_goto_step:
            self.storage.current_step = wizard_goto_step
            return self.render(self.get_form())
        return super().post(*args, **kwargs)

    def done(self, form_list, **kwargs):
        data0 = form_list[0].cleaned_data
        data1 = form_list[1].cleaned_data
        formset = form_list[2]
        #
        # # pengecekan tanggal agar tanggal ulangan yang diupload berada di dalam term
        # semester, today = data0['period'], timezone.localdate()
        # term = LearningPeriod.objects.filter(
        #     academic_year=data0['academic_year'], period_name__istartswith='term',
        #     date_start__lte=today, date_end__gte=today,
        # ).first()
        # if not term:
        #     messages.error(self.request,
        #                    f"No term of {data0['academic_year']} is running today, so grades can't be entered right now.")
        #     return redirect('grade-entry')
        # if not (
        #         semester.date_start <= term.date_end and semester.date_end >= term.date_start):  # overlap, not exact dates
        #     messages.error(self.request,
        #                    f"It's {term.period_name} now, so grades can't be entered for {semester.period_name}.")
        #     return redirect('grade-entry')

        if data0.get('is_activity'):
            root, _ = CapaianPemelajaranLulusan.objects.get_or_create(text="-")
            # outcome, _ = CapaianPemelajaranMataPelajaran.objects.get_or_create(
            #     academic_year=data0['academic_year'], level=data0['level'],
            #     subject=data0['subject'], text="Activity",
            #     defaults={'cpl_root': root},
            # )
            outcome = CapaianPemelajaranMataPelajaran.objects.filter(
                academic_year=data0['academic_year'], level=data0['level'],
                subject=data0['subject'], text="Activity",
            ).order_by('id').first() or CapaianPemelajaranMataPelajaran.objects.create(
                academic_year=data0['academic_year'], level=data0['level'],
                subject=data0['subject'], text="Activity", cpl_root=root,
            )
            assignment_type = AssignmentType.objects.get(short_name='ACT')
            category = 'AC'
            outcomes = [outcome]
        else:
            assignment_type = data0['assignment_type']
            category = data0['assignment_category']
            outcomes = data0['cpmp_target']

        assignment_head = AssignmentHead(
            # assignment=data0['assignment_type'],
            # category=data0['assignment_category'],
            assignment=assignment_type,
            category=category,
            course=data0['course'],
            date=data1['date'],
            topic=data1['topic'],
            max_score=data1['max_score'],
        )
        assignment_head.save()
        # assignment_head.cpmp_target.set(data0['cpmp_target'])
        assignment_head.cpmp_target.set(outcomes)

        max_score = assignment_head.max_score
        details_to_create = []

        for form in formset:
            if not form.is_valid() or not form.cleaned_data:
                continue
            detail = form.save(commit=False)
            detail.assignment_head = assignment_head
            detail.teacher_notes = form.cleaned_data.get('teacher_notes')
            if detail.score > max_score:
                # rollback the head we just saved
                assignment_head.delete()
                messages.error(self.request, f"Score for a student exceeds max score of {max_score}.")
                return redirect('grade-entry')
            details_to_create.append(detail)

        AssignmentDetail.objects.bulk_create(details_to_create)
        log_activity(self.request.user, assignment_head, 'add', "Created new grade entry")
        messages.success(self.request, "Grade entry saved successfully!")
        return redirect('grade-entry')



def midterm_report(request):
    # all_users = User.objects.filter(groups=1).order_by('-angkatan').all() # semuanya kecuali
    all_students = Student.objects.all()

    # This will be the final list we send to the template.
    # student_list = []
    # user_rekap_list_by_prodi = []
    # user_rekap_list_by_angkatan = []

    # Loop through each user to perform calculations.
    # for u in all_students:
    #     # Calculate total 'Aktivitas' points for this specific user.
    #     aktivitas_points = Aktivitas.objects.filter(user=u, status="approved").aggregate(
    #         total=Sum(F('aturan_merit__poin') * F('kuantitas'), default=0)
    #     )['total']

    #     # Calculate total 'Pelanggaran' points for this specific user.
    #     pelanggaran_points = Pelanggaran.objects.filter(user=u).aggregate(
    #         total=Sum(F('aturan_demerit__poin') * F('kuantitas'), default=0)
    #     )['total']

    #     modal_poin = u.modal_poin_awal

    #     # Calculate the final total points, starting with a base of 100.
    #     total_points = (aktivitas_points or 0) - (pelanggaran_points or 0) + modal_poin

    #     # Append a dictionary with this user's complete data to our list.
    #     user_rekap_list.append({
    #         'user_obj': u,
    #         'aktivitas': aktivitas_points,
    #         'pelanggaran': pelanggaran_points,
    #         'total': total_points,
    #         'modal_poin': modal_poin
    #     })

    # The context now only needs to contain our clean, processed list.
    context = {
        # 'user_rekap_list': user_rekap_list,
        'all_students': all_students
    }
    # print(f"Sort type: {sort_type}, Order field: {order_field}")
    # print(f"All users count: {all_users.count()}")
    # print(f"First user: {all_users.first()}")
    # return render(request, 'rekap.html', context)
    # if request.headers.get('HX-Request'):
    #     return render(request, 'partials/rekap_table.html', context)

    return render(request, "partials/gradebook/generate_report.html", context)


def midterm_report_pdf(request, student_id=None):
    buf = io.BytesIO()
    # student_id = Student.id

    header_data = []
    # If user_id provided, limit to that user's records and set filename accordingly
    if student_id:
        stud_obj = get_object_or_404(Student, id=student_id)
        class_obj = get_object_or_404(Class, id=student_id)
        lperiod_obj = get_object_or_404(LearningPeriod, id=student_id)
        filename = f'ekupoint_report_table_{stud_obj}.pdf'

        header_data = [
            ['Nama: ', stud_obj.registration_data.first_name],
            ['NIS: ', stud_obj.id_number],
            ['NISN: ', stud_obj.nisn],
            ['        '],
            ['Kelas: ', class_obj.name],
            ['Semester: ', lperiod_obj.period_name],
            ['Tahun Ajaran: ', lperiod_obj.academic_year],
        ]
    else:
        filename = 'ekupoint_report_table.pdf'

    doc = SimpleDocTemplate(buf, pagesize=(595, 842))
    flowables = []

    styles = getSampleStyleSheet()

    center_style = ParagraphStyle(
        'Center',
        parent=styles['Normal'],
        alignment=TA_CENTER,
        fontName='Times-Roman'
    )

    center_style_small = ParagraphStyle(
        'Center',
        parent=styles['Normal'],
        alignment=TA_CENTER,
        fontSize=8,
        fontName='Times-Roman'
    )

    title_style = ParagraphStyle(
        'TitleStyle',  # A name for the style
        parent=styles['Heading3'],  # Base it on the default "Heading1"
        fontSize=20,  # "Really big" size
        alignment=TA_CENTER,  # Center the text
        fontName='Times-Bold'  # Make sure it's bold
    )

    heading_style = ParagraphStyle(
        'HeadingStyle',  # A name for the style
        parent=styles['Heading3'],
        # Base it on the default "Heading1"              # "Really big" size        # Center the text
        fontName='Times-Bold'  # Make sure it's bold
    )

    times_nr = ParagraphStyle(
        'TimesNewRoman',
        fontName='Times-Bold'
    )

    kopsurat_nama_institusi = ParagraphStyle(
        'KopSuratNamaInstitusi',
        parent=styles['Normal'],
        fontSize=24,
        leading=24,
        alignment=TA_CENTER,
        fontName='Times-Roman',
        textColor="#5A0303"
    )
    available_width = doc.width

    separator = Drawing(available_width, 2)

    line = Line(
        x1=1, y1=1,
        x2=available_width, y2=1,
        strokeColor=colors.HexColor("#510000"),
        strokeWidth=1
    )

    separator.add(line)

    # # kopsurat versi gambar
    # kop_surat = os.path.join(settings.BASE_DIR, 'media/ekupoint/kopsurat.jpg')

    # # logo STTE, buat rekreasi kopsurat
    # logo = os.path.join(settings.BASE_DIR, 'media/ekupoint/logo-stte-jakarta-bwt-kopsurat.png')

    # setting gambar
    # kopsur = Image(kop_surat)
    # logo_stte = Image(logo, width=120, height=90)

    # kopsurat yang diambil dari dokumen2 lain; kalo mau dipake tinggal di uncomment
    # flowables.append(kopsur)

    header_text = "LAPORAN HASIL BELAJAR PESERTA DIDIK"
    akt_text_raw = "Aktivitas Mahasiswa:"
    pel_text_raw = "Pelanggaran Mahasiswa:"
    akt_text = Paragraph(akt_text_raw, times_nr)
    pel_text = Paragraph(pel_text_raw, times_nr)
    # header_2 = f"Nama: {user_obj.get_full_name()}"
    # header_3 = f"NIM: {user_obj.nim}"
    # header_4 = f"Prodi: {user_obj.prodi}"
    # header_5 = f"Angkatan: {user_obj.angkatan}"
    header = Paragraph(header_text, title_style)
    # header_dua = Paragraph(header_2)
    # header_tiga = Paragraph(header_3)
    # header_empat = Paragraph(header_4)
    # header_lima = Paragraph(header_5)

    # data2 rekreasi kop surat
    # kop_left_content = [
    #     logo_stte,
    # ]

    # kop_right_content = [
    #     Paragraph("SEKOLAH TINGGI TEOLOGI EKUMENE JAKARTA", kopsurat_nama_institusi),
    #     Spacer(1, 4),
    #     Paragraph("Mall Artha Gading Lantai 3, Jl. Artha Gading Sel. No. 3, Kelapa Gading, Jakarta Utara, Indonesia 14240", center_style_small),
    #     Paragraph("+628197577740      institusi.stte@sttekumene.ac.id      sttekumene.ac.id", center_style_small),
    # ]

    # kopsurat_data_1 = [
    #     [kop_right_content],
    # ]

    # kopsurat_table = Table(kopsurat_data_1, colWidths=[100, 400])

    # kopsurat_table.setStyle(TableStyle([
    #         ('GRID', (0, 0), (-1, -1), 0.5, "#FFFFFFFF"), # No grid
    #         ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    #         ('ALIGN', (0, 0), (0, 0), 'LEFT'),  # Align labels (col 0) to the left
    #         ('ALIGN', (1, 0), (1, -1), 'LEFT'), # Align values (col 1) to the left
    #         ('FONTNAME', (0, 0), (0, -1), 'Times-Roman') # Make labels bold
    #     ]))
    # # rekreasi kop surat
    # flowables.append(kopsurat_table)
    # flowables.append(separator)
    # flowables.append(Spacer(1, 24))

    # judul ("EKUPOINT REPORT")
    flowables.append(header)
    # flowables.append(Spacer(1, 12))
    # flowables.append(header_dua)
    flowables.append(Spacer(1, 24))
    # flowables.append(header_tiga)
    # flowables.append(Spacer(1, 12))
    # flowables.append(header_empat)
    # flowables.append(Spacer(1, 12))
    # flowables.append(header_lima)
    # flowables.append(Spacer(1, 12))

    # not functional
    # title_data = [
    #         ["EKUPOINT REPORT", ""]
    #     ]

    # title_table = Table(title_data, colWidths=[100, 740])

    # title_table.setStyle(TableStyle([
    #         ('GRID', (0, 0), (-1, -1), 0.5, "#FFFFFF"), # No grid
    #         ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    #         ('ALIGN', (0, 0), (0, -1), 'LEFT'),  # Align labels (col 0) to the left
    #         ('ALIGN', (1, 0), (1, -1), 'LEFT'), # Align values (col 1) to the left
    #         ('FONTNAME', (0, 0), (0, -1), 'Times-Bold'), # Make labels bold
    #     ]))

    # table format, biar rapi
    # if student_id:

    header_table = Table(header_data, colWidths=[100, 300])

    header_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, "#FFFFFF"),  # No grid
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),  # Align labels (col 0) to the left
        ('ALIGN', (1, 0), (1, -1), 'LEFT'),  # Align values (col 1) to the left
        ('FONTNAME', (0, 0), (0, -1), 'Times-Bold'),  # Make labels bold
        ('FONTNAME', (1, 0), (1, -1), 'Times-Roman')
    ]))

    # data2 mahasiswa
    flowables.append(header_table)
    separator.add(line)
    flowables.append(Spacer(1, 24))

    # access student id dari: ReportCardgrade > StudentReportcard > Student
    student_qs = Student.objects.all()
    stdnt_rpc = StudentReportcard.objects.get(student=student_id)
    rpcgrade = ReportcardGrade.objects.get(reportcard=stdnt_rpc)
    rpcard_to_print = ReportcardGrade.objects.filter(reportcard=stdnt_rpc)

    # Aktivitas table
    styles = getSampleStyleSheet()
    small = ParagraphStyle('small', parent=styles['Normal'], fontSize=8, leading=10, fontName='Times-Roman',
                           splitLongWords=1, wordWrap='LTR')
    # headers_aktivitas = ["Aktivitas", "Jenis", "Lingkup", "Poin", "Kuantitas", "Keterangan", "File", "Status", "Tanggal"]
    headers_nilai = ["Mata Pelajaran", "KKM", "Nilai", "Predikat"]
    # aktivitas_total = contactdata.aggregate(
    #     total=Sum(F('aturan_merit__poin') * F('kuantitas'))
    # )['total'] or 0

    # pelanggaran_total = pelanggaran.aggregate(
    #     total=Sum(F('aturan_demerit__poin') * F('kuantitas'))
    # )['total'] or 0
    data_nilai = [headers_nilai]

    for obj in rpcard_to_print:
        data_row = [
            obj.subject,
            obj.final_score,
            obj.final_grade,
            obj.teacher_notes

        ]
        data_nilai.append(data_row)

    table_aktivitas = Table(data_nilai, repeatRows=1)
    table_aktivitas.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, '#000000'),
        ('BACKGROUND', (0, 0), (-1, 0), '#eeeeee'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('FONTNAME', (0, 0), (-1, 0), 'Times-Bold'),
        ('FONTNAME', (0, 1), (-1, -1), 'Times-Roman')
    ]))
    flowables.append(akt_text)
    flowables.append(table_aktivitas)

    doc.build(flowables)
    buf.seek(0)
    return FileResponse(buf, as_attachment=True, filename=filename)


# @method_decorator(perm_required('gradebook.change_studentreportcard'), name='dispatch')
@method_decorator(role_required('Teachers', 'Leaders'), name='dispatch')
class ReportCardForm(LoginRequiredMixin, SessionWizardView):
    template_name = "partials/gradebook/report_card.html"

    form_list = [
        ("0", StudentReportcardForm),
        ("1", ReportCardGradeFormset),
    ]

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)
        if step == '0':
            kwargs['user'] = self.request.user
        return kwargs

    def _get_homeroom_class(self):
        user = self.request.user
        return Class.objects.filter(teacher__user=user).first()

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            user = self.request.user
            data0 = self.get_cleaned_data_for_step('0')

            if not data0:
                return initial

            academic_year = data0.get('academic_year')
            period = data0.get('period')
            is_mid = data0.get('is_mid')
            #OLD
            kelas = data0.get('kelas')
            level = kelas.level
            #
            #
            # # admin/staff uses kelas from step 0
            # # homeroom teacher is locked to their own class
            # if user.is_staff or user.is_superuser:
            #     kelas = data0.get('kelas')
            #     if not kelas:
            #         return initial
            #     members = ClassMember.objects.filter(
            #         kelas=kelas,
            #         is_active=True,
            #     ).select_related('student__registration_data')
            # else:
            #     homeroom_class = Class.objects.filter(
            #         teacher__user=user
            #     ).first()
            #     if not homeroom_class:
            #         return initial
            #     members = ClassMember.objects.filter(
            #         kelas=homeroom_class,
            #         is_active=True,
            #     ).select_related('student__registration_data')

            # admin/staff uses kelas from step 0
            # homeroom teacher is locked to their own class
            if user.is_staff or user.is_superuser:
                kelas = data0.get('kelas')
                if not kelas:
                    return initial
            else:
                kelas = Class.objects.filter(
                    teacher__user=user
                ).first()
                if not kelas:
                    return initial

            level = kelas.level

            members = ClassMember.objects.filter(
                kelas=kelas,
                is_active=True,
            ).select_related('student__registration_data')

            # batch fetch existing reportcards to avoid N+1
            student_ids = [m.student_id for m in members]
            existing_reportcards = {
                rc.student_id: rc
                for rc in StudentReportcard.objects.filter(
                    student_id__in=student_ids,
                    academic_year=academic_year,
                    period=period,
                    is_mid=is_mid,
                    level=level
                )
            }


            # ADDING THE LOGIC TO GET IS_MID STATUS FROM STEP 0
            # IF THIS GOES WRONG COMPARE AND BRING THIS BLOCK BACK TO HOW IT WAS
            # BEFORE 26/11/2026
            initial_list = []
            for member in members:
                student = member.student
                rc = existing_reportcards.get(student.id)
                initial_list.append({
                    'student_id': student.id,
                    'student_name': f"{student.id_number} - {student.registration_data.first_name} {student.registration_data.last_name}",
                    'ht_comment': rc.ht_comment if rc else None,
                    'is_mid': is_mid,  # switch starts at the term chosen in step 0
                })
            return initial_list
        # END OF REPLACEMENT
        return initial

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)

        data0 = self.get_cleaned_data_for_step('0')
        if data0:
            context['selected_academic_year'] = data0.get('academic_year')
            context['selected_period'] = data0.get('period')
            context['selected_is_mid'] = data0.get('is_mid')
            context['selected_level'] = data0.get('level')
            context['selected_kelas'] = data0.get('kelas')

        if self.steps.current == '0' or self.steps.current == '1':
            context['homeroom_class'] = self._get_homeroom_class()

        if self.steps.current == '1':
            context['selected_academic_year'] = data0.get('academic_year')
            context['selected_period'] = data0.get('period')
            context['selected_is_mid'] = data0.get('is_mid')
            context['selected_level'] = data0.get('level')
            context['selected_kelas'] = data0.get('kelas')

        return context

    def done(self, form_list, **kwargs):
        data0 = form_list[0].cleaned_data
        formset = form_list[1]

        academic_year = data0['academic_year']
        period = data0['period']
        is_mid = data0['is_mid']
        #OLD
        # level = data0['level']
        # level = kelas.level
        #
        # if not level:
        #     messages.error(self.request,
        #                    f"Class '{kelas}' has no Grade Level set. Assign one in the admin panel first.")
        #     return redirect('report-card')
        #
        # homeroom_class = self._get_homeroom_class()
        # if not homeroom_class:
        #     messages.error(self.request, "No homeroom class found for this teacher.")
        #     return redirect('report-card')
        user = self.request.user
        if user.is_staff or user.is_superuser:
            kelas = data0.get('kelas')
        else:
            kelas = Class.objects.filter(teacher__user=user).first()

        if not kelas:
            messages.error(self.request, "No class found. Please select a class or check the homeroom assignment.")
            return redirect('report-card')

        level = kelas.level
        if not level:
            messages.error(self.request,
                           f"Class '{kelas}' has no Grade Level set. Assign one in the admin panel first.")
            return redirect('report-card')

        # ANYTHING GOES WRONG BEYOND THIS POINT
        # COMPARE AND APPLY THE CODE BLOCK BELOW
        # FROM BEFORE 26/11/2026
        source_mid = is_mid                      # the term picked in step 0
        rows = [f.cleaned_data for f in formset if f.is_valid() and f.cleaned_data]
        student_ids = [r['student_id'] for r in rows]

        # one query: both terms' report cards for the whole class, flagged for "has grades"
        cards = {
            (rc.student_id, rc.is_mid): rc
            for rc in StudentReportcard.objects.filter(
                student_id__in=student_ids, academic_year=academic_year,
                period=period, level=level,
            ).annotate(
                has_grades=Exists(ReportcardGrade.objects.filter(reportcard=OuterRef('pk')))
            )
        }

        to_update, no_grades, conflicts, moved = [], [], [], 0

        for r in rows:
            sid = r['student_id']
            comment = r.get('ht_comment') or ''
            target_mid = r['is_mid']
            target = cards.get((sid, target_mid))

            if target is None or not target.has_grades:
                no_grades.append(sid)
                continue

            if target_mid == source_mid:                      # normal save
                if (target.ht_comment or '') != comment:
                    target.ht_comment = comment
                    to_update.append(target)
                continue

            # switch flipped: move to the other term
            if not comment:
                continue                                       # nothing to move
            if target.ht_comment and target.ht_comment != comment:
                conflicts.append(sid)                          # don't overwrite a different comment
                continue
            target.ht_comment = comment
            to_update.append(target)
            source = cards.get((sid, source_mid))
            if source and source.ht_comment:
                source.ht_comment = ''                         # clear it from the old term
                to_update.append(source)
            moved += 1

        if to_update:
            with transaction.atomic():
                StudentReportcard.objects.bulk_update(to_update, ['ht_comment'])

        HC_TAG = "hc-comments"

        if moved:
            messages.info(self.request, f"{moved} comment(s) moved to the other term.", extra_tags=HC_TAG)
        if no_grades:
            messages.warning(self.request, f"Skipped {len(no_grades)} student(s): the report card grades for that term aren't saved yet.", extra_tags=HC_TAG)
        if conflicts:
            messages.warning(self.request, f"{len(conflicts)} comment(s) were not moved: the other term already has a different comment.", extra_tags=HC_TAG)
        if not (no_grades or conflicts):
            messages.success(self.request, "Homeroom comments saved successfully!", extra_tags=HC_TAG)

        return redirect('report-card')
    # END OF REPLACEMENT

# Grade Entry dynamic fields
def get_levels_ge(request):
    # Check for the variable name sent by the 'teacher' field
    # (Django form fields usually send '0-teacher')
    teacher_id = request.GET.get('0-teacher') or request.GET.get('teacher')
    selected_level = request.GET.get('0-level') or request.GET.get('level')

    if teacher_id:
        # Load only levels this teacher actually has courses in
        levels = GradeLevel.objects.select_related('school_level').filter(
            course__teacher_id=teacher_id
        ).distinct()
    else:
        levels = GradeLevel.objects.none()

    context = {'levels': levels, 'selected_level': selected_level}
    # Use your existing folder structure
    return render(request, "partials/gradebook/gradeentry_partials/level.html", context)


def get_teachers(request):
    period_id = request.GET.get('0-period') or request.GET.get('period')
    selected_teacher = request.GET.get('0-teacher') or request.GET.get('teacher')
    user = request.user

    if period_id:
        teachers = Teacher.objects.filter(user=user).all()
        if user.is_staff:
            teachers = Teacher.objects.all()
    else:
        teachers = Teacher.objects.none()

    if not user.is_staff and teachers.count() == 1:
        selected_teacher = str(teachers.first().id)

    teacher_html = render_to_string("partials/gradebook/gradeentry_partials/teacher.html", {
        'teachers': teachers, 'selected_teacher': selected_teacher
    })

    return HttpResponse(teacher_html)

def get_courses(request):
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('1-academic_year')  or request.GET.get('subject')
    subject_id = request.GET.get('0-subject') or request.GET.get('1-subject') or request.GET.get('subject')
    selected_course = request.GET.get('0-course') or request.GET.get('1-course') or request.GET.get('course')
    if subject_id:
        courses = Course.objects.filter(subject_id=subject_id, academic_year_id=acayear_id)
    else:
        courses = Course.objects.all()
    context = {
        'courses': courses,
        'selected_course': selected_course
    }
    return render(request, "partials/gradebook/course_list.html", context)


def get_period_ge(request):
    # acayear_id = AcademicYear.objects.first().id
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('1-academic_year') or request.GET.get(
        'academic_year')
    selected_period = request.GET.get('0-period') or request.GET.get('1-period') or request.GET.get('period')
    if acayear_id:
        periods = LearningPeriod.objects.filter(Q(academic_year_id=acayear_id) & Q(period_name__icontains='semester'))
    else:
        periods = LearningPeriod.objects.none()

    # Level now cascades off Teacher (not Academic Year), so no OOB update needed here.
    return render(request, "partials/gradebook/gradeentry_partials/period.html", {
        'periods': periods,
        'selected_period': selected_period
    })


def get_subjects_ge(request):
    user = request.user
    teacher_id = request.GET.get('0-teacher') or request.GET.get('1-teacher') or request.GET.get('teacher')
    level_id = request.GET.get('0-level') or request.GET.get('1-level') or request.GET.get('level')
    selected_subject = request.GET.get('0-subject') or request.GET.get('1-subject') or request.GET.get('subject')
    is_activity = request.GET.get('0-is_activity') or request.GET.get('1-is_activity') or request.GET.get('is_activity')
    is_activity = bool(is_activity) and is_activity not in ('false', 'False', '0')

    if teacher_id and level_id:
        subjects = Subject.objects.filter(
            course__teacher__id=teacher_id, course__level_id=level_id, is_activity=is_activity
        ).distinct()
    else:
        subjects = Subject.objects.none()
    context = {
        'subjects': subjects,
        'selected_subject': selected_subject
    }
    return render(request, "partials/gradebook/gradeentry_partials/subject.html", context)



def get_kelas_ge(request):
    teacher_id = request.GET.get('0-teacher') or request.GET.get('teacher')
    selected_kelas = request.GET.get('0-kelas') or request.GET.get('kelas')
    if teacher_id:
        # Filter classes where the teacher is the homeroom teacher
        # classes = Class.objects.filter(teacher__id=teacher_id, is_home_class=True).distinct()
        classes = Class.objects.filter(teacher__id=teacher_id).distinct()
    else:
        classes = Class.objects.none()
    context = {
        'classes': classes,
        'selected_kelas': selected_kelas
    }
    return render(request, "partials/gradebook/gradeentry_partials/kelas.html", context)


def get_courses_ge(request):
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')
    subject_id = request.GET.get('0-subject') or request.GET.get('subject')
    selected_course = request.GET.get('0-course') or request.GET.get('course')
    level_id = request.GET.get('0-level') or request.GET.get('level')
    teacher_id = request.GET.get('0-teacher') or request.GET.get('teacher')
    is_activity = request.GET.get('0-is_activity') or request.GET.get('is_activity')
    is_activity = bool(is_activity) and is_activity not in ('false', 'False', '0')

    if subject_id and level_id and teacher_id:
        courses = Course.objects.filter(
            subject_id=subject_id, level_id=level_id, teacher_id=teacher_id, is_activity=is_activity
        )
        if acayear_id:
            courses = courses.filter(academic_year_id=acayear_id)
    else:
        courses = Course.objects.none()

    context = {
        'courses': courses,
        'selected_course': selected_course
    }
    return render(request, "partials/gradebook/gradeentry_partials/course.html", context)



def get_assignment_types_ge(request):
    # Check for the course ID
    course_id = request.GET.get('0-course') or request.GET.get('course')
    is_activity = request.GET.get('0-is_activity') or request.GET.get('is_activity')
    is_activity = bool(is_activity) and is_activity not in ('false', 'False', '0')

    if is_activity:
        act = AssignmentType.objects.filter(short_name='ACT').first()
        if act:
            return HttpResponse('<div hx-swap-oob="innerHTML:#assignment-category-select-ge"></div>')

    if course_id:
        # Get the subject from the course
        course = Course.objects.get(id=course_id)
        subject_id = course.subject_id
        # Get assignment types associated with the subject via Weighting table
        assignment_ids = Weighting.objects.filter(subject_id=subject_id).values_list('assignment_id',
                                                                                     flat=True).distinct()
        # types = AssignmentType.objects.filter(id__in=assignment_ids)
        types = AssignmentType.objects.exclude(name__icontains='activity')
    else:
        types = AssignmentType.objects.none()

    context = {'assignment_types': types, 'is_activity': is_activity}  # Make sure this key matches your template loop
    return render(request, "partials/gradebook/gradeentry_partials/assignment_type.html", context)


def get_assignment_category_ge(request):
    assignment_type_id = request.GET.get('0-assignment_type') or request.GET.get('assignment_type')
    selected_category = request.GET.get('0-assignment_category') or request.GET.get('assignment_category')

    allowed_codes = []
    if assignment_type_id:
        at_obj = AssignmentType.objects.filter(pk=assignment_type_id).first()
        if at_obj:
            allowed_codes = ASSIGNMENT_CAT_BY_TYPE.get(at_obj.short_name, [])

    category_html = render_to_string("partials/gradebook/gradeentry_partials/assignment_category.html", {
        'categories': [c for c in ASSIGNMENT_CAT_CHOICES if c[0] in allowed_codes],
        'selected_category': selected_category,
    })

    # OOB: refresh CPMP target too, same filter logic as get_cpmp_target_ge
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')
    subject_id = request.GET.get('0-subject') or request.GET.get('subject')
    level_id = request.GET.get('0-level') or request.GET.get('level')
    selected_cpmp_target = request.GET.getlist('0-cpmp_target') or request.GET.getlist('cpmp_target')

    if acayear_id and subject_id and level_id:
        cpmp_ids = CapaianPemelajaranMataPelajaran.objects.filter(
            academic_year_id=acayear_id, subject_id=subject_id, level_id=level_id
        ).values_list('id', flat=True).distinct()
        cpmp_trg = CapaianPemelajaranMataPelajaran.objects.filter(id__in=cpmp_ids)
    else:
        cpmp_trg = CapaianPemelajaranMataPelajaran.objects.none()

    cpmp_html = render_to_string("partials/gradebook/gradeentry_partials/cpmp_target.html", {
        'cpmp_trg': cpmp_trg,
        'selected_cpmp_target': selected_cpmp_target,
    })

    return HttpResponse(
        category_html +
        f'<div hx-swap-oob="innerHTML:#cpmp-select-ge">{cpmp_html}</div>'
    )


# Report Card / Teacher Notes dynamic fields
def get_period_reportcard(request):
    # acayear_id = AcademicYear.objects.first().id
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('1-academic_year') or request.GET.get(
        'academic_year')
    selected_period = request.GET.get('0-period') or request.GET.get('1-period') or request.GET.get('period')
    if acayear_id:
        periods = LearningPeriod.objects.filter(academic_year_id=acayear_id, period_name__icontains='semester')
    else:
        periods = LearningPeriod.objects.none()
    context = {
        'periods': periods,
        'selected_period': selected_period
    }
    return render(request, "partials/gradebook/reportcard_partials/period.html", context)


def get_level_reportcard(request):
    # Check for the variable name sent by the 'academic_year' field
    # (Django form fields usually send '0-academic_year')
    period_id = request.GET.get('0-period') or request.GET.get('1-period') or request.GET.get('period')

    if period_id:
        # Load levels only if a period is selected
        levels = GradeLevel.objects.all()
    else:
        levels = GradeLevel.objects.none()

    context = {'levels': levels}
    # Use your existing folder structure
    return render(request, "partials/gradebook/reportcard_partials/level.html", context)


def get_cpmp_target_ge(request):

    acayear_id = (request.GET.get('0-academic_year')
                  or request.GET.get('1-academic_year')
                  or request.GET.get('academic_year'))
    course_id = (request.GET.get('0-course')
                 or request.GET.get('1-course')
                 or request.GET.get('course'))
    selected_cpmp_target = (request.GET.get('0-cpmp_target')
                            or request.GET.get('1-cpmp_target')
                            or request.GET.get('cpmp_target'))
    subject_id = (request.GET.get('0-subject')
                  or request.GET.get('1-subject')
                  or request.GET.get('subject'))
    level_id = (request.GET.get('0-level')
                  or request.GET.get('1-level')
                  or request.GET.get('level'))

    if course_id:
        # filter by course directly — most precise
        cpmp_ids = CapaianPemelajaranMataPelajaran.objects.filter(
    academic_year_id=acayear_id, subject_id=subject_id, level_id=level_id
)
        cpmp_trg = CapaianPemelajaranMataPelajaran.objects.filter(id__in=cpmp_ids)
    elif acayear_id:
        # fallback: filter by academic year
        cpmp_ids = CapaianPemelajaranMataPelajaran.objects.filter(
            academic_year_id=acayear_id
        ).values_list('id', flat=True).distinct()
        cpmp_trg = CapaianPemelajaranMataPelajaran.objects.filter(id__in=cpmp_ids)
    else:
        cpmp_trg = CapaianPemelajaranMataPelajaran.objects.none()

    return render(request, "partials/gradebook/gradeentry_partials/cpmp_target.html", {
        'cpmp_trg': cpmp_trg,
        'selected_cpmp_target': selected_cpmp_target
    })


def toggle_na_reason(request):
    form_index = request.GET.get('form_index', '0')
    step = request.GET.get('step', '2')
    base_name = f'{step}-{form_index}'
    is_active = request.GET.get(f'{base_name}-is_active') == 'on'
    student_id = request.GET.get(f'{base_name}-student', '')
    student_nisn = request.GET.get(f'{base_name}-student_nisn', '')
    student_name = request.GET.get(f'{base_name}-student_name', '')

    if is_active:
        score_attrs = ''
        na_attrs = 'readonly style="background-color:#e9ecef;cursor:not-allowed;"'
    else:
        score_attrs = 'readonly style="background-color:#e9ecef;cursor:not-allowed;"'
        na_attrs = 'placeholder="Enter reason..."'

    html = f'''
        <input type="hidden" name="{base_name}-student" value="{student_id}">
        <td>{student_nisn}</td>
        <td><input type="text" readonly class="form-control-plaintext" name="{base_name}-student_name" value="{student_name}"></td>
        <td id="score_td_{form_index}">
            <input type="number" class="input"
                   name="{base_name}-score" value="0" {score_attrs}>
        </td>
        <td id="na_reason_td_{form_index}">
            <input type="text" class="input"
                   name="{base_name}-na_reason" value="" {na_attrs}>
        </td>
        <td class="text-center">
            <input type="checkbox"
                   name="{base_name}-is_active"
                   {"checked" if is_active else ""}
                   hx-get="/gradebook/toggle-na-reason/?form_index={form_index}&step={step}"
                   hx-trigger="change"
                   hx-target="#row_{form_index}"
                   hx-swap="innerHTML"
                   hx-include="[name='{base_name}-is_active'],[name='{base_name}-student'],[name='{base_name}-student_name'],[name='{base_name}-student_nisn'], [name='{base_name}-score']">
        </td>
    '''
    return HttpResponse(html)


# biar short name subject keliatan
# kalau pakai cara ini berarti ComputationField yg biasanya dipake di ReportView
# diambil alih scr manual pake yg ini
class ScoreField(ComputationField):
    # nama bisa apa aja (INI PENTING, HARUS ADA)
    name = "scorecolumn"
    # metode penghitungan (Sum, Avg, Count, dll)
    # calculation_method = Max
    # field yg mana yg mau dihitung
    calculation_field = "final_score"
    # nama output / nama non-internal (mau ditampilin sebagai apa)
    verbose_name = "Score"  # Default fallback
    # mau ditotalin apa kgk
    is_summable = False

    @classmethod  # ----> msh blm ngerti ini buat apaan
    def get_crosstab_field_verbose_name(cls, model, id):
        """
        This runs for EVERY dynamic column.
        model: The model class of the crosstab field (e.g., Subject)
        id: The ID of the specific item (e.g., Subject ID 1)
        """
        # If the ID is invalid (e.g. remainder column), return generic name

        # Fetch the subject name directly
        # Note: 'model' here is automatically passed as the Subject model class
        subject = Subject.objects.get(pk=id)
        # Use short_name if available, else subject_name
        return subject.short_name

class AssignmentLedgerGenerator(ReportGenerator):
    def get_database_columns(self):
        # pull these fields into the row even though they're not display columns
        return super().get_database_columns() + [
            "registration_data__first_name",
            "registration_data__last_name",
        ]

class AssignmentScoreField(ComputationField):
    name = "assignmentscorecolumn"
    calculation_field = "score"
    verbose_name = "Score"
    is_summable = False

    @classmethod
    def get_crosstab_field_verbose_name(cls, model, id):
        ah = AssignmentHead.objects.filter(pk=id).select_related('course').first()
        if not ah:
            return "N/A"

        return f"F-{ah.date.strftime('%d/%m/%Y')}" if ah.assignment.short_name == "FORM" else f"S-{ah.date.strftime('%d/%m/%Y')}" if ah.assignment.short_name == "SUMM" else "ASGN-N/A"

@method_decorator(role_required('Teachers', 'Leaders'), name='dispatch')
class ReportCardGradeSummary(LoginRequiredMixin, ReportView):
    template_name = "partials/gradebook/report.html"

    report_title = "Report Card Ledger"

    # model yg mau dipake
    report_model = ReportcardGrade

    # form utk filtering (dari forms.py)
    form_class = RequestLogForm

    # date_field = "reportcard__period__date_end"

    report_generator_class = AssignmentLedgerGenerator

    # di grup dari apa
    # NOTE: hanya value dari ini saja yg akan keliatan di kolom, gtau knp
    group_by = "reportcard__student"


    def full_name(self, obj, data):
        return f"{obj.get('registration_data__first_name', '')} {obj.get('registration_data__last_name', '')}".strip()
    full_name.verbose_name = "Peserta Didik"

    def nis(self, obj, data):
        return obj.get('id_number')
    nis.verbose_name = "NIS"

    # sediain header yg mau ditampilin apa aja
    columns = [
        "nis",
        "full_name",
    ]



    # 2. Crosstab
    # filtering berdasarkan field apa
    crosstab_field = "subject"
    # isi kolom
    crosstab_columns = [ScoreField]
    # total (utk skrg ga ada ngapa2in ini var)
    crosstab_compute_remainder = False

    # logic filter dari forms.py diulangi lagi disini
    def get_crosstab_ids(self):
        """
        Determine which Subjects to show as columns.
        """
        # Get filters from the request
        ay_id = self.request.GET.get('academic_year')
        period_id = self.request.GET.get('period')
        level_id = self.request.GET.get('level')
        # course_id = self.request.GET.get('course')
        kelas_id = self.request.GET.get('kelas')
        # Checkbox often comes as 'on' or 'true' or just present
        is_mid = self.request.GET.get('is_mid')

        # --- SCENARIO 1: NOT FILTERED (Default View) ---
        if not ay_id and not period_id:
            # Return just the first 5 subjects as placeholders
            return [s.pk for s in Subject.objects.order_by('id')[:5]]

        # --- SCENARIO 2: FILTERED (User selected Year/Period) ---
        # We start with all grades
        qs = ReportcardGrade.objects.filter(subject__is_activity=False).all()

        # Apply the same filters that the report body uses
        if ay_id:
            qs = qs.filter(reportcard__academic_year_id=ay_id)
        if period_id:
            qs = qs.filter(reportcard__period_id=period_id)
        if level_id:
            qs = qs.filter(reportcard__level_id=level_id)
        # if course_id:
        #     qs = qs.filter(
        #         reportcard__student__coursemember__course_id=course_id,
        #         reportcard__student__coursemember__is_active=True,
        #         subject_id=F('reportcard__student__coursemember__course__subject_id'),
        #     )
        if kelas_id:
            qs = qs.filter(reportcard__student__classmember__kelas_id=kelas_id)
        if is_mid:
            qs = qs.filter(reportcard__is_mid=True)

        # distinct() ensures we don't get duplicate IDs
        # values_list('subject_id', flat=True) returns a list of IDs like [1, 2, 5]
        subject_ids = qs.values_list('subject_id', flat=True).distinct().order_by('subject_id')

        return list(subject_ids)

    def get_crosstab_compute_remainder(self):
        return False

    export_actions = ["export_pdf"]

    def export_pdf(self, report_data):
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = 'inline; filename="grade_report.pdf"'

        buffer = io.BytesIO()
        HEADER_GAP = 0.5 * cm
        page_width, page_height = GOV_LEGAL
        header_height = get_pdf_header_height(page_width)
        doc = SimpleDocTemplate(
            buffer,
            pagesize=landscape(GOV_LEGAL),
            topMargin=header_height + HEADER_GAP,
            bottomMargin=2 * cm,
            leftMargin=2.3 * cm,
            rightMargin=2.3 * cm,
        )
        elements = []

        styles, table_style, reportc_table_style = get_pdf_styles()

        columns = report_data['columns']
        headers = [col['verbose_name'] for col in columns]
        table_data = [headers]

        for record in report_data['data']:
            row = [str(record.get(col['name'], "-")) for col in columns]
            table_data.append(row)

        table = Table(table_data)
        table.setStyle(table_style)

        ay_id = self.request.GET.get('academic_year')
        period_id = self.request.GET.get('period')
        level_id = self.request.GET.get('level')
        kelas_id = self.request.GET.get('kelas')
        is_mid = self.request.GET.get('is_mid')

        academic_year = get_object_or_404(AcademicYear, pk=ay_id) if ay_id else None
        period = get_object_or_404(LearningPeriod, pk=period_id) if period_id else None
        level = get_object_or_404(GradeLevel, pk=level_id) if level_id else None
        kelas = get_object_or_404(Class, pk=kelas_id) if kelas_id else None

        elements.append(Paragraph("Report Card Ledger", styles['title']))
        elements.append(Spacer(1, 0.3 * cm))

        acayear = int(academic_year.year) if academic_year else None
        meta_data = [
            ['Tahun Ajaran', ':', f"{acayear}/{acayear + 1}" if acayear else '-'],
            ['Semester', ':', period.period_name if period else '-'],
            ['Level', ':', str(level) if level else '-'],
            ['Kelas', ':', str(kelas) if kelas else '-'],
            ['Midterm', ':', 'Yes' if is_mid else 'No'],
        ]
        meta_table = Table(meta_data, colWidths=[2.5 * cm, 0.4 * cm, 6.3 * cm])
        meta_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        elements.append(meta_table)
        elements.append(Spacer(0, 0.3 * cm))
        elements.append(table)
        elements.append(Spacer(0, 0.3 * cm))


        # KETERANGAN NAMA MATPEL PANJANG DAN PENDEK
        subj = Subject.objects.all()
        legend = " | ".join(
            f"<b>{escape(s.subject_name)}</b>&nbsp;=&nbsp;{escape(s.short_name)}" for s in subj
        )
        elements.append(Paragraph(f"Keterangan: {legend}", styles['label']))
        doc.build(elements, onFirstPage=get_pdf_header, onLaterPages=get_pdf_header)

        pdf = buffer.getvalue()
        buffer.close()
        response.write(pdf)
        return response

    export_pdf.title = ("Export PDF")
    export_pdf.icon = "fa fa-file-pdf-o"
    export_pdf.css_class = "btn btn-primary"
    export_pdf.new_window = True

    def export_csv(self, report_data):
        return super().export_csv(report_data)

    export_csv.title = ("Export Report Card to CSV")
    export_csv.css_class = "btn btn-success"

    filters = [
        "reportcard__student__id_number",
        "reportcard__student__registration_data__first_name",
        "reportcard__student__registration_data__last_name"
    ]


def get_period_ledger(request):
    acayear_id = request.GET.get('academic_year')
    selected_period = request.GET.get('period')
    periods = LearningPeriod.objects.filter(
        academic_year_id=acayear_id,
        period_name__icontains='semester'
    ) if acayear_id else LearningPeriod.objects.none()

    html = '<option value="">All</option>'
    for p in periods:
        selected = 'selected' if selected_period == str(p.id) else ''
        html += f'<option value="{p.id}" {selected}>{p.period_name}</option>'

    return HttpResponse(html)


def get_period_rpledger(request):
    acayear_id = request.GET.get('academic_year')
    selected_period = request.GET.get('period')
    periods = LearningPeriod.objects.filter(
        academic_year_id=acayear_id,
        period_name__icontains='semester'
    ) if acayear_id else LearningPeriod.objects.none()

    html = ''
    for p in periods:
        checked = 'checked' if selected_period == str(p.id) else ''
        html += f'''
        <div class="form-check">
            <input class="form-check-input" type="radio" name="period"
                   id="id_period_{p.id}" value="{p.id}" {checked}
                   hx-get="/gradebook/get_level_rpledger/"
                   hx-trigger="change"
                   hx-target="#level-select-ledger"
                   hx-swap="innerHTML">
            <label class="form-check-label" for="id_period_{p.id}">
                {p}
            </label>
        </div>'''

    return HttpResponse(html)



def get_level_rpledger(request):
    period_id = request.GET.get('period')
    selected_level = request.GET.get('level')
    levels = GradeLevel.objects.all() if period_id else GradeLevel.objects.none()

    html = ''
    for l in levels:
        checked = 'checked' if selected_level == str(l.id) else ''
        html += f'''
        <div class="form-check">
            <input class="form-check-input" type="radio" name="level"
                   id="id_level_{l.id}" value="{l.id}" {checked}
                   hx-get="/gradebook/get_kelas_rpledger/"
                   hx-trigger="change"
                   hx-target="#kelas-select-ledger"
                   hx-swap="innerHTML">
            <label class="form-check-label" for="id_level_{l.id}">
                {l}
            </label>
        </div>'''

    return HttpResponse(html)


# def get_course_rpledger(request):
#     level_id = request.GET.get('level')
#     selected_course = request.GET.get('course')
#     courses = Course.objects.filter(level_id=level_id) if level_id else Course.objects.none()
#
#     html = ''
#     for c in courses:
#         checked = 'checked' if selected_course == str(c.id) else ''
#         html += f'''
#         <div class="form-check">
#             <input class="form-check-input" type="radio" name="course"
#                    id="id_course_{c.id}" value="{c.id}" {checked}>
#             <label class="form-check-label" for="id_course_{c.id}">
#                 {c}
#             </label>
#         </div>'''
#
#     return HttpResponse(html)
def get_kelas_rpledger(request):
    level_id = request.GET.get('level')
    selected_kelas = request.GET.get('kelas')
    classes = Class.objects.filter(level_id=level_id) if level_id else Class.objects.none()

    html = ''
    for c in classes:
        checked = 'checked' if selected_kelas == str(c.id) else ''
        html += f'''
        <div class="form-check">
            <input class="form-check-input" type="radio" name="kelas"
                   id="id_kelas_{c.id}" value="{c.id}" {checked}>
            <label class="form-check-label" for="id_kelas_{c.id}">
                {c}
            </label>
        </div>'''

    return HttpResponse(html)

def get_subjects_ledger(request):
    teacher_id = request.GET.get('teacher')
    selected_subject = request.GET.get('subject')
    subjects = Subject.objects.filter(
        course__teacher_id=teacher_id, is_activity=False
    ).distinct() if teacher_id else Subject.objects.filter(is_activity=False).all()

    html = '<option value="">All</option>'
    for s in subjects:
        selected = 'selected' if selected_subject == str(s.id) else ''
        html += f'<option value="{s.id}" {selected}>{s.subject_name}</option>'

    return HttpResponse(html)

# @login_required
# @require_POST
# def ge_bulk_delete(request):
#     # Ambil list ID yang dicentang dari form
#     selected_ids = request.POST.getlist('selected_ids')
#
#     if selected_ids:
#         # Django otomatis nge-bulk delete data terkait secara teroptimasi
#         deleted_count, _ = AssignmentHead.objects.filter(id__in=selected_ids).delete()
#         messages.success(request, f"{deleted_count} data berhasil dibuang sekaligus.")
#     else:
#         messages.warning(request, "Belum ada data yang terpilih")
#
#     return redirect('ge-table')  # Sesuaikan dengan nama URL routing tabel kamu

@login_required
@role_required('Teachers', 'Leaders')
def ge_table(request):
    user = request.user
    teacher = Teacher.objects.filter(user=user).first()

    # sorting
    order_field, sort_by, sort_dir = get_sort_params(request, {
        'date': 'date',
        'course': 'course__name',
        'assignment': 'assignment__name',
        'topic': 'topic',
        'max_score': 'max_score',
    }, default_sort='date')

    # base queryset
    if teacher:
        ah = AssignmentHead.objects.filter(
            course__teacher=teacher
        ).select_related('course__subject', 'course__teacher', 'assignment')
    else:
        ah = AssignmentHead.objects.select_related(
            'course__subject', 'course__teacher', 'assignment'
        )

    # filtering — BEFORE pagination
    ah = apply_filters(ah, request, {
        'subject': 'course__subject_id',
        'course': 'course_id',
        'year': 'course__academic_year_id',
        'type': 'assignment_id'
    })
    # period = LearningPeriod.objects.filter(pk=request.GET.get('period'), academic_year_id=request.GET.get('year')).first()
    # if period:
    #     ah = ah.filter(date__range=(period.date_start, period.date_end))
    # fixed below
    period_id, year_id = request.GET.get('period'), request.GET.get('year')
    if period_id:
        periods = LearningPeriod.objects.filter(pk=period_id)
        if year_id:
            periods = periods.filter(academic_year_id=year_id)  # ignore a period left over from another year
        period = periods.first()
        if period:
            ah = ah.filter(date__range=(period.date_start, period.date_end))


    # search — BEFORE pagination
    search_query = request.GET.get('q', '')
    if search_query:
        ah = ah.filter(
            Q(topic__icontains=search_query) |
            Q(course__name__icontains=search_query) |
            Q(assignment__name__icontains=search_query)
        )

    # apply sort AFTER filtering
    ah = ah.order_by(order_field)

    # pagination — LAST
    pnation = Paginator(ah, 9)
    pnation_ah = pnation.get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/grade_entry_table.html', {
        'pnation_ah': pnation_ah,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'selected_subject': request.GET.get('subject', ''),
        'selected_course': request.GET.get('course', ''),
        'extra_filters': [
            {
                'label': 'Academic Year',
                'param': 'year',
                'options': AcademicYear.objects.all(),
                'selected': request.GET.get('year', ''),
            },
            {
                'label': 'Period',
                'param': 'period',
                'options': LearningPeriod.objects.filter(
                    academic_year_id=request.GET['year'], period_name__icontains='semester'
                ).select_related('academic_year').order_by('date_start') if request.GET.get(
                    'year') else LearningPeriod.objects.none(),
                'selected': request.GET.get('period', ''),
            },
            {
                'label': 'Course',
                'param': 'course',
                'options': Course.objects.filter(teacher=teacher, is_activity=False).select_related('subject') if teacher else Course.objects.all() if user.is_staff else Course.objects.none(),
                'selected': request.GET.get('course', ''),
            },
            {
                'label': 'Assignment Type',
                'param': 'type',
                'options': AssignmentType.objects.all(),
                'selected': request.GET.get('type', ''),
            },
        ],
        'academic_years': AcademicYear.objects.all(),
        'classes': Course.objects.filter(teacher=teacher, is_activity=False).select_related('subject') if teacher else Course.objects.none(),
        'selected_year': request.GET.get('year', ''),
        'selected_class': request.GET.get('class', ''),
    })



# INGET YA ID ASSIGNMENTDETAIL != ID ASSIGNMENTHEAD PANTES DRTD NGACO MULU QUERYSETNYA
@login_required
@role_required('Teachers', 'Leaders')
def ge_edit(request, pk):
    parent_head = get_object_or_404(
        AssignmentHead.objects.select_related(
            'course', 'assignment'
        ).prefetch_related('cpmp_target'),
        pk=pk
    )

    # lock check
    locked = LockDataEntry.objects.filter(lock_start__lte=now, lock_end__gte=now)


    active_members = CourseMember.objects.filter(
        course=parent_head.course, is_active=True
    ).select_related('student')

    # bulk sync — one query to check, one to insert
    existing_ids = set(
        AssignmentDetail.objects.filter(
            assignment_head=parent_head
        ).values_list('student_id', flat=True)
    )
    new_details = [
        AssignmentDetail(
            assignment_head=parent_head,
            student=member.student,
            score=0,
            is_active=True
        )
        for member in active_members
        if member.student_id not in existing_ids
    ]
    if new_details:
        AssignmentDetail.objects.bulk_create(new_details, ignore_conflicts=True)

    queryset = AssignmentDetail.objects.filter(
        assignment_head=parent_head
    ).order_by('student__id').select_related('student__registration_data')

    AssignmentFormSet = modelformset_factory(
        AssignmentDetail,
        fields=('score', 'na_reason', 'is_active'),
        extra=0,
    )

    if request.method == 'POST':
        head_form = AssignmentHeadEditForm(request.POST, instance=parent_head)
        formset = AssignmentFormSet(request.POST, queryset=queryset)
        if head_form.is_valid() and formset.is_valid():
            head_form.save()
            formset.save()
            # if request.GET.get('next') == 'print':
            #     return redirect('print-grade-list', pk=parent_head.pk)
            # kalo bisa ini detect apa yg diedit dan didisplay editannya apa; buat later consideration aja
            log_activity(request.user, parent_head, 'change', "Updated via Grade Entry form")
            messages.success(request, "Grade record edited!")
            next_url = request.POST.get('next') or request.GET.get('next')
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect('grade-entry-table')
    else:
        head_form = AssignmentHeadEditForm(instance=parent_head)
        formset = AssignmentFormSet(queryset=queryset)

    for i, form in enumerate(formset):
        htmx_attrs = {
            'hx-get': f'/gradebook/toggle-na-reason/?form_index={i}',
            'hx-trigger': 'change',
            'hx-target': f'#na_reason_td_{i}',
            'hx-swap': 'innerHTML',
            'hx-include': f'[name="{form.add_prefix("na_reason")}"], [name="{form.add_prefix("is_active")}"]',
        }
        form.fields['na_reason'].widget.attrs.update({
            **htmx_attrs,
            'class': 'form-control textarea textarea-bordered w-full min-w-24 focus:outline-0 transition-all focus:outline-offset-0'
        })
        form.fields['is_active'].widget.attrs.update(htmx_attrs)

    return render(request, 'partials/gradebook/grade_entry_edit.html', {
        'formset': formset,
        'parent_head': parent_head,
        'head_form': head_form,
        'title': parent_head.topic,
        'date': parent_head.date,
        'max_score': parent_head.max_score,
        'assign_type': parent_head.assignment,
        'assign_cat': parent_head.get_category_display(),
        'cpmp_target': '\n'.join(t.text for t in parent_head.cpmp_target.all()) or '-',
        'subject': parent_head.course.subject,
        'teacher': parent_head.course.teacher,
        'course': parent_head.course,
        'breadcrumb_extra': str(parent_head.topic),
        'locked': locked,
    })

def get_cpmp_target_for_head(request):
    course = Course.objects.filter(pk=request.GET.get('course')).first()
    cpmp_trg = (
        CapaianPemelajaranMataPelajaran.objects.filter(
            subject_id=course.subject_id,
            academic_year_id=course.academic_year_id,
            level_id=course.level_id,
        )
        if course else CapaianPemelajaranMataPelajaran.objects.none()
    )
    return render(request, "partials/gradebook/gradeentry_partials/cpmp_target_edit.html", {
        'cpmp_trg': cpmp_trg,
    })

# def topic_edit(request, pk):
#     assignh = get_object_or_404(AssignmentHead, pk=pk)
#     if request.method == "POST":
#         assignh.topic = request.POST.get("topic", "").strip()
#         if assignh.topic:
#             assignh.save()
#         return render(request, "partials/field_display.html", {"obj": obj})
#     return render(request, "partials/field_edit.html", {"obj": obj})

@login_required
@role_required('Teachers', 'Leaders')
def ge_del(request, pk):
    ahead = get_object_or_404(AssignmentHead.objects.prefetch_related('cpmp_target'), pk=pk)
    cpmp_trg = '\n'.join(target.text for target in ahead.cpmp_target.all())
    # topic = ahead.topic
    if request.method == 'POST':
        log_activity(request.user, ahead, 'delete', "Deleted via table view")
        ahead.delete()
        return redirect('grade-entry-table')

    # For a GET request, show the empty form
    # form = PelanggaranForm()
    context = {
        'ahead': ahead,
        'cpmp_target': ahead.cpmp_target.all(),
        'breadcrumb_extra': str(ahead.topic)
    }
    return render(request, 'partials/gradebook/grade_entry_delconf.html', context)


# WARNING: UNOPTIMIZED
@login_required
@role_required('Teachers', 'Leaders')
def tc_table(request):
    user = request.user
    superadmin = user.is_superuser
    staff = user.is_staff
    teacher = Teacher.objects.filter(user=user).first()

    # which classes this user may see
    if superadmin or staff:
        homeroom_class = Class.objects.all()
    elif teacher:
        homeroom_class = Class.objects.filter(teacher=teacher)
    else:
        homeroom_class = Class.objects.none()

    order_field, sort_by, sort_dir = get_sort_params(request, {
        'academic_year': 'academic_year',
        'period': 'period',
        'student': 'student',
        'is_mid': 'is_mid',
        'level': 'level'
    }, default_sort='academic_year')

    src = StudentReportcard.objects.filter(
        ht_comment__isnull=False
    ).exclude(
        ht_comment=""
    ).select_related(
        'student__registration_data',
        'academic_year',
        'period',
    )

    # narrow to the allowed classes
    src = src.filter(
        student__classmember__kelas__in=homeroom_class,
        student__classmember__is_active=True,
    ).distinct()

    src = apply_filters(src, request, {
        'academic_year': 'academic_year_id',
        'period': 'period_id',
        'student': 'student_id',
        'is_mid': 'is_mid'
    })

    search_query = request.GET.get('q', '')
    if search_query:
        src = src.filter(
            Q(student__registration_data__first_name__icontains=search_query) |
            Q(student__registration_data__last_name__icontains=search_query) |
            Q(student__id_number__icontains=search_query) |
            Q(student__nisn__icontains=search_query)
        )

    src = src.order_by(order_field)

    pnation = Paginator(src, 9)
    pnation_src = pnation.get_page(request.GET.get('page'))

    for strepc in pnation_src:
        cm = ClassMember.objects.filter(
            student=strepc.student,
            kelas__academic_year=strepc.academic_year,
            is_active=True
        ).select_related('kelas').first()
        strepc.student_class = cm.kelas if cm else None

    student_options = Student.objects.filter(
        classmember__kelas__in=homeroom_class,
        classmember__is_active=True,
    ).distinct()

    return render(request, 'partials/gradebook/report_card_table.html', {
        'pnation_src': pnation_src,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'extra_filters': [
            {
                'label': 'Academic Year',
                'param': 'year',
                'options': AcademicYear.objects.all(),
                'selected': request.GET.get('year', ''),
            },
            {
                'label': 'Learning Period',
                'param': 'period',
                'options': LearningPeriod.objects.filter(period_name__icontains='semester'),
                'selected': request.GET.get('period', ''),
            },
            {
                'label': 'Student',
                'param': 'student',
                'options': student_options,
                'selected': request.GET.get('student', ''),
            },
        ],
    })


@login_required
@role_required('Teachers', 'Leaders')
def tc_view(request, pk):
    # 1. Get the reference detail to find the 'Head' assignment
    # target_detail = get_object_or_404(AssignmentDetail, pk=pk)
    user = request.user
    parent_head = get_object_or_404(StudentReportcard, pk=pk)
    selected_student = parent_head.student
    selected_ismid = parent_head.is_mid
    selected_acayear = parent_head.academic_year
    selected_period = parent_head.period


    # # 2. DATA SYNC: Ensure ALL active students in this course have a row for this assignment
    # # This fixes the issue where only 1 student shows up.
    # active_members = CourseMember.objects.filter(course=current_subject.id, is_active=True)

    # for member in active_members:
    #     # Create a blank row (score=0) if it doesn't exist yet
    #     ReportcardGrade.objects.get_or_create(
    #         reportcard=parent_head,
    #         student=member.student,
    #         defaults={'score': 0, 'is_active': True}
    #     )

    # print(f"Target Detail:  {target_detail}")
    # print(f"Parent: {parent_head}")
    # print(f"Course: {current_course}")

    # 3. Create the Queryset containing ALL students for this assignment
    # We order by student ID (or name if available) to keep the list stable
    queryset = StudentReportcard.objects.filter(student=selected_student, is_mid=selected_ismid, academic_year=selected_acayear, period=selected_period)

    # 4. Define the Formset
    class OptionalGradeForm(forms.ModelForm):
        class Meta:
            model = StudentReportcard
            # Include all fields you plan to use in the factory
            fields = ('student', 'ht_comment')
            # widgets = {
            #     'student': forms.Textarea(attrs={'class': 'form-control', 'rows': 1}),
            #     'ht_comment': forms.TextInput(attrs={'class': 'form-control', 'rows': 1}),
            # }


    # --- 2. Pass the custom form to the factory ---
    ReportCardGradeFormset = modelformset_factory(
        StudentReportcard,
        form=OptionalGradeForm,  # <--- THIS IS THE KEY CHANGE
        extra=0
    )

    if request.method == 'POST':
        formset = ReportCardGradeFormset(request.POST, queryset=queryset)
        if formset.is_valid():
            formset.save()
            return redirect('report-card-table')  # Make sure this URL name is correct in urls.py
        else:
            # print(formset.errors)
            pass
    else:
        formset = ReportCardGradeFormset(queryset=queryset)

    return render(request, 'partials/gradebook/report_card_edit.html', {
        'formset': formset,
        'parent_head': parent_head,
        'breadcrumb_extra': str(parent_head.ht_comment)
    })

@login_required
@role_required('Teachers', 'Leaders')
def tc_del(request, pk):
    src = get_object_or_404(StudentReportcard, pk=pk)
    if request.method == 'POST':
        src.ht_comment = None
        # not sure if its gonna be any useful to track a data deletion inside the history of the data that was deleted
        log_activity(self.request.user, src, 'delete', "Deleted a comment")
        src.save()
        return redirect('report-card-table')

    # For a GET request, show the empty form
    # form = PelanggaranForm()
    context = {
        'src': src,
        'breadcrumb_extra': str(src.ht_comment)
    }
    return render(request, 'partials/gradebook/grade_entry_delconf.html', context)


@login_required
def toggle_na_reason(request):
    form_index = request.GET.get('form_index', '0')
    base_name = f'form-{form_index}'

    na_reason_name = f'{base_name}-na_reason'
    score_name = f'{base_name}-score'
    is_active = request.GET.get(f'{base_name}-is_active') == 'on'

    if is_active:
        na_reason_html = f'''<input id="na_reason_input_{form_index}"
               type="text" class="input"
               name="{na_reason_name}" value=""
               readonly style="background-color:#e9ecef;cursor:not-allowed;">'''
        score_html = f'''<input type="number" class="input"
               name="{score_name}" value="0">'''
    else:
        na_reason_html = f'''<input id="na_reason_input_{form_index}"
               type="text" class="input"
               name="{na_reason_name}" value=""
               placeholder="Enter reason...">'''
        score_html = f'''<input type="number" class="input"
               name="{score_name}" value="0"
               readonly style="background-color:#e9ecef;cursor:not-allowed;">'''

    return HttpResponse(
        na_reason_html +
        f'<div id="score_td_{form_index}" hx-swap-oob="innerHTML">{score_html}</div>'
    )




# Create FormSet for Step 1 (Student List)
StudentListFormSet = formset_factory(StudentListForm, formset=StudentListFormSetBase, extra=0)


# ENTRY NILAI SIKAP
@method_decorator(role_required('Teachers', 'Leaders'), name='dispatch')
class RubricEntryWizard(LoginRequiredMixin, SessionWizardView):
    # Definisikan template untuk setiap step (opsional, bisa pakai satu template saja)
    template_name = "partials/gradebook/rubric_entry.html"

    form_list = [
        ("0", RubricEntryForm),
        ("1", StudentListFormSet)
    ]

    # def get_template_names(self):
    #     return [self.templates[self.steps.current]]

    def get(self, request, *args, **kwargs):
        """Override GET to allow redirecting to a specific step without resetting storage."""
        goto_step = request.GET.get('step')

        # If we passed a specific step in the URL (?step=1) and it exists in our wizard
        if goto_step in self.steps.all:
            # Update the current step WITHOUT resetting the storage
            self.storage.current_step = goto_step
            # Return an unbound form. This ensures get_form_initial runs again
            # so the "Pending" badge updates to "Graded"!
            return self.render(self.get_form())

        # Default behavior for a normal GET request: wipe data and start fresh
        self.storage.reset()
        self.storage.current_step = self.steps.first
        return self.render(self.get_form())

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            data0 = self.get_cleaned_data_for_step('0')
            if not data0: return initial

            # Cari siapa aja yang udah punya nilai di session ini
            graded_student_ids = StudentBehaviourReport.objects.filter(
                behaviour__academic_year=data0['academic_year'],
                behaviour__period=data0['period'],
                behaviour__level=data0['level'],
                behaviour__is_mid=data0['is_mid']
            ).values_list('student_id', flat=True).distinct()

            # filter by coursemember (child of Course)
            # students = CourseMember.objects.filter(
            #     course=data0['kelas'],  # kelas now holds a Course instance
            #     is_active=True
            # ).select_related('student')


            # filter by classmember (child of Class / kelas)
            students = ClassMember.objects.filter(
                kelas=data0['kelas'],  # kelas now holds a Course instance
                is_active=True
            ).select_related('student')

            initial_list = []
            for member in students:
                initial_list.append({
                    'student': member.student.id,
                    'is_graded': member.student.id in graded_student_ids,  # Ini logic kuncinya
                    'is_active': member.is_active,
                })
            return initial_list
        return initial

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)
        if step == '0':
            kwargs['user'] = self.request.user
        if step == '1':
            step0_data = self.get_cleaned_data_for_step('0')
            if step0_data and 'kelas' in step0_data:
                kwargs['kelas'] = step0_data['kelas']
            # Pass form_kwargs_list for each form in the formset
            initial = self.get_form_initial(step)
            kwargs['form_kwargs_list'] = [{'form_index': i} for i in range(len(initial))]
        return kwargs

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)

        if self.steps.current == '1':
            data_step0 = self.get_cleaned_data_for_step('0')
            if data_step0:
                context['selected_kelas'] = data_step0.get('kelas')  # actual selected Course instance

        if self.steps.current == '0':
            context['selected_acayear'] = AcademicYear.objects.all()
            context['selected_period'] = LearningPeriod.objects.all().select_related('academic_year')

            # filter by course
            # context['selected_kelas'] = Course.objects.all().select_related('subject')  # Course not Class

            # filter by hr class
            context['selected_kelas'] = Class.objects.all().select_related('teacher')  # Course not Class
            context['selected_level'] = GradeLevel.objects.all()

        return context

    # def post(self, *args, **kwargs):
    #     """Handle the 'Back' button logic to delete data if going to step 0"""
    #     if self.request.POST.get('wizard_goto_step') == '0' and self.steps.current == '1':
    #         step0_data = self.get_cleaned_data_for_step('0')
    #         if step0_data:
    #             # Find the container
    #             behaviour = ReportcardBehaviour.objects.filter(
    #                 academic_year=step0_data.get('academic_year'),
    #                 period=step0_data.get('period'),
    #                 level=step0_data.get('level'),
    #                 is_mid=False
    #             ).first()
    #
    #             if behaviour:
    #                 # Delete all reports associated with this specific behavior grading session
    #                 # This acts as the 'Undo' logic for the Back button
    #                 StudentBehaviourReport.objects.filter(behaviour=behaviour).delete()
    #                 messages.info(self.request, "Previous grading progress cleared.")

        return super().post(*args, **kwargs)

    def done(self, form_list, **kwargs):
        form_data_0 = form_list[0].cleaned_data

        # 1. Safely get or create the Behaviour container
        # (Just in case they clicked 'Submit' without grading anyone yet)
        behaviour, created = ReportcardBehaviour.objects.get_or_create(
            academic_year=form_data_0['academic_year'],
            period=form_data_0['period'],
            level=form_data_0['level'],
            is_mid=form_data_0['is_mid'],
        )

        # 2. DO NOT create score=0 entries here if the individual
        # grading view is already handling the database saves!
        # We can just leave this empty, or use it to mark the class as "Finalized"
        # if you have a status field on ReportcardBehaviour.

        # 3. Add a success message

        messages.success(self.request, "Class behavior grading has been finalized!")

        # 4. Redirect to wherever you want them to go next
        # (e.g., the main gradebook index or a specific table)
        return redirect('rubric-entry')


# @login_required
def get_kelas_rubric(request):
    teacher_id = request.GET.get('0-teacher') or request.GET.get('teacher')
    level_id = request.GET.get('0-level') or request.GET.get('level')
    selected_kelas = request.GET.get('0-kelas') or request.GET.get('kelas')
    if teacher_id and level_id:
        classes = Class.objects.filter(teacher_id=teacher_id, level_id=level_id)
    else:
        classes = Class.objects.none()
    context = {
        'kelas_list': classes,
        'selected_kelas': selected_kelas
    }
    return render(request, "partials/gradebook/rubric_entry_partials/kelas.html", context)

# @login_required
def get_levels_rubric(request):
    teacher_id = request.GET.get('0-teacher') or request.GET.get('teacher')
    if teacher_id:
        levels = GradeLevel.objects.filter(class__teacher_id=teacher_id).distinct()
    else:
        levels = GradeLevel.objects.none()
    context = {'levels': levels}
    response = render(request, "partials/gradebook/rubric_entry_partials/level.html", context)
    response['HX-Trigger'] = 'levelsLoaded'
    return response

# @login_required
def get_teachers_rubric(request):
    period_id = request.GET.get('0-period') or request.GET.get('period')
    selected_teacher = request.GET.get('0-teacher') or request.GET.get('teacher')
    user = request.user

    if not period_id:
        teachers = Teacher.objects.none()
    elif user.is_staff or user.is_superuser:
        teachers = Teacher.objects.filter(pk__in=Class.objects.values('teacher_id'))
    else:
        teachers = Teacher.objects.filter(user=user)
        if teachers.count() == 1:
            selected_teacher = str(teachers[0].id)

    html = '<option value="">All</option>'
    for t in teachers:
        selected = 'selected' if selected_teacher == str(t.id) else ''
        html += f'<option value="{t.id}" {selected}>{t}</option>'

    return HttpResponse(html)

# def get_kelas_rubric(request):
#     rubric.existing_score = existing_scores.get(rubric.id, None)
#
#     # Process form submission
#
#
#     if request.method == 'POST':
#         # 1. Ensure the container exists
#         if academic_year and period and level:
#             behaviour_obj, _ = ReportcardBehaviour.objects.get_or_create(
#                 academic_year=academic_year,
#                 period=period,
#                 level=level,
#                 is_mid=False
#             )
#
#             # 2. Save each score from the radio buttons
#             for rubric in rubrics:
#                 score_val = request.POST.get(f'rubric_{rubric.id}')
#                 if score_val:
#                     StudentBehaviourReport.objects.update_or_create(
#                         student=student,
#                         behaviour=behaviour_obj,
#                         rubric=rubric,
#                         defaults={'score': int(score_val)}
#                     )
#
#         # 3. Manually set wizard back to Step 1 (the table screen)
#         wizard_key = 'wizard_rubric_entry_wizard'
#
#         if wizard_key in request.session:
#             data = request.session[wizard_key]
#             data['step'] = '1'
#             request.session[wizard_key] = data
#             request.session.modified = True
#
#             return redirect('rubric-entry')
#
#     context = {
#                   'student': student,
#     }


@login_required
def student_behavior_grading(request, pk):
    try:
        student = Student.objects.select_related('registration_data').get(pk=pk)
    except Student.DoesNotExist:
        return HttpResponse("Student not found", status=404)

    # NAMA KEY HARUS SAMA: Sesuai nama class Wizard (snake_case)
    # Jika class: RubricEntryWizard -> key: wizard_rubric_entry_wizard
    wizard_key = 'wizard_rubric_entry_wizard'
    wizard_data = request.session.get(wizard_key, {})
    step_data = wizard_data.get('step_data', {}).get('0', {})

    # Helper buat ambil ID dari session (karena formatnya list: ['2'])
    def get_id(field):
        val = step_data.get(f'0-{field}')
        return val[0] if isinstance(val, list) and val else val

    ay_id = get_id('academic_year')
    p_id = get_id('period')
    l_id = get_id('level')
    is_mid_raw = get_id('is_mid')
    is_mid = str(is_mid_raw).lower() in ('true', 'on', '1')

    # Ambil object untuk context template
    academic_year = AcademicYear.objects.filter(pk=ay_id).first()
    period = LearningPeriod.objects.filter(pk=p_id).first()
    level = GradeLevel.objects.filter(pk=l_id).first()

    # Ambil rubrik
    rubrics = list(Rubric.objects.all())

    # Ambil teks narasi
    desc = ReportcardRubricTemplate.objects.values_list('text', flat=True)

    # Ambil container Behaviour
    behaviour, _ = ReportcardBehaviour.objects.get_or_create(
        academic_year=academic_year,
        period=period,
        level=level,
        is_mid=is_mid
    )

    # LOGIC SIMPAN (POST) - Ini yang tadi kamu belum ada:
    if request.method == 'POST':
        for rubric in rubrics:
            score = request.POST.get(f'rubric_{rubric.id}')
            if score:
                # Simpan atau update nilai per rubrik
                StudentBehaviourReport.objects.update_or_create(
                    student=student,
                    behaviour=behaviour,
                    rubric=rubric,
                    defaults={'score': int(score)}
                )

        # Redirect balik ke wizard step 1
        url = reverse('rubric-entry')
        return HttpResponseRedirect(f"{url}?step=1")

    # Ambil nilai yang sudah ada buat ditampilin di form
    existing_scores = {r.rubric_id: r.score for r in
                       StudentBehaviourReport.objects.filter(student=student, behaviour=behaviour)}
    for rubric in rubrics:
        rubric.existing_score = existing_scores.get(rubric.id)



    context = {
        'student': student,
        'academic_year': academic_year,
        'period': period,
        'level': level,
        'rubrics': rubrics,
    }
    return render(request, 'partials/gradebook/rubric_entry_behav_notes.html', context)



@login_required
@role_required('Teachers', 'Leaders')
def rb_table(request):
    user = request.user
    teacher = Teacher.objects.filter(user=user).first()

    order_field, sort_by, sort_dir = get_sort_params(request, {
        'student':       'student__registration_data__first_name',
        'academic_year': 'behaviour__academic_year__year',
        'period':        'behaviour__period__period_name',
        'is_mid':        'behaviour__is_mid',
        'level':         'behaviour__level__grade_name',
    }, default_sort='student')

    reports = StudentBehaviourReport.objects.select_related(
        'student__registration_data',
        'behaviour__academic_year',
        'behaviour__period',
        'behaviour__level',
    )

    if teacher and not user.is_staff:
        reports = reports.filter(
            student__classmember__kelas__teacher=teacher,
            student__classmember__is_active=True,
        )

    reports = apply_filters(reports, request, {
        'year':   'behaviour__academic_year_id',
        'period': 'behaviour__period_id',
        'level':  'behaviour__level_id',
    })

    search_query = request.GET.get('q', '')
    if search_query:
        reports = reports.filter(
            Q(student__registration_data__first_name__icontains=search_query) |
            Q(student__registration_data__last_name__icontains=search_query) |
            Q(student__id_number__icontains=search_query)
        )

    # Collapse to ONE row per student per behaviour session, instead of
    # one row per individual rubric score
    sessions = reports.values(
        'student_id',
        'student__id_number',
        'student__registration_data__first_name',
        'student__registration_data__last_name',
        'behaviour_id',
        'behaviour__academic_year__year',
        'behaviour__period__period_name',
        'behaviour__is_mid',
        'behaviour__level__grade_name',
    ).distinct().order_by(order_field)

    pnation = Paginator(sessions, 10)
    pnation_sessions = pnation.get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/rubric_table.html', {
        'pnation_sessions': pnation_sessions,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'extra_filters': [
            {
                'label': 'Academic Year',
                'param': 'year',
                'options': AcademicYear.objects.all(),
                'selected': request.GET.get('year', ''),
            },
            {
                'label': 'Period',
                'param': 'period',
                'options': LearningPeriod.objects.filter(period_name__icontains='semester'),
                'selected': request.GET.get('period', ''),
            },
            {
                'label': 'Level',
                'param': 'level',
                'options': GradeLevel.objects.all(),
                'selected': request.GET.get('level', ''),
            },
        ],
    })

@login_required
@role_required('Teachers', 'Leaders')
def rb_edit(request, pk):
    behaviour = get_object_or_404(
        ReportcardBehaviour.objects.select_related('academic_year', 'period', 'level'),
        pk=pk
    )

    student_id = request.GET.get('student')
    student = get_object_or_404(Student, pk=student_id) if student_id else None

    queryset = StudentBehaviourReport.objects.filter(
        behaviour=behaviour
    ).select_related('student__registration_data', 'rubric').order_by('rubric__type', 'rubric__index')

    student_class = ClassMember.objects.filter(
        student=student, is_active=True
    ).select_related('kelas').first()

    if student:
        queryset = queryset.filter(student=student)

    BehaviourFormSet = modelformset_factory(
        StudentBehaviourReport,
        fields=('score', 'description'),
        extra=0,
    )

    if request.method == 'POST':
        formset = BehaviourFormSet(request.POST, queryset=queryset)
        if formset.is_valid():
            formset.save()
            messages.success(request, "Behaviour grades updated successfully!")
            next_url = request.POST.get('next') or request.GET.get('next')
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            redirect_url = reverse('rubric-table')
            return redirect(redirect_url)
            # if request.GET.get('next') == 'print' and student:
            #     pdf_url = reverse('rubric-pdf', kwargs={'pk': pk})
            #     return redirect(f"{pdf_url}?student={student.pk}")
            log_activity(request.user, behaviour, 'change', "Updated student behaviour grades")
            return redirect('rubric-table')
    else:
        formset = BehaviourFormSet(queryset=queryset)

    rows = list(zip(formset.forms, queryset))

    return render(request, 'partials/gradebook/rubric_edit.html', {
        'formset': formset,
        'rows': rows,
        'behaviour': behaviour,
        'student': student,
        'student_class': student_class,
        'breadcrumb_extra': str(student)
    })

def set_print_rubric_date(request, pk):
    form = RPCPrintDate(initial={"date": timezone.localdate()})
    return render(request, "partials/gradebook/rubric_entry_partials/set_print_date/rubric_set_print_date.html",
                  {"form": form, "pk": pk, "student_id": request.GET.get("student")})

@login_required
@role_required('Teachers', 'Leaders')
def rb_del(request, pk):
    behaviour = get_object_or_404(
        ReportcardBehaviour.objects.select_related('academic_year', 'period', 'level'),
        pk=pk
    )

    student_id = request.GET.get('student')
    student = get_object_or_404(Student, pk=student_id) if student_id else None

    reports = StudentBehaviourReport.objects.filter(behaviour=behaviour)
    if student:
        reports = reports.filter(student=student)

    if request.method == 'POST':
        log_activity(request.user, behaviour, 'delete', f"Deleted behaviour records for {student}")
        reports.delete()
        messages.success(request, "Behaviour records deleted successfully!")
        return redirect('rubric-table')

    return render(request, 'partials/gradebook/grade_entry_delconf.html', {
        'behaviour': behaviour,
        'student': student,
        'reports': reports,
    })

@login_required
@role_required('Teachers', 'Leaders')
def rb_pdf(request, pk):
    behaviour = get_object_or_404(
        ReportcardBehaviour.objects.select_related('academic_year', 'period', 'level'),
        pk=pk
    )

    student_id = request.GET.get('student')
    student = get_object_or_404(
        Student.objects.select_related('registration_data'), pk=student_id
    )  # no longer optional — always require a student

    reports = StudentBehaviourReport.objects.filter(
        behaviour=behaviour, student=student
    ).select_related('rubric').order_by('rubric__type', 'rubric__index')

    student_class = ClassMember.objects.filter(
        student=student, is_active=True
    ).select_related('kelas').first()

    user = request.user
    date = datetime.now().strftime("%d %B %Y, %H:%M")

    headmaster = HeadMaster.objects.first()
    homeroom_teacher = student_class.kelas.teacher if student_class else None

    form = RPCPrintDate(request.GET)
    set_date = form.cleaned_data["date"] if form.is_valid() else timezone.localdate()
    signing_date = f"{set_date.day} {INDONESIAN_MONTHS[set_date.month]} {set_date.year}"

    buf = io.BytesIO()
    F4 = (21.0 * cm, 33.0 * cm)
    # HEADER_GAP = 0.5 * cm
    page_width, page_height = F4
    header_height = get_pdf_header_height(page_width)
    doc = SimpleDocTemplate(
        buf,
        pagesize=F4,
        topMargin=header_height + 0.5*cm,
        # bottomMargin=2*cm,
        # leftMargin=2.3*cm,
        # rightMargin=2.3*cm,
    )

    styles, table_style, reportc_table_style = get_pdf_styles()

    flowables = [Spacer(1, 0.0*cm)]

    flowables.append(Paragraph("LAPORAN PENILAIAN SIKAP", styles['title']))
    # flowables.append(Paragraph(
    #     f"{student.registration_data.first_name} {student.registration_data.last_name} — {behaviour.academic_year} / {behaviour.period.period_name} — {behaviour.level}",
    #     styles['subtitle']
    # ))
    if not behaviour.period.period_name:
        term_label = "-"
    elif "Semester 1" in (behaviour.period.period_name or ""):
        term_label = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid else "1<sup rise='2.5' size='7.5'>ST</sup> SEMESTER REPORT CARD"
    elif "Semester 2" in (behaviour.period.period_name or ""):
        term_label = "2<sup rise='2.5' size='7.5'>ND</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid else "2<sup rise='2.5' size='7.5'>ND</sup> SEMESTER REPORT CARD"
    else:
        term_label = behaviour.period.period_name
    # sub_title_text = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid and behaviour.period.period_name else "1<sup rise='2.5' size='7.5'>ST</sup> SEMESTER REPORT CARD"
    flowables.append(Paragraph(term_label, styles['title2']))
    flowables.append(Spacer(1, 0.2*cm))

    acayear = int(behaviour.academic_year.year)

    # kalo ada teks ditukar dengan karakter kosong (jadi nanti yg keisi cuma '1' atau '2')
    period_number = ''.join(filter(str.isdigit, behaviour.period.period_name)) or behaviour.period.period_name

    # isian kata2 untuk header; disetor dalam sebuah array
    meta_data = [
        ['', 'Nama', ':', f"{student.registration_data.first_name or ''} {student.registration_data.middle_name or ''} {student.registration_data.last_name or ''}".strip(),
         'Kelas', ':', str(student_class.kelas.short_name) if student_class else '-'],
        ['', 'NIS', ':', student.id_number or '-',
         'Semester', ':', period_number],
        ['', 'NISN', ':', student.nisn or '-',
         'Tahun Ajaran', ':', f"{acayear}/{acayear + 1}"],
    ]
    # ORIGINAL VALUES IN CASE SOMETHING GOES WRONG
    # meta_table = Table(meta_data, colWidths=[1.8 * cm, 0.4 * cm, 6.3 * cm, 2.3 * cm, 0.4 * cm, 5.8 * cm])

    # isian array itu dimasukkin ke dlm tabel, sama konfigurasi jarak kiri-kanan antar kolom)
    meta_table = Table(meta_data, colWidths=[0.5 * cm, 3.5 * cm, 0.4 * cm, 6.3 * cm, 2.3 * cm, 0.4 * cm, 6.0 * cm])

    # styling tabel
    meta_table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        # ('FONTNAME', (3, 0), (3, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 1.7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
    ]))

    # append / catat ke flowables (kertas)
    flowables.append(meta_table)
    flowables.append(Spacer(0, 0.0 * cm))

    RUBRIC_TYPE_PDF_LABELS = {
        "Spiritual": "A. SIKAP SPIRITUAL DAN KARAKTER",
        "Social": "B. SIKAP SOSIAL",
    }

    RUBRIC_TYPE_ORDER = ["Spiritual", "Social"]

    grouped = {}
    for report in reports:
        grouped.setdefault(report.rubric.type, []).append(report)

    for rubric_key in RUBRIC_TYPE_ORDER:
        rows = grouped.get(rubric_key)
        if not rows:
            continue
        # pdf_label = RUBRIC_TYPE_PDF_LABELS.get(rubric_key, rubric_key)
        pdf_label = RUBRIC_TYPE_PDF_LABELS.get(rubric_key, rubric_key)
        pdf_label_content = [
            [f"{pdf_label}"]
        ]
        label_table = Table(pdf_label_content, colWidths=[19.8 * cm])
        # flowables.append(Paragraph(pdf_label, styles['group']))
        label_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow-bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
        ]))
        flowables.append(label_table)
        flowables.append(Spacer(0, 0.0 * cm))

        indikator_style = ParagraphStyle(
            'IndikatorStyle', parent=styles['content'], fontSize=8.3,
        )

        grade_style = ParagraphStyle(
            'GradeStyle', parent=styles['content'], fontSize=8.3, alignment=TA_CENTER
        )

        table_data = [['Indikator', 'Grade', 'Deskripsi']]
        for r in rows:
            table_data.append([
                # Paragraph(r.rubric.description or '-', styles['content']),
                Paragraph(r.rubric.description or '-', indikator_style),
                # Paragraph(str(r.score) or '-', styles['grading']),
                # Paragraph(r.grade or '-', styles['grading']),
                Paragraph(r.grade or '-', grade_style),
                Paragraph(r.description or '-', styles['content']),
            ])

        # col_widths = [9 * cm] + [2.5 * cm] * len(RUBRIC_TYPE_PDF_LABELS)
        # table = Table(table_data, colWidths=[7.5*cm, 1.2*cm, 1.2*cm, 6.6*cm])
        table = Table(table_data, colWidths=[7.1 * cm, 1.1 * cm, 11.2 * cm])
        deskripsi_header_size = 10.2 if rubric_key == 'Social' else 10
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.transparent),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.black),
            ('FONTNAME', (0, 0), (-1, 0), 'arial-narrow'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),  # bump everything up first
            ('FONTSIZE', (2, 1), (2, -1), 9),  # then put Deskripsi (col 2) back down
            ('FONTSIZE', (2, 0), (2, 0), deskripsi_header_size),
            # ('FONTSIZE', (0, 0), (-1, -1), 8),
            # ('FONTSIZE', (0, -1), (-1, 0), 10), # table headers
            # ('FONTSIZE', (0, 0), (-2, -1), 10),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.transparent, colors.transparent]),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('BOX', (0, 0), (-1, -1), 1, colors.black),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
        ]))
        # table.setStyle(table_style)
        # table.setStyle(behav_table)
        flowables.append(table)
        flowables.append(Spacer(1, 0.3*cm))

    # flowables.append(Paragraph(f"Printed by {user} on {date}", styles['footer']))

    page_decorator = partial(get_pdf_page_decorations, user=user, date=date)

    # Signatures
    sig_data = [
        ['',f"Jakarta, {signing_date}"],
        ['Orang Tua/Wali', 'Wali Kelas,'],
        ['Peserta Didik,', ''],
        ['', ''],
        ['_________________________', f"{homeroom_teacher.fullname_wtitle if homeroom_teacher else '-'}"],
    ]
    sig_table = Table(sig_data, colWidths=[9*cm, 9*cm], rowHeights=[16, 14, 12, 10, 30])
    sig_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('TOPPADDING', (0, -1), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold')
    ]))
    # flowables.append(sig_table)
    # flowables.append(Spacer(1, 0.3*cm))
    center_style = ParagraphStyle(
        'CenterText', fontSize=9, fontName='arial-narrow',
        alignment=TA_CENTER,
    )
    # flowables.append(Paragraph("Mengetahui,", center_style))
    flowables.append(Spacer(1, 0.1 * cm))
    headmaster_sig_data = [
        ['Kepala Sekolah'],
        [''],
        # ['_________________________'],
        [f"{headmaster.full_name if headmaster else '-'}"]
    ]
    headmaster_sig_table = Table(headmaster_sig_data, colWidths=[9*cm], rowHeights=[16, 23, 30])
    headmaster_sig_table.hAlign = 'CENTER'
    headmaster_sig_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold')
    ]))

    # semua dikumpulin jadi 1 block
    signature_block = [
        sig_table,
        Spacer(1, 0.01 * cm),
        Paragraph("Mengetahui,", center_style),
        Spacer(1, 0.01 * cm),
        headmaster_sig_table,
    ]
    flowables.append(KeepTogether(signature_block))

    doc.build(flowables, onFirstPage=page_decorator, onLaterPages=page_decorator)
    # doc.build(flowables, onFirstPage=get_pdf_header, onLaterPages=get_pdf_header)
    buf.seek(0)

    filename = f"behaviour_{student.id_number if student else behaviour.pk}_{behaviour.level}_{behaviour.period.period_name}.pdf"
    return FileResponse(buf, as_attachment=False, filename=filename)


# pls github i need this

# EXTRA REPORT FORM LOGIC
class ExtraReportWizard(LoginRequiredMixin, SessionWizardView):
    template_name = "partials/gradebook/report_extra.html"

    form_list = [
        ("0", ExtraGradeItemForm),
        ("1", ExtraGradeFormSet),
    ]

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)
        if step == '0':
            kwargs['user'] = self.request.user
        return kwargs

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            data0 = self.get_cleaned_data_for_step('0')
            if not data0:
                return initial

            kelas = data0.get('kelas')
            if not kelas:
                return initial

            act_subj = data0.get('subject')

            members = CourseMember.objects.filter(
                course=kelas,
                is_active=True,
            ).select_related('student__registration_data')

            initial_list = []
            for member in members:
                student = member.student
                initial_list.append({
                    'student_id': student.id,
                    'student_nisn': student.nisn,
                    'student_name': f"{student.registration_data.first_name} {student.registration_data.last_name}",
                    'extra_score': 0,
                    'extra_description': '',
                    'extra_notes': '',
                })
            return initial_list

        return initial

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)

        data0 = self.get_cleaned_data_for_step('0')
        if data0:
            context['selected_kelas'] = data0.get('kelas')
            context['selected_act_subj'] = data0.get('act_subj')
            context['selected_period'] = data0.get('period')
            context['selected_academic_year'] = data0.get('academic_year')

        return context

    def done(self, form_list, **kwargs):
        data0 = form_list[0].cleaned_data
        formset = form_list[1]

        academic_year = data0['academic_year']
        period = data0['period']
        level = data0['level']
        act_subj = data0['act_subj']

        # Determine extra_type from act_subj's is_activity flag
        # (adjust this logic if you have a more specific mapping)
        extra_type = "EK"  # default to Ekstrakurikuler

        with transaction.atomic():
            for form in formset:
                if form.is_valid() and form.cleaned_data:
                    data = form.cleaned_data
                    student_id = data.get('student_id')

                    reportcard, _ = StudentReportcard.objects.get_or_create(
                        student_id=student_id,
                        academic_year=academic_year,
                        period=period,
                        is_mid=False,
                        defaults={'level': level}
                    )

                    StudentReportExtra.objects.update_or_create(
                        reportcard=reportcard,
                        extra_type=extra_type,
                        defaults={
                            'extra_description': data.get('extra_description', ''),
                            'extra_score': data.get('extra_score', 0),
                            'extra_notes': data.get('extra_notes', ''),
                        }
                    )

        messages.success(self.request, "Extracurricular grades saved successfully!")
        return redirect('extra-report')


@login_required
def student_act_extra_grading(request, pk):
    """View for grading individual student behavior using rubrics and indicators"""
    try:
        student = Student.objects.select_related('registration_data').get(pk=pk)
    except Student.DoesNotExist:
        return HttpResponse("Student not found", status=404)

    # Get data from the first step of the Rubric Entry form (from session)
    wizard_key = 'wizard_rubric_entry_wizard'
    wizard_data = request.session.get(wizard_key, {})
    step_data = wizard_data.get('step_data', {})
    step0_data = step_data.get('0', {})

    # Helper to extract PK from raw wizard session data
    def get_pk_from_step0(key, fallback=None):
        # 1. Add the step prefix to the key (e.g., '0-academic_year')
        prefixed_key = f'0-{key}'
        val = step0_data.get(prefixed_key)

        # 2. Extract the string from the list if it's stored as a list
        if isinstance(val, list) and val:
            val = val[0]

        # 3. Return the string ID if it exists
        if val:
            return val

        return fallback

    academic_year_id = get_pk_from_step0('academic_year', request.GET.get('academic_year'))
    period_id = get_pk_from_step0('period', request.GET.get('period'))
    level_id = get_pk_from_step0('level', request.GET.get('level'))

    academic_year = None
    period = None
    level = None
    try:
        if academic_year_id:
            academic_year = AcademicYear.objects.get(pk=academic_year_id)
        if period_id:
            period = LearningPeriod.objects.get(pk=period_id)
        if level_id:
            level = GradeLevel.objects.get(pk=level_id)
    except (AcademicYear.DoesNotExist, LearningPeriod.DoesNotExist, GradeLevel.DoesNotExist):
        academic_year = period = level = None

    # Get all rubrics for this academic year (both Spiritual and Social)
    activities = Subject.objects.filter(is_activity=True)

    # 1. Fetch the Behaviour container if it already exists
    behaviour = None
    if academic_year and period and level:
        behaviour = ReportcardBehaviour.objects.filter(
            academic_year=academic_year,
            period=period,
            level=level,
            is_mid=False
        ).first()

    # 2. Get all rubrics (convert to list so we can inject temporary attributes)
    activities = list(Subject.objects.filter(is_activity=True))

    # 3. Create a dictionary of existing scores {rubric_id: score}
    existing_scores = {}
    if behaviour:
        reports = StudentBehaviourReport.objects.filter(student=student, behaviour=behaviour)
        for report in reports:
            existing_scores[report.rubric_id] = report.score

        # # 4. Attach the existing score directly to each rubric object
        # for activity in activities:
        #     # This creates a temporary 'existing_score' attribute for the template
        #     rubric.existing_score = existing_scores.get(rubric.id, None)

        # Process form submission
        if request.method == 'POST':
            # --- NEW SAVING LOGIC START ---

            # 1. Ensure the ReportcardBehaviour container exists
            if academic_year and period and level:
                behaviour, created = ReportcardBehaviour.objects.get_or_create(
                    academic_year=academic_year,
                    period=period,
                    level=level,
                    is_mid=False
                )

                # 2. Loop through rubrics and save the submitted scores
                # for rubric in rubrics:
                #     # Look for the input name we define in the HTML (e.g., 'rubric_1', 'rubric_2')
                #     score_val = request.POST.get(f'rubric_{rubric.id}')
                #
                #     if score_val:  # Only save if a value was actually typed in
                #         try:
                #             score_int = int(score_val)
                #             # Save or update the individual student's score
                #             StudentBehaviourReport.objects.update_or_create(
                #                 student=student,
                #                 behaviour=behaviour,
                #                 rubric=rubric,
                #                 defaults={'score': score_int}
                #             )
                # except ValueError:
                #     # Ignore if they somehow bypassed frontend validation and submitted text
                #     pass
                # --- NEW SAVING LOGIC END ---

        # 3. Define the wizard's session key
        wizard_key = 'wizard_rubric_entry_wizard'

        # 4. Update the session to set the current step back to '1'
        if wizard_key in request.session:
            data = request.session[wizard_key]
            data['step'] = '1'
            request.session[wizard_key] = data
            request.session.modified = True

        # 5. Add success message
        messages.success(request, f"Behavior grades successfully saved for {student}!")

        # 6. Redirect back to the Wizard instead of rendering a raw partial
        return redirect('rubric-entry')

    context = {
        'student': student,
        'academic_year': academic_year,
        'period': period,
        'level': level,
        'activities': activities,
        # 'score_choices' is no longer needed since we are using a textbox
    }
    return render(request, 'partials/gradebook/report_extra_extrac_grade.html', context)

@login_required
def student_act_other_grading(request, pk):
    """View for grading individual student behavior using rubrics and indicators"""
    try:
        student = Student.objects.select_related('registration_data').get(pk=pk)
    except Student.DoesNotExist:
        return HttpResponse("Student not found", status=404)

    # Get data from the first step of the Rubric Entry form (from session)
    wizard_key = 'wizard_rubric_entry_wizard'
    wizard_data = request.session.get(wizard_key, {})
    step_data = wizard_data.get('step_data', {})
    step0_data = step_data.get('0', {})

    # Helper to extract PK from raw wizard session data
    def get_pk_from_step0(key, fallback=None):
        # 1. Add the step prefix to the key (e.g., '0-academic_year')
        prefixed_key = f'0-{key}'
        val = step0_data.get(prefixed_key)

        # 2. Extract the string from the list if it's stored as a list
        if isinstance(val, list) and val:
            val = val[0]

        # 3. Return the string ID if it exists
        if val:
            return val

        return fallback

    academic_year_id = get_pk_from_step0('academic_year', request.GET.get('academic_year'))
    period_id = get_pk_from_step0('period', request.GET.get('period'))
    level_id = get_pk_from_step0('level', request.GET.get('level'))

    academic_year = None
    period = None
    level = None
    try:
        if academic_year_id:
            academic_year = AcademicYear.objects.get(pk=academic_year_id)
        if period_id:
            period = LearningPeriod.objects.get(pk=period_id)
        if level_id:
            level = GradeLevel.objects.get(pk=level_id)
    except (AcademicYear.DoesNotExist, LearningPeriod.DoesNotExist, GradeLevel.DoesNotExist):
        academic_year = period = level = None

    # Get all rubrics for this academic year (both Spiritual and Social)
    rubrics = Rubric.objects.all()

    # 1. Fetch the Behaviour container if it already exists
    behaviour = None
    if academic_year and period and level:
        behaviour = ReportcardBehaviour.objects.filter(
            academic_year=academic_year,
            period=period,
            level=level,
            is_mid=False
        ).first()

    # 2. Get all rubrics (convert to list so we can inject temporary attributes)
    rubrics = list(Rubric.objects.all())

    # 3. Create a dictionary of existing scores {rubric_id: score}
    existing_scores = {}
    if behaviour:
        reports = StudentBehaviourReport.objects.filter(student=student, behaviour=behaviour)
        for report in reports:
            existing_scores[report.rubric_id] = report.score

        # 4. Attach the existing score directly to each rubric object
        for rubric in rubrics:
            # This creates a temporary 'existing_score' attribute for the template
            rubric.existing_score = existing_scores.get(rubric.id, None)

        # Process form submission
        if request.method == 'POST':
            # --- NEW SAVING LOGIC START ---

            # 1. Ensure the ReportcardBehaviour container exists
            if academic_year and period and level:
                behaviour, created = ReportcardBehaviour.objects.get_or_create(
                    academic_year=academic_year,
                    period=period,
                    level=level,
                    is_mid=False
                )

                # 2. Loop through rubrics and save the submitted scores
                for rubric in rubrics:
                    # Look for the input name we define in the HTML (e.g., 'rubric_1', 'rubric_2')
                    score_val = request.POST.get(f'rubric_{rubric.id}')

                    if score_val:  # Only save if a value was actually typed in
                        try:
                            score_int = int(score_val)
                            # Save or update the individual student's score
                            StudentBehaviourReport.objects.update_or_create(
                                student=student,
                                behaviour=behaviour,
                                rubric=rubric,
                                defaults={'score': score_int}
                            )
                        except ValueError:
                            # Ignore if they somehow bypassed frontend validation and submitted text
                            pass
                            # --- NEW SAVING LOGIC END ---

            # 3. Define the wizard's session key
            wizard_key = 'wizard_rubric_entry_wizard'

            # 4. Update the session to set the current step back to '1'
            if wizard_key in request.session:
                data = request.session[wizard_key]
                data['step'] = '1'
                request.session[wizard_key] = data
                request.session.modified = True

            # 5. Add success message
            messages.success(request, f"Behavior grades successfully saved for {student}!")

            # 6. Redirect back to the Wizard instead of rendering a raw partial
            return redirect('rubric-entry')

    context = {
        'student': student,
        'academic_year': academic_year,
        'period': period,
        'level': level,
        'rubrics': rubrics,
        # 'score_choices' is no longer needed since we are using a textbox
    }
    return render(request, 'partials/gradebook/report_extra_other_grade.html', context)


@login_required
def report_extra_table(request):
    order_field, sort_by, sort_dir = get_sort_params(request, {
        'student':       'reportcard__student__registration_data__first_name',
        'academic_year': 'reportcard__academic_year__year',
        'period':        'reportcard__period__period_name',
        'level':         'reportcard__level_id',
        'extra_type':    'extra_type',
        'extra_score':   'extra_score',
    }, default_sort='student')

    extras = StudentReportExtra.objects.select_related(
        'reportcard__student__registration_data',
        'reportcard__academic_year',
        'reportcard__period',
        'reportcard__level',
    )

    extras = apply_filters(extras, request, {
        'year':       'reportcard__academic_year_id',
        'period':     'reportcard__period_id',
        'level':      'reportcard__level_id',
        'extra_type': 'extra_type',
    })

    search_query = request.GET.get('q', '')
    if search_query:
        extras = extras.filter(
            Q(reportcard__student__registration_data__first_name__icontains=search_query) |
            Q(reportcard__student__registration_data__last_name__icontains=search_query) |
            Q(reportcard__student__id_number__icontains=search_query)
        )

    extras = extras.order_by(order_field)

    pnation = Paginator(extras, 9)
    pnation_extras = pnation.get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/report_extra_table.html', {
        'pnation_extras': pnation_extras,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'extra_filters': [
            {
                'label': 'Academic Year',
                'param': 'year',
                'options': AcademicYear.objects.all(),
                'selected': request.GET.get('year', ''),
            },
            {
                'label': 'Period',
                'param': 'period',
                'options': LearningPeriod.objects.filter(period_name__icontains='semester'),
                'selected': request.GET.get('period', ''),
            },
            {
                'label': 'Level',
                'param': 'level',
                'options': GradeLevel.objects.all(),
                'selected': request.GET.get('level', ''),
            },
            {
                'label': 'Type',
                'param': 'extra_type',
                'options': EXTRA_CHOICES,
                'selected': request.GET.get('extra_type', ''),
                'is_choices': True,
            },
            {
                'label': 'Grade',
                'param': 'extra_description',
                'options': [("A", "A"), ("B", "B"), ("C", "C"), ("D", "D"), ("E", "E")],
                'selected': request.GET.get('extra_description', ''),
                'is_choices': True,
            },
        ],
    })


@login_required
def report_extra_edit(request, pk):
    extra = get_object_or_404(
        StudentReportExtra.objects.select_related(
            'reportcard__student__registration_data',
            'reportcard__academic_year',
            'reportcard__period',
            'reportcard__level',
        ),
        pk=pk
    )

    ReportExtraForm = modelform_factory(
        StudentReportExtra,
        fields=('extra_type', 'extra_description', 'extra_score', 'extra_notes'),
    )

    if request.method == 'POST':
        form = ReportExtraForm(request.POST, instance=extra)
        if form.is_valid():
            form.save()
            log_activity(request.user, extra, 'change', "Updated extracurricular/achievement grade")
            messages.success(request, "Record updated successfully!")
            return redirect('report-extra-table')
    else:
        form = ReportExtraForm(instance=extra)

    form.fields['extra_type'].widget.attrs.update({'class': 'select select-bordered w-full'})
    form.fields['extra_description'].widget.attrs.update({'class': 'textarea textarea-bordered w-full', 'rows': 3})
    form.fields['extra_score'].widget.attrs.update({'class': 'input input-bordered w-full'})
    form.fields['extra_notes'].widget.attrs.update({'class': 'input input-bordered w-full'})

    return render(request, 'partials/gradebook/report_extra_edit.html', {
        'form': form,
        'extra': extra,
        'student': extra.reportcard.student,
        'reportcard': extra.reportcard,
    })


@login_required
def report_extra_del(request, pk):
    extra = get_object_or_404(StudentReportExtra, pk=pk)
    if request.method == 'POST':
        log_activity(request.user, extra, 'delete', "Deleted via table view")
        extra.delete()
        return redirect('report-extra-table')

    # For a GET request, show the empty form
    context = {
        'extra': extra,
    }
    return render(request, 'partials/gradebook/grade_entry_delconf.html', context)


# @login_required
def get_period_extra(request):
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')
    teacher_id = request.GET.get('0-teacher') or request.GET.get('1-teacher') or request.GET.get('teacher')
    # period = LearningPeriod.objects.filter(academic_year_id=acayear_id, period_name__icontains='semester')
    if acayear_id:
        period = LearningPeriod.objects.filter(academic_year_id=acayear_id, period_name__icontains='semester')
    else:
        period = LearningPeriod.objects.none()
    context = {'period': period}
    # return render(request, "partials/gradebook/totalgrade_partials/period.html", context)

    return render(request, "partials/gradebook/reportextra_partials/period.html", {'periods': period})

# @login_required
def get_teachers_extra(request):
    period_id = request.GET.get('0-period') or request.GET.get('period')
    user = request.user

    if period_id:
        teachers = Teacher.objects.filter(user=user).all()
        if user.is_staff:
            teachers = Teacher.objects.all()
    else:
        teachers = Teacher.objects.none()
    context = {'teachers': teachers}
    return render(request, "partials/gradebook/reportextra_partials/teacher.html", context)

# @login_required
def get_kelas_extra(request):
    teacher_id = request.GET.get('0-teacher') or request.GET.get('teacher')
    selected_kelas = request.GET.get('0-kelas') or request.GET.get('kelas')
    level_id = request.GET.get('0-level') or request.GET.get('level')
    if teacher_id:
        # Filter classes where the teacher is the homeroom teacher
        classes = Course.objects.filter(is_activity=True, teacher=teacher_id, level=level_id)
    else:
        classes = Course.objects.none()
    context = {
        'classes': classes,
        'selected_kelas': selected_kelas
    }

    return render(request, "partials/gradebook/reportextra_partials/kelas.html", context)

# @login_required
def get_level_extra(request):
    levels = GradeLevel.objects.all()
    context = {'levels': levels}
    return render(request, "partials/gradebook/reportextra_partials/level.html", context)

# @login_required
def get_act_subj(request):
    kelas_id = request.GET.get('0-kelas') or request.GET.get('kelas')
    selected_extra_info = request.GET.get('0-subject') or request.GET.get('subject')
    selected_course = request.GET.get('0-course') or request.GET.get('course')
    if kelas_id:
        # Filter classes where the teacher is the homeroom teacher
        subject = Subject.objects.filter(
            course__id=kelas_id,
            is_activity=True
        )
    else:
        subject = Subject.objects.none()
    context = {
        'extra_info': subject,
        'selected_extra_info': selected_extra_info
    }

    return render(request, "partials/gradebook/reportextra_partials/act_subj.html", context)


# class TotalGrading(LoginRequiredMixin, SessionWizardView):
#     template_name = "partials/gradebook/total_grade.html"
#
#     form_list = [
#         ("0", TotalGradesForm),
#         ("1", TotalGradesFormSet)
#     ]
#
#     def get_form_initial(self, step):
#         initial = super().get_form_initial(step)
#
#         if step == '1':
#             step0_data = self.get_cleaned_data_for_step('0')
#             if step0_data:
#                 period = step0_data.get('period')
#
#                 # Query StudentReportcard filtered by the selected period
#                 student_rc = StudentReportcard.objects.filter(
#                     period=period
#                 ).select_related('student', 'student__registration_data')
#
#                 initial_list = []
#                 for rc in student_rc:
#                     initial_list.append({
#                         'student': rc.student.id,
#                         # The student_name and student_nisn fields in TotalGradesTestList
#                         # will be populated by the form's __init__ logic using this ID
#                     })
#
#                 # Ensure we return the list for the formset
#                 return initial_list
#
#         return initial
#
#     def get_form_kwargs(self, step=None):
#         kwargs = super().get_form_kwargs(step)
#         if step == '1':
#             # Pass form_kwargs_list for each form in the formset
#             initial = self.get_form_initial(step)
#             kwargs['form_kwargs_list'] = [{'form_index': i} for i in range(len(initial))]
#             # Pass the current user to each individual form in the formset
#             kwargs['form_kwargs'] = {'user': self.request.user}
#
#         if step == '0':
#             kwargs['user'] = self.request.user
#         return kwargs
#
#     def get_context_data(self, form, **kwargs):
#         context = super().get_context_data(form=form, **kwargs)
#
#         if self.steps.current == '1':
#             data_step0 = self.get_cleaned_data_for_step('0')
#             if data_step0:
#                 context['selected_period'] = data_step0.get('period')
#
#         if self.steps.current == '0':
#             acayear = AcademicYear.objects.all()
#             period = LearningPeriod.objects.all().select_related('academic_year')
#             subject = Subject.objects.all()
#             context['selected_acayear'] = acayear
#             context['selected_period'] = period
#             context['selected_subject'] = subject
#
#         return context
#
#
#
#     def done(self, form_list, **kwargs):
#         form_data = form_list[0].cleaned_data
#
#         academic_year = form_data.get('academic_year')
#         level = form_data.get('level')
#         kelas = form_data.get('kelas')
#         subject = form_data.get('subject')
#         is_mid = form_data.get('is_mid')  # Boolean
#
#         # 1. Grab weightings filtered by is_mid — this is the key isolation
#         weightings = Weighting.objects.filter(
#             academic_year=academic_year,
#             level=level,
#             subject=subject,
#             is_mid=is_mid,  # <-- only mid OR final weights, never both
#         ).select_related('assignment')
#
#         # 2. Determine date boundary so mid scores don't bleed into final and vice versa
#         period = LearningPeriod.objects.filter(academic_year=academic_year).first()
#         if is_mid:
#             date_filter = {'assignment_head__date__lte': period.midterm_end_date}
#         else:
#             date_filter = {'assignment_head__date__gt': period.midterm_end_date}
#
#         # 3. Students scoped to the selected kelas AND subject
#         students = Student.objects.filter(
#             coursemember__course__subject=subject,
#             coursemember__course__academic_year=academic_year,
#             coursemember__course__level=level,
#             coursemember__course=kelas,  # ties to the specific class instance
#             coursemember__is_active=True,
#         ).distinct()
#
#         student_results = []
#
#         for student in students:
#             total_weighted_avg = 0.0
#             per_type_breakdown = []  # optional: useful for debugging in template
#
#             for weighting in weightings:
#                 avg_result = AssignmentDetail.objects.filter(
#                     student=student,
#                     assignment_head__course__subject=subject,
#                     assignment_head__course__level=level,
#                     assignment_head__assignment=weighting.assignment,
#                     is_active=True,
#                     **date_filter,  # mid or final boundary applied here
#                 ).aggregate(avg=Avg('score'))['avg']
#
#                 avg_score = float(avg_result) if avg_result is not None else 0.0
#
#                 # weight is stored as 0.70 (not 70), so multiply directly
#                 contribution = avg_score * float(weighting.weight)
#                 total_weighted_avg += contribution
#
#                 per_type_breakdown.append({
#                     'assignment_type': weighting.assignment,
#                     'weight': weighting.weight,
#                     'avg_score': round(avg_score, 2),
#                     'contribution': round(contribution, 2),
#                 })
#
#             student_results.append({
#                 'nisn': getattr(student, 'nisn', '-'),
#                 'student_name': str(student),
#                 'kelas': kelas,
#                 'subject': subject,
#                 'weighted_avg': round(total_weighted_avg, 2),
#                 'final_score': round(total_weighted_avg),  # int, ready for ReportcardGrade
#                 'breakdown': per_type_breakdown,
#             })
#
#         context = {
#             'student_results': student_results,
#             'selected_academic_year': academic_year,
#             'selected_subject': subject,
#             'selected_kelas': kelas,
#             'selected_level': level,
#             'is_mid': is_mid,
#             'weightings': weightings,  # handy for rendering table headers
#             'period': period,
#         }
#
#
#
#         return render(self.request, "partials/gradebook/assignment_avg_result.html", context)


# @login_required
def get_subject_totalg(request):
    subject_id = request.GET.get('subject_id')
    if subject_id:
        subject = Subject.objects.all()
    else:
        subject = Subject.objects.none()

    return render(request, "partials/gradebook/totalgrade_partials/subject.html", {'subject': subject})


# @login_required
def get_academic_year_totalg(request):
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')
    selected_subject = request.GET.get('0-subject') or request.GET.get('subject')
    if selected_subject:
        acayear_id = AcademicYear.objects.all()
    else:
        acayear_id = AcademicYear.objects.none()

    return render(request, "partials/gradebook/totalgrade_partials/academic_year.html", {'periods': periods})

# @login_required
def get_period_tgrade(request):
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')
    period = LearningPeriod.objects.filter(academic_year_id=acayear_id, period_name__icontains='semester')
    context = {'period': period}
    return render(request, "partials/gradebook/totalgrade_partials/period.html", context)

# @login_required
def assignm_avg(request):
    user = request.user
    teach = Teacher.objects.filter(user=user).first()
    avg = AssignmentDetail.objects.filter(assignment_head__course__teacher=teach).aggregate(Avg('score'))
    # weight = Weighting.objects.filter(assignment_head__course__teacher=teach) bwt weighting ntar aja
    context = {
        'avg' : avg
    }
    return render(request, "partials/gradebook/allassignm_avg.html", context)


import json
from django.core.serializers.json import DjangoJSONEncoder

# KALKULASI NILAI AKHIR (UTS & UAS)
# CATATAN: SELURUH KODINGAN PERHITUNGAN SUDAH DIREVAMP BIAR LEBIH SIMPLE DAN OPTIMIZED (niatnya sih gitu ya)
# KALO ADA MASALAH BOLEH DI RESTORE DARI FILE VIEWS.PY DALAM REPO GITHUB SEBELUM TANGGAL 16 OKT 2026
# @login_required
def get_effective_weightings(academic_year, level, period, is_mid, subject):
    """
    Weighting rows for this subject. Uses the subject-specific rows if any exist,
    otherwise falls back to the global rows (subject=None).
    """
    base = Weighting.objects.filter(
        academic_year=academic_year, level=level, period=period, is_mid=is_mid,
    ).select_related('assignment')
    # `or` evaluates the first queryset once; if it's empty we use the fallback.
    return base.filter(subject=subject) or base.filter(subject__isnull=True)


# UPDATED ON 03-12-2026
def calculate_student_averages_optimized(academic_year, subject, level, is_mid, period):
    weightings = get_effective_weightings(academic_year, level, period, is_mid, subject)
    if not weightings:
        return [], None

    # {assignment_type_id: weight} and {assignment_type_id: short_name}
    weight_map, label_map = {}, {}
    total_weight = 0.0
    for w in weightings:
        name = w.assignment.short_name
        if name == 'ACT' and not subject.is_activity:
            continue  # global ACT row (0.99 + 0.01) is for activity subjects only
        weight = float(w.weight)
        total_weight += weight  # raw value, before the ACT +0.01 tweak
        if name == 'ACT' and w.subject_id is None:
            weight += 0.01  # kept from the old code
        weight_map[w.assignment_id] = weight
        label_map[w.assignment_id] = name

    # Which "term" do the scores come from? UTS -> first term, UAS -> last term.
    all_terms = list(LearningPeriod.objects.filter(
        academic_year=academic_year,
        date_start__lte=period.date_end, date_end__gte=period.date_start,
        period_name__icontains='term',
    ).order_by('date_start'))

    if all_terms:
        term_period = all_terms[0] if is_mid else all_terms[-1]
    else:
        term_period = period

    scores = AssignmentDetail.objects.filter(
        assignment_head__course__subject=subject,
        assignment_head__course__level=level,
        assignment_head__course__academic_year=academic_year,
        assignment_head__assignment_id__in=weight_map.keys(),
    ).exclude(is_active=False)

    # Per-type averages for EVERY student, one query per term:
    # {term_id: {student_id: {assignment_type_id: avg}}}
    avgs = {}
    for term in all_terms or [term_period]:
        rows = (scores
                .filter(assignment_head__date__range=(term.date_start, term.date_end))
                .values('student_id', 'assignment_head__assignment_id')
                .annotate(avg=Avg('score')))
        avgs[term.id] = defaultdict(dict)
        for r in rows:
            avgs[term.id][r['student_id']][r['assignment_head__assignment_id']] = float(r['avg'])
    current = avgs[term_period.id]  # the term that decides the final score

    # Individual scores for the detail view (DB does the sorting)
    scores_by_student = defaultdict(list)
    detail_rows = (scores
                   .filter(assignment_head__date__range=(term_period.date_start, term_period.date_end))
                   .order_by('assignment_head__assignment__short_name', 'assignment_head__date')
                   .values('student_id', 'score', 'assignment_head__topic', 'assignment_head__date',
                           'assignment_head__assignment__short_name', 'assignment_head__assignment__name'))
    for r in detail_rows:
        scores_by_student[r['student_id']].append({
            'topic': r['assignment_head__topic'],
            'date': r['assignment_head__date'],
            'type': r['assignment_head__assignment__short_name'],
            'type_name': r['assignment_head__assignment__name'],
            'score': float(r['score']),
        })

    # UAS: carried UTS takes whatever weight is left so the total reaches 100%
    uts_weight, uts_scores = 0.0, {}
    if not is_mid and not subject.is_activity:
        uts_weight = max(0.0, round(1 - total_weight, 2))
        uts_scores = {
            s_id: float(score)
            for s_id, score in ReportcardGrade.objects.filter(
                reportcard__academic_year=academic_year, reportcard__period=period,
                reportcard__is_mid=True, subject=subject,
            ).values_list('reportcard__student_id', 'final_score')
        }

    students = Student.objects.in_bulk(list(current))
    courses = {
        cm.student_id: cm.course
        for cm in CourseMember.objects.filter(
            student_id__in=current.keys(),
            course__subject=subject, course__level=level, course__academic_year=academic_year,
            is_active=True,
        ).select_related('course')
    }

    results = []
    for s_id, type_avgs in current.items():
        student = students.get(s_id)
        if not student:
            continue

        uts_score = uts_scores.get(s_id, 0.0)  # stays 0.0 on UTS runs (uts_scores is empty)
        weighted_avg = sum(avg * weight_map[t] for t, avg in type_avgs.items()) + uts_score * uts_weight

        breakdown = []
        for t, weight in weight_map.items():
            avg = type_avgs.get(t, 0.0)
            breakdown.append({
                'label': label_map[t],
                'avg': round(avg, 2),
                'weight': weight,
                'weighted': round(avg * weight, 2),
            })

        term_breakdown = [
            {
                'term_name': term.period_name,
                'rows': [{'label': label_map[t], 'avg': round(avg, 2)}
                         for t, avg in avgs[term.id].get(s_id, {}).items()],
            }
            for term in all_terms
        ]

        results.append({
            'student_obj': student,
            'student_name': str(student),
            'nisn': getattr(student, 'nisn', '-'),
            'subject': subject,
            'course': courses.get(s_id),
            'level': level,
            'raw_avg': sum(type_avgs.values()) / len(type_avgs),
            'weighted_avg': weighted_avg,
            'final_score_preview': min(100, round(weighted_avg)),
            'period': period,
            'breakdown': breakdown,
            'term_breakdown': term_breakdown,
            'uts_breakdown': {
                'score': uts_score,
                'weight': uts_weight,
                'weighted': round(uts_score * uts_weight, 2),
            } if uts_score else None,
            'individual_scores': scores_by_student.get(s_id, []),
        })

    return results, term_period

def calculate_for_subjects(academic_year, level, period, is_mid, subjects=None):
    # """
    # One subject if given, otherwise every subject that has a course at this
    # level in this academic year.
    # Returns (rows, names of subjects that produced no rows).
    # """
    # if subject:
    #     subjects = [subject]
    # else:
    #     subjects = Subject.objects.filter(
    #         course__academic_year=academic_year, course__level=level,
    #     ).distinct().order_by('subject_name')

    """One Subject, a list/queryset of them, or None/empty = every subject at this level."""
    if isinstance(subjects, Subject):
        subjects = [subjects]
    subjects = list(subjects) if subjects else None

    if not subjects:
        subjects = Subject.objects.filter(
            course__academic_year=academic_year, course__level=level,
        ).distinct().order_by('subject_name')

    results, empty = [], []
    for s in subjects:
        rows, _ = calculate_student_averages_optimized(
            academic_year=academic_year, subject=s, level=level,
            is_mid=is_mid, period=period,
        )
        if rows:
            results.extend(rows)
        else:
            empty.append(s.subject_name)

    results.sort(key=lambda r: (r['student_name'], r['subject'].subject_name))
    return results, empty

@method_decorator(role_required('Teachers', 'Leaders'), name='dispatch')
class AssignmentAvgWizard(LoginRequiredMixin, SessionWizardView):
    template_name = "partials/gradebook/assignment_avg.html"

    form_list = [
        ("0", AssignmentAvgForm),
    ]

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)
        if step == '0':
            kwargs['user'] = self.request.user
        return kwargs

    def done(self, form_list, **kwargs):
        form_data = form_list[0].cleaned_data
        academic_year = form_data.get('academic_year')
        level = form_data.get('level')
        subjects = form_data.get('subject')
        is_mid = form_data.get('is_mid')
        period = form_data.get('period')
        # pengecekan user
        user = self.request.user
        if len(subjects) != 1 and not (user.is_staff or user.is_superuser):
            messages.error(self.request, "Only admins can calculate several subjects at once.")
            return redirect('assignment-avg-wizard')

        if period is None:
            period = LearningPeriod.objects.filter(
                academic_year=academic_year, period_name__icontains='Semester'
            ).order_by('date_start').first()

        # old, before using the bulk + mass
        # student_results, _ = calculate_student_averages_optimized(
        #     academic_year=academic_year, subject=subject, level=level,
        #     is_mid=is_mid, period=period,
        # )
        student_results, empty = calculate_for_subjects(
            academic_year, level, period, is_mid, subjects,
        )
        if empty:
            messages.warning(self.request, "No weightings or scores for: " + ", ".join(empty))

        result_subjects = sorted({r['subject'] for r in student_results}, key=lambda s: s.subject_name)

        context = {
            'student_results': student_results,
            'selected_academic_year': academic_year,
            'selected_subject': subjects,
            'selected_level': level,
            'selected_period': period,
            'is_mid': is_mid,
            'result_subjects': result_subjects,
        }
        return render(self.request, "partials/gradebook/assignment_avg_result.html", context)


@login_required
@require_POST
def save_assignment_results(request):
    period_id = request.POST.get('period_id')
    if not period_id:
        messages.error(request, "Gagal. ID Periode tidak ditemukan dari template.")
        return redirect('assignment-avg-wizard')

    academic_year = get_object_or_404(AcademicYear, id=request.POST.get('academic_year_id'))
    subject = get_object_or_404(Subject, id=request.POST.get('subject_id'))
    level = get_object_or_404(GradeLevel, id=request.POST.get('level_id'))
    period = get_object_or_404(LearningPeriod, id=period_id)
    is_mid = request.POST.get('is_mid', 'False').lower() == 'true'

    # Recalculate on the server instead of trusting scores posted from the page.
    calculated_data, _ = calculate_student_averages_optimized(
        academic_year=academic_year, subject=subject, level=level,
        is_mid=is_mid, period=period,
    )

    with transaction.atomic():
        for data in calculated_data:
            reportcard, _ = StudentReportcard.objects.update_or_create(
                student=data['student_obj'], academic_year=academic_year,
                period=period, is_mid=is_mid,
                defaults={'level': level},
            )
            # lookup = WHO the row is; defaults = WHAT we overwrite
            ReportcardGrade.objects.update_or_create(
                reportcard=reportcard, subject=subject,
                # terakhir kali defaults={} dibawah ada buat masalah makanya di comment out
                # uncomment karena mau percobaan fitur mass calc (belum dulu sih)
                # kalo ada masalah boleh direstore dari github repo sblm tgl 16 Okt 2026
                defaults={'final_score': data['final_score_preview']},
            )

    messages.success(request, f"Successfully saved grades for {subject.subject_name} ({period.period_name})!")
    return redirect('assignment-avg-wizard')


# BULK version of the save step -- compare with save_assignment_results() in
# mass_calculation.py (that file is NOT modified). Both need calculate_for_subjects()
# from mass_calculation.py. While comparing, give this view its own URL name,
# e.g. path('.../save-bulk/', save_assignment_results_bulk, name='save-assignment-results-bulk').
#
# STAFF-ONLY GUARD for "all subjects" mode. This view has it built in. Also add it to:
#   - AssignmentAvgWizard.done(), right after `subject = form_data.get('subject')`:
#
#         if not subject and not (self.request.user.is_staff or self.request.user.is_superuser):
#             messages.error(self.request, "Only admins can calculate all subjects at once.")
#             return redirect('assignment-avg-wizard')
#
#   - the update_or_create version of save_assignment_results(), right after `is_mid = ...`:
#
#         if not subject and not (request.user.is_staff or request.user.is_superuser):
#             messages.error(request, "Only admins can save all subjects at once.")
#             return redirect('assignment-avg-wizard')



@login_required
@require_POST
def save_assignment_results_bulk(request):
    period_id = request.POST.get('period_id')
    if not period_id:
        messages.error(request, "Gagal. ID Periode tidak ditemukan dari template.")
        return redirect('assignment-avg-wizard')

    academic_year = get_object_or_404(AcademicYear, id=request.POST.get('academic_year_id'))
    level = get_object_or_404(GradeLevel, id=request.POST.get('level_id'))
    period = get_object_or_404(LearningPeriod, id=period_id)
    # sub_id = request.POST.get('subject_id')
    # subject = get_object_or_404(Subject, id=sub_id) if sub_id else None  # empty = all subjects
    is_mid = request.POST.get('is_mid', 'False').lower() == 'true'
    #
    # if not subject and not (request.user.is_staff or request.user.is_superuser):
    #     messages.error(request, "Only admins can save all subjects at once.")
    #     return redirect('assignment-avg-wizard')
    #
    # calculated_data, _ = calculate_for_subjects(academic_year, level, period, is_mid, subject)
    sub_ids = {i for i in request.POST.getlist('subject_id') if i.isdigit()}  # none = all subjects
    subjects = list(Subject.objects.filter(id__in=sub_ids))
    if len(subjects) != len(sub_ids):
        raise Http404("Unknown subject")  # a stale id must never become "all subjects"

    if len(subjects) != 1 and not (request.user.is_staff or request.user.is_superuser):
        messages.error(request, "Only admins can save several subjects at once.")
        return redirect('assignment-avg-wizard')

    calculated_data, _ = calculate_for_subjects(academic_year, level, period, is_mid, subjects)

    if not calculated_data:
        messages.warning(request, "Nothing to save.")
        return redirect('assignment-avg-wizard')

    student_ids = {d['student_obj'].id for d in calculated_data}
    subject_ids = {d['subject'].id for d in calculated_data}

    # replaces the old `sub_id = ...` / `subject = get_object_or_404(...)` lines
    # uncomment below if you want to use multiselect checkboxes for subjects
    # sub_ids = set(request.POST.getlist('subject_id'))  # none = all subjects
    # subjects = list(Subject.objects.filter(id__in=sub_ids))
    # if len(subjects) != len(sub_ids):  # a stale id must never become "all subjects"
    #     raise Http404("Unknown subject")
    #
    # if len(subjects) != 1 and not (request.user.is_staff or request.user.is_superuser):
    #     messages.error(request, "Only admins can save several subjects at once.")
    #     return redirect('assignment-avg-wizard')
    #
    # calculated_data, _ = calculate_for_subjects(academic_year, level, period, is_mid,
    #                                             subjects)  # <- subjects, not subject
    # if not calculated_data:
    #     messages.warning(request, "Nothing to save.")
    #     return redirect('assignment-avg-wizard')
    #
    # student_ids = {d['student_obj'].id for d in calculated_data}
    # subject_ids = {d['subject'].id for d in calculated_data}

    with transaction.atomic():
        # 1) Report cards: create the missing ones in one INSERT, keep level in sync
        reportcards = StudentReportcard.objects.filter(
            academic_year=academic_year, period=period, is_mid=is_mid, student_id__in=student_ids,
        )
        have_reportcard = set(reportcards.values_list('student_id', flat=True))
        StudentReportcard.objects.bulk_create([
            StudentReportcard(student_id=sid, academic_year=academic_year,
                              period=period, is_mid=is_mid, level=level)
            for sid in student_ids - have_reportcard
        ])
        reportcards.update(level=level)  # same as the old defaults={'level': level}
        reportcard_ids = dict(reportcards.values_list('student_id', 'id'))  # {student_id: reportcard_id}

        # 2) Grades: load what already exists, then split into "update" and "create"
        existing = {
            (g.reportcard_id, g.subject_id): g
            for g in ReportcardGrade.objects.filter(
                reportcard_id__in=list(reportcard_ids.values()), subject_id__in=subject_ids,
            )
        }

        templates = {
            (t.subject_id, t.lookup_grade): t.text
            for t in ReportcardNarrationTemplate.objects.filter(level=level, subject_id__in=subject_ids)
            if t.text
        }
        names = {
            s.id: f"{s.registration_data.first_name} {s.registration_data.last_name}"
            for s in Student.objects.filter(id__in=student_ids).select_related('registration_data')
        }

        def narration(subject_id, letter, student_id):
            text = templates.get((subject_id, letter))
            return text.replace("[Nama Siswa]", names[student_id]) if text else None

        to_create, to_update = [], []
        for d in calculated_data:
            sid, subj = d['student_obj'].id, d['subject']
            key = (reportcard_ids[sid], subj.id)
            score = d['final_score_preview']
            letter = calc_letter_grade(score)
            grade = existing.get(key)

            if grade is None:
                to_create.append(ReportcardGrade(
                    reportcard_id=key[0], subject=subj, final_score=score, final_grade=letter,
                    teacher_notes=narration(subj.id, letter, sid),
                ))
                continue

            notes = grade.teacher_notes
            if (grade.final_grade and grade.final_grade != letter) or not notes:  # same rule as the signal
                notes = narration(subj.id, letter, sid) or notes

            if (grade.final_score, grade.final_grade, grade.teacher_notes) != (score, letter, notes):
                grade.final_score, grade.final_grade, grade.teacher_notes = score, letter, notes
                to_update.append(grade)

        ReportcardGrade.objects.bulk_create(to_create)
        ReportcardGrade.objects.bulk_update(to_update, ['final_score', 'final_grade', 'teacher_notes'])

    # label = subject.subject_name if subject else "all subjects"
    label = ", ".join(s.subject_name for s in subjects) if subjects else "all subjects"
    messages.success(request, f"Successfully saved grades for {label} ({period.period_name})!")
    return redirect('assignment-avg-wizard')



class GradesWizard(LoginRequiredMixin, SessionWizardView):
    template_name = "partials/gradebook/grades_wizard.html"

    form_list = [
        ("0", GradesSelectionForm),
        ("1", ReportCardGradeFormset),
    ]

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            # Get data from step 0
            step0_data = self.get_cleaned_data_for_step('0')
            if step0_data:
                academic_year = step0_data.get('academic_year')
                period = step0_data.get('period')
                level = step0_data.get('level')
                subject = step0_data.get('subject')
                is_mid = step0_data.get('is_mid')

                # Get students based on subject through courses
                if subject and academic_year:
                    # Get courses for this subject in this academic year
                    courses = Course.objects.filter(
                        subject=subject,
                        academic_year=academic_year
                    )
                    # Get students enrolled in these courses (active only)
                    students = Student.objects.filter(
                        coursemember__course__in=courses,
                        coursemember__is_active=True
                    ).distinct().order_by('id')

                    # For each student, create initial data
                    initial_list = []
                    for student in students:
                        initial_list.append({
                            'student_name': str(student),
                            'subject': subject.id if subject else None,
                            'subject_name': subject.subject_name if subject else '',
                            # Add other initials if needed
                        })
                    return initial_list
        return initial

    def post(self, *args, **kwargs):
        wizard_goto_step = self.request.POST.get('wizard_goto_step', None)
        if wizard_goto_step:
            # Skip current step validation entirely when navigating via Back button
            self.storage.current_step = wizard_goto_step
            return self.render(self.get_form())
        return super().post(*args, **kwargs)

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)
        if step == '1':
            # For formset step, we need to pass initial data properly
            initial = self.get_form_initial(step)
            if initial:
                kwargs['initial'] = initial
        return kwargs

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)

        # Get cleaned data from step 0 if available
        step0_data = self.get_cleaned_data_for_step('0')
        if step0_data:
            context['selected_academic_year'] = step0_data.get('academic_year')
            context['selected_period'] = step0_data.get('period')
            context['selected_level'] = step0_data.get('level')
            context['selected_subject'] = step0_data.get('subject')
            context['selected_is_mid'] = step0_data.get('is_mid')

        return context

    def done(self, form_list, **kwargs):
        # Process the forms
        step0_data = form_list[0].cleaned_data
        step1_forms = form_list[1]

        academic_year = step0_data['academic_year']
        period = step0_data['period']
        level = step0_data['level']
        subject = step0_data['subject']
        is_mid = step0_data['is_mid']

        # Get students based on subject through courses
        courses = Course.objects.filter(
            subject=subject,
            academic_year=academic_year
        )
        students = list(Student.objects.filter(
            coursemember__course__in=courses,
            coursemember__is_active=True
        ).distinct().order_by('id'))

        # Create StudentReportcard for each student if not exists
        reportcards = {}
        for student in students:
            reportcard, created = StudentReportcard.objects.get_or_create(
                academic_year=academic_year,
                period=period,
                level=level,
                student=student,
                defaults={'is_mid': is_mid}
            )
            reportcards[student.id] = reportcard

        # Save the grades - assume order matches
        for form, student in zip(step1_forms, students):
            if form.is_valid() and form.cleaned_data:
                reportcard = reportcards[student.id]
                ReportcardGrade.objects.update_or_create(
                    reportcard=reportcard,
                    subject=subject,
                    defaults={
                        'final_score': form.cleaned_data.get('final_score'),
                        'final_grade': form.cleaned_data.get('final_grade'),
                        'teacher_notes': form.cleaned_data.get('teacher_notes'),
                    }
                )

        return HttpResponseRedirect('/gradebook/')


def get_period_grades(request):
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')
    if acayear_id:
        periods = LearningPeriod.objects.none()
    else:
        periods = LearningPeriod.objects.none()
    context = {
        'periods': periods,
    }
    return render(request, "partials/gradebook/gradeentry_partials/period.html", context)

def get_level_grades(request):
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')
    if acayear_id:
        levels = GradeLevel.objects.all()
    else:
        levels = GradeLevel.objects.none()
    context = {
        'levels': levels,
    }
    return render(request, "partials/gradebook/gradeentry_partials/period.html", context)


def get_period_assignment_avg(request):
    # print(request.GET)
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')
    # print(f"acayear_id: {acayear_id}")
    selected_period = request.GET.get('0-period') or request.GET.get('period')
    if acayear_id:
        # periods = LearningPeriod.objects.filter(academic_year_id=acayear_id)
        periods = LearningPeriod.objects.filter(academic_year=acayear_id, period_name__icontains='semester').select_related('academic_year')
    else:
        periods = LearningPeriod.objects.none()
    html = render_to_string("partials/gradebook/assignment_avg_partials/period.html", {
        'periods': periods,
        'selected_period': selected_period
    })
    return HttpResponse(html)


def get_subjects_assignment_avg(request):
    # 1. Look at the ID badge of the person currently clicking the screen
    user = request.user

    # 2. Look up that person in the Teacher directory
    teacher = Teacher.objects.filter(user=user).first()

    level_id = request.GET.get('0-level') or request.GET.get('level')
    selected_subject = request.GET.get('0-subject') or request.GET.get('subject')

    # isi subject nurut level (perlu diingat: ada yang kedisplay 2 kali (lebih keliatan di grade 11 & 12) karena dibuat untuk I & II)
    if level_id:
        # subjects = Subject.objects.all()
        # subjects = Subject.objects.filter(course__level=level_id)
        subjects = Subject.objects.filter(
            Exists(Course.objects.filter(subject=OuterRef('pk'), level=level_id))
        ).order_by('subject_name')
    else:
        subjects = Subject.objects.none()

    html = render_to_string("partials/gradebook/assignment_avg_partials/subject.html", {
        'subjects': subjects,
        'selected_subject': selected_subject
    })
    return HttpResponse(html)


def get_courses_assignment_avg(request):
    subject_ids = request.GET.getlist('0-subject') or request.GET.getlist('subject')
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')
    selected_course = request.GET.get('0-course') or request.GET.get('course')

    if subject_ids:
        courses = Course.objects.filter(subject_id__in=subject_ids)
        if acayear_id:
            courses = courses.filter(academic_year_id=acayear_id)
        courses = courses.select_related('subject', 'teacher')
    else:
        courses = Course.objects.none()

    html = render_to_string("partials/gradebook/assignment_avg_partials/course.html", {
        'courses': courses,
        'selected_course': selected_course,
    })
    return HttpResponse(html)

def print_grade_list(request, pk):
    parent_head = get_object_or_404(AssignmentHead, pk=pk)
    current_course = parent_head.course
    cpmp_lines = [target.text for target in parent_head.cpmp_target.all()]
    cpmp_trg = "<br/>".join(f"{line}" for line in cpmp_lines) if cpmp_lines else "-"

    user = request.user
    date = datetime.now().strftime("%d %B %Y, %H:%M")

    active_members = CourseMember.objects.filter(course=current_course, is_active=True)
    for member in active_members:
        AssignmentDetail.objects.get_or_create(
            assignment_head=parent_head,
            student=member.student,
            defaults={'score': 0, 'is_active': True}
        )

    queryset = AssignmentDetail.objects.filter(
        assignment_head=parent_head
    ).order_by('student__id').select_related('student__registration_data')

    buf = io.BytesIO()
    page_width, page_height = GOV_LEGAL
    header_height = get_pdf_header_height(page_width)
    doc = SimpleDocTemplate(
        buf,
        pagesize=GOV_LEGAL,
        topMargin=header_height + 0.5*cm,
        bottomMargin=2*cm,
        leftMargin=2.3*cm,
        rightMargin=2.3*cm,
    )

    styles, table_style, reportc_table_style = get_pdf_styles()

    cell_style = ParagraphStyle(
        'CellText', parent=styles['label'],
        fontSize=8, fontName='arial-narrow', leading=10,
    )

    flowables = []
    flowables.append(Paragraph("Laporan Penilaian Ujian Siswa", styles['title']))
    # flowables.append(Paragraph(
    #     f"{reportcard.academic_year} / {reportcard.period.period_name}",
    #     styles['subtitle']
    # ))
    flowables.append(Spacer(1, 1*cm))

    meta_data = [
        ['Mata Pelajaran', ':', str(parent_head.course.subject or '-')],
        ['Nama Guru', ':', str(parent_head.course.teacher or '-')],
        ['Kelas', ':', str(parent_head.course or '-')],
        ['Topik',       ':', str(parent_head.topic or '-')],
        ['Tanggal',        ':', str(parent_head.date or '-')],
        ['Nilai Max',   ':', str(parent_head.max_score)],
        ['Tipe Tugas',  ':', str(parent_head.assignment.name)],
        ['Tujuan Pembelajaran', ':', Paragraph(f'<font size="9">{cpmp_trg}</font>', styles['label'])],
    ]
    meta_table = Table(meta_data, colWidths=[4*cm, 0.5*cm, 10*cm])
    meta_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (0, -1), 'arial-narrow'),
        ('FONTNAME', (2, 0), (2, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    flowables.append(meta_table)
    flowables.append(Spacer(1, 0.5*cm))

    table_data = [['No', 'NIS', 'Peserta Didik', 'Nilai', 'Status', 'Keterangan']]
    for i, detail in enumerate(queryset, start=1):
        student = detail.student
        reg = student.registration_data
        full_name = f"{reg.first_name or ''} {reg.last_name or ''}".strip()
        table_data.append([
            str(i), student.id_number, full_name, str(detail.score),
            'Active' if detail.is_active else 'Inactive',
            Paragraph(detail.na_reason or '-', cell_style)
        ])

    grade_table = Table(table_data, colWidths=[1*cm, 3*cm, 5*cm, 2*cm, 2*cm, 4*cm])
    grade_table.setStyle(TableStyle([
        *table_style.getCommands(),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (3, 1), (4, -1), 'CENTER'),
        *[
            ('BACKGROUND', (0, i+1), (-1, i+1), colors.transparent) # <---- keep this just incase they want this to be differentiated
            for i, detail in enumerate(queryset)
            if not detail.is_active
        ],
    ]))

    flowables.append(grade_table)
    # flowables.append(Spacer(1, 15.0 * cm))

    page_decorator = partial(get_pdf_page_decorations, user=user, date=date)
    doc.build(flowables, onFirstPage=page_decorator, onLaterPages=page_decorator)
    buf.seek(0)

    filename = f"grade_entry_{current_course.short_name}_{parent_head.date}.pdf"
    return FileResponse(buf, as_attachment=False, filename=filename)

@method_decorator(role_required('Counselor', 'Leaders'), name='dispatch')
class PersonalDevWizard(LoginRequiredMixin, SessionWizardView):
    template_name = 'partials/gradebook/personal_dev.html'

    form_list = [
        ('0', PersonalDevSelectForm),
        ('1', PersonalDevGradeForm),
    ]

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)

        if step == '1':
            data0 = self.get_cleaned_data_for_step('0')
            if not data0:
                return kwargs  # bail out early if step 0 isn't filled yet

            # student = data0.get('student')
            classmember = data0.get('student')
            academic_year = data0.get('academic_year')
            period = data0.get('period')
            level = data0.get('level')
            is_mid = data0.get('is_mid', False)

            # if not all([student, academic_year, period]):
            if not all([classmember, academic_year, period]):
                kwargs['existing_instance'] = None
                return kwargs

            reportcard = StudentReportcard.objects.filter(
                student=classmember.student,
                academic_year=academic_year,
                level=level,
                period=period,
                is_mid=is_mid,
            ).first()
            # reportcard = ClassMember.objects.all()

            existing = ReportcardPersonalDev.objects.filter(
                reporcard=reportcard,
            ).first() if reportcard else None

            kwargs['existing_instance'] = None

        return kwargs

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)

        data0 = self.get_cleaned_data_for_step('0')
        if data0:
            context['selected_student'] = data0.get('student')
            context['selected_academic_year'] = data0.get('academic_year')
            context['selected_period'] = data0.get('period')
            context['selected_level'] = data0.get('level')
            context['selected_is_mid'] = data0.get('is_mid')
            # contect['selected_kelas'] = data0.get('kelas')

        if self.steps.current == '1':
            context['field_groups'] = {
                group_name: [form[field_name] for field_name in fields]
                for group_name, fields in PERSONAL_DEV_FIELDS.items()
            }

        # Pass the grouped field structure for the template to loop over
        # Easy to update — just edit PERSONAL_DEV_FIELDS in forms.py
        # context['field_groups'] = PERSONAL_DEV_FIELDS

        return context

    def post(self, *args, **kwargs):
        # Allow going back without current step validation
        wizard_goto_step = self.request.POST.get('wizard_goto_step', None)
        if wizard_goto_step:
            self.storage.current_step = wizard_goto_step
            return self.render(self.get_form())
        return super().post(*args, **kwargs)

    def done(self, form_list, **kwargs):
        data0 = form_list[0].cleaned_data
        data1 = form_list[1].cleaned_data
        classmember = data0['student']
        student = classmember.student
        reportcard = data0['student']
        academic_year = data0['academic_year']
        period = data0['period']
        level = data0['level']
        is_mid = data0.get('is_mid', False)

        with transaction.atomic():
            # Get or create the reportcard
            # reportcard, _ = StudentReportcard.objects.get_or_create(
            #     # student=student,
            #     academic_year=academic_year,
            #     period=period,
            #     is_mid=is_mid,
            #     defaults={'level': level}
            # )
            reportcard, _ = StudentReportcard.objects.get_or_create(
                student=student,
                academic_year=academic_year,
                period=period,
                is_mid=is_mid,
                defaults={'level': level}
            )

            # Build the grade data from the form
            grade_data = {
                field: form_list[1].cleaned_data[field]
                for field in form_list[1].cleaned_data
            }

            # update_or_create so re-submissions update rather than duplicate
            ReportcardPersonalDev.objects.update_or_create(
                reporcard=reportcard,
                defaults=grade_data
            )

        messages.success(self.request, f"Personal development grades saved for {student}!")
        return redirect('personal-dev')


def get_period_pd(request):
    acayear_id = (request.GET.get('0-academic_year')
                  or request.GET.get('1-academic_year')
                  or request.GET.get('academic_year'))
    selected_period = (request.GET.get('0-period')
                       or request.GET.get('1-period')
                       or request.GET.get('period'))

    periods = LearningPeriod.objects.filter(
        academic_year_id=acayear_id,
        period_name__icontains='semester'
    ) if acayear_id else LearningPeriod.objects.none()

    return render(request, "partials/gradebook/pdevelopment_partials/period.html", {
        'periods': periods,
        'selected_period': selected_period
    })



def get_levels_pd(request):
    user = request.user
    # Check for the variable name sent by the 'academic_year' field
    # (Django form fields usually send '0-academic_year')
    teacher = Teacher.objects.filter(user=user).first()
    is_admin = user.is_staff or user.is_superuser
    counselor = user.groups.filter(name="Counselor").exists()
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')

    if acayear_id:
        if is_admin or counselor:
            levels = GradeLevel.objects.all()
        elif teacher:
            levels = GradeLevel.objects.filter(class__teacher=teacher).distinct()
        else:
            levels = GradeLevel.objects.none()
    else:
        levels = GradeLevel.objects.none()

    context = {'levels': levels}
    # Use your existing folder structure
    return render(request, "partials/gradebook/pdevelopment_partials/level.html", context)

def get_kelas_pd(request):
    user = request.user
    teacher = Teacher.objects.filter(user=user).first()
    level_id = request.GET.get('0-level') or request.GET.get('level')
    selected_kelas = request.GET.get('0-kelas') or request.GET.get('kelas')
    if level_id:
        # Filter classes where the teacher is the homeroom teacher
        # classes = Class.objects.filter(teacher__id=teacher_id, is_home_class=True).distinct()
        classes = Class.objects.filter(level_id=level_id).distinct()
    else:
        classes = Class.objects.none()
    context = {
        'classes': classes,
        'selected_kelas': selected_kelas
    }
    return render(request, "partials/gradebook/pdevelopment_partials/kelas.html", context)


def get_student_pd(request):
    user = request.user
    teacher = Teacher.objects.filter(user=user).first()
    level_id = request.GET.get('0-level') or request.GET.get('level')
    kelas_id = request.GET.get('0-kelas') or request.GET.get('kelas')
    is_mid_status = request.GET.get('0-is_mid') or request.GET.get('is_mid')
    is_mid = is_mid_status in ('on', 'True', 'true', '1')
    period_id = request.GET.get('0-period') or request.GET.get('period')
    counselor = user.groups.filter(name="Counselor").exists()

    # gets StudentReportcard data which gets filtered by other params
    # student = StudentReportcard.objects.select_related('student').filter(
    #     is_mid=is_mid, period_id=period_id, level_id=level_id
    # )

    # checks ClassMember data by logged in teacher's homeroom class
    # student = ClassMember.objects.filter(
    #     kelas__teacher=teacher
    # )


    student = (
        ClassMember.objects.filter(kelas_id=kelas_id)
        if kelas_id else ClassMember.objects.none()
    )
    context = {'students': student}
    return render(request, "partials/gradebook/pdevelopment_partials/student.html", context)

@login_required
@role_required('Counselor', 'Leaders')
def pdev_table(request):
    order_field, sort_by, sort_dir = get_sort_params(request, {
        'student':       'reporcard__student__registration_data__first_name',
        'academic_year': 'reporcard__academic_year__year',
        'period':        'reporcard__period__period_name',
        'is_mid':        'reporcard__is_mid',
        'level':         'reporcard__level__grade_name',
    }, default_sort='student')

    srpc = ReportcardPersonalDev.objects.select_related(
        'reporcard__student__registration_data',
        'reporcard__academic_year',
        'reporcard__period',
        'reporcard__level',
    )

    srpc = apply_filters(srpc, request, {
        'year':   'reporcard__academic_year_id',
        'period': 'reporcard__period_id',
        'level':  'reporcard__level_id',
    })

    search_query = request.GET.get('q', '')
    if search_query:
        srpc = srpc.filter(
            Q(reporcard__student__registration_data__first_name__icontains=search_query) |
            Q(reporcard__student__registration_data__last_name__icontains=search_query) |
            Q(reporcard__student__id_number__icontains=search_query)
        )

    srpc = srpc.order_by(order_field)

    pnation_srpc = Paginator(srpc, 9).get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/personal_dev_table.html', {
        'pnation_srpc': pnation_srpc,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'extra_filters': [
            {
                'label': 'Academic Year',
                'param': 'year',
                'options': AcademicYear.objects.all(),
                'selected': request.GET.get('year', ''),
            },
            {
                'label': 'Period',
                'param': 'period',
                'options': LearningPeriod.objects.filter(period_name__icontains='semester'),
                'selected': request.GET.get('period', ''),
            },
            {
                'label': 'Level',
                'param': 'level',
                'options': GradeLevel.objects.all(),
                'selected': request.GET.get('level', ''),
            },
        ],
    })


@login_required
@role_required('Counselor', 'Leaders')
def pdev_edit(request, pk):
    instance = get_object_or_404(ReportcardPersonalDev, pk=pk)
    queryset = ReportcardPersonalDev.objects.filter(reporcard=instance.reporcard)

    pdev_fields = ['care1', 'care2', 'care3',
                   'respect1', 'respect2', 'respect3', 'respect4',
                   'responsibility1', 'responsibility2', 'responsibility3', 'responsibility4',
                   'excellence1', 'excellence2', 'excellence3', 'excellence4']

    PersonalDevFormSet = modelformset_factory(
        ReportcardPersonalDev,
        exclude=['reporcard', 'id'],
        extra=0,
        widgets={field: forms.RadioSelect for field in pdev_fields}
    )

    if request.method == 'POST':
        formset = PersonalDevFormSet(request.POST, queryset=queryset)
        if formset.is_valid():
            formset.save()
            log_activity(request.user, instance, 'change', "changed a personal development data")
            messages.success(request, "Personal development grades updated!")
            next_url = request.POST.get('next') or request.GET.get('next')
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect('pdev-edit', pk=pk)
    else:
        formset = PersonalDevFormSet(queryset=queryset)

    if not formset.forms:
        messages.error(request, "No record found.")
        return redirect('pdev-table')

    form = formset.forms[0]
    reportcard = instance.reporcard  # fix undefined variable

    label_map = {
        'care1': 'Menunjukkan kepedulian terhadap sesama',
        'care2': 'Membantu teman yang membutuhkan',
        'care3': 'Peka terhadap lingkungan sekitar',
        'respect1': 'Menghormati guru dan staff',
        'respect2': 'Menghargai pendapat orang lain',
        'respect3': 'Bersikap sopan dalam berkomunikasi',
        'respect4': 'Menghormati perbedaan',
        'responsibility1': 'Mengerjakan tugas tepat waktu',
        'responsibility2': 'Bertanggung jawab atas tindakannya',
        'responsibility3': 'Menjaga kebersihan kelas',
        'responsibility4': 'Aktif dalam kegiatan kelas',
        'excellence1': 'Berusaha memberikan yang terbaik',
        'excellence2': 'Tidak mudah menyerah',
        'excellence3': 'Menyelesaikan pekerjaan dengan baik',
        'excellence4': 'Memiliki inisiatif tinggi',
    }
    for field_name, label in label_map.items():
        if field_name in form.fields:
            form.fields[field_name].label = label

    field_groups = {
        group_name: [form[field_name] for field_name in fields]
        for group_name, fields in PERSONAL_DEV_FIELDS.items()
    }

    return render(request, 'partials/gradebook/personal_dev_edit.html', {
        'formset': formset,
        'form': form,
        'instance': instance,
        'reportcard': reportcard,
        'field_groups': field_groups,
        'breadcrumb_extra': str(reportcard)
    })

@login_required
@role_required('Counselor', 'Leaders')
def pdev_del(request, pk):
    pdev = get_object_or_404(ReportcardPersonalDev, pk=pk)
    if request.method == 'POST':
        log_activity(request.user, pdev, 'delete', "Deleted a personal development data")
        pdev.delete()
        return redirect('pdev-table')

    # For a GET request, show the empty form
    # form = PelanggaranForm()
    context = {
        'pdev': pdev,
    }
    return render(request, 'partials/gradebook/grade_entry_delconf.html', context)

@login_required
def set_print_pdev_date(request, pk):
    return render(request, "partials/gradebook/print_date_modal.html", {
        "form": RPCPrintDate(initial={"date": timezone.localdate()}),
        "print_url": reverse("pdev-print", args=[pk]),  # ← check your real URL name
    })

@login_required
def print_pdev_pdf(request, pk):
    instance = get_object_or_404(
        ReportcardPersonalDev.objects.select_related(
            'reporcard__student__registration_data',
            'reporcard__period', 'reporcard__academic_year', 'reporcard__level',
        ),
        pk=pk
    )
    reportcard = instance.reporcard
    student = reportcard.student
    reg = student.registration_data
    user = request.user
    date = datetime.now().strftime("%d %B %Y, %H:%M")

    # get counselor teacher
    # remove / disable if it weighs on performance too much
    counselor = (Teacher.objects
                 .filter(user__groups__name="Counselor")
                 .select_related('user')
                 .distinct()
                 .first())




    student_class = ClassMember.objects.filter(
        student=student, is_active=True
    ).select_related('kelas').first()

    headmaster = HeadMaster.objects.first()
    homeroom_teacher = student_class.kelas.teacher if student_class else None

    buf = io.BytesIO()
    HEADER_GAP = 0.5 * cm
    F4 = (21.0 * cm, 33.0 * cm)
    page_width, page_height = F4
    header_height = get_pdf_header_height(page_width)

    form = RPCPrintDate(request.GET)
    set_date = form.cleaned_data["date"] if form.is_valid() else timezone.localdate()
    signing_date = f"{set_date.day} {INDONESIAN_MONTHS[set_date.month]} {set_date.year}"

    doc = SimpleDocTemplate(
        buf,
        pagesize=F4,
        topMargin=header_height + HEADER_GAP,
        bottomMargin=0.01*cm,
        # leftMargin=2.3*cm,
        # rightMargin=2.3*cm,
    )

    styles, table_style, reportc_table_style = get_pdf_styles()
    flowables = [Spacer(1, 0.0*cm)]
    flowables.append(Paragraph("LAPORAN KONSELING PESERTA DIDIK", styles['title']))
    # flowables.append(Paragraph(
    #     f"{reportcard.academic_year} / {reportcard.period.period_name}",
    #     styles['subtitle']
    # ))
    if not reportcard.period.period_name:
        term_label = "-"
    elif "Semester 1" in (reportcard.period.period_name or ""):
        term_label = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if reportcard.is_mid else "1<sup rise='2.5' size='7.5'>ST</sup> SEMESTER REPORT CARD"
    elif "Semester 2" in (reportcard.period.period_name or ""):
        term_label = "2<sup rise='2.5' size='7.5'>ND</sup> MID-SEMESTER REPORT CARD" if reportcard.is_mid else "2<sup rise='2.5' size='7.5'>ND</sup> SEMESTER REPORT CARD"
    else:
        term_label = reportcard.period.period_name
    # sub_title_text = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if reportcard.is_mid else "SEMESTER REPORT CARD"
    flowables.append(Paragraph(term_label, styles['title2']))
    flowables.append(Spacer(1, 0.2 * cm))

    acayear = int(reportcard.academic_year.year)

    # kalo ada teks ditukar dengan karakter kosong (jadi nanti yg keisi cuma '1' atau '2')
    period_number = ''.join(filter(str.isdigit, reportcard.period.period_name)) or reportcard.period.period_name

    # isian kata2 untuk header; disetor dalam sebuah array
    meta_data = [
        ['', 'Nama', ':', f"{reg.first_name or ''} {reg.middle_name or ''} {reg.last_name or ''}".strip(),
         'Kelas', ':', str(student_class.kelas.short_name) if student_class else '-'],
        ['', 'NIS', ':', student.id_number or '-',
         'Semester', ':', period_number],
        ['', 'NISN', ':', student.nisn or '-',
         'Tahun Ajaran', ':', f"{acayear}/{acayear + 1}"],
    ]
    # ORIGINAL VALUES IN CASE SOMETHING GOES WRONG
    # meta_table = Table(meta_data, colWidths=[1.8 * cm, 0.4 * cm, 6.3 * cm, 2.3 * cm, 0.4 * cm, 5.8 * cm])

    # isian array itu dimasukkin ke dlm tabel, sama konfigurasi jarak kiri-kanan antar kolom)
    meta_table = Table(meta_data, colWidths=[0.5 * cm, 3.5 * cm, 0.4 * cm, 6.3 * cm, 2.3 * cm, 0.4 * cm, 6.0 * cm])

    # styling tabel
    meta_table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        # ('FONTNAME', (3, 0), (3, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 1.7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
    ]))

    # append / catat ke flowables (kertas)
    flowables.append(meta_table)
    flowables.append(Spacer(0, 0.0 * cm))

    choice_labels = [label for val, label in PDRPT_CHOICES]
    label_map = {
        'care1': 'Menunjukkan kepedulian terhadap sesama', 'care2': 'Membantu teman yang membutuhkan',
        'care3': 'Peka terhadap lingkungan sekitar', 'respect1': 'Menghormati guru dan staff',
        'respect2': 'Menghargai pendapat orang lain', 'respect3': 'Bersikap sopan dalam berkomunikasi',
        'respect4': 'Menghormati perbedaan', 'responsibility1': 'Mengerjakan tugas tepat waktu',
        'responsibility2': 'Bertanggung jawab atas tindakannya', 'responsibility3': 'Menjaga kebersihan kelas',
        'responsibility4': 'Aktif dalam kegiatan kelas', 'excellence1': 'Berusaha memberikan yang terbaik',
        'excellence2': 'Tidak mudah menyerah', 'excellence3': 'Menyelesaikan pekerjaan dengan baik',
        'excellence4': 'Memiliki inisiatif tinggi',
    }

    indicator_style = ParagraphStyle(
        'IndicatorStyle', parent=styles['content'], fontSize=9,
    )

    desc_style = ParagraphStyle(
        'GroupDesc', parent=indicator_style, fontName='arial-narrow-italic', fontSize=9, alignment=TA_CENTER,
    )


    for group_name, field_names in PERSONAL_DEV_FIELDS.items():
        pdf_label_content = [[group_name]]
        label_table = Table(pdf_label_content, colWidths=[19.4 * cm])
        label_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow-italic'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('BACKGROUND', (0, 0), (-1, -1), colors.lightgrey),
            # ('TOPPADDING', (0, 0), (-1, -1), 0.1),
            # ('BOTTOMPADDING', (0, 0), (-1, -1), 0.5),
        ]))
        flowables.append(label_table)
        desc_text = PERSONAL_DEV_DESCRIPTIONS.get(group_name)
        if desc_text:
            desc_table = Table([[Paragraph(desc_text, desc_style)]], colWidths=[19.4 * cm])
            desc_table.setStyle(TableStyle([
                ('BOX', (0, 0), (-1, -1), 1, colors.black),
                ('TOPPADDING', (0, 0), (-1, -1), 2),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
            ]))
            flowables.append(desc_table)
        # flowables.append(Spacer(0, 0.0 * cm))

        # harus pake font lain, pake arial narrow nggak bisa
        checkmark = ParagraphStyle(
            'CheckStyle', fontName='Helvetica', fontSize=8, alignment=TA_CENTER,
        )

        table_data = [['Indikator'] + choice_labels]
        for field_name in field_names:
            value = getattr(instance, field_name)
            row = [Paragraph(label_map.get(field_name, field_name), indicator_style)]
            for choice_val, _ in PDRPT_CHOICES:
                row.append(Paragraph('✓' if value == choice_val else '', checkmark))
            table_data.append(row)

        col_widths = [11.9 * cm] + [2.5 * cm] * len(PDRPT_CHOICES)
        table = Table(table_data, colWidths=col_widths)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.transparent),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.black),
            ('FONTNAME', (0, 0), (-1, 0), 'arial-narrow'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.transparent, colors.transparent]),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('BOX', (0, 0), (-1, -1), 1, colors.black),
            ('TOPPADDING', (0, 0), (-1, -1), 1.7),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('ALIGN', (0, 1), (0, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ]))
        flowables.append(table)
        # flowables.append(Spacer(1, 0.3 * cm))


    page_decorator = partial(get_pdf_page_decorations, user=user, date=date)

    # Signatures
    sig_data = [
        ['Mengetahui,',f"Jakarta, {signing_date}"],
        ['Kepala Sekolah', 'Guru Bimbingan dan Konseling,'],
        ['', ''],
        ['', ''],
        [f"{headmaster.full_name if headmaster else '-'}", f"{counselor.fullname_wtitle if counselor else '-'}"],
    ]
    sig_table = Table(sig_data, colWidths=[9*cm, 9*cm], rowHeights=[16, 14, 12, 10, 30])
    sig_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('TOPPADDING', (0, -1), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (0, -1), (-1, -1), 'arial-narrow-bold')
    ]))
    # flowables.append(sig_table)
    # flowables.append(Spacer(1, 0.3*cm))
    center_style = ParagraphStyle(
        'CenterText', fontSize=9, fontName='arial-narrow',
        alignment=TA_CENTER,
    )
    # flowables.append(Paragraph("Mengetahui,", center_style))
    flowables.append(Spacer(1, 0.3 * cm))
    headmaster_sig_data = [
        ['Kepala Sekolah'],
        [''],
        # ['_________________________'],
        [f"{headmaster.full_name if headmaster else '-'}"]
    ]
    headmaster_sig_table = Table(headmaster_sig_data, colWidths=[9*cm], rowHeights=[16, 23, 30])
    headmaster_sig_table.hAlign = 'CENTER'
    headmaster_sig_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold')
    ]))

    # semua dikumpulin jadi 1 block
    signature_block = [
        sig_table,
        Spacer(1, 0.01 * cm),
        # Paragraph("Mengetahui,", center_style),
        # Spacer(1, 0.01 * cm),
        # headmaster_sig_table,
    ]
    flowables.append(KeepTogether(signature_block))

    # flowables.append(Paragraph(f"Kepala Sekolah — {headmaster.full_name if headmaster else '-'}", styles['label']))
    doc.build(flowables, onFirstPage=page_decorator, onLaterPages=page_decorator)
    buf.seek(0)

    filename = f"pd_{reg.first_name}_{reg.last_name}_{reportcard.period.period_name}.pdf"
    return FileResponse(buf, as_attachment=False, filename=filename)


@login_required
def grade_ledger(request):
    ay_id = request.GET.get('academic_year')
    period_id = request.GET.get('period')
    is_mid = request.GET.get('is_mid') in ('on', 'true', '1', 'True')
    level_id = request.GET.get('level')

    grade_qs = ReportcardGrade.objects.select_related('reportcard__student')
    if ay_id:
        grade_qs = grade_qs.filter(reportcard__academic_year_id=ay_id)
    if period_id:
        grade_qs = grade_qs.filter(reportcard__period_id=period_id)
    if is_mid:
        grade_qs = grade_qs.filter(reportcard__is_mid=True)
    if level_id:
        grade_qs = grade_qs.filter(reportcard__level_id=level_id)

    subjects = Subject.objects.filter(
        id__in=grade_qs.values('subject_id').distinct()
    ).order_by('id')

    students = Student.objects.filter(
        studentreportcard__reportcardgrade__in=grade_qs
    ).distinct().select_related('registration_data').order_by(
        'registration_data__first_name'
    )

    # one query, dict keyed by (student_id, subject_id)
    all_grades = {
        (g.reportcard.student_id, g.subject_id): g
        for g in grade_qs.select_related('reportcard')
    }

    rows = []
    for student in students:
        cells = []
        for subject in subjects:
            grade = all_grades.get((student.id, subject.id))
            cells.append({
                'final_score': grade.final_score if grade else '-',
                'final_grade': grade.final_grade if grade else '-',
            })
        rows.append({
            'student': student,
            'cells': cells,
        })

    # pass filter form context too
    academic_years = AcademicYear.objects.all().order_by('-year')
    periods = LearningPeriod.objects.filter(
        academic_year_id=ay_id,
        period_name__icontains='semester'
    ) if ay_id else LearningPeriod.objects.none()

    return render(request, 'partials/gradebook/grade_ledger_alt.html', {
        'subjects': subjects,
        'rows': rows,
        'academic_years': academic_years,
        'periods': periods,
        'sel_ay': ay_id,
        'sel_period': period_id,
        'sel_is_mid': is_mid,
    })

@login_required
def cpmp_create(request):
    if request.method == 'POST':
        form = CpmpCreateForm(request.POST, user=request.user)
        if form.is_valid():
            default_root, _ = CapaianPemelajaranLulusan.objects.get_or_create(text="-")

            lines = [
                line.strip()
                for line in form.cleaned_data['text'].splitlines()
                if line.strip()
            ]

            created = [
                CapaianPemelajaranMataPelajaran(
                    academic_year=form.cleaned_data['academic_year'],
                    level=form.cleaned_data['level'],
                    subject=form.cleaned_data['subject'],
                    # teacher=form.cleaned_data['teacher'],
                    cpl_root=default_root,
                    text=line,
                )
                for line in lines
            ]

            CapaianPemelajaranMataPelajaran.objects.bulk_create(created)

            for cpmp in created:
                log_activity(request.user, cpmp, 'add', "Created CPMP entry via frontend")

            messages.success(request, f"{len(created)} learning target(s) added successfully!")
            return redirect('cpmp-create')
    else:
        form = CpmpCreateForm(user=request.user)

    return render(request, 'partials/gradebook/cpmp_create.html', {'form': form})

@login_required
def get_subjects_cpmp(request):
    user = request.user
    teacher_id = request.GET.get('0-teacher') or request.GET.get('1-teacher') or request.GET.get('teacher')
    level_id = request.GET.get('0-level') or request.GET.get('1-level') or request.GET.get('level')
    selected_subject = request.GET.get('0-subject') or request.GET.get('1-subject') or request.GET.get('subject')
    is_activity = request.GET.get('is_activity')
    is_activity = bool(is_activity) and is_activity not in ('false', 'False', '0')
    # if teacher_id:
    #     subjects = Subject.objects.filter(
    #         course__teacher__id=teacher_id, is_activity=is_activity
    #     ).distinct()
    # # elif user.is_staff or user.is_superuser:
    # #     subjects = Subject.objects.filter(
    # #         course__teacher__id=teacher_id, course__level_id=level_id, is_activity=False
    # #     ).distinct()
    # else:
    #     subjects = Subject.objects.none()

    is_admin = user.is_staff or user.is_superuser
    logged_in_teacher = Teacher.objects.filter(user=user).first()

    if is_admin:
        subjects = Subject.objects.filter(is_activity=is_activity).distinct()
    elif logged_in_teacher:
        subjects = Subject.objects.filter(
            course__teacher=logged_in_teacher, course__level_id=level_id, is_activity=is_activity
        ).distinct()
    else:
        subjects = Subject.objects.none()

    context = {
        'subjects': subjects,
        'selected_subject': selected_subject
    }
    return render(request, "partials/gradebook/cpmp_partials/subject.html", context)


# @method_decorator(perm_required('gradebook.change_reportcardgrade'), name='dispatch')
class RPCCommentsForm(LoginRequiredMixin, SessionWizardView):
    template_name = "partials/gradebook/rp_comments.html"

    form_list = [
        ("0", GetRPCAcademicComments),
        ("1", RPCAcademicCommentsFormset),
    ]

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)
        if step == '0':
            kwargs['user'] = self.request.user
        return kwargs

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            data0 = self.get_cleaned_data_for_step('0')
            # kalo mau debug step 0 (mau cek parameter value yg didapet bener apa kgk) kasih breakpoint di line di bawah comment ini (if not data0:)
            if not data0:
                return initial

            course = data0.get('course')
            subject = data0.get('subject')
            academic_year = data0.get('academic_year')
            period = data0.get('period')
            level = data0.get('level')
            # is_mid = bool(data0.get('is_mid'))
            is_mid = data0.get('is_mid')
            # is_mid = False

            if not course or not subject:
                return initial

            # Only active members of the selected course
            member_student_ids = CourseMember.objects.filter(
                course=course, is_active=True
            ).values_list('student_id', flat=True)

            # Only students who already have a ReportcardGrade for this subject/period —
            # ungraded students simply don't appear

            grades = ReportcardGrade.objects.filter(
                subject=subject,
                reportcard__student_id__in=member_student_ids,
                reportcard__academic_year=academic_year,
                reportcard__period=period,
                # reportcard__is_mid=is_mid,
                reportcard__is_mid=False,
                reportcard__level=level,
            ).select_related('reportcard__student__registration_data')

            initial_list = []
            for grade in grades:
                student = grade.reportcard.student
                initial_list.append({
                    'student_id': student.id,
                    'reportcard_grade_id': grade.id,
                    'student_name': f"{student.id_number} - {student.registration_data.first_name} {student.registration_data.last_name}",
                    'final_score': grade.final_score,
                    'final_grade': grade.final_grade,
                    'teacher_notes': grade.teacher_notes or '',
                })

            return initial_list
        return initial

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)

        data0 = self.get_cleaned_data_for_step('0')
        if data0:
            context.update({
                'selected_academic_year': data0.get('academic_year'),
                'selected_period': data0.get('period'),
                'selected_level': data0.get('level'),
                'selected_teacher': data0.get('teacher'),
                'selected_subject': data0.get('subject'),
                'selected_course': data0.get('course'),
                'selected_is_mid': data0.get('is_mid'),
            })

        return context

    def done(self, form_list, **kwargs):
        formset = form_list[1]

        updated_count = 0
        with transaction.atomic():
            for form in formset:
                if form.is_valid() and form.cleaned_data:
                    data = form.cleaned_data
                    reportcard_grade_id = data.get('reportcard_grade_id')
                    if not reportcard_grade_id:
                        continue

                    ReportcardGrade.objects.filter(pk=reportcard_grade_id).update(
                        teacher_notes=data.get('teacher_notes')
                    )
                    updated_count += 1

        messages.success(self.request, f"Saved comments for {updated_count} student(s).")
        return redirect('rp-comment')

def get_subjects_rpc(request):
    user = request.user
    teacher_id = request.GET.get('0-teacher') or request.GET.get('1-teacher') or request.GET.get('teacher')
    level_id = request.GET.get('0-level') or request.GET.get('1-level') or request.GET.get('level')
    selected_subject = request.GET.get('0-subject') or request.GET.get('1-subject') or request.GET.get('subject')

    if teacher_id and level_id:
        subjects = Subject.objects.filter(
            course__teacher__id=teacher_id, course__level_id=level_id
        ).distinct()
    else:
        subjects = Subject.objects.none()
    context = {
        'subjects': subjects,
        'selected_subject': selected_subject
    }
    # template still reuses GE's
    return render(request, "partials/gradebook/gradeentry_partials/subject.html", context)

def get_courses_rpc(request):
    acayear_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')
    subject_id = request.GET.get('0-subject') or request.GET.get('subject')
    selected_course = request.GET.get('0-course') or request.GET.get('course')
    level_id = request.GET.get('0-level') or request.GET.get('level')
    teacher_id = request.GET.get('0-teacher') or request.GET.get('teacher')

    if subject_id and level_id and teacher_id:
        courses = Course.objects.filter(
            subject_id=subject_id, level_id=level_id, teacher_id=teacher_id
        )
        if acayear_id:
            courses = courses.filter(academic_year_id=acayear_id)
    else:
        courses = Course.objects.none()

    context = {
        'courses': courses,
        'selected_course': selected_course
    }
    return render(request, "partials/gradebook/gradeentry_partials/course.html", context)



@login_required
def teacher_notes_table(request):
    user = request.user
    teacher = Teacher.objects.filter(user=user).first()

    order_field, sort_by, sort_dir = get_sort_params(request, {
        'student':       'reportcard__student__registration_data__first_name',
        'subject':       'subject__subject_name',
        'academic_year': 'reportcard__academic_year__year',
        'period':        'reportcard__period__period_name',
        'final_grade':   'final_grade',
        'final_score':   'final_score',
    }, default_sort='student')

    notes = ReportcardGrade.objects.exclude(
        teacher_notes__isnull=True
    ).exclude(
        teacher_notes=""
    ).filter(subject__is_activity=False).select_related(
        'reportcard__student__registration_data',
        'reportcard__academic_year',
        'reportcard__period',
        'subject',
    )

    # restrict to notes the logged-in subject teacher actually wrote,
    # via their own Course -> Subject link, unless staff
    if teacher and not user.is_staff:
        notes = notes.filter(
            subject__course__teacher=teacher
        ).distinct()

    notes = apply_filters(notes, request, {
        'year':    'reportcard__academic_year_id',
        'period':  'reportcard__period_id',
        'subject': 'subject_id',
        'final_grade': 'final_grade'
    })

    search_query = request.GET.get('q', '')
    if search_query:
        notes = notes.filter(
            Q(reportcard__student__registration_data__first_name__icontains=search_query) |
            Q(reportcard__student__registration_data__last_name__icontains=search_query) |
            Q(reportcard__student__id_number__icontains=search_query)
        )

    notes = notes.order_by(order_field)

    pnation = Paginator(notes, 9)
    pnation_notes = pnation.get_page(request.GET.get('page'))



    return render(request, 'partials/gradebook/rp_comments_table.html', {
        'pnation_notes': pnation_notes,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'extra_filters': [
            {
                'label': 'Academic Year',
                'param': 'year',
                'options': AcademicYear.objects.all(),
                'selected': request.GET.get('year', ''),
            },
            {
                'label': 'Period',
                'param': 'period',
                'options': LearningPeriod.objects.filter(period_name__icontains='semester'),
                'selected': request.GET.get('period', ''),
            },
            {
                'label': 'Subject',
                'param': 'subject',
                'options': Subject.objects.filter(is_activity=False),
                'selected': request.GET.get('subject', ''),
            },
            {
                'label': 'Grade',
                'param': 'final_grade',
                'options': GRADE_CHOICES,
                'selected': request.GET.get('final_grade', ''),
                'is_choices': True,
            },
        ],
    })

@login_required
def teacher_notes_edit(request, pk):
    grade = get_object_or_404(
        ReportcardGrade.objects.select_related(
            'reportcard__student__registration_data',
            'reportcard__academic_year',
            'reportcard__period',
            'subject',
        ),
        pk=pk
    )

    student = grade.reportcard.student
    student_class = ClassMember.objects.filter(
        student=student, is_active=True
    ).select_related('kelas').first()

    TeacherNotesForm = modelform_factory(
        ReportcardGrade,
        fields=('teacher_notes',),
    )

    if request.method == 'POST':
        form = TeacherNotesForm(request.POST, instance=grade)
        if form.is_valid():
            form.save()
            log_activity(request.user, grade, 'change', "Updated subject teacher notes")
            messages.success(request, "Teacher notes updated successfully!")
            next_url = request.POST.get('next') or request.GET.get('next')
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect('teacher-notes-table')
    else:
        form = TeacherNotesForm(instance=grade)

    return render(request, 'partials/gradebook/rp_comments_edit.html', {
        'form': form,
        'grade': grade,
        'student': student,
        'student_class': student_class,
        'breadcrumb_extra': str(student)
    })

@login_required
def teacher_notes_del(request, pk):
    src = get_object_or_404(ReportcardGrade, pk=pk)
    if request.method == 'POST':
        src.teacher_notes = None
        src.save()
        return redirect('teacher-notes-table')

    # For a GET request, show the empty form
    # form = PelanggaranForm()
    context = {
        'src': src,
    }
    return render(request, 'partials/gradebook/grade_entry_delconf.html', context)

def get_course_ledger(request):
    """
    Cascade endpoint for AssignmentLedgerForm: teacher -> course.
    course is a RadioSelect field, so this builds raw radio-input HTML
    (same approach as get_period_ledger) instead of reusing course.html,
    which only outputs bare <option> tags -- invalid, and invisible,
    outside a <select>.
    """
    teacher_id = request.GET.get('teacher')
    selected_course = request.GET.get('course')
    courses = Course.objects.filter(
        teacher_id=teacher_id, is_activity=False
    ).select_related('subject') if teacher_id else Course.objects.none()

    html = ''
    for c in courses:
        checked = 'checked' if selected_course == str(c.id) else ''
        html += f'''
        <div class="form-check">
            <input class="form-check-input" type="radio" name="course"
                   id="id_course_{c.id}" value="{c.id}" {checked}>
            <label class="form-check-label" for="id_course_{c.id}">
                {c}
            </label>
        </div>'''

    return HttpResponse(html)


class RoundedAverageField(ComputationField):
    name = "avg__score"
    verbose_name = "Average"
    calculation_field = "score"
    calculation_method = Avg          # plain, unmodified Avg — no SQL touched
    is_summable = False

    def resolve(self, prepared_results, required_computation_results, current_pk, current_row=None):
        value = super().resolve(prepared_results, required_computation_results, current_pk, current_row)
        return round(value, 2) if value else value

class AssignmentGradeLedger(LoginRequiredMixin, ReportView):
    template_name = "partials/gradebook/report_assignment.html"
    report_title = "Assignment Ledger"
    report_model = AssignmentDetail
    report_generator_class = AssignmentLedgerGenerator   # <-- new
    form_class = AssignmentLedgerForm
    group_by = "student"

    def full_name(self, obj, data):
        return f"{obj.get('registration_data__first_name', '')} {obj.get('registration_data__last_name', '')}".strip()
    full_name.verbose_name = "Peserta Didik"

    def nis(self, obj, data):
        return obj.get('id_number')
    nis.verbose_name = "NIS"

    def resolve(self, prepared_results, required_computation_results, current_pk, current_row=None):
        value = super().resolve(prepared_results, required_computation_results, current_pk, current_row)
        return round(value, 2) if value else value

    # sediain header yg mau ditampilin apa aja
    columns = [
        "nis",
        "full_name",                                    # <-- replaces the two name fields
        # ComputationField.create(Avg, "score", verbose_name="Average", is_summable=False),
        # RoundedAverageField
    ]

    # def full_name(self, obj, data):
    #     return f"{obj.get('registration_data__first_name', '')} {obj.get('registration_data__last_name', '')}".strip()
    # full_name.verbose_name = "Student Name"

    crosstab_field = "assignment_head"
    crosstab_columns = [AssignmentScoreField]
    crosstab_compute_remainder = False

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_crosstab_ids(self):
        course_id = self.request.GET.get('course')
        teacher_id = self.request.GET.get('teacher')

        if not course_id:
            return [a.pk for a in AssignmentHead.objects.order_by('date')[:5]]

        qs = AssignmentHead.objects.filter(course_id=course_id)

        if teacher_id:
            qs = qs.filter(course__teacher_id=teacher_id)

        assignment_ids = qs.values_list('id', flat=True).distinct().order_by('date')

        return list(assignment_ids)

    def get_crosstab_compute_remainder(self):
        return False

    export_actions = ["export_pdf"]

    def export_pdf(self, report_data):
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = 'inline; filename="assignment_grade_report.pdf"'

        buffer = io.BytesIO()
        HEADER_GAP = 0.5 * cm
        page_width, page_height = landscape(GOV_LEGAL)
        header_height = get_pdf_header_height(page_width)
        doc = SimpleDocTemplate(
            buffer,
            pagesize=landscape(GOV_LEGAL),
            topMargin=header_height + HEADER_GAP,
            bottomMargin=2 * cm,
            leftMargin=2.3 * cm,
            rightMargin=2.3 * cm,
        )
        elements = []

        styles, table_style, reportc_table_style = get_pdf_styles()

        columns = report_data['columns']
        headers = [col['verbose_name'] for col in columns]
        table_data = [headers]

        for record in report_data['data']:
            row = [str(record.get(col['name'], "-")) for col in columns]
            table_data.append(row)

        table = Table(table_data)
        table.setStyle(table_style)
        course_id = self.request.GET.get('course')
        teacher_id = self.request.GET.get('teacher')
        # subject_id = self.request.GET.get('subject')
        # level_id = self.request.GET.get('level')

        qs = AssignmentHead.objects.filter(course_id=course_id)

        if teacher_id:
            qs = qs.filter(course__teacher_id=teacher_id)

        student_id = self.request.GET.get('student')

        course = get_object_or_404(Course, pk=course_id) if course_id else None
        student = get_object_or_404(Student, pk=student_id) if student_id else None
        teacher = get_object_or_404(Teacher, pk=teacher_id) if teacher_id else None
        subject = course.subject if course else None
        level = course.level if course else None
        reg = student.registration_data if student else None

        acayear = int(course.academic_year.year) if course else None

        elements.append(Paragraph("Assignment Ledger", styles['title']))
        elements.append(Spacer(1, 0.3 * cm))
        meta_data = [
            ['Tahun Ajaran', ':', f"{acayear}/{acayear + 1}" if acayear else '-'],
            ['Level', ':', level.short_name],
            ['Subject', ':', subject],
            ['Teacher', ':', teacher]
        ]
        meta_table = Table(meta_data, colWidths=[2.5 * cm, 0.4 * cm, 6.3 * cm])
        # meta_table.hAlign = "LEFT"
        meta_table.setStyle(TableStyle([
            # ('BOX', (0, 0), (-1, -1), 1, colors.black),
            # ('FONTNAME', (0, 0), (0, -1), 'arial-narrow'),
            # ('FONTNAME', (3, 0), (3, -1), 'arial-narrow'),
            ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        elements.append(meta_table)
        elements.append(Spacer(0, 0.3 * cm))
        elements.append(table)

        doc.build(elements, onFirstPage=get_pdf_header, onLaterPages=get_pdf_header)

        pdf = buffer.getvalue()
        buffer.close()
        response.write(pdf)
        return response

    export_pdf.title = ("Export PDF")
    export_pdf.icon = "fa fa-file-pdf-o"
    export_pdf.css_class = "btn btn-primary"

    def export_csv(self, report_data):
        return super().export_csv(report_data)

    export_csv.title = ("Export Grades to CSV")
    export_csv.css_class = "btn btn-success"

    filters = [
        "student__id_number",
        "student__registration_data__first_name",
        "student__registration_data__last_name",
    ]

class CourseGroupByGenerator(ReportGenerator):
    def get_database_columns(self):
        # pull course-relative fields into the row alongside Course's own concrete fields
        return super().get_database_columns() + [
            # "subject__short_name",
            "teacher__first_name",
            "teacher__last_name",
        ]


class AssignmentCategoryCountField(ComputationField):
    name = "gradedcount"
    calculation_field = "id"
    calculation_method = Count
    verbose_name = "Graded"
    is_summable = False  # lets the "Total" column add up counts across categories

    @classmethod
    def get_crosstab_field_verbose_name(cls, model, id):
        assignment_type = AssignmentType.objects.filter(pk=id).first()
        return assignment_type.short_name if assignment_type else "N/A"


@method_decorator(role_required('Teachers', 'Leaders'), name='dispatch')
class HomeroomAssignmentMonitor(LoginRequiredMixin, ReportView):
    template_name = "partials/gradebook/hr_monitor.html"
    report_title = "Assignment Grading Monitor"
    report_model = AssignmentHead
    report_generator_class = CourseGroupByGenerator
    form_class = HomeroomAssignmentMonitorForm
    # group_by_custom_querysets = [AssignmentHead.objects.all()]  # placeholder, only satisfies the class-time check
    # group_by_custom_querysets_column_verbose_name = ""

    def subject_name(self, obj, data):
        return obj.get('subject__short_name')
    subject_name.verbose_name = "Subject"

    def course_name(self, obj, data):
        return obj.get('short_name') or obj.get('name')
    course_name.verbose_name = "Course"

    def teacher_name(self, obj, data):
        return f"{obj.get('teacher__first_name', '')} {obj.get('teacher__last_name', '')}".strip()
    teacher_name.verbose_name = "Teacher"

    # group_by_custom_querysets_column_verbose_name = "Subject"

    def get_group_by_custom_querysets(self):
        # self._subjects = list(Subject.objects.all())
        # return [AssignmentHead.objects.filter(course__subject_id=s.id) for s in self._subjects]
        # self._subjects = list(Subject.objects.all())
        self._courses = list(Course.objects.all())
        # return [AssignmentHead.objects.filter(course__subject_id=s.id) for s in self._subjects]
        return [AssignmentHead.objects.filter(course_id=c.id) for c in self._courses]

    def format_row(self, row_obj):
        course = self._courses[row_obj["__index__"]]
        # row_obj["__index__"] = course
        row_obj["course_name"] = course.short_name or course.name or "-"
        row_obj["subject_name"] = course.subject.short_name or course.subject.subject_name if course.subject else "-"
        row_obj["teacher_name"] = (
            f"{course.teacher.first_name} {course.teacher.last_name}".strip()
            if course.teacher else "-"
        )
        return row_obj

    columns = [
        "teacher_name",
        # "__index__",
        "subject_name",
        "course_name",
    ]

    crosstab_field = "assignment"
    crosstab_columns = [AssignmentCategoryCountField]
    crosstab_compute_remainder = True
    crosstab_ids = [x['id'] for x in Course.objects.values('id')]




    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        # if user.is_staff:
        return qs

        # teacher = Teacher.objects.filter(user=user).first()
        # homeroom_class = Class.objects.filter(teacher=teacher).first() if teacher else None
        # if not homeroom_class:
        #     return qs.none()
        #
        # return qs.filter(
        #     course__coursemember__student__classmember__kelas=homeroom_class,
        #     course__coursemember__student__classmember__is_active=True,
        #     course__coursemember__is_active=True,
        # ).distinct()

    def get_crosstab_ids(self):
        # always show all 4 categories as columns, even at 0 — the gaps are the point
        academic_year_id = self.request.GET.get('academic_year')
        level_id = self.request.GET.get('level')
        period_id = self.request.GET.get('period')

        if not academic_year_id:
            return [a.pk for a in AssignmentType.objects.order_by('id')[:5]]

        qs = AssignmentHead.objects.filter(
            course__academic_year_id=academic_year_id,
            course__is_activity=False,
        )
        if level_id:
            qs = qs.filter(course__level_id=level_id)
        if period_id:
            period = LearningPeriod.objects.filter(pk=period_id).first()
            if period:
                qs = qs.filter(date__range=(period.date_start, period.date_end))

        assignment_ids = qs.values_list('assignment_id', flat=True).distinct().order_by('assignment_id')
        return list(assignment_ids)

    def get_crosstab_compute_remainder(self):
        return True

    def filter_results(self, data, for_print=False):
        field_name = AssignmentCategoryCountField.name

        for row in data:
            for key, val in list(row.items()):
                if field_name in key and "__crosstab__" in key and val is not None:
                    row[key] = f"{val} kg"

        return data

    # group_by = "id"
    #
    # # 3. Kolom dinamis dibentuk berdasarkan Produk yang ada di dalam transaksi klien
    # crosstab_field = "course__subject"
    #
    # # 4. Filter tanggal diarahkan ke field date yang ada di tabel transaksi
    # date_field = "date"
    #
    # # 5. Operasi hitung pada titik temu baris & kolom (menggunakan relasi transaksi)
    # crosstab_columns = [
    #     ComputationField.create(
    #         method=Count,
    #         field="assignment_type",
    #         verbose_name=("Total")
    #     ),
    # ]
    #
    # # 6. Susunan kolom akhir pada tabel HTML
    # columns = [
    #     "name",  # Kolom 1: Nama Klien (diambil dari model Client)
    #     "__crosstab__",  # Kolom Tengah: Produk A, Produk B, dst (Dinamis)
    #
    #     # Kolom Terakhir: Total keseluruhan belanja per klien di ujung kanan
    # #     ComputationField.create(
    # #         method=Sum,
    # #         field="transactions__value",
    # #         verbose_name=_("Total Penjualan")
    # #     ),
    # ]

    export_actions = ["export_pdf"]

    def export_pdf(self, report_data):
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = 'inline; filename="assignment_monitor.pdf"'

        buffer = io.BytesIO()
        HEADER_GAP = 0.5 * cm
        page_width, page_height = GOV_LEGAL
        header_height = get_pdf_header_height(page_width)
        doc = SimpleDocTemplate(
            buffer, pagesize=GOV_LEGAL,
            topMargin=header_height + HEADER_GAP, bottomMargin=2 * cm,
            leftMargin=2.3 * cm, rightMargin=2.3 * cm,
        )
        styles, table_style, _ = get_pdf_styles()

        columns = report_data['columns']
        table_data = [[col['verbose_name'] for col in columns]]
        for record in report_data['data']:
            table_data.append([str(record.get(col['name'], "-")) for col in columns])

        table = Table(table_data)
        table.setStyle(table_style)

        elements = [
            Paragraph("Assignment Grading Monitor", styles['title']),
            Spacer(1, 0.3 * cm),
            table,
        ]
        doc.build(elements, onFirstPage=get_pdf_header, onLaterPages=get_pdf_header)

        pdf = buffer.getvalue()
        buffer.close()
        response.write(pdf)
        return response

    export_pdf.title = "Export PDF"
    export_pdf.icon = "fa fa-file-pdf-o"
    export_pdf.css_class = "btn btn-primary"

    def export_csv(self, report_data):
        return super().export_csv(report_data)

    export_csv.title = "Export to CSV"
    export_csv.css_class = "btn btn-success"

    filters = [
        "course__short_name",
        "course__name",
        "course__subject__subject_name",
    ]

# @login_required
def set_print_rpc_date(request, pk):
    form = RPCPrintDate(initial={"date": timezone.localdate()})
    return render(request, "partials/gradebook/assignment_avg_partials/rpc_print/rpc_set_print_date.html",
                  {"form": form, "pk": pk})
                  
                  
@method_decorator(role_required('Teachers', 'Leaders'), name='dispatch')
class ReportCardAchForm(LoginRequiredMixin, SessionWizardView):
    template_name = "partials/gradebook/report_card_ach.html"

    form_list = [
        ("0", ReportCardAchSearch),
        ("1", StudentListFormSet),
    ]

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)
        if step == '0':
            kwargs['user'] = self.request.user
        return kwargs

    def _get_homeroom_class(self):
        user = self.request.user
        return Class.objects.filter(teacher__user=user).first()

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            data0 = self.get_cleaned_data_for_step('0')
            if not data0:
                return initial

            # all classmember__ filters in ONE filter() -> same class row
            students = Student.objects.filter(
                is_active=True,
                classmember__is_active=True,
                classmember__kelas=data0['kelas'],
                classmember__kelas__academic_year=data0['academic_year'],
                classmember__kelas__level=data0['level'],
            ).distinct().order_by('registration_data__first_name', 'registration_data__last_name')

            # {student_id: number of achievements}. A student with a report card but no achievement gets 0,
            # a student without a report card is not in the dict at all
            n_achievements = dict(
                StudentReportcard.objects.filter(
                    academic_year=data0['academic_year'],
                    period=data0['period'],
                    level=data0['level'],
                    is_mid=data0['is_mid'],
                ).values('student_id')
                .annotate(n=Count('studentreportextra', filter=Q(studentreportextra__extra_type='P')))
                .values_list('student_id', 'n')
            )

            initial_list = []
            for student in students:
                initial_list.append({
                    'student': student.id,
                    'has_reportcard': student.id in n_achievements,
                    'n_achievements': n_achievements.get(student.id, 0),
                    'is_active': True,
                })
            return initial_list

        return initial

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)
        data0 = self.get_cleaned_data_for_step('0')
        if self.steps.current == '1' and data0:
            context.update({
                'selected_academic_year': data0['academic_year'],
                'selected_period': data0['period'],
                'selected_is_mid': data0['is_mid'],
                'selected_level': data0['level'],
                'selected_kelas': data0['kelas'],
            })
        return context

    def done(self, form_list, **kwargs):
        # the achievements are saved per student by student_achievement_grading, nothing left to save here
        return redirect('report-card-ach')
        

@login_required
@role_required('Teachers', 'Leaders')
def student_achievement_grading(request, pk):
    student = get_object_or_404(Student.objects.select_related('registration_data'), pk=pk)

    # NAMA KEY HARUS SAMA: class ReportCardAchForm -> key wizard_report_card_ach_form
    wizard_data = request.session.get('wizard_report_card_ach_form', {})
    step_data = wizard_data.get('step_data', {}).get('0', {})

    def get_id(field):     # session stores values as lists: {'0-level': ['3']}
        val = step_data.get(f'0-{field}')
        return val[0] if isinstance(val, list) and val else val

    academic_year = AcademicYear.objects.filter(pk=get_id('academic_year')).first()
    period = LearningPeriod.objects.filter(pk=get_id('period')).first()
    level = GradeLevel.objects.filter(pk=get_id('level')).first()
    is_mid = bool(get_id('is_mid'))     # an unchecked checkbox is not sent at all -> None -> False

    # a homeroom teacher's class field is disabled, and browsers don't send disabled fields:
    # it's never in the session, so look it up the same way the step 0 form does
    kelas = None
    if not (request.user.is_staff or request.user.is_superuser):
        kelas = Class.objects.filter(teacher__user=request.user).order_by('-academic_year__year').first()
    if kelas is None:
        kelas = Class.objects.filter(pk=get_id('kelas')).first()

    if not (academic_year and period and level and kelas):
        messages.warning(request, "Please choose the academic year, period, level and class first.")
        return redirect('report-card-ach')

    # the student must be in the selection (stops grading other students by editing the URL)
    in_selection = ClassMember.objects.filter(
        student=student, is_active=True, kelas=kelas,
        kelas__academic_year=academic_year, kelas__level=level,
    ).exists()
    if not in_selection:
        raise Http404("This student is not in the selected academic year / level / class.")

    back_url = f"{reverse('report-card-ach')}?step=1"      # the student list

    reportcard = StudentReportcard.objects.filter(
        student=student, academic_year=academic_year, period=period, level=level, is_mid=is_mid).first()
    if reportcard is None:
        messages.warning(request, f"{student.registration_data.first_name} has no report card for that term yet. Save the grades first.")
        return HttpResponseRedirect(back_url)

    achievements = StudentReportExtra.objects.filter(reportcard=reportcard, extra_type='P').order_by('id')

    if request.method == 'POST':
        save_achievements(request, reportcard)
        messages.success(request, f"Saved achievements for {student.registration_data.first_name}.")
        return HttpResponseRedirect(back_url)

    return render(request, 'partials/gradebook/report_card_ach_grading.html', {
        'student': student,
        'academic_year': academic_year,
        'period': period,
        'is_mid': is_mid,
        'level': level,
        'kelas': kelas,
        'achievements': achievements,
        'back_url': back_url,
    })


@login_required
def achievement_row(request):
    """HTMX: one empty row, added to the bottom of the table by the + button"""
    return render(request, 'partials/gradebook/achievement_partials/row.html')


@login_required
def midterm_reportcard_pdf(request, pk):
    parent_head = get_object_or_404(StudentReportcard, pk=pk)
    current_course = parent_head.course
    cpmp_lines = [target.text for target in parent_head.cpmp_target.all()]
    cpmp_trg = "<br/>".join(f"{line}" for line in cpmp_lines) if cpmp_lines else "-"

    user = request.user
    date = datetime.now().strftime("%d %B %Y, %H:%M")



    active_members = CourseMember.objects.filter(course=current_course, is_active=True)
    for member in active_members:
        AssignmentDetail.objects.get_or_create(
            assignment_head=parent_head,
            student=member.student,
            defaults={'score': 0, 'is_active': True}
        )

    queryset = AssignmentDetail.objects.filter(
        assignment_head=parent_head
    ).order_by('student__id').select_related('student__registration_data')

    buf = io.BytesIO()
    page_width, page_height = GOV_LEGAL
    header_height = get_pdf_header_height(page_width)
    doc = SimpleDocTemplate(
        buf,
        pagesize=GOV_LEGAL,
        topMargin=header_height + 0.5*cm,
        bottomMargin=2*cm,
        leftMargin=2.3*cm,
        rightMargin=2.3*cm,
    )

    styles, table_style, reportc_table_style = get_pdf_styles()

    cell_style = ParagraphStyle(
        'CellText', parent=styles['label'],
        fontSize=8, fontName='arial-narrow', leading=10,
    )

    flowables = []
    flowables.append(Paragraph("Laporan Penilaian Ujian Siswa", styles['title']))
    # flowables.append(Paragraph(
    #     f"{reportcard.academic_year} / {reportcard.period.period_name}",
    #     styles['subtitle']
    # ))
    flowables.append(Spacer(1, 1*cm))

    meta_data = [
        ['Mata Pelajaran', ':', str(parent_head.course.subject or '-')],
        ['Nama Guru', ':', str(parent_head.course.teacher or '-')],
        ['Kelas', ':', str(parent_head.course or '-')],
        ['Topik',       ':', str(parent_head.topic or '-')],
        ['Tanggal',        ':', str(parent_head.date or '-')],
        ['Nilai Max',   ':', str(parent_head.max_score)],
        ['Tipe Tugas',  ':', str(parent_head.assignment.name)],
        ['Tujuan Pembelajaran', ':', Paragraph(cpmp_trg)],
    ]
    meta_table = Table(meta_data, colWidths=[4*cm, 0.5*cm, 10*cm])
    meta_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (0, -1), 'arial-narrow'),
        ('FONTNAME', (2, 0), (2, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    flowables.append(meta_table)
    flowables.append(Spacer(1, 0.5*cm))

    table_data = [['No', 'NIS', 'Peserta Didik', 'Nilai', 'Status', 'Keterangan']]
    for i, detail in enumerate(queryset, start=1):
        student = detail.student
        reg = student.registration_data
        full_name = f"{reg.first_name or ''} {reg.last_name or ''}".strip()
        table_data.append([
            str(i), student.id_number, full_name, str(detail.score),
            'Active' if detail.is_active else 'Inactive',
            Paragraph(detail.na_reason or '-', cell_style)
        ])

    grade_table = Table(table_data, colWidths=[1*cm, 3*cm, 5*cm, 2*cm, 2*cm, 4*cm])
    grade_table.setStyle(TableStyle([
        *table_style.getCommands(),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (3, 1), (4, -1), 'CENTER'),
        *[
            ('BACKGROUND', (0, i+1), (-1, i+1), colors.transparent) # <---- keep this just incase they want this to be differentiated
            for i, detail in enumerate(queryset)
            if not detail.is_active
        ],
    ]))

    flowables.append(grade_table)
    # flowables.append(Spacer(1, 15.0 * cm))

    page_decorator = partial(get_pdf_page_decorations, user=user, date=date)
    doc.build(flowables, onFirstPage=page_decorator, onLaterPages=page_decorator)
    buf.seek(0)

    filename = f"grade_entry_{current_course.short_name}_{parent_head.date}.pdf"
    return FileResponse(buf, as_attachment=False, filename=filename)


# DISCLAIMER: nggak cuma buat mid doang sih ini, final juga
@login_required
@role_required('Admission', 'Leaders')
def print_midterm_report(request, pk):
    reportcard = get_object_or_404(
        StudentReportcard.objects.select_related(
            'student__registration_data', 'academic_year', 'period', 'level'
        ),
        pk=pk
    )
    user = request.user
    student = reportcard.student
    reg = student.registration_data
    show_notes = not reportcard.is_mid
    date = datetime.now().strftime("%d %B %Y, %H:%M")

    terms = LearningPeriod.objects.filter(
        academic_year=reportcard.academic_year,
        date_start__lte=reportcard.period.date_end,
        date_end__gte=reportcard.period.date_start,
        period_name__icontains='term'
    ).order_by('date_start')

    term_period = terms.first() if reportcard.is_mid else terms.last()
    term_period = term_period or reportcard.period

    student_class = ClassMember.objects.filter(
        student=student, is_active=True
    ).select_related('kelas').first()
    

    form = RPCPrintDate(request.GET)
    set_date = form.cleaned_data["date"] if form.is_valid() else timezone.localdate()
    signing_date = f"{set_date.day} {INDONESIAN_MONTHS[set_date.month]} {set_date.year}"

    # A. SIKAP — same pattern as rb_pdf
    behaviour_session = ReportcardBehaviour.objects.filter(
        academic_year=reportcard.academic_year,
        period=reportcard.period,
        is_mid=reportcard.is_mid,
        level=reportcard.level,
    ).first()

    behaviour_reports = StudentBehaviourReport.objects.filter(
        student=student,
        behaviour=behaviour_session,
    ).select_related('rubric') if behaviour_session else StudentBehaviourReport.objects.none()

    spiritual = behaviour_reports.filter(rubric__type='Spiritual').first()
    social = behaviour_reports.filter(rubric__type='Social').first()

    # print_order = ReportCardOrder.objects.all()

    # B. PENGETAHUAN DAN KETERAMPILAN — reiterate from ReportcardGrade (child of StudentReportcard)
    order_subq = ReportCardOrder.objects.filter(
        level=reportcard.level,
        subject=OuterRef('subject')
    ).values('order')[:1]

    grades = ReportcardGrade.objects.filter(
        reportcard=reportcard
    ).exclude(
        subject__is_activity=True
    ).select_related('subject').annotate(
        print_order=Subquery(order_subq)
    ).order_by(F('print_order').asc(nulls_last=True), 'subject__subject_name')
    #OLD
    # grades = ReportcardGrade.objects.filter(
    #     reportcard=reportcard
    # ).exclude(
    #     subject__is_activity=True).select_related('subject')
    # ).order_by('print_order__order').select_related('subject')

    # C. EXTRAKURIKULER — via StudentReportExtra, reversed through reportcard
    # OLD
    # activity_courses = CourseMember.objects.filter(
    #     student=student, is_active=True, course__subject__is_activity=True
    # ).select_related('course', 'course__subject')

    activity_courses = ReportcardGrade.objects.filter(
        reportcard=reportcard,
        subject__is_activity=True
    ).select_related('subject').order_by('subject__subject_name')

    # PROPER QUERY
#     activity_courses = StudentReportExtra.objects.filter(
#     reportcard=reportcard, extra_type='EK'
# ).select_related('reportcard')

    extra_scores = list(StudentReportExtra.objects.filter(
        reportcard=reportcard, extra_type='EK'
    ))

    # OLD
    # extracurricular_rows = []
    # for i, member in enumerate(activity_courses):
    #     matching_extra = extra_scores[i] if i < len(extra_scores) else None
    #     extracurricular_rows.append({
    #         'course_name': member.course.name,
    #         'score': matching_extra.extra_score if matching_extra else '-',
    #         'grade': matching_extra.extra_description if matching_extra else '-',
    #     })

    # D. PENGEMBANGAN DIRI — leave commented for now
    # personal_dev = StudentReportExtra.objects.filter(reportcard=reportcard, extra_type='PD')

    # E. PRESTASI — leave commented for now
    prestasi = StudentReportExtra.objects.filter(reportcard=reportcard, extra_type='P')

    # F. KETIDAKHADIRAN — StudentAttendance, filtered by student + period date range
    attendance = StudentAttendance.objects.filter(
        student=student,
        attendance_date__gte=reportcard.period.date_start,
        attendance_date__lte=reportcard.period.date_end,
        # attendance_date__gte=term_period.date_start,
        # attendance_date__lte=term_period.date_end,
    )
    attendance_summary = {
        'S': attendance.filter(attendance_type='S').count(),
        'P': attendance.filter(attendance_type='P').count(),
        'A': attendance.filter(attendance_type='A').count(),
    }

    # G. CATATAN WALI KELAS
    ht_comment = reportcard.ht_comment

    # Signatures — HeadMaster, take the first
    headmaster = HeadMaster.objects.first()
    homeroom_teacher = student_class.kelas.teacher if student_class else None

    # ─── PDF SETUP ──────────────────────────────────────────
    HEADER_GAP = 0.5 * cm
    F4 = (21.0 * cm, 33.0 * cm)
    page_width, page_height = F4
    header_height = get_pdf_header_height(page_width)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=F4,
        topMargin=header_height + HEADER_GAP,
        bottomMargin=1.5*cm,
        # leftMargin=2.3*cm,
        # rightMargin=2.3*cm,
    )

    styles, table_style, reportc_table_style = get_pdf_styles()
    flowables = [Spacer(1, 0.0*cm)]

    title_text = "LAPORAN HASIL BELAJAR PESERTA DIDIK"
    if not reportcard.period.period_name:
        term_label = "-"
    elif "Semester 1" in (reportcard.period.period_name or ""):
        term_label = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if reportcard.is_mid else "1<sup rise='2.5' size='7.5'>ST</sup> SEMESTER REPORT CARD"
    elif "Semester 2" in (reportcard.period.period_name or ""):
        term_label = "2<sup rise='2.5' size='7.5'>ND</sup> MID-SEMESTER REPORT CARD" if reportcard.is_mid else "2<sup rise='2.5' size='7.5'>ND</sup> SEMESTER REPORT CARD"
    else:
        term_label = reportcard.period.period_name
    # sub_title_text = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if reportcard.is_mid else "SEMESTER REPORT CARD"
    flowables.append(Paragraph(title_text, styles['title']))
    # flowables.append(Paragraph(sub_title_text, styles['title2']))
    flowables.append(Paragraph(term_label, styles['title2']))
    flowables.append(Spacer(1, 0.2*cm))

    # convert ke integer biar bisa +1 di dalam array teksnya dibawah
    acayear = int(reportcard.academic_year.year)

    # kalo ada teks ditukar dengan karakter kosong (jadi nanti yg keisi cuma '1' atau '2')
    period_number = ''.join(filter(str.isdigit, reportcard.period.period_name)) or reportcard.period.period_name

    # isian kata2 untuk header; disetor dalam sebuah array
    meta_data = [
        ['', 'Nama', ':', f"{reg.first_name or ''} {reg.middle_name or ''} {reg.last_name or ''}".strip(),
         'Kelas', ':', str(student_class.kelas.short_name) if student_class else '-'],
        ['', 'NIS', ':', student.id_number or '-',
         # 'Semester', ':', reportcard.period.period_name],
         'Semester', ':', period_number],
        ['', 'NISN', ':', student.nisn or '-',
         'Tahun Ajaran', ':', f"{acayear}/{acayear + 1}"],
    ]
    #ORIGINAL VALUES IN CASE SOMETHING GOES WRONG
    # meta_table = Table(meta_data, colWidths=[1.8 * cm, 0.4 * cm, 6.3 * cm, 2.3 * cm, 0.4 * cm, 5.8 * cm])

    # isian array itu dimasukkin ke dlm tabel, sama konfigurasi jarak kiri-kanan antar kolom)
    meta_table = Table(meta_data, colWidths=[0.5 * cm, 3.5 * cm, 0.4 * cm, 6.3 * cm, 2.3 * cm, 0.4 * cm, 6.0 * cm])

    # styling tabel
    meta_table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        # ('FONTNAME', (3, 0), (3, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 1.7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
    ]))

    # append / catat ke flowables (kertas)
    flowables.append(meta_table)

    # spacing antar konten dibawah
    flowables.append(Spacer(0, 0.0 * cm))

    # A. SIKAP
    # flowables.append(Paragraph("A. SIKAP SPIRITUAL DAN SOSIAL", styles['group']))
    # sikap_data = [['No', 'Sikap', 'Predikat', 'Keterangan']]
    # sikap_data.append(['1', 'Sikap Spiritual', spiritual.grade if spiritual else '-', Paragraph(spiritual.description or '-') if spiritual else '-'])
    # sikap_data.append(['2', 'Sosial', social.grade if social else '-', Paragraph(social.description or '-') if social else '-'])
    # sikap_table = Table(sikap_data, colWidths=[1*cm, 4*cm, 2*cm, 9*cm])
    # sikap_table.setStyle(table_style)
    # flowables.append(sikap_table)
    # flowables.append(Spacer(1, 0.4*cm))

    # # B. PENGETAHUAN DAN KETERAMPILAN
    # show_notes = not reportcard.is_mid
    # if show_notes:
    #     flowables.append(Paragraph("A. INTRAKURIKULER", styles['group']))
    # else:
    #     flowables.append(Paragraph("A. INTRAKURIKULER", styles['group']))

    #OLD, SPACING NOT SYNCED WITH TABLES
    # flowables.append(Paragraph("A. INTRAKURIKULER", styles['group']))
    #NEW ONE USES THE "TABLE" STYLING DEFINED FROM WAY ABOVE THIS FILE TO MATCH THE SPACING WITH THE TABLES (section_header() is the func)

    int_header = section_header("A. INTRAKURIKULER")
    flowables.append(int_header)


    if show_notes:
        grade_data = [['No', 'Mata Pelajaran', 'NMK', 'Nilai', 'Catatan Kompetensi']]
    else:
        grade_data = [['No', 'Mata Pelajaran', 'NMK', 'Nilai', 'Predikat']]

    #OLD
    # for i, g in enumerate(grades, start=1):
    #     row = [str(i), g.subject.subject_name, '82', str(g.final_score), g.final_grade]
    #     if show_notes:
    #         row.append(Paragraph(g.teacher_notes or '-', styles['label']))
    #     grade_data.append(row)

    #NEW
    notes_style = ParagraphStyle('label_notes', parent=styles['label'], fontSize=7, leading=10)
    for i, g in enumerate(grades, start=1):
        if show_notes:
            row = [str(i), g.subject.subject_name, '82', str(g.final_score)]
            row.append(Paragraph(g.teacher_notes or '-', notes_style))
        else:
            row = [str(i), g.subject.subject_name, '82', str(g.final_score), g.final_grade]
        grade_data.append(row)

    if show_notes:
        col_widths = [1.1 * cm, 6.3 * cm, 1.4 * cm, 1.4 * cm, 9.2 * cm]
    else:
        col_widths = [1.1 * cm, 9.1 * cm, 2.4 * cm, 2.4 * cm, 4.4 * cm]

    grade_table = Table(grade_data, colWidths=col_widths, repeatRows=1)
    grade_table_style = TableStyle(reportc_table_style.getCommands() + [
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (2, 0), (2, -1), 'CENTER'),
        ('ALIGN', (3, 0), (3, -1), 'CENTER'),
        ('ALIGN', (4, 0), (4, -1), 'CENTER'),
    ])
    if show_notes:
        # Catatan (comments) column — reset body rows only, keep header at 10
        # grade_table_style.add('FONTSIZE', (4, 1), (4, -1), 8)
        # grade_table_style.add('LEADING', (4, 1), (4, -1), 100)
        grade_table_style.add('TOPPADDING', (4, 1), (4, -1), 0.5)
        grade_table_style.add('BOTTOMPADDING', (4, 1), (4, -1), 0.3)
        grade_table_style.add('LEFTPADDING', (4, 1), (4, -1), 2)


    grade_table.setStyle(grade_table_style)
    flowables.append(grade_table)
    # flowables.append(Spacer(1, 0.4*cm))

    # C. EXTRAKURIKULER
    # flowables.append(section_header("B. EKSTRAKURIKULER"))
    extra_data = [['No', 'Mata Pelajaran', 'Predikat', 'Deskripsi']]
    #OLD
    # for i, row in enumerate(extracurricular_rows, start=1):
    #     extra_data.append([str(i), row['course_name'], str(row['score']), row['grade']])

    #NEW
    for i, g in enumerate(activity_courses, start=1):
        # row = [str(i), g.subject.subject_name, g.final_grade, str(g.final_score)]
        # row = [str(i), g.subject.subject_name, g.final_grade, g.teacher_notes]
        row = [str(i), g.subject.subject_name, g.final_grade]
        row.append(Paragraph(g.teacher_notes or '-', notes_style))
        extra_data.append(row)
    # extra_table = Table(extra_data, colWidths=[1.1 * cm, 9.1 * cm, 2.4 * cm, 6.8 * cm])

    # buat final reportcard
    # extra_table = Table(extra_data, colWidths=[1.1 * cm, 7.7 * cm, 1.4 * cm, 9.2 * cm])

    if show_notes:
        extra_table = Table(extra_data, colWidths=[1.1 * cm, 7.7 * cm, 1.4 * cm, 9.2 * cm], repeatRows=1)
    else:
        extra_table = Table(extra_data, colWidths=[1.1 * cm, 9.1 * cm, 2.4 * cm, 6.8 * cm], repeatRows=1)
    extra_table.setStyle(TableStyle(reportc_table_style.getCommands() + [
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (2, 0), (2, -1), 'CENTER'),
        ('ALIGN', (3, 0), (3, -1), 'CENTER'),
        ('ALIGN', (4, 0), (4, -1), 'CENTER'),
        ('TOPPADDING', (4, 1), (4, -1), 0.5),
        ('BOTTOMPADDING', (4, 1), (4, -1), 0.3),
        ('LEFTPADDING', (4, 1), (4, -1), 2),
    ]))
    # flowables.append(extra_table)
    flowables.append(KeepTogether([
        section_header("B. EKSTRAKURIKULER"),
        extra_table,
    ]))
    # flowables.append(Spacer(1, 0.4 * cm))

    # D. PRESTASI
    # flowables.append(Paragraph("D. PRESTASI", styles['group']))
    # pd_data = [['No', 'Mata Pelajaran', 'Keterangan']]
    # for i, pd in enumerate(personal_dev, start=1):
    #     pd_data.append([str(i), pd.extra_notes or '-', pd.extra_description or '-'])
    # pd_table = Table(pd_data, colWidths=[1*cm, 11*cm, 4*cm])
    # pd_table.setStyle(table_style)
    # flowables.append(pd_table)
    # flowables.append(Spacer(1, 0.4*cm))

    # E. PRESTASI — commented out, no data source wired yet
    # flowables.append(Paragraph("D. PRESTASI", styles['group']))
    prestasi_data = [['No', 'Jenis Kegiatan', 'Keterangan']]
    for i, p in enumerate(prestasi, start=1):
        prestasi_data.append([str(i), p.extra_description or '-', p.extra_notes or '-'])
    prestasi_table = Table(prestasi_data, colWidths=[1*cm, 11*cm, 4*cm])
    prestasi_table.setStyle(table_style)
    # flowables.append(prestasi_table)
    # flowables.append(Spacer(1, 0.4*cm))

    # D. PRESTASI
    # flowables.append(section_header("C. PRESTASI"))
    # prest_data = [
    #     ['No', 'Jenis Kegiatan', 'Keterangan'],
    #     ['1', '-', '-'],
    # ]
    prest_table = Table(prestasi_data, colWidths=[1.1 * cm, 9.1 * cm, 9.2 * cm], repeatRows=1)
    prest_table.setStyle(TableStyle(reportc_table_style.getCommands() + [
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('FONTSIZE', (2, 1), (2, -1), 8),  # Keterangan body — keep small
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        # ('ALIGN', (1, 1), (1, 1), 'CENTER'),
        # ('ALIGN', (2, 0), (2, -1), 'CENTER'),
    ]))
    flowables.append(KeepTogether([
        section_header("C. PRESTASI"),
        prest_table
    ]))

    # F. KETIDAKHADIRAN
    attd_data = [
        ['No', 'Keterangan', 'Jumlah'],
        ['1', 'Sakit', str(attendance_summary['S']) if attendance_summary['S'] else '-'],
        ['2', 'Izin', str(attendance_summary['P']) if attendance_summary['P'] else '-'],
        ['3', 'Tanpa Keterangan', str(attendance_summary['A']) if attendance_summary['A'] else '-'],
    ]
    attd_table = Table(attd_data, colWidths=[1.1 * cm, 9.1 * cm, 9.2 * cm], repeatRows=1)
    attd_table.setStyle(TableStyle(reportc_table_style.getCommands() + [
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (2, 0), (2, -1), 'CENTER'),
    ]))
    flowables.append(KeepTogether([
        section_header("D. KETIDAKHADIRAN"),
        attd_table
    ]))
    # flowables.append(Spacer(1, 0.4 * cm))



    # G. CATATAN WALI KELAS
    # flowables.append(section_header("E. CATATAN WALI KELAS"))

    hr_notes_style = ParagraphStyle(
        'HomeroomNotesStyle', parent=styles['content'], fontSize=7.8,
    )

    catatan_table = Table(
        [[Paragraph(ht_comment or '-', hr_notes_style)]],
        colWidths=[19.4 * cm],
    )
    catatan_table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]))
    # flowables.append(catatan_table)
    flowables.append(KeepTogether([
        section_header("E. CATATAN WALI KELAS"),
        catatan_table
    ]))
    flowables.append(Spacer(1, 0.09 * cm))



    # Signatures
    sig_data = [
        ['',f"Jakarta, {signing_date}"],
        # ['', f"Jakarta, {print_date}"],
        ['Orang Tua/Wali', 'Wali Kelas,'],
        ['Peserta Didik,', ''],
        ['', ''],
        ['_________________________', f"{homeroom_teacher.fullname_wtitle if homeroom_teacher else '-'}"],
    ]
    sig_table = Table(sig_data, colWidths=[9*cm, 9*cm], rowHeights=[16, 14, 12, 10, 30])
    sig_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('TOPPADDING', (0, -1), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold')
    ]))
    # flowables.append(sig_table)
    # flowables.append(Spacer(1, 0.3*cm))
    center_style = ParagraphStyle(
        'CenterText', fontSize=9, fontName='arial-narrow',
        alignment=TA_CENTER,
    )
    # flowables.append(Paragraph("Mengetahui,", center_style))
    flowables.append(Spacer(1, 0.1 * cm))
    headmaster_sig_data = [
        ['Kepala Sekolah'],
        [''],
        # ['_________________________'],
        [f"{headmaster.full_name if headmaster else '-'}"]
    ]
    headmaster_sig_table = Table(headmaster_sig_data, colWidths=[9*cm], rowHeights=[16, 23, 30])
    headmaster_sig_table.hAlign = 'CENTER'
    headmaster_sig_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold')
    ]))

    # semua dikumpulin jadi 1 block
    signature_block = [
        sig_table,
        Spacer(1, 0.01 * cm),
        Paragraph("Mengetahui,", center_style),
        Spacer(1, 0.01 * cm),
        headmaster_sig_table,
    ]
    flowables.append(KeepTogether(signature_block))
    # flowables.append(Paragraph(f"Kepala Sekolah — {headmaster.full_name if headmaster else '-'}", styles['label']))

    page_decorator = partial(get_pdf_page_decorations, user=user, date=date)
    doc.build(flowables, onFirstPage=page_decorator, onLaterPages=page_decorator, canvasmaker=NumberedCanvas)
    buf.seek(0)

    if show_notes:
        filename = f"finals_{student.id_number}_{reportcard.period.period_name}.pdf"
    else:
        filename = f"midsem_{student.id_number}_{reportcard.period.period_name}.pdf"

    return FileResponse(buf, as_attachment=False, filename=filename)


@login_required
def midterm_report_select(request):
    user = request.user
    teacher = Teacher.objects.filter(user=user).first()
    homeroom_class = Class.objects.filter(teacher=teacher).first() if teacher else None

    order_field, sort_by, sort_dir = get_sort_params(request, {
        'student':       'student__registration_data__first_name',
        'academic_year': 'academic_year__year',
        'period':        'period__period_name',
        'is_mid':        'is_mid',
        'level':         'level__grade_name',
    }, default_sort='student')

    reportcards = StudentReportcard.objects.select_related(
        'student__registration_data', 'academic_year', 'period', 'level'
    )

    if homeroom_class and not user.is_staff:
        reportcards = reportcards.filter(
            student__classmember__kelas=homeroom_class,
            student__classmember__is_active=True,
        ).distinct()

    reportcards = apply_filters(reportcards, request, {
        'year':   'academic_year_id',
        'period': 'period_id',
        'level':  'level_id',
    })

    search_query = request.GET.get('q', '')
    if search_query:
        reportcards = reportcards.filter(
            Q(student__registration_data__first_name__icontains=search_query) |
            Q(student__registration_data__last_name__icontains=search_query) |
            Q(student__id_number__icontains=search_query)
        )

    reportcards = reportcards.order_by(order_field)

    pnation = Paginator(reportcards, 9)
    pnation_reportcards = pnation.get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/midterm_report_select.html', {
        'pnation_reportcards': pnation_reportcards,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'extra_filters': [
            {
                'label': 'Academic Year',
                'param': 'year',
                'options': AcademicYear.objects.all(),
                'selected': request.GET.get('year', ''),
            },
            {
                'label': 'Period',
                'param': 'period',
                'options': LearningPeriod.objects.filter(period_name__icontains='semester'),
                'selected': request.GET.get('period', ''),
            },
            {
                'label': 'Level',
                'param': 'level',
                'options': GradeLevel.objects.all(),
                'selected': request.GET.get('level', ''),
            },
        ],
    })


# def get_cpmp_edit(request):
#     form = GetCpmpListForEdit(user=request.user)
#     acayear_id = request.GET.get('academic_year')
#     level_id = request.GET.get('level')
#     subject_id = request.GET.get('subject')
#
#     selected_cpmp = CapaianPemelajaranMataPelajaran.objects.none()
#     if acayear_id and level_id and subject_id:
#         selected_cpmp = CapaianPemelajaranMataPelajaran.objects.filter(
#             academic_year_id=acayear_id,
#             level_id=level_id,
#             subject_id=subject_id,
#         ).select_related('academic_year', 'level', 'subject')
#
#     return render(request, 'partials/gradebook/cpmp_edit.html', {
#         'form': form,
#         'selected_cpmp': selected_cpmp,
#     })

def save_achievements(request, reportcard):
    """Saves the rows of report_card_ach_grading.html, used by student_achievement_grading and achievement_edit"""
    # every row sends these 3 inputs, so the lists have the same length and order
    ids = request.POST.getlist('extra_id')                  # '' = new row
    descriptions = request.POST.getlist('extra_description')
    notes = request.POST.getlist('extra_notes')
    shown_ids = request.POST.getlist('shown_id')            # saved rows that were on the page when it opened

    # only this report card's rows can be edited
    saved = {str(ach.id): ach for ach in StudentReportExtra.objects.filter(reportcard=reportcard, extra_type='P')}

    with transaction.atomic():
        # was on the page, but its row was removed with the x button -> delete
        for ach_id, ach in saved.items():
            if ach_id in shown_ids and ach_id not in ids:
                ach.delete()

        for ach_id, description, note in zip(ids, descriptions, notes):
            description = description.strip()
            if not description:
                continue
            if ach_id and ach_id not in saved:              # deleted by someone else in the meantime
                continue
            ach = saved[ach_id] if ach_id else StudentReportExtra(reportcard=reportcard, extra_type='P')
            ach.extra_description = description
            ach.extra_notes = note.strip()
            ach.save()

        log_activity(request.user, reportcard.student, 'change',
                     f"Saved achievements for {reportcard.level} / {reportcard.period}")


def achievement_scope(user):
    """Report cards this user may see: staff -> all, homeroom teacher -> only the students of their own class."""
    reportcards = StudentReportcard.objects.select_related(
        'student__registration_data', 'academic_year', 'period', 'level',
    )
    if user.is_staff or user.is_superuser:
        return reportcards

    students = Student.objects.filter(
        classmember__kelas__teacher__user=user,
        classmember__is_active=True,
    )
    return reportcards.filter(student__in=students)


@login_required
@role_required('Teachers', 'Leaders')
def achievement_table(request):
    order_field, sort_by, sort_dir = get_sort_params(request, {
        'student':        'student__registration_data__first_name',
        'academic_year':  'academic_year__year',
        'period':         'period__period_name',
        'is_mid':         'is_mid',
        'level':          'level__grade_name',
        'n_achievements': 'n_achievements',
    }, default_sort='student', default_dir='asc')

    prestasi = StudentReportExtra.objects.filter(extra_type='P').order_by('id')

    # one row = one report card (one student in one term), only those with at least 1 achievement
    reportcards = achievement_scope(request.user).annotate(
        n_achievements=Count('studentreportextra', filter=Q(studentreportextra__extra_type='P')),
    ).filter(n_achievements__gt=0)

    reportcards = apply_filters(reportcards, request, {
        'year':   'academic_year_id',
        'period': 'period_id',
        'is_mid': 'is_mid',
        'level':  'level_id',
    })

    search_query = request.GET.get('q', '')
    if search_query:
        reportcards = reportcards.filter(
            Q(student__registration_data__first_name__icontains=search_query) |
            Q(student__registration_data__last_name__icontains=search_query) |
            Q(student__id_number__icontains=search_query) |
            Q(id__in=prestasi.filter(extra_description__icontains=search_query).order_by().values('reportcard_id'))
        )

    # sorted column first, then id, so rows with the same value keep the same order on every page
    # prefetch: loads the achievements of all rows on the page in 1 query -> reportcard.achievements in the template
    reportcards = reportcards.order_by(order_field, 'id').prefetch_related(
        Prefetch('studentreportextra_set', queryset=prestasi, to_attr='achievements'))

    pnation_ach = Paginator(reportcards, 10).get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/achievement_table.html', {
        'pnation_ach': pnation_ach,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'extra_filters': [
            {
                'label': 'Academic Year',
                'param': 'year',
                'options': [{'id': y.id, 'label': y} for y in AcademicYear.objects.all()],
                'selected': request.GET.get('year', ''),
            },
            {
                'label': 'Period',
                'param': 'period',
                'options': [{'id': p.id, 'label': p} for p in LearningPeriod.objects.filter(period_name__icontains='semester').select_related('academic_year')],
                'selected': request.GET.get('period', ''),
            },
            {
                'label': 'Term',
                'param': 'is_mid',
                'options': [{'id': 'True', 'label': 'Mid'}, {'id': 'False', 'label': 'Final'}],
                'selected': request.GET.get('is_mid', ''),
            },
            {
                'label': 'Level',
                'param': 'level',
                'options': [{'id': lv.id, 'label': lv} for lv in GradeLevel.objects.all()],
                'selected': request.GET.get('level', ''),
            },
        ],
    })


@login_required
@role_required('Teachers', 'Leaders')
def achievement_edit(request, pk):
    """pk = the report card of the clicked row. Same page as student_achievement_grading, without the wizard."""
    reportcard = get_object_or_404(achievement_scope(request.user), pk=pk)
    student = reportcard.student

    # back to the same page / sort / filter of the table
    back_url = request.GET.get('next')      # the form posts to its own URL, so ?next= is still there on save
    if not (back_url and url_has_allowed_host_and_scheme(
        back_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    )):
        back_url = reverse('achievement-table')

    if request.method == 'POST':
        save_achievements(request, reportcard)
        messages.success(request, f"Saved achievements for {student.registration_data.first_name}.")
        return HttpResponseRedirect(back_url)

    # the report card doesn't store the class, so look it up (only shown in the header)
    member = ClassMember.objects.filter(
        student=student,
        kelas__academic_year=reportcard.academic_year,
        kelas__level=reportcard.level,
    ).select_related('kelas').order_by('-is_active').first()

    return render(request, 'partials/gradebook/report_card_ach_grading.html', {
        'student': student,
        'academic_year': reportcard.academic_year,
        'period': reportcard.period,
        'is_mid': reportcard.is_mid,
        'level': reportcard.level,
        'kelas': member.kelas if member else '-',
        'achievements': StudentReportExtra.objects.filter(reportcard=reportcard, extra_type='P').order_by('id'),
        'back_url': back_url,
    })


@login_required
@role_required('Teachers', 'Leaders')
def achievement_del(request, pk):
    ach = get_object_or_404(achievement_scope(request.user), pk=pk)

    if request.method == 'POST':
        log_activity(request.user, ach, 'delete', f"Deleted achievement: {ach.extra_description}")
        ach.delete()
        messages.success(request, "Achievement deleted.")
        next_url = request.GET.get('next')      # the confirmation form posts to its own URL, so ?next= is still there
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect('achievement-table')

    return render(request, 'partials/gradebook/grade_entry_delconf.html', {'ach': ach})

from django.views.decorators.http import require_POST
@require_POST
@login_required
def delete_cpmp_single(request, pk):
    CapaianPemelajaranMataPelajaran.objects.filter(pk=pk).delete()
    return HttpResponse(status=200)

@login_required
def get_cpmp_edit(request):
    form = GetCpmpListForEdit(user=request.user)
    acayear_id = request.GET.get('academic_year')
    level_id = request.GET.get('level')
    subject_id = request.GET.get('subject')

    queryset = CapaianPemelajaranMataPelajaran.objects.none()
    if acayear_id and level_id and subject_id:
        queryset = CapaianPemelajaranMataPelajaran.objects.filter(
            academic_year_id=acayear_id,
            level_id=level_id,
            subject_id=subject_id,
        ).select_related('academic_year', 'level', 'subject')

    formset = CpmpFormSet(queryset=queryset, prefix='cpmp')

    return render(request, 'partials/gradebook/cpmp_edit.html', {
        'form': form,
        'formset': formset,
        'filter_academic_year': acayear_id,
        'filter_level': level_id,
        'filter_subject': subject_id,
        'academic_year': CapaianPemelajaranMataPelajaran.objects.values_list('academic_year', flat=True),
        'level': CapaianPemelajaranMataPelajaran.objects.values_list('level', flat=True),
        'subject': CapaianPemelajaranMataPelajaran.objects.values_list('subject', flat=True)
    })


def _rerender_cpmp_edit(request):
    form = GetCpmpListForEdit(user=request.user)
    acayear_id = request.POST.get('academic_year')
    level_id = request.POST.get('level')
    subject_id = request.POST.get('subject')

    queryset = CapaianPemelajaranMataPelajaran.objects.none()
    if acayear_id and level_id and subject_id and acayear_id.isdigit() and level_id.isdigit() and subject_id.isdigit():
        queryset = CapaianPemelajaranMataPelajaran.objects.filter(
            academic_year_id=acayear_id,
            level_id=level_id,
            subject_id=subject_id,
        ).select_related('academic_year', 'level', 'subject')

    formset = CpmpFormSet(queryset=queryset, prefix='cpmp')

    return render(request, 'partials/gradebook/cpmp_edit.html', {
        'form': form,
        'formset': formset,
        'filter_academic_year': acayear_id,
        'filter_level': level_id,
        'filter_subject': subject_id,
    })

from django.contrib import messages

@require_POST
@login_required
def save_cpmp_list(request):
    formset = CpmpFormSet(request.POST, prefix='cpmp')
    cpmp = CapaianPemelajaranMataPelajaran.objects.all()
    if formset.is_valid():
        saved_instances = formset.save()
        for cpmp in saved_instances:
            log_activity(request.user, cpmp, 'change', f"NV: {cpmp.text}")
        messages.success(request, "Lesson Plan data successfully updated!")
    else:
        print(formset.errors)
        logging.warning("CPMP formset errors: %s", formset.errors)
        messages.error(request, "Failed to update Lesson Plan data. Please check the errors and try again.")

    return _rerender_cpmp_edit(request)






# EDIT LANGSUNG DI GRADE ENTRY
def _render_cpmp_row(request, cpmp):
    selected_cpmp_target = (request.POST.getlist('0-cpmp_target')
                             or request.GET.getlist('0-cpmp_target')
                             or request.GET.getlist('cpmp_target'))
    return render(request, "partials/gradebook/gradeentry_partials/cpmp_row.html", {
        'target': cpmp,
        'selected_cpmp_target': selected_cpmp_target,
    })


@login_required
def cpmp_row_ge(request, pk):
    # Plain re-render, used to "cancel" out of edit/delete mode back to display mode
    cpmp = get_object_or_404(CapaianPemelajaranMataPelajaran, pk=pk)
    return _render_cpmp_row(request, cpmp)


@login_required
def cpmp_edit_ge(request, pk):
    cpmp = get_object_or_404(CapaianPemelajaranMataPelajaran, pk=pk)

    if request.method == 'POST':
        new_text = request.POST.get('text', '').strip()
        if new_text:
            cpmp.text = new_text
            cpmp.save(update_fields=['text'])
            log_activity(request.user, cpmp, 'change', f"NV via GE: {cpmp.text}")
        return _render_cpmp_row(request, cpmp)

    return render(request, "partials/gradebook/gradeentry_partials/cpmp_row_edit.html", {
        'target': cpmp,
    })


@login_required
def cpmp_delete_ge(request, pk):
    cpmp = get_object_or_404(CapaianPemelajaranMataPelajaran, pk=pk)
    in_use = AssignmentHead.objects.filter(cpmp_target=cpmp).exists()

    if request.method == 'POST':
        # if in_use:
        #     return render(request, "partials/gradebook/gradeentry_partials/cpmp_row_confirm_delete.html", {
        #         'target': cpmp,
        #         'in_use': in_use,
        #     })
        cpmp.delete()
        log_activity(request.user, cpmp, 'delete', "Deleted CPMP entry via Grade Entry")
        return HttpResponse('')  # row is gone, nothing to swap back in

    return render(request, "partials/gradebook/gradeentry_partials/cpmp_row_confirm_delete.html", {
        'target': cpmp,
        'in_use': in_use,
    })


@login_required
@role_required('Teachers', 'Leaders')
def cpmp_table(request):
    user = request.user
    teacher = Teacher.objects.filter(user=user).first()

    order_field, sort_by, sort_dir = get_sort_params(request, {
        'student':       'student__registration_data__first_name',
        'academic_year': 'behaviour__academic_year__year',
        'period':        'behaviour__period__period_name',
        'is_mid':        'behaviour__is_mid',
        'level':         'behaviour__level__grade_name',
    }, default_sort='student')

    reports = StudentBehaviourReport.objects.select_related(
        'student__registration_data',
        'behaviour__academic_year',
        'behaviour__period',
        'behaviour__level',
    )

    if teacher and not user.is_staff:
        reports = reports.filter(
            student__classmember__kelas__teacher=teacher,
            student__classmember__is_active=True,
        )

    reports = apply_filters(reports, request, {
        'year':   'behaviour__academic_year_id',
        'period': 'behaviour__period_id',
        'level':  'behaviour__level_id',
    })

    search_query = request.GET.get('q', '')
    if search_query:
        reports = reports.filter(
            Q(student__registration_data__first_name__icontains=search_query) |
            Q(student__registration_data__last_name__icontains=search_query) |
            Q(student__id_number__icontains=search_query)
        )

    # Collapse to ONE row per student per behaviour session, instead of
    # one row per individual rubric score
    sessions = reports.values(
        'student_id',
        'student__id_number',
        'student__registration_data__first_name',
        'student__registration_data__last_name',
        'behaviour_id',
        'behaviour__academic_year__year',
        'behaviour__period__period_name',
        'behaviour__is_mid',
        'behaviour__level__grade_name',
    ).distinct().order_by(order_field)

    pnation = Paginator(sessions, 9)
    pnation_sessions = pnation.get_page(request.GET.get('page'))

    # return render(request, 'partials/gradebook/rubric_table.html', {
    #     'pnation_sessions': pnation_sessions,
    #     'sort_by': sort_by,
    #     'sort_dir': sort_dir,
    #     'search_query': search_query,
    #     'extra_filters': [
    #         {
    #             'label': 'Academic Year',
    #             'param': 'year',
    #             'options': AcademicYear.objects.all(),
    #             'selected': request.GET.get('year', ''),
    #         },
    #         {
    #             'label': 'Period',
    #             'param': 'period',
    #             'options': LearningPeriod.objects.filter(period_name__icontains='semester'),
    #             'selected': request.GET.get('period', ''),
    #         },
    #         {
    #             'label': 'Level',
    #             'param': 'level',
    #             'options': GradeLevel.objects.all(),
    #             'selected': request.GET.get('level', ''),
    #         },
    #     ],
    # })

    return HttpResponse(status=204)


# @property
# def is_locked(self):
#     now = timezone.now()
#     return self.date_start < now < self.date_end


@login_required
@role_required('Teachers', 'Leaders')
def hr_monitor_table(request):
    form = HomeroomAssignmentMonitorForm(request.GET or None)
    types = dict(AssignmentType.objects.filter(short_name__in=['FORM', 'SUMM']).values_list('short_name', 'id'))

    if request.GET.get('academic_year'):
        period_id = request.GET.get('period')
        period = LearningPeriod.objects.filter(
            pk=period_id, academic_year_id=request.GET['academic_year']
        ).first() if period_id else None
        in_period = Q(assignmenthead__date__range=(period.date_start, period.date_end)) if period else Q()
        subject_id = request.GET.get('subject')
        is_act = Subject.objects.filter(pk=subject_id, is_activity=True).exists() if subject_id else False

        left = (
            Course.objects.filter(academic_year_id=request.GET['academic_year'])
            .annotate(
                form_count=Count('assignmenthead', filter=in_period & Q(assignmenthead__assignment__short_name='FORM'),
                                 distinct=True),
                summ_count=Count('assignmenthead', filter=in_period & Q(assignmenthead__assignment__short_name='SUMM'),
                                 distinct=True),
                # buat matpel ekskul, dikeep aja buat jaga2, gabakal kepake kecuali ada ditrigger di template
                # kalo misalnya loading page lama karena tambahan query dibawah boleh di comment out (jgn lupa contextnya dibawah dibuang jg)
                act_count=Count('assignmenthead', filter=in_period & Q(assignmenthead__assignment__short_name='ACT'),
                                distinct=True),
            )
            .select_related('subject', 'teacher')
            .order_by('teacher__first_name', 'subject__subject_name', 'short_name')
        )
        # if request.GET.get('academic_year'):
        #     left = left.filter(academic_year_id=request.GET.get('academic_year'))
        if request.GET.get('teacher'):
            left = left.filter(teacher_id=request.GET.get('teacher'))
        if request.GET.get('subject'):
            left = left.filter(subject_id=request.GET.get('subject'))
    else:
        left = Course.objects.none()


    paginator = Paginator(left, 9)
    pnation_left = paginator.get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/hr_monitor_basic.html', {
        'form': form,
        'pnation_left': pnation_left,
        'form_type': types.get('FORM'),
        'summ_type': types.get('SUMM'),
        # 'is_act': is_act,
        'act_type': types.get('ACT'),
    })


@login_required
@role_required('Teachers', 'Leaders')
def hr_monitor_pdf(request):
    form = HomeroomAssignmentMonitorForm(request.GET)
    if not form.is_valid() or not form.cleaned_data.get('academic_year'):
        return HttpResponse("Pilih tahun ajaran terlebih dahulu.", status=400)

    cd = form.cleaned_data

    period_id = request.GET.get('period')
    period = LearningPeriod.objects.filter(
        pk=period_id, academic_year_id=request.GET['academic_year']
    ).first() if period_id else None
    in_period = Q(assignmenthead__date__range=(period.date_start, period.date_end)) if period else Q()

    courses = (
            Course.objects.filter(academic_year_id=request.GET['academic_year'])
            .annotate(
                form_count=Count('assignmenthead', filter=in_period & Q(assignmenthead__assignment__short_name='FORM'),
                                 distinct=True),
                summ_count=Count('assignmenthead', filter=in_period & Q(assignmenthead__assignment__short_name='SUMM'),
                                 distinct=True),
            )
            .select_related('subject', 'teacher')
            .order_by('teacher__first_name', 'subject__subject_name', 'short_name')
        )
    if cd.get('teacher'):
        courses = courses.filter(teacher=cd['teacher'])
    if cd.get('subject'):
        courses = courses.filter(subject=cd['subject'])


    date = datetime.now().strftime("%d %B %Y, %H:%M")

    buf = io.BytesIO()
    page_width, page_height = GOV_LEGAL
    header_height = get_pdf_header_height(page_width)
    doc = SimpleDocTemplate(
        buf,
        pagesize=GOV_LEGAL,
        topMargin=header_height + 0.5 * cm,
        bottomMargin=2 * cm,
        leftMargin=2.3 * cm,
        rightMargin=2.3 * cm,
    )

    styles, table_style, reportc_table_style = get_pdf_styles()
    cell_style = ParagraphStyle(
        'CellText', parent=styles['label'],
        fontSize=8, fontName='arial-narrow', leading=10,
    )

    flowables = []
    flowables.append(Paragraph("Grade Entry Progress Report", styles['title']))
    flowables.append(Spacer(1, 1 * cm))

    meta_data = [
        ['Tahun Ajaran', ':', f"{cd['academic_year'].begin_date.year}/{cd['academic_year'].end_date.year}" if cd else '-'],
        ['Period', ':', str(cd['period']) if cd.get('period') else 'Semua'],
        # ['Nama Guru', ':', str(cd['teacher']) if cd.get('teacher') else 'Semua'],
        ['Nama Guru', ':', str(cd['teacher'].fullname_wtitle) if cd.get('teacher') else 'Semua'],
        ['Mata Pelajaran', ':', str(cd['subject']) if cd.get('subject') else 'Semua'],
    ]
    meta_table = Table(meta_data, colWidths=[4 * cm, 0.5 * cm, 10 * cm])
    meta_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    flowables.append(meta_table)
    flowables.append(Spacer(1, 0.5 * cm))

    # uncomment and comment out the one right below if you wanna bring back teacher and subject name
    # table_data = [['No', 'Nama Guru', 'Mata Pelajaran', 'Kelas', 'Formatif', 'Sumatif']]
    table_data = [['No', 'Kelas', 'Formatif', 'Sumatif']]
    for i, c in enumerate(courses, start=1):
        table_data.append([
            str(i),
            # removed teacher name from the table coz its redundant
            # Paragraph(str(c.teacher), cell_style),
            # removed subject name for the same reason
            # Paragraph(str(c.subject), cell_style),
            Paragraph(c.short_name, cell_style),
            str(c.form_count),
            str(c.summ_count),
        ])

    monitor_table = Table(
        table_data,
        # uncomment and comment out the one right below if you wanna bring back teacher and subject name or reuse its row width values
        # colWidths=[1 * cm, 4.5 * cm, 5 * cm, 2.5 * cm, 2 * cm, 2 * cm],
        colWidths=[1 * cm, 2.5 * cm, 2 * cm, 2 * cm],
        repeatRows=1,
    )
    monitor_table.setStyle(TableStyle([
        *table_style.getCommands(),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (4, 0), (-1, -1), 'CENTER'),
    ]))
    flowables.append(monitor_table)

    page_decorator = partial(get_pdf_page_decorations, user=request.user, date=date)
    doc.build(flowables, onFirstPage=page_decorator, onLaterPages=page_decorator)
    buf.seek(0)

    filename = f"assignment_monitor_{cd['academic_year']}.pdf"
    return FileResponse(buf, as_attachment=False, filename=filename)


AbsentCountField = SlickReportField.create(
    Count, "id", name="absent_count", verbose_name="Absent"
)


@login_required
@role_required('Teachers', 'Leaders')
def ClassAttendanceLedger(request):
    user = request.user
    form = ClassAttendanceRecap(request.GET or None, user=user)

    if request.GET.get('period') and form.is_valid():
        cd = form.cleaned_data
        period = cd['period']

        members = ClassMember.objects.filter(kelas__academic_year=cd['academic_year'])
        if not (user.is_staff or user.is_superuser):
            members = members.filter(kelas__teacher__user=user)
        if cd.get('kelas'):
            members = members.filter(kelas=cd['kelas'])
        elif cd.get('level'):
            members = members.filter(kelas__level=cd['level'])

        att = 'student__studentattendance'
        in_period = Q(**{f'{att}__attendance_date__range': (period.date_start, period.date_end)})

        ledger = (
            members.select_related('kelas', 'student__registration_data')
            .annotate(
                sick=Count(att, filter=in_period & Q(**{f'{att}__attendance_type': 'S'})),
                permit=Count(att, filter=in_period & Q(**{f'{att}__attendance_type': 'P'})),
                absent=Count(att, filter=in_period & Q(**{f'{att}__attendance_type': 'A'})),
                total=Count(att, filter=in_period),
            )
            .order_by('kelas__name', 'student__registration_data__first_name')
        )
    else:
        ledger = ClassMember.objects.none()

    return render(request, 'partials/gradebook/attendance_ledger.html', {
        'form': form,
        'ledger': ledger,
    })


@login_required
@role_required('Teachers', 'Leaders')
def class_attendance_ledger_pdf(request):
    user = request.user
    form = ClassAttendanceRecap(request.GET, user=user)
    if not form.is_valid():
        return HttpResponse("Filter belum lengkap.", status=400)

    cd = form.cleaned_data
    period = cd['period']

    # same query as ClassAttendanceLedger
    members = ClassMember.objects.filter(kelas__academic_year=cd['academic_year'])
    if not (user.is_staff or user.is_superuser):
        members = members.filter(kelas__teacher__user=user)
    if cd.get('kelas'):
        members = members.filter(kelas=cd['kelas'])
    elif cd.get('level'):
        members = members.filter(kelas__level=cd['level'])

    # homeroom = members.kelas.teacher

    att = 'student__studentattendance'
    in_period = Q(**{f'{att}__attendance_date__range': (period.date_start, period.date_end)})

    ledger = (
        members.select_related('kelas', 'student__registration_data')
        .annotate(
            sick=Count(att, filter=in_period & Q(**{f'{att}__attendance_type': 'S'})),
            permit=Count(att, filter=in_period & Q(**{f'{att}__attendance_type': 'P'})),
            absent=Count(att, filter=in_period & Q(**{f'{att}__attendance_type': 'A'})),
            total=Count(att, filter=in_period),
        )
        .order_by('kelas__name', 'student__registration_data__first_name')
    )

    date = datetime.now().strftime("%d %B %Y, %H:%M")

    buf = io.BytesIO()
    page_width, page_height = GOV_LEGAL
    header_height = get_pdf_header_height(page_width)
    doc = SimpleDocTemplate(
        buf,
        pagesize=GOV_LEGAL,
        topMargin=header_height + 0.5 * cm,
        bottomMargin=2 * cm,
        leftMargin=2.3 * cm,
        rightMargin=2.3 * cm,
    )

    styles, table_style, reportc_table_style = get_pdf_styles()
    cell_style = ParagraphStyle(
        'CellText', parent=styles['label'],
        fontSize=8, fontName='arial-narrow', leading=10,
    )

    flowables = []
    flowables.append(Paragraph("Rekap Ketidakhadiran Siswa", styles['title']))
    flowables.append(Spacer(1, 1 * cm))

    meta_data = [
        ['Tahun Ajaran', ':', f"{cd['academic_year'].begin_date.year}/{cd['academic_year'].end_date.year}" if cd else '-'],
        ['Periode', ':', period.period_name],
        ['Tingkat', ':', str(cd['level'])],
        # ['Wali Kelas', ':', homeroom],
        ['Kelas', ':', str(cd['kelas']) if cd.get('kelas') else 'Semua'],
    ]
    meta_table = Table(meta_data, colWidths=[4 * cm, 0.5 * cm, 10 * cm])
    meta_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    flowables.append(meta_table)
    flowables.append(Spacer(1, 0.5 * cm))

    # table_data = [['No', 'NIS', 'Peserta Didik', 'Kelas', 'Sakit', 'Izin', 'Tanpa Ket.', 'Total']]
    table_data = [['No', 'NIS', 'Peserta Didik', 'Kelas', 'Sakit', 'Izin', 'Absen']]
    for i, m in enumerate(ledger, start=1):
        reg = m.student.registration_data
        full_name = f"{reg.first_name or ''} {reg.last_name or ''}".strip()
        table_data.append([
            str(i),
            m.student.id_number or '-',
            Paragraph(full_name, cell_style),
            Paragraph(m.kelas.short_name, cell_style),
            str(m.sick or '-'),
            str(m.permit or '-'),
            str(m.absent or '-'),
            # str(m.total or '-'),
        ])

    ledger_table = Table(
        table_data,
        colWidths=[1 * cm, 2.6 * cm, 5.4 * cm, 2.2 * cm, 1.4 * cm, 1.4 * cm, 1.6 * cm, 1.4 * cm],
        repeatRows=1,
    )
    ledger_table.setStyle(TableStyle([
        *table_style.getCommands(),
        ('ALIGN', (0, 0), (1, -1), 'CENTER'),
        ('ALIGN', (4, 0), (-1, -1), 'CENTER'),
    ]))
    flowables.append(ledger_table)

    page_decorator = partial(get_pdf_page_decorations, user=request.user, date=date)
    doc.build(flowables, onFirstPage=page_decorator, onLaterPages=page_decorator)
    buf.seek(0)

    filename = f"attendance_ledger_{period.period_name}.pdf"
    return FileResponse(buf, as_attachment=False, filename=filename)


# ENTRY NILAI ASRAMA
@method_decorator(role_required('Dorm Mentor', 'Leaders'), name='dispatch')
class DormRubricEntryWizard(LoginRequiredMixin, SessionWizardView):
    # Definisikan template untuk setiap step (opsional, bisa pakai satu template saja)
    template_name = "partials/gradebook/dorm_rubric_entry.html"

    form_list = [
        ("0", DormitoryRubricEntryForm),
        ("1", StudentListFormSet)
    ]

    # def get_template_names(self):
    #     return [self.templates[self.steps.current]]

    def get(self, request, *args, **kwargs):
        """Override GET to allow redirecting to a specific step without resetting storage."""
        goto_step = request.GET.get('step')

        # If we passed a specific step in the URL (?step=1) and it exists in our wizard
        if goto_step in self.steps.all:
            # Update the current step WITHOUT resetting the storage
            self.storage.current_step = goto_step
            # Return an unbound form. This ensures get_form_initial runs again
            # so the "Pending" badge updates to "Graded"!
            return self.render(self.get_form())

        # Default behavior for a normal GET request: wipe data and start fresh
        self.storage.reset()
        self.storage.current_step = self.steps.first
        return self.render(self.get_form())

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            data0 = self.get_cleaned_data_for_step('0')
            if not data0: return initial

            # Cari siapa aja yang udah punya nilai di session ini
            graded_student_ids = StudentDormitoryReport.objects.filter(
                behaviour__academic_year=data0['academic_year'],
                behaviour__period=data0['period'],
                behaviour__level=data0['level'],
                behaviour__is_mid=data0['is_mid']
            ).values_list('student_id', flat=True).distinct()

            # filter by coursemember (child of Course)
            # students = CourseMember.objects.filter(
            #     course=data0['kelas'],  # kelas now holds a Course instance
            #     is_active=True
            # ).select_related('student')


            # filter by classmember (child of Class / kelas)
            students = ClassMember.objects.filter(
                kelas=data0['kelas'],  # kelas now holds a Course instance
                is_active=True
            ).select_related('student')

            initial_list = []
            for member in students:
                initial_list.append({
                    'student': member.student.id,
                    'is_graded': member.student.id in graded_student_ids,  # Ini logic kuncinya
                    'is_active': member.is_active,
                })
            return initial_list
        return initial

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)
        if step == '0':
            kwargs['user'] = self.request.user
        if step == '1':
            step0_data = self.get_cleaned_data_for_step('0')
            if step0_data and 'kelas' in step0_data:
                kwargs['kelas'] = step0_data['kelas']
            # Pass form_kwargs_list for each form in the formset
            initial = self.get_form_initial(step)
            kwargs['form_kwargs_list'] = [{'form_index': i} for i in range(len(initial))]
        return kwargs

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)

        if self.steps.current == '1':
            data_step0 = self.get_cleaned_data_for_step('0')
            if data_step0:
                context['selected_kelas'] = data_step0.get('kelas')  # actual selected Course instance
                context['selected_academic_year'] = data_step0.get('academic_year')
                context['selected_period'] = data_step0.get('period')
                context['selected_level'] = data_step0.get('level')

        if self.steps.current == '0':
            context['selected_acayear'] = AcademicYear.objects.all()
            context['selected_period'] = LearningPeriod.objects.all().select_related('academic_year')

            # filter by course
            # context['selected_kelas'] = Course.objects.all().select_related('subject')  # Course not Class

            # filter by hr class
            context['selected_kelas'] = Class.objects.all().select_related('teacher')  # Course not Class
            context['selected_level'] = GradeLevel.objects.all()

        return context

    # def post(self, *args, **kwargs):
    #     """Handle the 'Back' button logic to delete data if going to step 0"""
    #     if self.request.POST.get('wizard_goto_step') == '0' and self.steps.current == '1':
    #         step0_data = self.get_cleaned_data_for_step('0')
    #         if step0_data:
    #             # Find the container
    #             behaviour = ReportcardBehaviour.objects.filter(
    #                 academic_year=step0_data.get('academic_year'),
    #                 period=step0_data.get('period'),
    #                 level=step0_data.get('level'),
    #                 is_mid=False
    #             ).first()
    #
    #             if behaviour:
    #                 # Delete all reports associated with this specific behavior grading session
    #                 # This acts as the 'Undo' logic for the Back button
    #                 StudentBehaviourReport.objects.filter(behaviour=behaviour).delete()
    #                 messages.info(self.request, "Previous grading progress cleared.")

        return super().post(*args, **kwargs)

    def done(self, form_list, **kwargs):
        # 1. No container is created here: student_dormitory_grading creates it on the first save.
        # (An empty container would show up as an empty row in dorm_narr_table.)

        # 2. DO NOT create score=0 entries here if the individual
        # grading view is already handling the database saves!
        # We can just leave this empty, or use it to mark the class as "Finalized"
        # if you have a status field on ReportcardBehaviour.

        # 3. Add a success message

        messages.success(self.request, "Class dormitory behavior grading has been finalized!")

        # 4. Redirect to wherever you want them to go next
        # (e.g., the main gradebook index or a specific table)
        return redirect('dorm-rubric-entry')

def get_levels_dorm(request):
    user = request.user

    is_admin = user.is_staff or user.is_superuser
    dorm_mentor = user.groups.filter(name="Dorm Mentor").exists()
    period_id = request.GET.get('0-period') or request.GET.get('period')
    selected_level = request.GET.get('0-level') or request.GET.get('level')

    if period_id:
        if is_admin or dorm_mentor:
            levels = GradeLevel.objects.all()
        else:
            levels = GradeLevel.objects.none()
    else:
        levels = GradeLevel.objects.none()

    context = {'levels': levels}
    response = render(request, "partials/gradebook/rubric_entry_partials/level.html", context)
    response['HX-Trigger'] = 'levelsLoaded'
    return response


def get_kelas_dorm(request):
    user = request.user
    teacher = Teacher.objects.filter(user=user).first()
    level_id = request.GET.get('0-level') or request.GET.get('level')
    selected_kelas = request.GET.get('0-kelas') or request.GET.get('kelas')
    if level_id:
        # Filter classes where the teacher is the homeroom teacher
        # classes = Class.objects.filter(teacher__id=teacher_id, is_home_class=True).distinct()
        classes = Class.objects.filter(level_id=level_id).distinct()
    else:
        classes = Class.objects.none()
    context = {
        'classes': classes,
        'selected_kelas': selected_kelas
    }
    return render(request, "partials/gradebook/pdevelopment_partials/kelas.html", context)


# def get_kelas_rubric(request):
#     rubric.existing_score = existing_scores.get(rubric.id, None)
#
#     # Process form submission
#
#
#     if request.method == 'POST':
#         # 1. Ensure the container exists
#         if academic_year and period and level:
#             behaviour_obj, _ = ReportcardBehaviour.objects.get_or_create(
#                 academic_year=academic_year,
#                 period=period,
#                 level=level,
#                 is_mid=False
#             )
#
#             # 2. Save each score from the radio buttons
#             for rubric in rubrics:
#                 score_val = request.POST.get(f'rubric_{rubric.id}')
#                 if score_val:
#                     StudentBehaviourReport.objects.update_or_create(
#                         student=student,
#                         behaviour=behaviour_obj,
#                         rubric=rubric,
#                         defaults={'score': int(score_val)}
#                     )
#
#         # 3. Manually set wizard back to Step 1 (the table screen)
#         wizard_key = 'wizard_rubric_entry_wizard'
#
#         if wizard_key in request.session:
#             data = request.session[wizard_key]
#             data['step'] = '1'
#             request.session[wizard_key] = data
#             request.session.modified = True
#
#             return redirect('rubric-entry')
#
#     context = {
#                   'student': student,
#     }


@login_required
@role_required('Dorm Mentor', 'Leaders')
def student_dormitory_grading(request, pk):
    try:
        student = Student.objects.select_related('registration_data').get(pk=pk)
    except Student.DoesNotExist:
        return HttpResponse("Student not found", status=404)

    # NAMA KEY HARUS SAMA: Sesuai nama class Wizard (snake_case)
    # Jika class: RubricEntryWizard -> key: wizard_rubric_entry_wizard
    wizard_key = 'wizard_dorm_rubric_entry_wizard'
    wizard_data = request.session.get(wizard_key, {})
    step_data = wizard_data.get('step_data', {}).get('0', {})

    # Helper buat ambil ID dari session (karena formatnya list: ['2'])
    def get_id(field):
        val = step_data.get(f'0-{field}')
        return val[0] if isinstance(val, list) and val else val

    ay_id = get_id('academic_year')
    p_id = get_id('period')
    l_id = get_id('level')
    is_mid_raw = get_id('is_mid')
    is_mid = str(is_mid_raw).lower() in ('true', 'on', '1')

    # Ambil object untuk context template
    academic_year = AcademicYear.objects.filter(pk=ay_id).first()
    period = LearningPeriod.objects.filter(pk=p_id).first()
    level = GradeLevel.objects.filter(pk=l_id).first()

    # Ambil rubrik
    rubrics = list(Rubric.objects.all())

    # Ambil teks narasi
    desc = ReportcardRubricTemplate.objects.values_list('text', flat=True)

    # Ambil container Behaviour (filter, bukan get_or_create: buka halaman aja jangan bikin
    # container kosong, nanti muncul sebagai baris kosong di dorm_narr_table)
    behaviour = ReportcardDormitory.objects.filter(
        academic_year=academic_year,
        period=period,
        level=level,
        is_mid=is_mid
    ).first()

    # LOGIC SIMPAN (POST) - Ini yang tadi kamu belum ada:
    if request.method == 'POST':
        # container baru dibuat pas beneran nyimpen nilai
        if behaviour is None:
            behaviour = ReportcardDormitory.objects.create(
                academic_year=academic_year,
                period=period,
                level=level,
                is_mid=is_mid
            )
        for rubric in rubrics:
            score = request.POST.get(f'rubric_{rubric.id}')
            if score:
                # Simpan atau update nilai per rubrik
                StudentDormitoryReport.objects.update_or_create(
                    student=student,
                    behaviour=behaviour,
                    rubric=rubric,
                    defaults={'score': int(score)}
                )

        # Redirect balik ke wizard step 1
        url = reverse('dorm-rubric-entry')
        return HttpResponseRedirect(f"{url}?step=1")

    # Ambil nilai yang sudah ada buat ditampilin di form
    existing_scores = {r.rubric_id: r.score for r in
                       StudentDormitoryReport.objects.filter(student=student, behaviour=behaviour)}
    for rubric in rubrics:
        rubric.existing_score = existing_scores.get(rubric.id)



    context = {
        'student': student,
        'academic_year': academic_year,
        'period': period,
        'level': level,
        'rubrics': rubrics,
    }
    return render(request, 'partials/gradebook/dorm_rubric_entry_behav_notes.html', context)



@login_required
@role_required('Dorm Mentor', 'Leaders')
def dorm_table(request):
    user = request.user
    teacher = Teacher.objects.filter(user=user).first()

    order_field, sort_by, sort_dir = get_sort_params(request, {
        'student':       'student__registration_data__first_name',
        'academic_year': 'behaviour__academic_year__year',
        'period':        'behaviour__period__period_name',
        'is_mid':        'behaviour__is_mid',
        'level':         'behaviour__level__grade_name',
    }, default_sort='student')

    reports = StudentDormitoryReport.objects.select_related(
        'student__registration_data',
        'behaviour__academic_year',
        'behaviour__period',
        'behaviour__level',
    )

    if teacher and not user.is_staff:
        reports = reports.filter(
            student__classmember__is_active=True,
        )

    reports = apply_filters(reports, request, {
        'year':   'behaviour__academic_year_id',
        'period': 'behaviour__period_id',
        'level':  'behaviour__level_id',
    })

    search_query = request.GET.get('q', '')
    if search_query:
        reports = reports.filter(
            Q(student__registration_data__first_name__icontains=search_query) |
            Q(student__registration_data__last_name__icontains=search_query) |
            Q(student__id_number__icontains=search_query)
        )

    # Collapse to ONE row per student per behaviour session, instead of
    # one row per individual rubric score
    sessions = reports.values(
        'student_id',
        'student__id_number',
        'student__registration_data__first_name',
        'student__registration_data__last_name',
        'behaviour_id',
        'behaviour__academic_year__year',
        'behaviour__period__period_name',
        'behaviour__is_mid',
        'behaviour__level__grade_name',
    ).distinct().order_by(order_field)

    pnation = Paginator(sessions, 10)
    pnation_sessions = pnation.get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/dorm_rubric_table.html', {
        'pnation_sessions': pnation_sessions,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'extra_filters': [
            {
                'label': 'Academic Year',
                'param': 'year',
                'options': AcademicYear.objects.all(),
                'selected': request.GET.get('year', ''),
            },
            {
                'label': 'Period',
                'param': 'period',
                'options': LearningPeriod.objects.filter(period_name__icontains='semester'),
                'selected': request.GET.get('period', ''),
            },
            {
                'label': 'Level',
                'param': 'level',
                'options': GradeLevel.objects.all(),
                'selected': request.GET.get('level', ''),
            },
        ],
    })

@login_required
@role_required('Dorm Mentor', 'Leaders')
def dorm_edit(request, pk):
    behaviour = get_object_or_404(
        ReportcardDormitory.objects.select_related('academic_year', 'period', 'level'),
        pk=pk
    )

    student_id = request.GET.get('student')
    student = get_object_or_404(Student, pk=student_id) if student_id else None

    queryset = StudentDormitoryReport.objects.filter(
        behaviour=behaviour
    ).select_related('student__registration_data', 'rubric').order_by('rubric__type', 'rubric__index')

    student_class = ClassMember.objects.filter(
        student=student, is_active=True
    ).select_related('kelas').first()

    if student:
        queryset = queryset.filter(student=student)

    BehaviourFormSet = modelformset_factory(
        StudentDormitoryReport,
        fields=('score', 'description'),
        extra=0,
    )

    if request.method == 'POST':
        formset = BehaviourFormSet(request.POST, queryset=queryset)
        if formset.is_valid():
            formset.save()
            messages.success(request, "Behaviour grades updated successfully!")
            log_activity(request.user, behaviour, 'change', "changed a dorm behaviour grade data")
            next_url = request.POST.get('next') or request.GET.get('next')
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect('dorm-rubric-table')
            # below is a part of the code to save on PDF print; the other one's on the edit template
            # if request.GET.get('next') == 'print' and student:
            #     pdf_url = reverse('dorm-rubric-pdf', kwargs={'pk': pk})
            #     return redirect(f"{pdf_url}?student={student.pk}")
            log_activity(request.user, behaviour, 'change', "Updated student behaviour grades")
            return redirect('dorm-rubric-table')
    else:
        formset = BehaviourFormSet(queryset=queryset)

    rows = list(zip(formset.forms, queryset))

    return render(request, 'partials/gradebook/dorm_rubric_edit.html', {
        'formset': formset,
        'rows': rows,
        'behaviour': behaviour,
        'student': student,
        'student_class': student_class,
        'breadcrumb_extra': str(student)
    })

@login_required
@role_required('Dorm Mentor', 'Leaders')
def dorm_del(request, pk):
    behaviour = get_object_or_404(
        ReportcardDormitory.objects.select_related('academic_year', 'period', 'level'),
        pk=pk
    )

    student_id = request.GET.get('student')
    student = get_object_or_404(Student, pk=student_id) if student_id else None

    reports = StudentDormitoryReport.objects.filter(behaviour=behaviour)
    if student:
        reports = reports.filter(student=student)

    if request.method == 'POST':
        log_activity(request.user, behaviour, 'delete', f"Deleted behaviour records for {student}")
        reports.delete()
        messages.success(request, "Behaviour records deleted successfully!")
        return redirect('dorm-rubric-table')

    return render(request, 'partials/gradebook/grade_entry_delconf.html', {
        'behaviour': behaviour,
        'student': student,
        'reports': reports,
    })

@login_required
def set_print_dorm_date(request, pk):
    return render(request, "partials/gradebook/print_date_modal.html", {
        "form": RPCPrintDate(initial={"date": timezone.localdate()}),
        "print_url": reverse("dorm-rubric-pdf", args=[pk]),
        "student_id": request.GET.get("student"),
    })

@login_required
@role_required('Dorm Mentor', 'Leaders')
def dorm_pdf(request, pk):
    behaviour = get_object_or_404(
        ReportcardDormitory.objects.select_related('academic_year', 'period', 'level'),
        pk=pk
    )

    student_id = request.GET.get('student')
    student = get_object_or_404(
        Student.objects.select_related('registration_data'), pk=student_id
    )  # no longer optional — always require a student

    reports = StudentDormitoryReport.objects.filter(
        behaviour=behaviour, student=student
    ).select_related('rubric').order_by('rubric__type', 'rubric__index')

    student_class = ClassMember.objects.filter(
        student=student, is_active=True
    ).select_related('kelas').first()

    # ubah header cuma buat laporan asrama
    # INI MASIH BLM FIX YA, LOKASI ASRAMA BELUM DIIMPLEMEN, INI PLACEHOLDER DOANG
    custom = {'school': "ASRAMA SMAK EKUMENE",
              'address': "Putra - Jl. Gading Mas Raya A8 No 11, Kelapa Gading Timur, Jakarta Utara; Klp. Cengkir Bar. X Blok FR2 No.3 RT.2/RW.13, Klp. Gading Tim., Kec. Klp. Gading, Jkt Utara, Daerah Khusus Ibukota Jakarta 14240<br/>Putri - Gading Kirana Barat VII Blok CS No.16, RT.014/RW.008, Jakarta Utara 14240",
              'npsn': None,
              'styles': {
                  'addr': {'spaceAfter': 0.5},
              }}

    user = request.user
    date = datetime.now().strftime("%d %B %Y, %H:%M")

    headmaster = HeadMaster.objects.first()
    homeroom_teacher = student_class.kelas.teacher if student_class else None

    form = RPCPrintDate(request.GET)
    set_date = form.cleaned_data["date"] if form.is_valid() else timezone.localdate()
    signing_date = f"{set_date.day} {INDONESIAN_MONTHS[set_date.month]} {set_date.year}"

    buf = io.BytesIO()
    F4 = (21.0 * cm, 33.0 * cm)
    # HEADER_GAP = 0.5 * cm
    page_width, page_height = F4
    header_height = get_pdf_header_height(page_width)
    doc = SimpleDocTemplate(
        buf,
        pagesize=F4,
        topMargin=header_height + 0.5*cm,
        # bottomMargin=2*cm,
        # leftMargin=2.3*cm,
        # rightMargin=2.3*cm,
    )

    styles, table_style, reportc_table_style = get_pdf_styles()

    flowables = [Spacer(1, 0.0*cm)]

    flowables.append(Paragraph("LAPORAN PENILAIAN SIKAP ASRAMA", styles['title']))
    # flowables.append(Paragraph(
    #     f"{student.registration_data.first_name} {student.registration_data.last_name} — {behaviour.academic_year} / {behaviour.period.period_name} — {behaviour.level}",
    #     styles['subtitle']
    # ))
    if not behaviour.period.period_name:
        term_label = "-"
    elif "Semester 1" in (behaviour.period.period_name or ""):
        term_label = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid else "1<sup rise='2.5' size='7.5'>ST</sup> SEMESTER REPORT CARD"
    elif "Semester 2" in (behaviour.period.period_name or ""):
        term_label = "2<sup rise='2.5' size='7.5'>ND</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid else "2<sup rise='2.5' size='7.5'>ND</sup> SEMESTER REPORT CARD"
    else:
        term_label = behaviour.period.period_name
    sub_title_text = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid else "LAST TERM REPORT CARD"
    flowables.append(Paragraph(term_label, styles['title2']))
    flowables.append(Spacer(1, 0.2*cm))

    acayear = int(behaviour.academic_year.year)

    # kalo ada teks ditukar dengan karakter kosong (jadi nanti yg keisi cuma '1' atau '2')
    period_number = ''.join(filter(str.isdigit, behaviour.period.period_name)) or behaviour.period.period_name

    # isian kata2 untuk header; disetor dalam sebuah array
    DORM_LOC = {
        'F': ["Gading Kirana Barat VII Blok CS No.16, RT.014/RW.008, Jakarta Utara 14240"],
        # 'M': ["• Jl. Gading Mas Raya A8 No 11, Kelapa Gading Timur, Jakarta Utara. <br/>• Klp. Cengkir Bar. X Blok FR2 No.3 RT.2/RW.13, Klp. Gading Tim., Kec. Klp. Gading, Jkt Utara, Daerah Khusus Ibukota Jakarta 14240"]
        'M': [
            "Jl. Gading Mas Raya A8 No 11, Kelapa Gading Timur, Jakarta Utara.", "Klp. Cengkir Bar. X Blok FR2 No.3 RT.2/RW.13, Kelapa Gading Timur, Jakarta Utara"]
    }
    location = DORM_LOC.get(student.registration_data.gender, DORM_LOC['M'])

    loc_style = ParagraphStyle(
        'LocCell', fontName='arial-narrow', fontSize=9, leading=13.5,
        alignment=TA_LEFT,  # or TA_CENTER, to match what you had
    )
    # loc_html = "<br/>".join(
    #     f"<font name='arial-narrow-bold'>Koordinator {i}</font>: {name}"
    #     for i, name in enumerate(staff['coordinators'], 1)
    # )
    location_items = [Paragraph(line, loc_style, bulletText='•') for line in location]

    loc_plain = ParagraphStyle('LocPlain', parent=loc_style, leftIndent=0)

    if len(location) > 1:
        location_items = [Paragraph(line, loc_style, bulletText='•') for line in location]
    else:
        location_items = [Paragraph(location[0], loc_plain)]

    meta_data = [
        ['', 'Nama', ':', f"{student.registration_data.first_name or ''} {student.registration_data.middle_name or ''} {student.registration_data.last_name or ''}".strip(),
         'Kelas', ':', str(student_class.kelas.short_name) if student_class else '-'],
        ['', 'NIS', ':', student.id_number or '-',
         'Semester', ':', period_number],
        ['', 'NISN', ':', student.nisn or '-',
         'Tahun Ajaran', ':', f"{acayear}/{acayear + 1}"],
        # [',', 'Asrama', ':', Paragraph("<br/>".join(location), loc_style),
        #  '', '', '', ''],
        ['', 'Asrama', ':', location_items, '', '', ''],
    ]
    # ORIGINAL VALUES IN CASE SOMETHING GOES WRONG
    # meta_table = Table(meta_data, colWidths=[1.8 * cm, 0.4 * cm, 6.3 * cm, 2.3 * cm, 0.4 * cm, 5.8 * cm])

    # isian array itu dimasukkin ke dlm tabel, sama konfigurasi jarak kiri-kanan antar kolom)
    meta_table = Table(meta_data, colWidths=[0.5 * cm, 2.6 * cm, 0.4 * cm, 11.1 * cm, 2.3 * cm, 0.4 * cm, 2.1 * cm, 0.0 * cm, 5.0 * cm], rowHeights=[0.53 * cm, 0.53 * cm, 0.6 * cm, None])

    # styling tabel
    meta_table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        # ('FONTNAME', (3, 0), (3, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 1.7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ('SPAN', (3, 3), (6, 3)),
    ]))

    # append / catat ke flowables (kertas)
    flowables.append(meta_table)
    flowables.append(Spacer(0, 0.0 * cm))

    RUBRIC_TYPE_PDF_LABELS = {
        "Spiritual": "A. SIKAP SPIRITUAL DAN KARAKTER",
        "Social": "B. SIKAP SOSIAL",
    }

    RUBRIC_TYPE_ORDER = ["Spiritual", "Social"]

    grouped = {}
    for report in reports:
        grouped.setdefault(report.rubric.type, []).append(report)

    for rubric_key in RUBRIC_TYPE_ORDER:
        rows = grouped.get(rubric_key)
        if not rows:
            continue
        # pdf_label = RUBRIC_TYPE_PDF_LABELS.get(rubric_key, rubric_key)
        pdf_label = RUBRIC_TYPE_PDF_LABELS.get(rubric_key, rubric_key)
        pdf_label_content = [
            [f"{pdf_label}"]
        ]
        label_table = Table(pdf_label_content, colWidths=[19.8 * cm])
        # flowables.append(Paragraph(pdf_label, styles['group']))
        label_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow-bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
        ]))
        flowables.append(label_table)
        flowables.append(Spacer(0, 0.0 * cm))

        indikator_style = ParagraphStyle(
            'IndikatorStyle', parent=styles['content'], fontSize=8.3,
        )

        grade_style = ParagraphStyle(
            'GradeStyle', parent=styles['content'], fontSize=8.3, alignment=TA_CENTER
        )

        table_data = [['Indikator', 'Grade', 'Deskripsi']]
        for r in rows:
            table_data.append([
                # Paragraph(r.rubric.description or '-', styles['content']),
                Paragraph(r.rubric.description or '-', indikator_style),
                # Paragraph(str(r.score) or '-', styles['grading']),
                # Paragraph(r.grade or '-', styles['grading']),
                Paragraph(r.grade or '-', grade_style),
                Paragraph(r.description or '-', styles['content']),
            ])

        # col_widths = [9 * cm] + [2.5 * cm] * len(RUBRIC_TYPE_PDF_LABELS)
        # table = Table(table_data, colWidths=[7.5*cm, 1.2*cm, 1.2*cm, 6.6*cm])
        table = Table(table_data, colWidths=[7.1 * cm, 1.1 * cm, 11.2 * cm])
        deskripsi_header_size = 10.2 if rubric_key == 'Social' else 10
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.transparent),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.black),
            ('FONTNAME', (0, 0), (-1, 0), 'arial-narrow'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),  # bump everything up first
            ('FONTSIZE', (2, 1), (2, -1), 9),  # then put Deskripsi (col 2) back down
            ('FONTSIZE', (2, 0), (2, 0), deskripsi_header_size),
            # ('FONTSIZE', (0, 0), (-1, -1), 8),
            # ('FONTSIZE', (0, -1), (-1, 0), 10), # table headers
            # ('FONTSIZE', (0, 0), (-2, -1), 10),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.transparent, colors.transparent]),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('BOX', (0, 0), (-1, -1), 1, colors.black),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
        ]))
        # table.setStyle(table_style)
        # table.setStyle(behav_table)
        flowables.append(table)
        flowables.append(Spacer(1, 0.2*cm))

    # flowables.append(Paragraph(f"Printed by {user} on {date}", styles['footer']))

    page_decorator = partial(get_pdf_page_decorations, user=user, date=date)

    # Signatures
    DORM_STAFF = {
        'F': {'coordinators': ["Keren Hapukh Keziah Cakrawati, M.Pd.", "Iis Dayanti, S.Pd.", "Angel Gabriela Jenesa, S.Pd.", "Raden Sani Lai’a", "Justiani Siriparang"],
              'mentor': "Dr. Lidya Yulianti, M.Th., M.Si."},
        'M': {'coordinators': ["Yunusman Hulu, S.Pd.", "Darman Syah Putra Zendrato. S.Pd.", "Willy Christian Pratama, S.Pd."],
              'mentor': "Dr. Lidya Yulianti, M.Th., M.Si."},
    }
    SIGN_SPACE = 50

    staff = DORM_STAFF.get(student.registration_data.gender, DORM_STAFF['M'])

    sig_style = ParagraphStyle(
        'SigCell', fontName='arial-narrow', fontSize=9, leading=10,
        alignment=TA_LEFT,  # or TA_CENTER, to match what you had
    )
    coord_html = "<br/>".join(
        f"<font name='arial-narrow-bold'>Koordinator {i}</font>: {name}"
        for i, name in enumerate(staff['coordinators'], 1)
    )

    sig_data = [
        ['', 'Mengetahui', f"Jakarta, {signing_date}"],
        ['Koordinator Asrama', 'Kepala Sekolah', 'Kepala Asrama,'],
        [Paragraph(coord_html, sig_style), '', ''],
        ['', headmaster.full_name if headmaster else '-', staff['mentor']],
    ]
    sig_table = Table(sig_data, colWidths=[7 * cm, 4 * cm, 8 * cm],
                      rowHeights=[16, 14, SIGN_SPACE, 30])
    sig_table.setStyle(TableStyle([
        ('VALIGN', (0, 2), (0, 2), 'TOP'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('TOPPADDING', (0, -1), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold'),
        ('FONTNAME', (1, -1), (1, -1), 'arial-narrow-bold')
    ]))
    # flowables.append(sig_table)
    # flowables.append(Spacer(1, 0.3*cm))
    center_style = ParagraphStyle(
        'CenterText', fontSize=9, fontName='arial-narrow',
        alignment=TA_CENTER,
    )
    # flowables.append(Paragraph("Mengetahui,", center_style))
    flowables.append(Spacer(1, 0.1 * cm))
    headmaster_sig_data = [
        ['Kepala Sekolah'],
        [''],
        # ['_________________________'],
        [f"{headmaster.full_name if headmaster else '-'}"]
    ]
    headmaster_sig_table = Table(headmaster_sig_data, colWidths=[9*cm], rowHeights=[16, 23, 30])
    headmaster_sig_table.hAlign = 'CENTER'
    headmaster_sig_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold')
    ]))

    # semua dikumpulin jadi 1 block
    signature_block = [
        sig_table,
        Spacer(1, 0.01 * cm),
        # Paragraph("Mengetahui,", center_style),
        # Spacer(1, 0.01 * cm),
        # headmaster_sig_table,
    ]
    flowables.append(KeepTogether(signature_block))

    doc.header_overrides = custom
    doc.build(flowables, onFirstPage=page_decorator, onLaterPages=page_decorator)
    # doc.build(flowables, onFirstPage=get_pdf_header, onLaterPages=get_pdf_header)
    buf.seek(0)

    filename = f"dorm_{student.id_number if student else behaviour.pk}_{behaviour.level}_{behaviour.period.period_name}.pdf"
    return FileResponse(buf, as_attachment=False, filename=filename)

@login_required
def print_student_transcript(request, pk):
    reportcard = get_object_or_404(
        StudentReportcard.objects.select_related(
            'student__registration_data', 'academic_year', 'period', 'level'
        ),
        pk=pk
    )
    reportcard_mid = StudentReportcard.objects.filter(
    student_id=reportcard.student_id,
    academic_year_id=reportcard.academic_year_id,
    period_id=reportcard.period_id,
    level_id=reportcard.level_id,
    is_mid=True,
).first()

    reportcard_s1 = StudentReportcard.objects.filter(
        student_id=reportcard.student_id,
        academic_year_id=reportcard.academic_year_id,
        period__period_name__icontains='semester 1',
        level_id=reportcard.level_id,
        is_mid=True,
    ).first()

    reportcard_s2 = StudentReportcard.objects.filter(
        student_id=reportcard.student_id,
        academic_year_id=reportcard.academic_year_id,
        period__period_name__icontains='semester 2',
        level_id=reportcard.level_id,
        is_mid=True,
    ).first()

    user = request.user
    student = reportcard.student
    reg = student.registration_data
    midsem = not reportcard.is_mid
    date = datetime.now().strftime("%d %B %Y, %H:%M")

    terms = LearningPeriod.objects.filter(
        academic_year=reportcard.academic_year,
        date_start__lte=reportcard.period.date_end,
        date_end__gte=reportcard.period.date_start,
        period_name__icontains='term'
    ).order_by('date_start')

    term_period = terms.first() if reportcard.is_mid else terms.last()
    term_period = term_period or reportcard.period

    student_class = ClassMember.objects.filter(
        student=student, is_active=True
    ).select_related('kelas').first()

    # A. SIKAP — same pattern as rb_pdf
    behaviour_session = ReportcardBehaviour.objects.filter(
        academic_year=reportcard.academic_year,
        period=reportcard.period,
        is_mid=reportcard.is_mid,
        level=reportcard.level,
    ).first()

    behaviour_reports = StudentBehaviourReport.objects.filter(
        student=student,
        behaviour=behaviour_session,
    ).select_related('rubric') if behaviour_session else StudentBehaviourReport.objects.none()

    spiritual = behaviour_reports.filter(rubric__type='Spiritual').first()
    social = behaviour_reports.filter(rubric__type='Social').first()

    # print_order = ReportCardOrder.objects.all()

    # B. PENGETAHUAN DAN KETERAMPILAN — reiterate from ReportcardGrade (child of StudentReportcard)
    order_subq = ReportCardOrder.objects.filter(
        level=reportcard.level,
        subject=OuterRef('subject')
    ).values('order')[:1]

    # grades = ReportcardGrade.objects.filter(
    #     reportcard=reportcard
    # ).exclude(
    #     subject__is_activity=True
    # ).select_related('subject').annotate(
    #     print_order=Subquery(order_subq)
    # ).order_by(F('print_order').asc(nulls_last=True), 'subject__subject_name')

    # grades = ReportcardGrade.objects.filter(
    #     reportcard=reportcard
    # ).exclude(
    #     subject__is_activity=True
    # ).select_related('subject').annotate(
    #     print_order=Subquery(order_subq)
    # ).order_by(F('print_order').asc(nulls_last=True), 'subject__subject_name')

    # not needed anymore technically, but im just gonna disable just incase
    # grades_ismid = ReportcardGrade.objects.filter(
    #     reportcard=reportcard_mid
    # ).exclude(
    #     subject__is_activity=True
    # ).select_related('subject').annotate(
    #     print_order=Subquery(order_subq)
    # ).order_by(F('print_order').asc(nulls_last=True), 'subject__subject_name')

    mid_scores = dict(
        ReportcardGrade.objects.filter(reportcard=reportcard_mid)
        .values_list('subject_id', 'final_score')
    ) if reportcard_mid else {}

    #OLD
    # grades = ReportcardGrade.objects.filter(
    #     reportcard=reportcard
    # ).exclude(
    #     subject__is_activity=True).select_related('subject')
    # ).order_by('print_order__order').select_related('subject')

    # C. EXTRAKURIKULER — via StudentReportExtra, reversed through reportcard
    # OLD
    # activity_courses = CourseMember.objects.filter(
    #     student=student, is_active=True, course__subject__is_activity=True
    # ).select_related('course', 'course__subject')

    activity_courses = ReportcardGrade.objects.filter(
        reportcard=reportcard,
        subject__is_activity=True
    ).select_related('subject').order_by('subject__subject_name')

    # PROPER QUERY
#     activity_courses = StudentReportExtra.objects.filter(
#     reportcard=reportcard, extra_type='EK'
# ).select_related('reportcard')

    extra_scores = list(StudentReportExtra.objects.filter(
        reportcard=reportcard, extra_type='EK'
    ))

    # OLD
    # extracurricular_rows = []
    # for i, member in enumerate(activity_courses):
    #     matching_extra = extra_scores[i] if i < len(extra_scores) else None
    #     extracurricular_rows.append({
    #         'course_name': member.course.name,
    #         'score': matching_extra.extra_score if matching_extra else '-',
    #         'grade': matching_extra.extra_description if matching_extra else '-',
    #     })

    # D. PENGEMBANGAN DIRI — leave commented for now
    # personal_dev = StudentReportExtra.objects.filter(reportcard=reportcard, extra_type='PD')

    # E. PRESTASI — leave commented for now
    # prestasi = StudentReportExtra.objects.filter(reportcard=reportcard, extra_type='P')

    # F. KETIDAKHADIRAN — StudentAttendance, filtered by student + period date range
    attendance = StudentAttendance.objects.filter(
        student=student,
        attendance_date__gte=reportcard.period.date_start,
        attendance_date__lte=reportcard.period.date_end,
        # attendance_date__gte=term_period.date_start,
        # attendance_date__lte=term_period.date_end,
    )
    attendance_summary = {
        'S': attendance.filter(attendance_type='S').count(),
        'P': attendance.filter(attendance_type='P').count(),
        'A': attendance.filter(attendance_type='A').count(),
    }

    # G. CATATAN WALI KELAS
    ht_comment = reportcard.ht_comment

    # Signatures — HeadMaster, take the first
    headmaster = HeadMaster.objects.first()
    homeroom_teacher = student_class.kelas.teacher if student_class else None

    # ─── PDF SETUP ──────────────────────────────────────────
    HEADER_GAP = 0.5 * cm
    F4 = (21.0 * cm, 33.0 * cm)
    page_width, page_height = F4
    header_height = get_pdf_header_height(page_width)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        # pagesize=landscape(F4),
        pagesize=F4,
        topMargin=header_height + HEADER_GAP,
        bottomMargin=1.5*cm,
        # leftMargin=2.3*cm,
        # rightMargin=2.3*cm,
    )

    styles, table_style, reportc_table_style = get_pdf_styles()
    flowables = [Spacer(1, 0.0*cm)]

    title_text = "LAPORAN TRANSKRIP PESERTA DIDIK"
    if not reportcard.period.period_name:
        term_label = "-"
    elif "Semester 1" in (reportcard.period.period_name or ""):
        term_label = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if reportcard.is_mid else "1<sup rise='2.5' size='7.5'>ST</sup> SEMESTER REPORT CARD"
    elif "Semester 2" in (reportcard.period.period_name or ""):
        term_label = "2<sup rise='2.5' size='7.5'>ND</sup> MID-SEMESTER REPORT CARD" if reportcard.is_mid else "2<sup rise='2.5' size='7.5'>ND</sup> SEMESTER REPORT CARD"
    else:
        term_label = reportcard.period.period_name
    # sub_title_text = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if reportcard.is_mid else "SEMESTER REPORT CARD"
    flowables.append(Paragraph(title_text, styles['title']))
    # flowables.append(Paragraph(sub_title_text, styles['title2']))
    # flowables.append(Paragraph(term_label, styles['title2']))
    flowables.append(Spacer(1, 0.6*cm))

    # convert ke integer biar bisa +1 di dalam array teksnya dibawah
    acayear = int(reportcard.academic_year.year)

    # kalo ada teks ditukar dengan karakter kosong (jadi nanti yg keisi cuma '1' atau '2')
    period_number = ''.join(filter(str.isdigit, reportcard.period.period_name)) or reportcard.period.period_name

    # isian kata2 untuk header; disetor dalam sebuah array
    # meta_data = [
    #     ['', 'Nama', ':', f"{reg.first_name or ''} {reg.middle_name or ''} {reg.last_name or ''}".strip(),
    #      'Semester', ':', period_number],
    #     ['', 'NIS', ':', student.id_number or '-',
    #      # 'Semester', ':', reportcard.period.period_name],
    #      'Tahun Ajaran', ':', f"{acayear}/{acayear + 1}"],
    #     ['', 'NISN', ':', student.nisn or '-',
    #      '', '', ''],
    # ]
    meta_data = [
        ['', 'Nama', ':', f"{reg.first_name or ''} {reg.middle_name or ''} {reg.last_name or ''}".strip()],
        ['', 'NIS', ':', student.id_number or '-'],
        ['', 'NISN', ':', student.nisn or '-'],
    ]
    #ORIGINAL VALUES IN CASE SOMETHING GOES WRONG
    # meta_table = Table(meta_data, colWidths=[1.8 * cm, 0.4 * cm, 6.3 * cm, 2.3 * cm, 0.4 * cm, 5.8 * cm])

    # isian array itu dimasukkin ke dlm tabel, sama konfigurasi jarak kiri-kanan antar kolom)
    # meta_table = Table(meta_data, colWidths=[0.5 * cm, 3.5 * cm, 0.4 * cm, 6.3 * cm, 2.3 * cm, 0.4 * cm, 6.0 * cm])
    meta_table = Table(meta_data, colWidths=[0.5 * cm, 3.5 * cm, 0.4 * cm, 6.3 * cm])

    # styling tabel
    meta_table.setStyle(TableStyle([
        # ('BOX', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        # ('FONTNAME', (3, 0), (3, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 1.7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
    ]))

    # append / catat ke flowables (kertas)
    flowables.append(meta_table)

    # spacing antar konten dibawah
    flowables.append(Spacer(0, 0.5 * cm))

    # A. SIKAP
    # flowables.append(Paragraph("A. SIKAP SPIRITUAL DAN SOSIAL", styles['group']))
    # sikap_data = [['No', 'Sikap', 'Predikat', 'Keterangan']]
    # sikap_data.append(['1', 'Sikap Spiritual', spiritual.grade if spiritual else '-', Paragraph(spiritual.description or '-') if spiritual else '-'])
    # sikap_data.append(['2', 'Sosial', social.grade if social else '-', Paragraph(social.description or '-') if social else '-'])
    # sikap_table = Table(sikap_data, colWidths=[1*cm, 4*cm, 2*cm, 9*cm])
    # sikap_table.setStyle(table_style)
    # flowables.append(sikap_table)
    # flowables.append(Spacer(1, 0.4*cm))

    # # B. PENGETAHUAN DAN KETERAMPILAN
    # show_notes = not reportcard.is_mid
    # if show_notes:
    #     flowables.append(Paragraph("A. INTRAKURIKULER", styles['group']))
    # else:
    #     flowables.append(Paragraph("A. INTRAKURIKULER", styles['group']))

    #OLD, SPACING NOT SYNCED WITH TABLES
    # flowables.append(Paragraph("A. INTRAKURIKULER", styles['group']))
    #NEW ONE USES THE "TABLE" STYLING DEFINED FROM WAY ABOVE THIS FILE TO MATCH THE SPACING WITH THE TABLES (section_header() is the func)

    levels = list(
        GradeLevel.objects.filter(
            students_level_reportcard__student_id=reportcard.student_id,
            students_level_reportcard__academic_year__begin_date__lte=reportcard.academic_year.begin_date,
        ).annotate(first=Min('students_level_reportcard__academic_year__begin_date')).order_by('first')
    )

    # grades = (
    #     ReportcardGrade.objects.filter(
    #         reportcard__student_id=reportcard.student_id, reportcard__level__in=levels,
    #     )
    #     .exclude(subject__is_activity=True)
    #     .select_related('subject', 'reportcard')
    #     .annotate(print_order=Subquery(order_subq))
    #     .order_by(F('print_order').asc(nulls_last=True), 'subject__subject_name',
    #               'reportcard__academic_year__begin_date', 'reportcard__period__date_start')
    # )
    grades = (
        ReportcardGrade.objects.filter(
            reportcard__student_id=reportcard.student_id,
            reportcard__level__in=levels,
            reportcard__is_mid=False,
            reportcard__period__period_name__icontains='semester',
        )
        .exclude(subject__is_activity=True)
        .select_related('subject', 'reportcard__period')
        .annotate(print_order=Subquery(order_subq))
        .order_by(F('print_order').asc(nulls_last=True), 'subject__subject_name',
                  'reportcard__academic_year__begin_date', 'reportcard__period__date_start')
    )

    # rows = {}
    # for g in grades:  # later periods come last, so they overwrite earlier ones
    #     rows.setdefault(g.subject_id, {'name': g.subject.subject_name})[
    #         (g.reportcard.level_id, g.reportcard.is_mid)] = g.final_score
    # rows = {}
    # for g in grades:
    #     sem = 2 if 'semester 2' in g.reportcard.period.period_name.lower() else 1
    #     rows.setdefault(g.subject_id, {'name': g.subject.subject_name})[(g.reportcard.level_id, sem)] = g.final_score
    rows = {}
    for g in grades:
        sem = 2 if 'semester 2' in g.reportcard.period.period_name.lower() else 1
        rows.setdefault(g.subject_id, {'name': g.subject.subject_name})[(g.reportcard.level_id, sem)] = g.final_score

    def pick(r, level_id, sem):
        v = r.get((level_id, sem, False), r.get((level_id, sem, True)))  # final first, mid as stand-in
        return '-' if v is None else str(v)

    grade_data = [
        ['No', 'Mata Pelajaran', *[x for l in levels for x in (l.grade_name, '')]],
        ['', '', *['Sem 1', 'Sem 2'] * len(levels)],
    ]
    semester_col = [['', '', 'Sem 1', 'Sem 2']]




    notes_style = ParagraphStyle('label_notes', parent=styles['label'], fontSize=7, leading=10)
    # grade_data.append(semester_col)
    # for i, g in enumerate(grades, start=1):
    #     row = [str(i), g.subject.subject_name, g.final_score, g.final_score]
    #     grade_data.append(row)
    for i, r in enumerate(rows.values(), start=1):
        grade_data.append([str(i), r['name']] + [str(r.get((l.id, sem), '-')) for l in levels for sem in (1, 2)])

    # for i, g in enumerate(grades, start=1):
    #     grade_data.append([
    #         str(i), g.subject.subject_name,
    #         str(mid_scores.get(g.subject_id, '-')), str(g.final_score),
    #     ])

    # for i, r in enumerate(rows.values(), start=1):
    #     grade_data.append([str(i), r['name']] + [str(r.get((l.id, mid), '-')) for l in levels for mid in (True, False)])

    col_widths = [0.6 * cm, 6.7 * cm] + [1.5 * cm] * (1 * len(levels))

    grade_table = Table(grade_data, colWidths=col_widths)
    grade_table_style = TableStyle(reportc_table_style.getCommands() + [
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (2, 0), (2, -1), 'CENTER'),
        ('ALIGN', (3, 0), (3, -1), 'CENTER'),
        ('ALIGN', (4, 0), (4, -1), 'CENTER'),
        ('SPAN', (0, 0), (0, 1)),  # No
        ('SPAN', (1, 0), (1, 1)),  # Mata Pelajaran
        *[('SPAN', (2 + 2 * k, 0), (3 + 2 * k, 0)) for k in range(len(levels))],
        ('ALIGN', (2, 0), (-1, -1), 'CENTER'),  # every level title, in one command
        ('VALIGN', (0, 0), (1, 1), 'MIDDLE'),
    ])


    grade_table.setStyle(grade_table_style)
    flowables.append(grade_table)
    # flowables.append(Spacer(1, 0.4*cm))


    # D. PENGEMBANGAN DIRI — commented out, no data source wired yet
    # flowables.append(Paragraph("D. PENGEMBANGAN DIRI", styles['group']))
    # pd_data = [['No', 'Mata Pelajaran', 'Predikat']]
    # for i, pd in enumerate(personal_dev, start=1):
    #     pd_data.append([str(i), pd.extra_notes or '-', pd.extra_description or '-'])
    # pd_table = Table(pd_data, colWidths=[1*cm, 11*cm, 4*cm])
    # pd_table.setStyle(table_style)
    # flowables.append(pd_table)
    # flowables.append(Spacer(1, 0.4*cm))

    # E. PRESTASI — commented out, no data source wired yet
    # flowables.append(Paragraph("E. PRESTASI", styles['group']))
    # prestasi_data = [['No', 'Jenis Kegiatan', 'Predikat']]
    # for i, p in enumerate(prestasi, start=1):
    #     prestasi_data.append([str(i), p.extra_notes or '-', p.extra_description or '-'])
    # prestasi_table = Table(prestasi_data, colWidths=[1*cm, 11*cm, 4*cm])
    # prestasi_table.setStyle(table_style)
    # flowables.append(prestasi_table)
    # flowables.append(Spacer(1, 0.4*cm))

    # flowables.append(Spacer(1, 0.4 * cm))


    # Signatures
    # sig_data = [
    #
    #     # ['Orang Tua/Wali', 'Wali Kelas,'],
    #     # ['Peserta Didik,', ''],
    #     # ['', ''],
    #     # ['_________________________', f"{homeroom_teacher.fullname_wtitle if homeroom_teacher else '-'}"],
    # ]
    # sig_table = Table(sig_data, colWidths=[9*cm, 9*cm])
    # sig_table.setStyle(TableStyle([
    #     ('FONTSIZE', (0, 0), (-1, -1), 9),
    #     ('TOPPADDING', (0, 0), (-1, -1), 1),
    #     ('TOPPADDING', (0, -1), (-1, -1), 1),
    #     ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
    #     ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
    #     ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold')
    # ]))
    # flowables.append(sig_table)
    # flowables.append(Spacer(1, 0.3*cm))
    center_style = ParagraphStyle(
        'CenterText', fontSize=9, fontName='arial-narrow',
        alignment=TA_CENTER,
    )
    # flowables.append(Paragraph("Mengetahui,", center_style))
    flowables.append(Spacer(1, 0.5 * cm))
    headmaster_sig_data = [
        ['', '', f"Jakarta, {signing_date}"],
        ['', '', 'Kepala Sekolah'],
        ['', '', ''],
        # ['_________________________'],
        ['', '',  f"{headmaster.full_name if headmaster else '-'}"]
    ]
    headmaster_sig_table = Table(headmaster_sig_data, colWidths=[6*cm], rowHeights=[16, 16, 23, 30])
    headmaster_sig_table.hAlign = 'CENTER'
    headmaster_sig_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold')
    ]))

    # semua dikumpulin jadi 1 block
    signature_block = [
        # Paragraph("Mengetahui,", center_style),
        Spacer(1, 0.01 * cm),
        headmaster_sig_table,
    ]
    flowables.append(KeepTogether(signature_block))
    # flowables.append(Paragraph(f"Kepala Sekolah — {headmaster.full_name if headmaster else '-'}", styles['label']))

    page_decorator = partial(get_pdf_page_decorations, user=user, date=date)
    doc.build(flowables, onFirstPage=page_decorator, onLaterPages=page_decorator)
    buf.seek(0)

    filename = f"transcript_{student.id_number}_{reportcard.period.period_name}.pdf"

    return FileResponse(buf, as_attachment=False, filename=filename)


@login_required
def student_transcript_select(request):
    user = request.user
    teacher = Teacher.objects.filter(user=user).first()
    homeroom_class = Class.objects.filter(teacher=teacher).first() if teacher else None

    order_field, sort_by, sort_dir = get_sort_params(request, {
        'student':       'student__registration_data__first_name',
        'academic_year': 'academic_year__year',
        'period':        'period__period_name',
        'is_mid':        'is_mid',
        'level':         'level__grade_name',
    }, default_sort='student')

    reportcards = StudentReportcard.objects.filter(is_mid=False).select_related(
        'student__registration_data', 'academic_year', 'period', 'level'
    )

    if homeroom_class and not user.is_staff:
        reportcards = reportcards.filter(
            student__classmember__kelas=homeroom_class,
            student__classmember__is_active=True,
        ).distinct()

    reportcards = apply_filters(reportcards, request, {
        'year':   'academic_year_id',
        'period': 'period_id',
        'level':  'level_id',
    })

    search_query = request.GET.get('q', '')
    if search_query:
        reportcards = reportcards.filter(
            Q(student__registration_data__first_name__icontains=search_query) |
            Q(student__registration_data__last_name__icontains=search_query) |
            Q(student__id_number__icontains=search_query)
        )

    reportcards = reportcards.order_by(order_field)

    pnation = Paginator(reportcards, 9)
    pnation_reportcards = pnation.get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/transcript_select.html', {
        'pnation_reportcards': pnation_reportcards,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'extra_filters': [
            {
                'label': 'Academic Year',
                'param': 'year',
                'options': AcademicYear.objects.all(),
                'selected': request.GET.get('year', ''),
            },
            {
                'label': 'Period',
                'param': 'period',
                'options': LearningPeriod.objects.filter(period_name__icontains='semester'),
                'selected': request.GET.get('period', ''),
            },
            {
                'label': 'Level',
                'param': 'level',
                'options': GradeLevel.objects.all(),
                'selected': request.GET.get('level', ''),
            },
        ],
    })


# def get_cpmp_edit(request):
#     form = GetCpmpListForEdit(user=request.user)
#     acayear_id = request.GET.get('academic_year')
#     level_id = request.GET.get('level')
#     subject_id = request.GET.get('subject')
#
#     selected_cpmp = CapaianPemelajaranMataPelajaran.objects.none()
#     if acayear_id and level_id and subject_id:
#         selected_cpmp = CapaianPemelajaranMataPelajaran.objects.filter(
#             academic_year_id=acayear_id,
#             level_id=level_id,
#             subject_id=subject_id,
#         ).select_related('academic_year', 'level', 'subject')
#
#     return render(request, 'partials/gradebook/cpmp_edit.html', {
#         'form': form,
#         'selected_cpmp': selected_cpmp,
#     })

# @method_decorator(perm_required('gradebook.change_reportcardnarrationtemplate'), name='dispatch')
@method_decorator(role_required('Teachers', 'Leaders'), name='dispatch')
class FinalRPCNarrationForm(LoginRequiredMixin, SessionWizardView):
    template_name = "partials/gradebook/rpc_final_narration.html"

    form_list = [
        ("0", GetRPCAcademicNarration),
        ("1", RPCNarrationCreateFormFormset),
    ]

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)
        if step == '0':
            kwargs['user'] = self.request.user
        return kwargs

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            data0 = self.get_cleaned_data_for_step('0')
            if not data0:
                return initial

            # one query: saved template text per grade -> text_A ... text_E
            saved = ReportcardNarrationTemplate.objects.filter(
                subject=data0['subject'], level=data0['level']
            ).values_list('lookup_grade', 'text')
            return {f'text_{grade}': text or '' for grade, text in saved}

        return initial

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)
        data0 = self.get_cleaned_data_for_step('0')
        if data0:
            context.update({
                'selected_academic_year': data0.get('academic_year'),
                'selected_period': data0.get('period'),
                'selected_level': data0.get('level'),
                'selected_subject': data0.get('subject'),
            })
        return context

    def done(self, form_list, **kwargs):
        data0 = form_list[0].cleaned_data
        data1 = form_list[1].cleaned_data
        texts = {code: data1[f'text_{code}'] for code, _ in GRADE_CHOICES}

        # pengecekan kalo ini record template yg baru ato bukan
        is_new = not ReportcardNarrationTemplate.objects.filter(
            subject=data0['subject'], level=data0['level']
        ).exists()

        with transaction.atomic():
            rows = []
            for code, text in texts.items():
                row, _ = ReportcardNarrationTemplate.objects.update_or_create(
                    subject=data0['subject'], level=data0['level'], lookup_grade=code,
                    defaults={'text': text},
                )
                rows.append(row)

            # apply to existing grades of this subject / level / year / period (final report cards only)
            grades = ReportcardGrade.objects.filter(
                subject=data0['subject'],
                reportcard__level=data0['level'],
                reportcard__academic_year=data0['academic_year'],
                reportcard__period=data0['period'],
                reportcard__is_mid=False,
            ).select_related('reportcard__student__registration_data')
            if not (is_new or data1['overwrite']):
                grades = grades.filter(Q(teacher_notes__isnull=True) | Q(teacher_notes=''))

            to_update = []
            for g in grades:
                text = texts.get(g.final_grade)
                if not text:
                    continue
                reg = g.reportcard.student.registration_data
                g.teacher_notes = text.replace("[Nama Siswa]", f"{reg.first_name} {reg.last_name}")
                to_update.append(g)
            ReportcardGrade.objects.bulk_update(to_update, ['teacher_notes'], batch_size=200)
            
            log_activity(
                self.request.user, rows[0], 'add' if is_new else 'change',
                f"{'Created' if is_new else 'Updated'} narration templates for {data0['subject']} / {data0['level']}, "
                f"applied to {len(to_update)} existing narration(s) of {data0['period']}"
            )

        messages.success(
            self.request,
            f"Saved narration templates for {data0['subject']} / {data0['level']} "
            f"and applied them to {len(to_update)} existing narration(s)."
        )

        return redirect('rp-narration-create')

def narr_scope(user):
    """Narration templates this user may see/edit: admins all, teachers only their (subject, level) pairs."""
    if user.is_staff or user.is_superuser:
        return ReportcardNarrationTemplate.objects.all()
    teacher = Teacher.objects.filter(user=user).first()
    if not teacher:
        return ReportcardNarrationTemplate.objects.none()
    return ReportcardNarrationTemplate.objects.filter(
        Exists(Course.objects.filter(teacher=teacher, subject=OuterRef('subject'), level=OuterRef('level')))
    )

# night fix
def apply_rubric_texts(report_model, academic_year, rubric, texts, old_texts, period=None, level=None):
    """Write rubric template texts into the existing narrations of one academic year / rubric (mid + final).

    - blank narrations get the text (only inside period / level, if given)
    - narrations still showing the old template text follow the new one, across the whole year,
      since there is one template per year / rubric (a partial update would leave the rest looking hand-written)
    - anything else was written by hand (e.g. in the report edit view) and is left alone
    bulk_update() skips the signals. Returns how many narrations changed.
    """
    reports = report_model.objects.filter(
        rubric=rubric, behaviour__academic_year=academic_year,
    ).select_related('student__registration_data')
    scope = {}
    if period:
        scope['behaviour__period'] = period
    if level:
        scope['behaviour__level'] = level
    if scope:   # skip blank narrations outside period / level
        reports = reports.exclude((Q(description__isnull=True) | Q(description='')) & ~Q(**scope))

    to_update = []
    for r in reports:
        new_text, old_text = texts.get(r.grade), old_texts.get(r.grade)
        if not new_text:
            continue
        reg = r.student.registration_data
        name = f"{reg.first_name} {reg.last_name}"
        untouched = not r.description or (old_text and r.description == old_text.replace("[Nama Siswa]", name))
        rendered = new_text.replace("[Nama Siswa]", name)
        if untouched and r.description != rendered:
            r.description = rendered
            to_update.append(r)
    report_model.objects.bulk_update(to_update, ['description'], batch_size=200)
    return len(to_update)


@login_required
@role_required('Teachers', 'Leaders')
def rpc_narr_table(request):
    user = request.user
    is_admin = user.is_staff or user.is_superuser
    teacher = Teacher.objects.filter(user=user).first()   # login_required => user is authenticated

    # base queryset + dropdown options, scoped to what this user teaches
    if is_admin:
        narr_data = ReportcardNarrationTemplate.objects.all()
        subjects, levels = Subject.objects.all(), GradeLevel.objects.all()
    elif teacher:
        # only (subject, level) pairs this teacher has a course for; Exists = no join duplicates
        narr_data = ReportcardNarrationTemplate.objects.filter(
            Exists(Course.objects.filter(
                teacher=teacher, subject=OuterRef('subject'), level=OuterRef('level')
            ))
        )
        subjects = Subject.objects.filter(course__teacher=teacher).distinct()
        levels = GradeLevel.objects.filter(course__teacher=teacher).distinct()
    else:
        narr_data = ReportcardNarrationTemplate.objects.none()
        subjects, levels = Subject.objects.none(), GradeLevel.objects.none()

    # sorting
    order_field, sort_by, sort_dir = get_sort_params(request, {
        'subject': 'subject__subject_name',
        'level': 'level__grade_name',
        'grade': 'lookup_grade',
    }, default_sort='subject')

    # filtering — BEFORE pagination
    narr_data = apply_filters(narr_data, request, {
        'subject': 'subject_id',
        'level': 'level_id',
    })

    # search — BEFORE pagination
    search_query = request.GET.get('q', '')
    if search_query:
        narr_data = narr_data.filter(
            Q(text__icontains=search_query) |
            Q(subject__subject_name__icontains=search_query) |
            Q(level__grade_name__icontains=search_query)
        )

    # apply sort AFTER filtering (tie-breakers keep pages stable)
    # narr_data = narr_data.select_related('subject', 'level').order_by(
    #     order_field, 'subject__subject_name', 'level__grade_name', 'lookup_grade'
    # )
    narr_data = (
        narr_data
        .values('subject_id', 'level_id',
                subject_name=F('subject__subject_name'), level_name=F('level__grade_name'))
        .annotate(first_id=Min('id'))
        .order_by(order_field, 'subject_name', 'level_name')
    )

    # pagination — LAST
    pnation = Paginator(narr_data, 9)
    pnation_narr_data = pnation.get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/rpc_final_narrative_table.html', {
        'pnation_narr_data': pnation_narr_data,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'extra_filters': [
            {
                'label': 'Subject',
                'param': 'subject',
                'options': subjects,
                'selected': request.GET.get('subject', ''),
            },
            {
                'label': 'Level',
                'param': 'level',
                'options': levels,
                'selected': request.GET.get('level', ''),
            },
        ],
    })

    if user.is_staff or user.is_superuser:
        return ReportcardNarrationTemplate.objects.all()
    teacher = Teacher.objects.filter(user=user).first()
    if not teacher:
        return ReportcardNarrationTemplate.objects.none()
    return ReportcardNarrationTemplate.objects.filter(
        Exists(Course.objects.filter(teacher=teacher, subject=OuterRef('subject'), level=OuterRef('level')))
    )





@login_required
@role_required('Teachers', 'Leaders')
# @perm_required('gradebook.change_reportcardnarrationtemplate')
def rpc_narr_edit(request, pk):
    # the row clicked in the table decides which subject/level pair gets edited
    instance = get_object_or_404(narr_scope(request.user).select_related('subject', 'level'), pk=pk)

    NarrFormSet = modelformset_factory(
        ReportcardNarrationTemplate, fields=['text'], extra=0,
        widgets={'text': forms.Textarea(attrs={'rows': 4, 'class': 'textarea textarea-bordered w-full'})},
    )
    formset = NarrFormSet(
        request.POST or None,
        queryset=ReportcardNarrationTemplate.objects.filter(
            subject=instance.subject, level=instance.level
        ).order_by('lookup_grade'),
    )

    if request.method == 'POST' and formset.is_valid():
        pair = ReportcardNarrationTemplate.objects.filter(subject=instance.subject, level=instance.level)
        old_texts = dict(pair.values_list('lookup_grade', 'text'))      # template text BEFORE saving
        changed = formset.save()    # only the grade texts that were actually edited
        if changed:
            log_activity(request.user, instance, 'change',
                         f"Updated narration templates for {instance.subject} / {instance.level} "
                         f"(grade {', '.join(o.lookup_grade for o in changed)})")

        def fill(text, reg):
            return text.replace("[Nama Siswa]", f"{reg.first_name} {reg.last_name}")

        updated = 0
        with transaction.atomic():
            formset.save()
            new_texts = dict(pair.values_list('lookup_grade', 'text'))  # template text AFTER saving

            # latest academic year = "current"; older years stay untouched
            academic_year = AcademicYear.objects.order_by('-year').first()
            if academic_year:
                grades = ReportcardGrade.objects.filter(
                    subject=instance.subject,
                    reportcard__level=instance.level,
                    reportcard__academic_year=academic_year,
                    reportcard__is_mid=False,
                ).select_related('reportcard__student__registration_data')

                to_update = []
                for g in grades:
                    new = new_texts.get(g.final_grade)
                    if not new:
                        continue
                    reg = g.reportcard.student.registration_data
                    old = old_texts.get(g.final_grade)

                    # only touch notes that are empty or still equal to the OLD template (teacher never edited them)
                    untouched = not g.teacher_notes or (old and g.teacher_notes == fill(old, reg))
                    if not untouched:
                        continue

                    text = fill(new, reg)
                    if text != g.teacher_notes:
                        g.teacher_notes = text
                        to_update.append(g)

                ReportcardGrade.objects.bulk_update(to_update, ['teacher_notes'], batch_size=200)
                updated = len(to_update)

        messages.success(
            request,
            f"Saved narration templates for {instance.subject} / {instance.level} "
            f"and updated {updated} existing narration(s)."
        )
        next_url = request.POST.get('next') or request.GET.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect('rp-narration-table')       # <- change to your table's url name

    return render(request, 'partials/gradebook/rpc_final_narrative_edit.html', {
        'formset': formset,
        'instance': instance,
    })

@login_required
@role_required('Teachers', 'Leaders')
def rpc_narr_del(request, pk):
    narration = get_object_or_404(narr_scope(request.user).select_related('subject', 'level'), pk=pk)

    # the whole subject/level pair (all its grades), same as one row in the table
    narrations = ReportcardNarrationTemplate.objects.filter(
        subject=narration.subject, level=narration.level
    )

    if request.method == 'POST':
        log_activity(request.user, narration, 'delete',
                     f"Deleted narration templates for {narration.subject} / {narration.level}")
        deleted, _ = narrations.delete()
        messages.success(request, f"Deleted {deleted} narration template(s).")
        return redirect('rp-narration-table')       # <- your table's url name

    return render(request, 'partials/gradebook/grade_entry_delconf.html', {
        'narration': narration,
        'narrations': narrations,
    })
def behaviour_narr_access(user):      # <- who may use these templates (change this line only)
    return user.is_authenticated and (user.is_staff or user.is_superuser or Class.objects.filter(teacher__user=user).exists())


def behaviour_narr_scope(user):
    qs = ReportcardRubricTemplate.objects.filter(type='B')
    return qs if behaviour_narr_access(user) else qs.none()

@method_decorator(role_required('Teachers', 'Leaders'), name='dispatch')
class BehaviourNarrationWizard(LoginRequiredMixin, SessionWizardView):
    template_name = "partials/gradebook/behaviour_narr.html"

    form_list = [
        ("0", GetBehaviourRubricNarration),
        ("1", RubricBehaviourNarrationCreateFormFormset),
    ]

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            data0 = self.get_cleaned_data_for_step('0')
            if not data0:
                return initial

            # one query: saved template text per grade -> text_A ... text_E
            saved = ReportcardRubricTemplate.objects.filter(
                academic_year=data0['academic_year'], rubric=data0['rubric'], type='B'
            ).values_list('lookup_grade', 'text')
            return {f'text_{grade}': text or '' for grade, text in saved}

        return initial

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)
        data0 = self.get_cleaned_data_for_step('0')
        if data0:
            context.update({
                'selected_academic_year': data0.get('academic_year'),
                'selected_rubric': data0.get('rubric'),
                'selected_period': data0.get('period'),
                'selected_level': data0.get('level'),
            })
        return context

    def done(self, form_list, **kwargs):
        data0, data1 = form_list[0].cleaned_data, form_list[1].cleaned_data
        texts = {code: data1[f'text_{code}'] for code, _ in GRADE_CHOICES}
        lookup = {'academic_year': data0['academic_year'], 'rubric': data0['rubric'], 'type': 'B'}
        old_texts = dict(ReportcardRubricTemplate.objects.filter(**lookup).values_list('lookup_grade', 'text'))
        is_new = not old_texts

        with transaction.atomic():
            rows = []
            for code, text in texts.items():
                row, _ = ReportcardRubricTemplate.objects.update_or_create(
                    **lookup, lookup_grade=code, defaults={'text': text},
                )
                rows.append(row)

            # blank narrations get the texts, untouched ones follow them, hand-written ones stay
            applied = apply_rubric_texts(StudentBehaviourReport, data0['academic_year'], data0['rubric'], texts, old_texts,
                                         data0['period'], data0['level'])

            log_activity(
                self.request.user, rows[0], 'add' if is_new else 'change',
                f"{'Created' if is_new else 'Updated'} behaviour narration templates for "
                f"{data0['rubric'].get_type_display()} / {data0['academic_year']}, "
                f"applied to {applied} existing narration(s)"
            )

        messages.success(
            self.request,
            f"Saved behaviour narration templates for {data0['rubric'].get_type_display()} / {data0['academic_year']} "
            f"and applied them to {applied} existing narration(s)."
        )
        return redirect('rb-narration-create')


@login_required
@role_required('Teachers', 'Leaders')
def behaviour_narr_table(request):
    narr_data = behaviour_narr_scope(request.user)

    order_field, sort_by, sort_dir = get_sort_params(request, {
        'year': 'year_name',
        'rubric': 'rubric_name',
        'period': 'period_name',
        'level': 'level_name',
    }, default_sort='year')

    narr_data = apply_filters(narr_data, request, {
        'academic_year': 'academic_year_id',
        'rubric': 'rubric_id',
        'period': 'academic_year__reportcardbehaviour__period_id',
        'level': 'academic_year__reportcardbehaviour__level_id',
    })

    search_query = request.GET.get('q', '')
    if search_query:
        narr_data = narr_data.filter(
            Q(text__icontains=search_query) |
            Q(rubric__description__icontains=search_query) |
            Q(academic_year__year__icontains=search_query) |
            Q(academic_year__reportcardbehaviour__period__period_name__icontains=search_query) |
            Q(academic_year__reportcardbehaviour__level__grade_name__icontains=search_query)
        )

    # one row per academic year / rubric pair (its grade texts), like the subject/level rows
    narr_data = (
        narr_data
        .values('academic_year_id', 'rubric_id', year_name=F('academic_year__year'), rubric_name=F('rubric__description'), period_name=F('academic_year__reportcardbehaviour__period__period_name'), level_name=F('academic_year__reportcardbehaviour__level__grade_name'))
        .annotate(first_id=Min('id'), n_grades=Count('lookup_grade', distinct=True))
        .order_by(order_field, 'rubric_name', 'period_name', 'level_name')
    )

    pnation = Paginator(narr_data, 9)
    pnation_narr_data = pnation.get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/behaviour_narr_table.html', {
        'pnation_narr_data': pnation_narr_data,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'academic_years': AcademicYear.objects.all(),
        'rubrics': Rubric.objects.order_by('type', 'index'),
        'selected_year': request.GET.get('academic_year', ''),
        'selected_rubric': request.GET.get('rubric', ''),
        'periods': LearningPeriod.objects.filter(period_name__icontains='semester').select_related('academic_year'),
        'levels': GradeLevel.objects.all(),
        'selected_period': request.GET.get('period', ''),
        'selected_level': request.GET.get('level', ''),
    })


@login_required
@role_required('Teachers', 'Leaders')
def behaviour_narr_edit(request, pk):
    # the row clicked in the table decides which academic year / rubric pair gets edited
    instance = get_object_or_404(behaviour_narr_scope(request.user).select_related('academic_year', 'rubric'), pk=pk)

    NarrFormSet = modelformset_factory(
        ReportcardRubricTemplate,
        fields=['text'],
        extra=0,
        widgets={'text': forms.Textarea(attrs={'rows': 4, 'class': 'textarea textarea-bordered w-full'})},
    )
    formset = NarrFormSet(
        request.POST or None,
        queryset=ReportcardRubricTemplate.objects.filter(
            academic_year=instance.academic_year, rubric=instance.rubric, type='B'
        ).order_by('lookup_grade', 'id'),
    )

    if request.method == 'POST' and formset.is_valid():
        old_texts = dict(formset.get_queryset().values_list('lookup_grade', 'text'))    # read before the save
        with transaction.atomic():
            changed = formset.save()    # only the grade texts that were actually edited
            texts = dict(formset.get_queryset().values_list('lookup_grade', 'text'))
            # blank narrations get the texts, untouched ones follow the edit, hand-written ones stay
            applied = apply_rubric_texts(StudentBehaviourReport, instance.academic_year, instance.rubric, texts, old_texts)
        if changed or applied:
            log_activity(request.user, instance, 'change',
                         f"Updated behaviour narration templates for {instance.rubric.get_type_display()} / {instance.academic_year} "
                         f"(grade {', '.join(o.lookup_grade for o in changed) or '-'}), applied to {applied} existing narration(s)")
        messages.success(request, f"Saved behaviour narration templates for {instance.rubric.get_type_display()} / {instance.academic_year} "
                                  f"and applied them to {applied} existing narration(s).")
        next_url = request.POST.get('next') or request.GET.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect('rb-narration-table')

    return render(request, 'partials/gradebook/behaviour_narr_edit.html', {'formset': formset, 'instance': instance})


@login_required
@role_required('Teachers', 'Leaders')
def behaviour_narr_del(request, pk):
    if not (request.user.is_staff or request.user.is_superuser):    # same as the delete icon: admins only
        raise Http404

    narration = get_object_or_404(behaviour_narr_scope(request.user).select_related('academic_year', 'rubric'), pk=pk)

    # a period / level row of the table: clear those students' narrations, keep the template texts (shared by all levels)
    period_id, level_id = request.GET.get('period'), request.GET.get('level')
    if period_id and level_id:
        period, level = get_object_or_404(LearningPeriod, pk=period_id), get_object_or_404(GradeLevel, pk=level_id)
        reports = StudentBehaviourReport.objects.filter(
            rubric=narration.rubric,
            behaviour__academic_year=narration.academic_year,
            behaviour__period=period,
            behaviour__level=level,
        ).exclude(Q(description__isnull=True) | Q(description=''))

        if request.method == 'POST':
            cleared = reports.update(description=None)     # .update() skips the signals, so nothing gets re-filled
            log_activity(request.user, narration, 'change',
                         f"Cleared {cleared} behaviour narration(s) of {narration.rubric.get_type_display()} / {level} / {period}")
            messages.success(request, f"Cleared {cleared} narration(s) of {level} / {period}. The template texts are kept.")
            return redirect('rb-narration-table')

        return render(request, 'partials/gradebook/grade_entry_delconf.html', {
            'narration': narration, 'period': period, 'level': level, 'n_reports': reports.count(),
        })

    # the whole academic year / rubric pair (all its grades), same as one row in the table
    narrations = ReportcardRubricTemplate.objects.filter(
        academic_year=narration.academic_year, rubric=narration.rubric, type='B'
    )

    if request.method == 'POST':
        log_activity(request.user, narration, 'delete',
                     f"Deleted behaviour narration templates for {narration.rubric.get_type_display()} / {narration.academic_year}")
        deleted, _ = narrations.delete()
        messages.success(request, f"Deleted {deleted} narration template(s).")
        return redirect('rb-narration-table')

    return render(request, 'partials/gradebook/grade_entry_delconf.html', {
        'narration': narration,
        'narrations': narrations,
    })


# DORM NARRATION
def dorm_narr_scope(user):
    qs = ReportcardRubricTemplate.objects.filter(type='D')
    return qs if behaviour_narr_access(user) else qs.none()

@method_decorator(role_required('Dorm Mentor', 'Leaders'), name='dispatch')
class DormNarrationWizard(LoginRequiredMixin, SessionWizardView):
    template_name = "partials/gradebook/dorm_narr.html"

    form_list = [
        ("0", GetDormRubricNarration),
        ("1", RubricDormNarrationCreateFormFormset),
    ]

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            data0 = self.get_cleaned_data_for_step('0')
            if not data0:
                return initial

            # one query: saved template text per grade -> text_A ... text_E
            saved = ReportcardRubricTemplate.objects.filter(
                academic_year=data0['academic_year'], rubric=data0['rubric'], type='D'
            ).values_list('lookup_grade', 'text')
            return {f'text_{grade}': text or '' for grade, text in saved}

        return initial

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)
        data0 = self.get_cleaned_data_for_step('0')
        if data0:
            context.update({
                'selected_academic_year': data0.get('academic_year'),
                'selected_rubric': data0.get('rubric'),
                'selected_period': data0.get('period'),
                'selected_level': data0.get('level'),
            })
        return context

    def done(self, form_list, **kwargs):
        data0, data1 = form_list[0].cleaned_data, form_list[1].cleaned_data
        texts = {code: data1[f'text_{code}'] for code, _ in GRADE_CHOICES}
        lookup = {'academic_year': data0['academic_year'], 'rubric': data0['rubric'], 'type': 'D'}
        old_texts = dict(ReportcardRubricTemplate.objects.filter(**lookup).values_list('lookup_grade', 'text'))
        is_new = not old_texts

        with transaction.atomic():
            rows = []
            for code, text in texts.items():
                row, _ = ReportcardRubricTemplate.objects.update_or_create(
                    **lookup, lookup_grade=code, defaults={'text': text},
                )
                rows.append(row)

            # blank narrations get the texts, untouched ones follow them, hand-written ones stay
            applied = apply_rubric_texts(StudentDormitoryReport, data0['academic_year'], data0['rubric'], texts, old_texts,
                                         data0['period'], data0['level'])

            log_activity(
                self.request.user, rows[0], 'add' if is_new else 'change',
                f"{'Created' if is_new else 'Updated'} dormitory behaviour narration templates for "
                f"{data0['rubric'].get_type_display()} / {data0['academic_year']}, "
                f"applied to {applied} existing narration(s)"
            )

        messages.success(
            self.request,
            f"Saved dormitory behaviour narration templates for {data0['rubric'].get_type_display()} / {data0['academic_year']} "
            f"and applied them to {applied} existing narration(s)."
        )
        return redirect('dorm-narration-create')


@login_required
@role_required('Dorm Mentor', 'Leaders')
def dorm_narr_table(request):
    narr_data = dorm_narr_scope(request.user)

    order_field, sort_by, sort_dir = get_sort_params(request, {
        'year': 'year_name',
        'rubric': 'rubric_name',
        'period': 'period_name',
        'level': 'level_name',
    }, default_sort='year')

    narr_data = apply_filters(narr_data, request, {
        'academic_year': 'academic_year_id',
        'rubric': 'rubric_id',
        'period': 'academic_year__reportcarddormitory__period_id',     # period / level come from the Dormitory report cards of that year
        'level': 'academic_year__reportcarddormitory__level_id',
    })

    search_query = request.GET.get('q', '')
    if search_query:
        narr_data = narr_data.filter(
            Q(text__icontains=search_query) |
            Q(rubric__description__icontains=search_query) |
            Q(academic_year__year__icontains=search_query) |
            Q(academic_year__reportcarddormitory__period__period_name__icontains=search_query) |
            Q(academic_year__reportcarddormitory__level__grade_name__icontains=search_query)
        )

    # one row per academic year / rubric pair, split by each period / level that has report cards that year
    narr_data = (
        narr_data
        .values('academic_year_id', 'rubric_id', year_name=F('academic_year__year'), rubric_name=F('rubric__description'),
                period_name=F('academic_year__reportcarddormitory__period__period_name'), level_name=F('academic_year__reportcarddormitory__level__grade_name'),
                period_id=F('academic_year__reportcarddormitory__period'), level_id=F('academic_year__reportcarddormitory__level'))
        .annotate(first_id=Min('id'), n_grades=Count('lookup_grade', distinct=True))
        .order_by(order_field, 'rubric_name', 'period_name', 'level_name')
    )

    pnation = Paginator(narr_data, 9)
    pnation_narr_data = pnation.get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/dorm_narr_table.html', {
        'pnation_narr_data': pnation_narr_data,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        'academic_years': AcademicYear.objects.all(),
        'rubrics': Rubric.objects.order_by('type', 'index'),
        'selected_year': request.GET.get('academic_year', ''),
        'selected_rubric': request.GET.get('rubric', ''),
        'periods': LearningPeriod.objects.filter(period_name__icontains='semester').select_related('academic_year'),
        'levels': GradeLevel.objects.all(),
        'selected_period': request.GET.get('period', ''),
        'selected_level': request.GET.get('level', ''),
    })


@login_required
@role_required('Dorm Mentor', 'Leaders')
def dorm_narr_edit(request, pk):
    # the row clicked in the table decides which academic year / rubric pair gets edited
    instance = get_object_or_404(dorm_narr_scope(request.user).select_related('academic_year', 'rubric'), pk=pk)

    NarrFormSet = modelformset_factory(
        ReportcardRubricTemplate,
        fields=['text'],
        extra=0,
        widgets={'text': forms.Textarea(attrs={'rows': 4, 'class': 'textarea textarea-bordered w-full'})},
    )
    formset = NarrFormSet(
        request.POST or None,
        queryset=ReportcardRubricTemplate.objects.filter(
            academic_year=instance.academic_year, rubric=instance.rubric, type='D'
        ).order_by('lookup_grade', 'id'),
    )

    if request.method == 'POST' and formset.is_valid():
        old_texts = dict(formset.get_queryset().values_list('lookup_grade', 'text'))    # read before the save
        with transaction.atomic():
            changed = formset.save()    # only the grade texts that were actually edited
            texts = dict(formset.get_queryset().values_list('lookup_grade', 'text'))
            # blank narrations get the texts, untouched ones follow the edit, hand-written ones stay
            applied = apply_rubric_texts(StudentDormitoryReport, instance.academic_year, instance.rubric, texts, old_texts)
        if changed or applied:
            log_activity(request.user, instance, 'change',
                         f"Updated dormitory behaviour narration templates for {instance.rubric.get_type_display()} / {instance.academic_year} "
                         f"(grade {', '.join(o.lookup_grade for o in changed) or '-'}), applied to {applied} existing narration(s)")
        messages.success(request, f"Saved dormitory behaviour narration templates for {instance.rubric.get_type_display()} / {instance.academic_year} "
                                  f"and applied them to {applied} existing narration(s).")
        next_url = request.POST.get('next') or request.GET.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect('dorm-narration-table')

    return render(request, 'partials/gradebook/dorm_narr_edit.html', {'formset': formset, 'instance': instance})


@login_required
@role_required('Dorm Mentor', 'Leaders')
def dorm_narr_del(request, pk):
    if not (request.user.is_staff or request.user.is_superuser):    # same as the delete icon: admins only
        raise Http404

    narration = get_object_or_404(dorm_narr_scope(request.user).select_related('academic_year', 'rubric'), pk=pk)

    # a period / level row of the table: clear those students' narrations, keep the template texts (shared by all levels)
    period_id, level_id = request.GET.get('period'), request.GET.get('level')
    if period_id and level_id:
        period, level = get_object_or_404(LearningPeriod, pk=period_id), get_object_or_404(GradeLevel, pk=level_id)
        reports = StudentDormitoryReport.objects.filter(
            rubric=narration.rubric,
            behaviour__academic_year=narration.academic_year,
            behaviour__period=period,
            behaviour__level=level,
        ).exclude(Q(description__isnull=True) | Q(description=''))

        if request.method == 'POST':
            cleared = reports.update(description=None)     # .update() skips the signals, so nothing gets re-filled
            log_activity(request.user, narration, 'change',
                         f"Cleared {cleared} dormitory behaviour narration(s) of {narration.rubric.get_type_display()} / {level} / {period}")
            messages.success(request, f"Cleared {cleared} narration(s) of {level} / {period}. The template texts are kept.")
            return redirect('dorm-narration-table')

        return render(request, 'partials/gradebook/grade_entry_delconf.html', {
            'narration': narration, 'period': period, 'level': level, 'n_reports': reports.count(),
        })

    # the whole academic year / rubric pair (all its grades), same as one row in the table
    narrations = ReportcardRubricTemplate.objects.filter(
        academic_year=narration.academic_year, rubric=narration.rubric, type='D'
    )

    if request.method == 'POST':
        log_activity(request.user, narration, 'delete',
                     f"Deleted dormitory behaviour narration templates for {narration.rubric.get_type_display()} / {narration.academic_year}")
        deleted, _ = narrations.delete()
        messages.success(request, f"Deleted {deleted} narration template(s).")
        return redirect('dorm-narration-table')

    return render(request, 'partials/gradebook/grade_entry_delconf.html', {
        'narration': narration,
        'narrations': narrations,
    })


# ENTRY NILAI ASRAMA PER INDIKATOR RUBRIK
from django.db.models import Prefetch


@method_decorator(role_required('Dorm Mentor', 'Leaders'), name='dispatch')
class DormIndicatorEntryWizard(LoginRequiredMixin, SessionWizardView):
    template_name = "partials/gradebook/dorm_indicator_entry.html"

    form_list = [
        ("0", DormBehaviourRubricIndicatorSearch),
        ("1", StudentListFormSet),
    ]

    def get(self, request, *args, **kwargs):
        """?step=1 (coming back from the grading page) keeps the stored selection, anything else starts fresh."""
        goto_step = request.GET.get('step')
        if goto_step in self.steps.all and self.get_cleaned_data_for_step('0'):
            self.storage.current_step = goto_step
            return self.render(self.get_form())     # unbound form, so the graded badges are recalculated

        self.storage.reset()
        self.storage.current_step = self.steps.first
        return self.render(self.get_form())

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            data0 = self.get_cleaned_data_for_step('0')
            if not data0:
                return initial

            # students of that year / level (all classmember__ filters in ONE filter() -> same class row)
            students = Student.objects.filter(
                is_active=True,
                classmember__is_active=True,
                classmember__kelas__academic_year=data0['academic_year'],
                classmember__kelas__level=data0['level'],
            ) 
            if data0.get('dorm'):   # no Dorm model yet: Boys dorm = male students, Girls dorm = female students
                students = students.filter(registration_data__gender={'B': 'M', 'G': 'F'}[data0['dorm']])
            students = students.distinct().order_by('registration_data__first_name', 'registration_data__last_name')

            # how many indicators each student already has a scale for in this year / period / level
            n_indicators = RubricIndicator.objects.filter(type='D').count()
            n_scored = dict(
                StudentDormDetailReport.objects.filter(
                    dorm__behaviour__academic_year=data0['academic_year'],
                    dorm__behaviour__period=data0['period'],
                    dorm__behaviour__level=data0['level'],
                    dorm__behaviour__is_mid=False,
                ).values('dorm__student_id')
                .annotate(n=Count('rubric_indicator', distinct=True))
                .values_list('dorm__student_id', 'n')
            )

            initial_list = []
            for student in students:
                done = n_scored.get(student.id, 0)
                initial_list.append({
                    'student': student.id,
                    'is_graded': n_indicators > 0 and done >= n_indicators,
                    'n_scored': done,
                    'n_indicators': n_indicators,
                    'is_active': True,
                })
            return initial_list

        return initial

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)
        if step == '1':
            initial = self.get_form_initial(step)
            kwargs['form_kwargs_list'] = [{'form_index': i} for i in range(len(initial))]
        return kwargs

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)
        data0 = self.get_cleaned_data_for_step('0')
        if self.steps.current == '1' and data0:
            context.update({
                'selected_academic_year': data0['academic_year'],
                'selected_period': data0['period'],
                'selected_level': data0['level'],
                'selected_dorm': dict(DORM_CHOICES).get(data0.get('dorm'), 'Boys & Girls'),
            })
        return context

    def done(self, form_list, **kwargs):
        # the scores are saved per student by student_dorm_indicator_grading, nothing left to save here
        messages.success(self.request, "Dormitory indicator grading has been finalized!")
        return redirect('dorm-indicator-entry')


@login_required
@role_required('Dorm Mentor', 'Leaders')
def student_dorm_indicator_grading(request, pk):
    student = get_object_or_404(Student.objects.select_related('registration_data'), pk=pk)

    # NAMA KEY HARUS SAMA: class DormIndicatorEntryWizard -> key wizard_dorm_indicator_entry_wizard
    wizard_data = request.session.get('wizard_dorm_indicator_entry_wizard', {})
    step_data = wizard_data.get('step_data', {}).get('0', {})

    def get_id(field):     # session stores values as lists: {'0-level': ['3']}
        val = step_data.get(f'0-{field}')
        return val[0] if isinstance(val, list) and val else val

    academic_year = AcademicYear.objects.filter(pk=get_id('academic_year')).first()
    period = LearningPeriod.objects.filter(pk=get_id('period')).first()
    level = GradeLevel.objects.filter(pk=get_id('level')).first()
    if not (academic_year and period and level):
        messages.warning(request, "Please choose the academic year, period and level first.")
        return redirect('dorm-indicator-entry')

    # the student must be in the selection (stops grading other students by editing the URL)
    dorm = get_id('dorm')
    in_selection = ClassMember.objects.filter(
        student=student, is_active=True,
        kelas__academic_year=academic_year, kelas__level=level,
    ).exists()
    if not in_selection or (dorm and student.registration_data.gender != {'B': 'M', 'G': 'F'}[dorm]):
        raise Http404("This student is not in the selected academic year / level / dorm.")

    # rubrics with their indicators (2 queries total), only rubrics that have indicators
    rubrics = Rubric.objects.order_by('-type', 'index').prefetch_related(
        Prefetch('rubricindicator_set', queryset=RubricIndicator.objects.filter(type='D').order_by('index', 'id'), to_attr='indicators'))
    rubrics = [r for r in rubrics if r.indicators]

    # filter, not get_or_create: an empty container would show up in dorm_narr_table
    behaviour = ReportcardDormitory.objects.filter(
        academic_year=academic_year, period=period, level=level, is_mid=False).first()

    if request.method == 'POST':
        with transaction.atomic():
            if behaviour is None:
                behaviour = ReportcardDormitory.objects.create(
                    academic_year=academic_year, period=period, level=level, is_mid=False)
            for rubric in rubrics:
                parent = None
                for ind in rubric.indicators:
                    scale = request.POST.get(f'indicator_{ind.id}')
                    if scale not in dict(SCALE_CHOICES):    # skipped / invalid radio
                        continue
                    if parent is None:   # the rubric's StudentDormitoryReport, created on its first scored indicator
                        parent, _ = StudentDormitoryReport.objects.get_or_create(
                            student=student, behaviour=behaviour, rubric=rubric)
                    StudentDormDetailReport.objects.update_or_create(
                        dorm=parent, rubric_indicator=ind, defaults={'scale': int(scale)})

                # saving
                if parent is not None:
                    total_scales = len(SCALE_CHOICES)
                    saved_scales = StudentDormDetailReport.objects.filter(dorm=parent).values_list('scale', flat=True)
                    rubric_result = sum(saved_scales) / (len(rubric.indicators) * total_scales) * 100
                    parent.score = int(rubric_result + 0.5)    # round half up (Python's round() turns 2.5 into 2)
                    parent.save()
            log_activity(request.user, student, 'change', f"Saved dormitory indicator scores for {level} / {period}")

        messages.success(request, f"Saved indicator scores for {student.registration_data.first_name}.")
        return HttpResponseRedirect(f"{reverse('dorm-indicator-entry')}?step=1")

    # saved scales, to pre-check the radios and fill the x/y badges
    existing = {}
    if behaviour:
        existing = dict(StudentDormDetailReport.objects.filter(dorm__student=student, dorm__behaviour=behaviour)
                        .values_list('rubric_indicator_id', 'scale'))
    all_scales = []
    for rubric in rubrics:
        for ind in rubric.indicators:
            ind.existing_scale = str(existing.get(ind.id, ''))    # SCALE_CHOICES keys are strings
        rubric.n_scored = sum(1 for ind in rubric.indicators if ind.existing_scale)
        # result = total of the saved scales / maximum score * 4 (same formula as dorm_indicator_count)
        scales = [existing.get(ind.id, 0) for ind in rubric.indicators]
        rubric.result = sum(scales) / (len(scales) * 4) * 4
        all_scales += scales
    total_result = sum(all_scales) / (len(all_scales) * 4) * 4 if all_scales else 0

    return render(request, 'partials/gradebook/dorm_indicator_grading.html', {
        'student': student,
        'behaviour': behaviour,
        'academic_year': academic_year,
        'period': period,
        'level': level,
        'dorm': dict(DORM_CHOICES).get(dorm, 'Boys & Girls'),
        'rubrics': rubrics,
        'scale_choices': SCALE_CHOICES,
        'total_result': total_result,
    })


@login_required
@role_required('Dorm Mentor', 'Leaders')
@require_POST
def dorm_indicator_count(request, pk):
    """HTMX: from the radios currently picked (nothing is saved), return
    - the x/y badge + result of one rubric (pk = Rubric id), swapped into #count-<pk>
    - the overall result of all rubrics, swapped into #total-score (hx-swap-oob)"""
    indicators = list(RubricIndicator.objects.filter(type='B').values_list('id', 'rubric_id'))   # ALL indicators, 1 query

    # picked scale of each indicator, 0 if not picked yet
    scales = {}
    for ind_id, _ in indicators:
        value = request.POST.get(f'indicator_{ind_id}', '')
        scales[ind_id] = int(value) if value.isdigit() else 0

    # result = total of the picked scales / maximum score * 4   (maximum score = number of indicators * 4)
    # rubric_scales = [scales[ind_id] for ind_id, rubric_id in indicators if rubric_id == pk]
    # rubric_result = sum(rubric_scales) / (len(rubric_scales) * 4) * 4 if rubric_scales else 0
    # total_result = sum(scales.values()) / (len(scales) * 4) * 4 if scales else 0
    total_scales = len(SCALE_CHOICES)

    print(total_scales)
    rubric_scales = [scales[ind_id] for ind_id, rubric_id in indicators if rubric_id == pk]
    rubric_result = sum(rubric_scales) / (len(rubric_scales) * total_scales) * total_scales if rubric_scales else 0
    total_result = sum(scales.values()) / (len(scales) * total_scales) * total_scales if scales else 0

    html = render_to_string('partials/gradebook/dorm_indicator_partials/count_badge.html', {
        'rubric_id': pk,
        'done': sum(1 for s in rubric_scales if s),
        'total': len(rubric_scales),
        'result': rubric_result,
    })
    # a 2nd element in the same response: hx-swap-oob makes HTMX put it into #total-score as well
    html += render_to_string('partials/gradebook/dorm_indicator_partials/total_badge.html', {
        'result': total_result,
        'oob': True,
    })
    return HttpResponse(html)
    
@login_required
def set_print_dorm_ind_date(request, pk):
    return render(request, "partials/gradebook/print_date_modal.html", {
        "form": RPCPrintDate(initial={"date": timezone.localdate()}),
        "print_url": reverse("dorm-indicator-pdf", args=[pk]),  # ← check your real URL name
        "student_id": request.GET.get("student"),
    })
    

@login_required
@role_required('Dorm Mentor', 'Leaders')
def dorm_indicator_pdf(request, pk):
    behaviour = get_object_or_404(
        ReportcardDormitory.objects.select_related('academic_year', 'period', 'level'),
        pk=pk
    )

    student_id = request.GET.get('student')
    student = get_object_or_404(
        Student.objects.select_related('registration_data'), pk=student_id
    )  # no longer optional — always require a student

    reports = StudentDormitoryReport.objects.filter(
        behaviour=behaviour, student=student
    ).select_related('rubric').order_by('rubric__type', 'rubric__index')

    # every rubric's indicators (all of them, also the ones not scored yet), same order as the grading page
    reports = reports.prefetch_related(
        Prefetch('rubric__rubricindicator_set', queryset=RubricIndicator.objects.order_by('index', 'id'), to_attr='indicators'))
    # saved scale of each indicator, per rubric report: {(dorm_id, indicator_id): scale}
    saved_scales = {
        (dorm_id, ind_id): scale
        for dorm_id, ind_id, scale in StudentDormDetailReport.objects.filter(dorm__in=reports)
                                          .values_list('dorm_id', 'rubric_indicator_id', 'scale')
    }

    student_class = ClassMember.objects.filter(
        student=student, is_active=True
    ).select_related('kelas').first()
    
    form = RPCPrintDate(request.GET)
    set_date = form.cleaned_data["date"] if form.is_valid() else timezone.localdate()
    signing_date = f"{set_date.day} {INDONESIAN_MONTHS[set_date.month]} {set_date.year}"
    

    # ubah header cuma buat laporan asrama
    # INI MASIH BLM FIX YA, LOKASI ASRAMA BELUM DIIMPLEMEN, INI PLACEHOLDER DOANG
    custom = {'school': "ASRAMA SMAK EKUMENE",
              'address': "Putra - Jl. Gading Mas Raya A8 No 11, Kelapa Gading Timur, Jakarta Utara; Klp. Cengkir Bar. X Blok FR2 No.3 RT.2/RW.13, Klp. Gading Tim., Kec. Klp. Gading, Jkt Utara, Daerah Khusus Ibukota Jakarta 14240<br/>Putri - Gading Kirana Barat VII Blok CS No.16, RT.014/RW.008, Jakarta Utara 14240",
              'npsn': None,
              'styles': {
                  'addr': {'spaceAfter': 0.5},
              }}

    user = request.user
    date = datetime.now().strftime("%d %B %Y, %H:%M")

    headmaster = HeadMaster.objects.first()
    homeroom_teacher = student_class.kelas.teacher if student_class else None


    buf = io.BytesIO()
    F4 = (21.0 * cm, 33.0 * cm)
    # HEADER_GAP = 0.5 * cm
    page_width, page_height = F4
    header_height = get_pdf_header_height(page_width)
    doc = SimpleDocTemplate(
        buf,
        pagesize=F4,
        topMargin=header_height + 0.5*cm,
        # bottomMargin=2*cm,
        # leftMargin=2.3*cm,
        # rightMargin=2.3*cm,
    )

    styles, table_style, reportc_table_style = get_pdf_styles()

    flowables = [Spacer(1, 0.0*cm)]

    flowables.append(Paragraph("LAPORAN PENILAIAN SIKAP ASRAMA", styles['title']))
    # flowables.append(Paragraph(
    #     f"{student.registration_data.first_name} {student.registration_data.last_name} — {behaviour.academic_year} / {behaviour.period.period_name} — {behaviour.level}",
    #     styles['subtitle']
    # ))
    if not behaviour.period.period_name:
        term_label = "-"
    elif "Semester 1" in (behaviour.period.period_name or ""):
        term_label = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid else "1<sup rise='2.5' size='7.5'>ST</sup> SEMESTER REPORT CARD"
    elif "Semester 2" in (behaviour.period.period_name or ""):
        term_label = "2<sup rise='2.5' size='7.5'>ND</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid else "2<sup rise='2.5' size='7.5'>ND</sup> SEMESTER REPORT CARD"
    else:
        term_label = behaviour.period.period_name
    sub_title_text = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid else "LAST TERM REPORT CARD"
    flowables.append(Paragraph(term_label, styles['title2']))
    flowables.append(Spacer(1, 0.2*cm))

    acayear = int(behaviour.academic_year.year)

    # kalo ada teks ditukar dengan karakter kosong (jadi nanti yg keisi cuma '1' atau '2')
    period_number = ''.join(filter(str.isdigit, behaviour.period.period_name)) or behaviour.period.period_name

    # isian kata2 untuk header; disetor dalam sebuah array
    DORM_LOC = {
        'F': ["Gading Kirana Barat VII Blok CS No.16, RT.014/RW.008, Jakarta Utara 14240"],
        # 'M': ["• Jl. Gading Mas Raya A8 No 11, Kelapa Gading Timur, Jakarta Utara. <br/>• Klp. Cengkir Bar. X Blok FR2 No.3 RT.2/RW.13, Klp. Gading Tim., Kec. Klp. Gading, Jkt Utara, Daerah Khusus Ibukota Jakarta 14240"]
        'M': [
            "Jl. Gading Mas Raya A8 No 11, Kelapa Gading Timur, Jakarta Utara.", "Klp. Cengkir Bar. X Blok FR2 No.3 RT.2/RW.13, Kelapa Gading Timur, Jakarta Utara"]
    }
    location = DORM_LOC.get(student.registration_data.gender, DORM_LOC['M'])

    loc_style = ParagraphStyle(
        'LocCell', fontName='arial-narrow', fontSize=9, leading=13.5,
        alignment=TA_LEFT,  # or TA_CENTER, to match what you had
    )
    # loc_html = "<br/>".join(
    #     f"<font name='arial-narrow-bold'>Koordinator {i}</font>: {name}"
    #     for i, name in enumerate(staff['coordinators'], 1)
    # )
    location_items = [Paragraph(line, loc_style, bulletText='•') for line in location]

    loc_plain = ParagraphStyle('LocPlain', parent=loc_style, leftIndent=0)

    if len(location) > 1:
        location_items = [Paragraph(line, loc_style, bulletText='•') for line in location]
    else:
        location_items = [Paragraph(location[0], loc_plain)]

    meta_data = [
        ['', 'Nama', ':', f"{student.registration_data.first_name or ''} {student.registration_data.middle_name or ''} {student.registration_data.last_name or ''}".strip(),
         'Kelas', ':', str(student_class.kelas.short_name) if student_class else '-'],
        ['', 'NIS', ':', student.id_number or '-',
         'Semester', ':', period_number],
        ['', 'NISN', ':', student.nisn or '-',
         'Tahun Ajaran', ':', f"{acayear}/{acayear + 1}"],
        # [',', 'Asrama', ':', Paragraph("<br/>".join(location), loc_style),
        #  '', '', '', ''],
        ['', 'Asrama', ':', location_items, '', '', ''],
    ]
    # ORIGINAL VALUES IN CASE SOMETHING GOES WRONG
    # meta_table = Table(meta_data, colWidths=[1.8 * cm, 0.4 * cm, 6.3 * cm, 2.3 * cm, 0.4 * cm, 5.8 * cm])

    # isian array itu dimasukkin ke dlm tabel, sama konfigurasi jarak kiri-kanan antar kolom)
    meta_table = Table(meta_data, colWidths=[0.5 * cm, 2.6 * cm, 0.4 * cm, 11.1 * cm, 2.3 * cm, 0.4 * cm, 2.1 * cm, 0.0 * cm, 5.0 * cm], rowHeights=[0.53 * cm, 0.53 * cm, 0.6 * cm, None])

    # styling tabel
    meta_table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        # ('FONTNAME', (3, 0), (3, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 1.7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ('SPAN', (3, 3), (6, 3)),
    ]))

    # append / catat ke flowables (kertas)
    flowables.append(meta_table)
    flowables.append(Spacer(0, 0.0 * cm))

    RUBRIC_TYPE_PDF_LABELS = {
        "Spiritual": "A. SIKAP SPIRITUAL DAN KARAKTER",
        "Social": "B. SIKAP SOSIAL",
    }
    
    RUBRIC_TYPE_HEADER_LABELS = {
        "Spiritual": "Sikap Spiritual",
        "Social": "Sikap Sosial"
    }

    RUBRIC_TYPE_ORDER = ["Spiritual", "Social"]

    grouped = {}
    for report in reports:
        grouped.setdefault(report.rubric.type, []).append(report)

    for rubric_key in RUBRIC_TYPE_ORDER:
        rows = grouped.get(rubric_key)
        if not rows:
            continue
        # pdf_label = RUBRIC_TYPE_PDF_LABELS.get(rubric_key, rubric_key)
        pdf_label = RUBRIC_TYPE_PDF_LABELS.get(rubric_key, rubric_key)
        pdf_label_content = [
            [f"{pdf_label}"]
        ]
        pdf_header = RUBRIC_TYPE_HEADER_LABELS.get(rubric_key, rubric_key)
        # pdf_header_content = [
        #     [f"{pdf_header}"]
        # ]
        label_table = Table(pdf_label_content, colWidths=[19.8 * cm])
        # flowables.append(Paragraph(pdf_label, styles['group']))
        label_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow-bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
        ]))
        flowables.append(label_table)
        flowables.append(Spacer(0, 0.0 * cm))

        indikator_style = ParagraphStyle(
            'IndikatorStyle', parent=styles['content'], fontSize=8,
        )

        grade_style = ParagraphStyle(
            'GradeStyle', parent=styles['content'], fontSize=8.3, alignment=TA_CENTER
        )
        
        checkmark = ParagraphStyle(
            'CheckStyle', fontName='Helvetica', fontSize=8, alignment=TA_CENTER,
        )

        scale_keys = [key for key, _ in SCALE_CHOICES]     # ['1', '2', '3', '4']
        n_scales = len(scale_keys)
        # tick = "<font name='ZapfDingbats'>4</font>"        # ✔ (ZapfDingbats is built into ReportLab; Arial Narrow has no tick glyph)
        tick = "✔"

        table_data = [['No', pdf_header, 'Indikator'] + scale_keys]
        rubric_spans = []   # (first_row, last_row) of each rubric, to merge No + Rubrik downwards
        total_rows = []     # row index of each Total row

        for no, r in enumerate(rows, 1):
            first = len(table_data)                        # row of this rubric's first indicator
            total = 0
            for ind in r.rubric.indicators:
                scale = saved_scales.get((r.id, ind.id))   # None = not scored yet
                total += scale or 0
                table_data.append(
                    ['', '', Paragraph(ind.indicator_text or '-', indikator_style)]
                    + [Paragraph(tick, checkmark) if str(scale) == key else '' for key in scale_keys]
                )
            if len(table_data) == first:                   # rubric without indicators: 1 empty row
                table_data.append(['', '', '-'] + [''] * n_scales)

            # No + Rubrik go in the first row only; SPAN stretches them down over the indicator rows
            table_data[first][0] = str(no)
            table_data[first][1] = Paragraph(r.rubric.description or '-', indikator_style)
            rubric_spans.append((first, len(table_data) - 1))

            # Total row: sum of the scales / maximum (number of indicators * number of scales)
            max_total = len(r.rubric.indicators) * n_scales
            table_data.append(['', '', 'Total Skor', f"{r.score} ({r.grade})"] + [''] * (n_scales - 1))
            total_rows.append(len(table_data) - 1)

        style = [
            ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('BOX', (0, 0), (-1, -1), 1, colors.black),
            ('TOPPADDING', (0, 0), (-1, -1), 1.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),          # header row
            ('ALIGN', (0, 1), (0, -1), 'CENTER'),          # No column
            ('ALIGN', (3, 1), (-1, -1), 'CENTER'),         # scale columns + total
        ]
        for first, last in rubric_spans:
            style += [('SPAN', (0, first), (0, last)),     # No
                      ('SPAN', (1, first), (1, last))]     # Rubrik
        for row in total_rows:
            style += [('SPAN', (3, row), (-1, row)),       # total value across the scale columns
                      ('FONTNAME', (2, row), (-1, row), 'arial-narrow-bold')]

        # 0.8 + 5.0 + 9.6 + 4 * 1.0 = 19.4 cm, same width as the old table
        table = Table(table_data, colWidths=[0.8 * cm, 5.0 * cm, 9.6 * cm] + [1.0 * cm] * n_scales, repeatRows=1)
        table.setStyle(TableStyle(style))
        flowables.append(table)
        flowables.append(Spacer(1, 0.2*cm))

    # flowables.append(Paragraph(f"Printed by {user} on {date}", styles['footer']))

    page_decorator = partial(get_pdf_page_decorations, user=user, date=date)

    # Signatures
    DORM_STAFF = {
        'F': {'coordinators': ["Keren Hapukh Keziah Cakrawati, M.Pd.", "Iis Dayanti, S.Pd.", "Angel Gabriela Jenesa, S.Pd.", "Raden Sani Lai’a", "Justiani Siriparang"],
              'mentor': "Dr. Lidya Yulianti, M.Th., M.Si."},
        'M': {'coordinators': ["Yunusman Hulu, S.Pd.", "Darman Syah Putra Zendrato. S.Pd.", "Willy Christian Pratama, S.Pd."],
              'mentor': "Dr. Lidya Yulianti, M.Th., M.Si."},
    }
    SIGN_SPACE = 50

    staff = DORM_STAFF.get(student.registration_data.gender, DORM_STAFF['M'])

    sig_style = ParagraphStyle(
        'SigCell', fontName='arial-narrow', fontSize=9, leading=10,
        alignment=TA_LEFT,  # or TA_CENTER, to match what you had
    )
    coord_html = "<br/>".join(
        f"<font name='arial-narrow-bold'>Koordinator {i}</font>: {name}"
        for i, name in enumerate(staff['coordinators'], 1)
    )

    sig_data = [
        ['', 'Mengetahui', f"Jakarta, {signing_date}"],
        ['Koordinator Asrama', 'Kepala Sekolah', 'Kepala Asrama,'],
        [Paragraph(coord_html, sig_style), '', ''],
        ['', headmaster.full_name if headmaster else '-', staff['mentor']],
    ]
    sig_table = Table(sig_data, colWidths=[7 * cm, 4 * cm, 8 * cm],
                      rowHeights=[16, 14, SIGN_SPACE, 30])
    sig_table.setStyle(TableStyle([
        ('VALIGN', (0, 2), (0, 2), 'TOP'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('TOPPADDING', (0, -1), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold'),
        ('FONTNAME', (1, -1), (1, -1), 'arial-narrow-bold')
    ]))
    # flowables.append(sig_table)
    # flowables.append(Spacer(1, 0.3*cm))
    center_style = ParagraphStyle(
        'CenterText', fontSize=9, fontName='arial-narrow',
        alignment=TA_CENTER,
    )
    # flowables.append(Paragraph("Mengetahui,", center_style))
    flowables.append(Spacer(1, 0.1 * cm))
    headmaster_sig_data = [
        ['Kepala Sekolah'],
        [''],
        # ['_________________________'],
        [f"{headmaster.full_name if headmaster else '-'}"]
    ]
    headmaster_sig_table = Table(headmaster_sig_data, colWidths=[9*cm], rowHeights=[16, 23, 30])
    headmaster_sig_table.hAlign = 'CENTER'
    headmaster_sig_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold')
    ]))

    # semua dikumpulin jadi 1 block
    signature_block = [
        sig_table,
        Spacer(1, 0.01 * cm),
        # Paragraph("Mengetahui,", center_style),
        # Spacer(1, 0.01 * cm),
        # headmaster_sig_table,
    ]
    flowables.append(KeepTogether(signature_block))

    doc.header_overrides = custom
    doc.build(flowables, onFirstPage=page_decorator, onLaterPages=page_decorator, canvasmaker=NumberedCanvas)
    # doc.build(flowables, onFirstPage=get_pdf_header, onLaterPages=get_pdf_header)
    buf.seek(0)

    filename = f"dorm_{student.id_number if student else behaviour.pk}_{behaviour.level}_{behaviour.period.period_name}.pdf"
    return FileResponse(buf, as_attachment=False, filename=filename)
    
@method_decorator(role_required('Teachers', 'Leaders'), name='dispatch')
class BehavIndicatorEntryWizard(LoginRequiredMixin, SessionWizardView):
    template_name = "partials/gradebook/rubric_indicator_entry.html"

    form_list = [
        ("0", AcademicBehaviourRubricIndicatorSearch),
        ("1", StudentListFormSet),
    ]

    def get(self, request, *args, **kwargs):
        """?step=1 (coming back from the grading page) keeps the stored selection, anything else starts fresh."""
        goto_step = request.GET.get('step')
        if goto_step in self.steps.all and self.get_cleaned_data_for_step('0'):
            self.storage.current_step = goto_step
            return self.render(self.get_form())     # unbound form, so the graded badges are recalculated

        self.storage.reset()
        self.storage.current_step = self.steps.first
        return self.render(self.get_form())

    def get_form_initial(self, step):
        initial = super().get_form_initial(step)

        if step == '1':
            data0 = self.get_cleaned_data_for_step('0')
            if not data0:
                return initial

            # students of that year / level (all classmember__ filters in ONE filter() -> same class row)
            students = Student.objects.filter(
                is_active=True,
                classmember__is_active=True,
                classmember__kelas__academic_year=data0['academic_year'],
                classmember__kelas__level=data0['level'],
            ) 
            if data0.get('kelas'):   # only the students of the selected (homeroom) class
                students = students.filter(classmember__kelas=data0['kelas'], classmember__is_active=True)
            students = students.distinct().order_by('registration_data__first_name', 'registration_data__last_name')

            # how many indicators each student already has a scale for in this year / period / level
            n_indicators = RubricIndicator.objects.filter(type='B').count()
            n_scored = dict(
                StudentBehavDetailReport.objects.filter(
                    behaviour__behaviour__academic_year=data0['academic_year'],
                    behaviour__behaviour__period=data0['period'],
                    behaviour__behaviour__level=data0['level'],
                    behaviour__behaviour__is_mid=False,
                ).values('behaviour__student_id')
                .annotate(n=Count('rubric_indicator', distinct=True))
                .values_list('behaviour__student_id', 'n')
            )

            initial_list = []
            for student in students:
                done = n_scored.get(student.id, 0)
                initial_list.append({
                    'student': student.id,
                    'is_graded': n_indicators > 0 and done >= n_indicators,
                    'n_scored': done,
                    'n_indicators': n_indicators,
                    'is_active': True,
                })
            return initial_list

        return initial

    def get_form_kwargs(self, step=None):
        kwargs = super().get_form_kwargs(step)
        if step == '0':
            kwargs['user'] = self.request.user
        if step == '1':
            initial = self.get_form_initial(step)
            kwargs['form_kwargs_list'] = [{'form_index': i} for i in range(len(initial))]
        return kwargs

    def get_context_data(self, form, **kwargs):
        context = super().get_context_data(form=form, **kwargs)
        data0 = self.get_cleaned_data_for_step('0')
        if self.steps.current == '1' and data0:
            context.update({
                'selected_academic_year': data0['academic_year'],
                'selected_period': data0['period'],
                'selected_level': data0['level'],
                'selected_kelas': data0['kelas'],
            })
        return context

    def done(self, form_list, **kwargs):
        # the scores are saved per student by student_dorm_indicator_grading, nothing left to save here
        messages.success(self.request, "Academic indicator grading has been finalized!")
        return redirect('rubric-indicator-entry')


@login_required
@role_required('Dorm Mentor', 'Leaders')
def student_behav_indicator_grading(request, pk):
    student = get_object_or_404(Student.objects.select_related('registration_data'), pk=pk)

    # NAMA KEY HARUS SAMA: class DormIndicatorEntryWizard -> key wizard_dorm_indicator_entry_wizard
    wizard_data = request.session.get('wizard_behav_indicator_entry_wizard', {})
    step_data = wizard_data.get('step_data', {}).get('0', {})

    def get_id(field):     # session stores values as lists: {'0-level': ['3']}
        val = step_data.get(f'0-{field}')
        return val[0] if isinstance(val, list) and val else val

    academic_year = AcademicYear.objects.filter(pk=get_id('academic_year')).first()
    period = LearningPeriod.objects.filter(pk=get_id('period')).first()
    level = GradeLevel.objects.filter(pk=get_id('level')).first()
    kelas = Class.objects.filter(pk=get_id('kelas')).first()
    if not (academic_year and period and level and kelas):
        messages.warning(request, "Please choose the academic year, period and level first.")
        return redirect('rubric-indicator-entry')

    # the student must be in the selection (stops grading other students by editing the URL)
    dorm = get_id('dorm')
    in_selection = ClassMember.objects.filter(
        student=student, is_active=True, kelas=kelas,
        kelas__academic_year=academic_year, kelas__level=level,
    ).exists()
    if not in_selection:
        raise Http404("This student is not in the selected academic year / level / class.")

    # rubrics with their indicators (2 queries total), only rubrics that have indicators
    rubrics = Rubric.objects.order_by('-type', 'index').prefetch_related(
        Prefetch('rubricindicator_set', queryset=RubricIndicator.objects.filter(type='B').order_by('index', 'id'), to_attr='indicators'))
    rubrics = [r for r in rubrics if r.indicators]

    # filter, not get_or_create: an empty container would show up in dorm_narr_table
    behaviour = ReportcardBehaviour.objects.filter(
        academic_year=academic_year, period=period, level=level, is_mid=False).first()

    if request.method == 'POST':
        with transaction.atomic():
            if behaviour is None:
                behaviour = ReportcardBehaviour.objects.create(
                    academic_year=academic_year, period=period, level=level, is_mid=False)
            for rubric in rubrics:
                parent = None
                for ind in rubric.indicators:
                    scale = request.POST.get(f'indicator_{ind.id}')
                    if scale not in dict(SCALE_CHOICES):    # skipped / invalid radio
                        continue
                    if parent is None:   # the rubric's StudentDormitoryReport, created on its first scored indicator
                        parent, _ = StudentBehaviourReport.objects.get_or_create(
                            student=student, behaviour=behaviour, rubric=rubric)
                    StudentBehavDetailReport.objects.update_or_create(
                        behaviour=parent, rubric_indicator=ind, defaults={'scale': int(scale)})

                # saving
                if parent is not None:
                    total_scales = len(SCALE_CHOICES)
                    saved_scales = StudentBehavDetailReport.objects.filter(behaviour=parent).values_list('scale', flat=True)
                    rubric_result = sum(saved_scales) / (len(rubric.indicators) * total_scales) * 100
                    parent.score = int(rubric_result + 0.5)    # round half up (Python's round() turns 2.5 into 2)
                    parent.save()
            log_activity(request.user, student, 'change', f"Saved academic indicator scores for {level} / {period}")

        messages.success(request, f"Saved indicator scores for {student.registration_data.first_name}.")
        return HttpResponseRedirect(f"{reverse('rubric-indicator-entry')}?step=1")

    # saved scales, to pre-check the radios and fill the x/y badges
    existing = {}
    if behaviour:
        existing = dict(StudentBehavDetailReport.objects.filter(behaviour__student=student, behaviour__behaviour=behaviour)
                        .values_list('rubric_indicator_id', 'scale'))
    all_scales = []
    for rubric in rubrics:
        for ind in rubric.indicators:
            ind.existing_scale = str(existing.get(ind.id, ''))    # SCALE_CHOICES keys are strings
        rubric.n_scored = sum(1 for ind in rubric.indicators if ind.existing_scale)
        # result = total of the saved scales / maximum score * 4 (same formula as dorm_indicator_count)
        scales = [existing.get(ind.id, 0) for ind in rubric.indicators]
        rubric.result = sum(scales) / (len(scales) * 4) * 4
        all_scales += scales
    total_result = sum(all_scales) / (len(all_scales) * 4) * 4 if all_scales else 0

    return render(request, 'partials/gradebook/rubric_indicator_grading.html', {
        'student': student,
        'behaviour': behaviour,
        'academic_year': academic_year,
        'period': period,
        'level': level,
        'kelas': kelas,
        'rubrics': rubrics,
        'scale_choices': SCALE_CHOICES,
        'total_result': total_result,
    })
    
@login_required
def get_kelas_behav_ind(request):
    level_id = request.GET.get('0-level') or request.GET.get('level')
    academic_year_id = request.GET.get('0-academic_year') or request.GET.get('academic_year')
    selected_kelas = request.GET.get('0-kelas') or request.GET.get('kelas')
    classes = Class.objects.filter(level_id=level_id) if level_id else Class.objects.none()
    if academic_year_id:
        classes = classes.filter(academic_year_id=academic_year_id)
    context = {
        'kelas_list': classes,
        'selected_kelas': selected_kelas,
    }
    return render(request, "partials/gradebook/rubric_entry_partials/kelas.html", context)


@login_required
@role_required('Dorm Mentor', 'Leaders')
@require_POST
def behav_indicator_count(request, pk):
    """HTMX: from the radios currently picked (nothing is saved), return
    - the x/y badge + result of one rubric (pk = Rubric id), swapped into #count-<pk>
    - the overall result of all rubrics, swapped into #total-score (hx-swap-oob)"""
    indicators = list(RubricIndicator.objects.filter(type='B').values_list('id', 'rubric_id'))   # ALL indicators, 1 query

    # picked scale of each indicator, 0 if not picked yet
    scales = {}
    for ind_id, _ in indicators:
        value = request.POST.get(f'indicator_{ind_id}', '')
        scales[ind_id] = int(value) if value.isdigit() else 0

    # result = total of the picked scales / maximum score * 4   (maximum score = number of indicators * 4)
    # rubric_scales = [scales[ind_id] for ind_id, rubric_id in indicators if rubric_id == pk]
    # rubric_result = sum(rubric_scales) / (len(rubric_scales) * 4) * 4 if rubric_scales else 0
    # total_result = sum(scales.values()) / (len(scales) * 4) * 4 if scales else 0
    total_scales = len(SCALE_CHOICES)

    print(total_scales)
    rubric_scales = [scales[ind_id] for ind_id, rubric_id in indicators if rubric_id == pk]
    rubric_result = sum(rubric_scales) / (len(rubric_scales) * total_scales) * total_scales if rubric_scales else 0
    total_result = sum(scales.values()) / (len(scales) * total_scales) * total_scales if scales else 0

    html = render_to_string('partials/gradebook/dorm_indicator_partials/count_badge.html', {
        'rubric_id': pk,
        'done': sum(1 for s in rubric_scales if s),
        'total': len(rubric_scales),
        'result': rubric_result,
    })
    # a 2nd element in the same response: hx-swap-oob makes HTMX put it into #total-score as well
    html += render_to_string('partials/gradebook/dorm_indicator_partials/total_badge.html', {
        'result': total_result,
        'oob': True,
    })
    return HttpResponse(html)
    
@login_required
def set_print_behav_acd_ind_date(request, pk):
    return render(request, "partials/gradebook/print_date_modal.html", {
        "form": RPCPrintDate(initial={"date": timezone.localdate()}),
        "print_url": reverse("rubric-indicator-pdf", args=[pk]),  # ← check your real URL name
        "student_id": request.GET.get("student"),
    })
    

@login_required
@role_required('Dorm Mentor', 'Leaders')
def behav_indicator_pdf(request, pk):
    behaviour = get_object_or_404(
        ReportcardBehaviour.objects.select_related('academic_year', 'period', 'level'),
        pk=pk
    )

    student_id = request.GET.get('student')
    student = get_object_or_404(
        Student.objects.select_related('registration_data'), pk=student_id
    )  # no longer optional — always require a student

    reports = StudentBehaviourReport.objects.filter(
        behaviour=behaviour, student=student
    ).select_related('rubric').order_by('rubric__type', 'rubric__index')

    # every rubric's indicators (all of them, also the ones not scored yet), same order as the grading page
    reports = reports.prefetch_related(
        Prefetch('rubric__rubricindicator_set', queryset=RubricIndicator.objects.filter(type='B').order_by('index', 'id'), to_attr='indicators'))
    # saved scale of each indicator, per rubric report: {(dorm_id, indicator_id): scale}
    saved_scales = {
        (report_id, ind_id): scale
        for report_id, ind_id, scale in StudentBehavDetailReport.objects.filter(behaviour__in=reports)
                                          .values_list('behaviour_id', 'rubric_indicator_id', 'scale')
    }

    student_class = ClassMember.objects.filter(
        student=student, is_active=True
    ).select_related('kelas').first()
    
    form = RPCPrintDate(request.GET)
    set_date = form.cleaned_data["date"] if form.is_valid() else timezone.localdate()
    signing_date = f"{set_date.day} {INDONESIAN_MONTHS[set_date.month]} {set_date.year}"
    

    # ubah header cuma buat laporan asrama
    # INI MASIH BLM FIX YA, LOKASI ASRAMA BELUM DIIMPLEMEN, INI PLACEHOLDER DOANG

    user = request.user
    date = datetime.now().strftime("%d %B %Y, %H:%M")

    headmaster = HeadMaster.objects.first()
    homeroom_teacher = student_class.kelas.teacher if student_class else None

    form = RPCPrintDate(request.GET)
    set_date = form.cleaned_data["date"] if form.is_valid() else timezone.localdate()
    signing_date = f"{set_date.day} {INDONESIAN_MONTHS[set_date.month]} {set_date.year}"

    buf = io.BytesIO()
    F4 = (21.0 * cm, 33.0 * cm)
    # HEADER_GAP = 0.5 * cm
    page_width, page_height = F4
    header_height = get_pdf_header_height(page_width)
    doc = SimpleDocTemplate(
        buf,
        pagesize=F4,
        topMargin=header_height + 0.5*cm,
        # bottomMargin=2*cm,
        # leftMargin=2.3*cm,
        # rightMargin=2.3*cm,
    )

    styles, table_style, reportc_table_style = get_pdf_styles()

    flowables = [Spacer(1, 0.0*cm)]

    flowables.append(Paragraph("LAPORAN PENILAIAN SIKAP", styles['title']))
    # flowables.append(Paragraph(
    #     f"{student.registration_data.first_name} {student.registration_data.last_name} — {behaviour.academic_year} / {behaviour.period.period_name} — {behaviour.level}",
    #     styles['subtitle']
    # ))
    if not behaviour.period.period_name:
        term_label = "-"
    elif "Semester 1" in (behaviour.period.period_name or ""):
        term_label = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid else "1<sup rise='2.5' size='7.5'>ST</sup> SEMESTER REPORT CARD"
    elif "Semester 2" in (behaviour.period.period_name or ""):
        term_label = "2<sup rise='2.5' size='7.5'>ND</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid else "2<sup rise='2.5' size='7.5'>ND</sup> SEMESTER REPORT CARD"
    else:
        term_label = behaviour.period.period_name
    sub_title_text = "1<sup rise='2.5' size='7.5'>ST</sup> MID-SEMESTER REPORT CARD" if behaviour.is_mid else "LAST TERM REPORT CARD"
    flowables.append(Paragraph(term_label, styles['title2']))
    flowables.append(Spacer(1, 0.2*cm))

    acayear = int(behaviour.academic_year.year)

    # kalo ada teks ditukar dengan karakter kosong (jadi nanti yg keisi cuma '1' atau '2')
    period_number = ''.join(filter(str.isdigit, behaviour.period.period_name)) or behaviour.period.period_name

    # isian kata2 untuk header; disetor dalam sebuah array
    DORM_LOC = {
        'F': ["Gading Kirana Barat VII Blok CS No.16, RT.014/RW.008, Jakarta Utara 14240"],
        # 'M': ["• Jl. Gading Mas Raya A8 No 11, Kelapa Gading Timur, Jakarta Utara. <br/>• Klp. Cengkir Bar. X Blok FR2 No.3 RT.2/RW.13, Klp. Gading Tim., Kec. Klp. Gading, Jkt Utara, Daerah Khusus Ibukota Jakarta 14240"]
        'M': [
            "Jl. Gading Mas Raya A8 No 11, Kelapa Gading Timur, Jakarta Utara.", "Klp. Cengkir Bar. X Blok FR2 No.3 RT.2/RW.13, Kelapa Gading Timur, Jakarta Utara"]
    }
    location = DORM_LOC.get(student.registration_data.gender, DORM_LOC['M'])

    loc_style = ParagraphStyle(
        'LocCell', fontName='arial-narrow', fontSize=9, leading=13.5,
        alignment=TA_LEFT,  # or TA_CENTER, to match what you had
    )
    # loc_html = "<br/>".join(
    #     f"<font name='arial-narrow-bold'>Koordinator {i}</font>: {name}"
    #     for i, name in enumerate(staff['coordinators'], 1)
    # )
    location_items = [Paragraph(line, loc_style, bulletText='•') for line in location]

    loc_plain = ParagraphStyle('LocPlain', parent=loc_style, leftIndent=0)

    if len(location) > 1:
        location_items = [Paragraph(line, loc_style, bulletText='•') for line in location]
    else:
        location_items = [Paragraph(location[0], loc_plain)]

    meta_data = [
        ['', 'Nama', ':', f"{student.registration_data.first_name or ''} {student.registration_data.middle_name or ''} {student.registration_data.last_name or ''}".strip(),
         'Kelas', ':', str(student_class.kelas.short_name) if student_class else '-'],
        ['', 'NIS', ':', student.id_number or '-',
         'Semester', ':', period_number],
        ['', 'NISN', ':', student.nisn or '-',
         'Tahun Ajaran', ':', f"{acayear}/{acayear + 1}"],
    ]
    meta_table = Table(meta_data, colWidths=[0.5 * cm, 3.5 * cm, 0.4 * cm, 6.3 * cm, 2.3 * cm, 0.4 * cm, 6.0 * cm])

    # styling tabel
    meta_table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        # ('FONTNAME', (3, 0), (3, -1), 'arial-narrow'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 1.7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ('SPAN', (3, 3), (6, 3)),
    ]))

    # append / catat ke flowables (kertas)
    flowables.append(meta_table)
    flowables.append(Spacer(0, 0.0 * cm))

    RUBRIC_TYPE_PDF_LABELS = {
        "Spiritual": "A. SIKAP SPIRITUAL DAN KARAKTER",
        "Social": "B. SIKAP SOSIAL",
    }
    
    RUBRIC_TYPE_HEADER_LABELS = {
        "Spiritual": "Sikap Spiritual",
        "Social": "Sikap Sosial"
    }

    RUBRIC_TYPE_ORDER = ["Spiritual", "Social"]

    grouped = {}
    for report in reports:
        grouped.setdefault(report.rubric.type, []).append(report)

    for rubric_key in RUBRIC_TYPE_ORDER:
        rows = grouped.get(rubric_key)
        if not rows:
            continue
        # pdf_label = RUBRIC_TYPE_PDF_LABELS.get(rubric_key, rubric_key)
        pdf_label = RUBRIC_TYPE_PDF_LABELS.get(rubric_key, rubric_key)
        pdf_label_content = [
            [f"{pdf_label}"]
        ]
        pdf_header = RUBRIC_TYPE_HEADER_LABELS.get(rubric_key, rubric_key)
        # pdf_header_content = [
        #     [f"{pdf_header}"]
        # ]
        label_table = Table(pdf_label_content, colWidths=[19.8 * cm])
        # flowables.append(Paragraph(pdf_label, styles['group']))
        label_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow-bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
        ]))
        flowables.append(label_table)
        flowables.append(Spacer(0, 0.0 * cm))

        indikator_style = ParagraphStyle(
            'IndikatorStyle', parent=styles['content'], fontSize=8,
        )

        grade_style = ParagraphStyle(
            'GradeStyle', parent=styles['content'], fontSize=8.3, alignment=TA_CENTER
        )
        
        checkmark = ParagraphStyle(
            'CheckStyle', fontName='Helvetica', fontSize=8, alignment=TA_CENTER,
        )

        scale_keys = [key for key, _ in SCALE_CHOICES]     # ['1', '2', '3', '4']
        n_scales = len(scale_keys)
        # tick = "<font name='ZapfDingbats'>4</font>"        # ✔ (ZapfDingbats is built into ReportLab; Arial Narrow has no tick glyph)
        tick = "✔"

        table_data = [['No', pdf_header, 'Indikator'] + scale_keys]
        rubric_spans = []   # (first_row, last_row) of each rubric, to merge No + Rubrik downwards
        total_rows = []     # row index of each Total row

        for no, r in enumerate(rows, 1):
            first = len(table_data)                        # row of this rubric's first indicator
            total = 0
            for ind in r.rubric.indicators:
                scale = saved_scales.get((r.id, ind.id))   # None = not scored yet
                total += scale or 0
                table_data.append(
                    ['', '', Paragraph(ind.indicator_text or '-', indikator_style)]
                    + [Paragraph(tick, checkmark) if str(scale) == key else '' for key in scale_keys]
                )
            if len(table_data) == first:                   # rubric without indicators: 1 empty row
                table_data.append(['', '', '-'] + [''] * n_scales)

            # No + Rubrik go in the first row only; SPAN stretches them down over the indicator rows
            table_data[first][0] = str(no)
            table_data[first][1] = Paragraph(r.rubric.description or '-', indikator_style)
            rubric_spans.append((first, len(table_data) - 1))

            # Total row: sum of the scales / maximum (number of indicators * number of scales)
            max_total = len(r.rubric.indicators) * n_scales
            table_data.append(['', '', 'Total Skor', f"{r.score} ({r.grade})"] + [''] * (n_scales - 1))
            total_rows.append(len(table_data) - 1)

        style = [
            ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
            ('BOX', (0, 0), (-1, -1), 1, colors.black),
            ('TOPPADDING', (0, 0), (-1, -1), 1.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),          # header row
            ('ALIGN', (0, 1), (0, -1), 'CENTER'),          # No column
            ('ALIGN', (3, 1), (-1, -1), 'CENTER'),         # scale columns + total
        ]
        for first, last in rubric_spans:
            style += [('SPAN', (0, first), (0, last)),     # No
                      ('SPAN', (1, first), (1, last))]     # Rubrik
        for row in total_rows:
            style += [('SPAN', (3, row), (-1, row)),       # total value across the scale columns
                      ('FONTNAME', (2, row), (-1, row), 'arial-narrow-bold')]

        # 0.8 + 5.0 + 9.6 + 4 * 1.0 = 19.4 cm, same width as the old table
        table = Table(table_data, colWidths=[0.8 * cm, 5.0 * cm, 9.6 * cm] + [1.0 * cm] * n_scales, repeatRows=1)
        table.setStyle(TableStyle(style))
        flowables.append(table)
        flowables.append(Spacer(1, 0.2*cm))

    # flowables.append(Paragraph(f"Printed by {user} on {date}", styles['footer']))

    page_decorator = partial(get_pdf_page_decorations, user=user, date=date)

    # Signatures
    DORM_STAFF = {
        'F': {'coordinators': ["Keren Hapukh Keziah Cakrawati, M.Pd.", "Iis Dayanti, S.Pd.", "Angel Gabriela Jenesa, S.Pd.", "Raden Sani Lai’a", "Justiani Siriparang"],
              'mentor': "Dr. Lidya Yulianti, M.Th., M.Si."},
        'M': {'coordinators': ["Yunusman Hulu, S.Pd.", "Darman Syah Putra Zendrato. S.Pd.", "Willy Christian Pratama, S.Pd."],
              'mentor': "Dr. Lidya Yulianti, M.Th., M.Si."},
    }
    SIGN_SPACE = 50

    staff = DORM_STAFF.get(student.registration_data.gender, DORM_STAFF['M'])

    sig_style = ParagraphStyle(
        'SigCell', fontName='arial-narrow', fontSize=9, leading=10,
        alignment=TA_LEFT,  # or TA_CENTER, to match what you had
    )
    coord_html = "<br/>".join(
        f"<font name='arial-narrow-bold'>Koordinator {i}</font>: {name}"
        for i, name in enumerate(staff['coordinators'], 1)
    )

    sig_data = [
        ['', 'Mengetahui', f"Jakarta, {signing_date}"],
        ['Koordinator Asrama', 'Kepala Sekolah', 'Kepala Asrama,'],
        [Paragraph(coord_html, sig_style), '', ''],
        ['', headmaster.full_name if headmaster else '-', staff['mentor']],
    ]
    sig_table = Table(sig_data, colWidths=[7 * cm, 4 * cm, 8 * cm],
                      rowHeights=[16, 14, SIGN_SPACE, 30])
    sig_table.setStyle(TableStyle([
        ('VALIGN', (0, 2), (0, 2), 'TOP'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('TOPPADDING', (0, -1), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold'),
        ('FONTNAME', (1, -1), (1, -1), 'arial-narrow-bold')
    ]))
    # flowables.append(sig_table)
    # flowables.append(Spacer(1, 0.3*cm))
    center_style = ParagraphStyle(
        'CenterText', fontSize=9, fontName='arial-narrow',
        alignment=TA_CENTER,
    )
    # flowables.append(Paragraph("Mengetahui,", center_style))
    flowables.append(Spacer(1, 0.1 * cm))
    headmaster_sig_data = [
        ['Kepala Sekolah'],
        [''],
        # ['_________________________'],
        [f"{headmaster.full_name if headmaster else '-'}"]
    ]
    headmaster_sig_table = Table(headmaster_sig_data, colWidths=[9*cm], rowHeights=[16, 23, 30])
    headmaster_sig_table.hAlign = 'CENTER'
    headmaster_sig_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, -1), 'arial-narrow'),
        ('FONTNAME', (-1, -1), (-1, -1), 'arial-narrow-bold')
    ]))

    # semua dikumpulin jadi 1 block
    signature_block = [
        sig_table,
        Spacer(1, 0.01 * cm),
        # Paragraph("Mengetahui,", center_style),
        # Spacer(1, 0.01 * cm),
        # headmaster_sig_table,
    ]
    flowables.append(KeepTogether(signature_block))

    doc.build(flowables, onFirstPage=page_decorator, onLaterPages=page_decorator, canvasmaker=NumberedCanvas)
    # doc.build(flowables, onFirstPage=get_pdf_header, onLaterPages=get_pdf_header)
    buf.seek(0)

    filename = f"behaviour_{student.id_number}_{behaviour.level}_{behaviour.period.period_name}.pdf"
    return FileResponse(buf, as_attachment=False, filename=filename)
    
@login_required
@role_required('Admission', 'Dorm Mentor', 'Teachers', 'Leaders')
def rubric_indicator_create(request):
    if request.method == 'POST':
        form = DormRubricIndCreateForm(request.POST, user=request.user)
        if form.is_valid():
            rubric = form.cleaned_data['rubric']
            ind_type = form.cleaned_data['type']
            lines = form.cleaned_data['indicator_text']

            # indicator_text is unique=True across ALL rubrics: skip lines that already exist, or bulk_create crashes
            existing = set(RubricIndicator.objects.filter(indicator_text__in=lines)
                           .values_list('indicator_text', flat=True))
            new_lines = [line for line in lines if line not in existing]

            # new indicators go after this rubric's last one, in the order they were typed
            last_index = RubricIndicator.objects.filter(rubric=rubric, type=ind_type).aggregate(m=Max('index'))['m'] or 0
            if last_index is None:          # no indicators in this rubric yet
                start = 1
            else:                           # continue after the last existing index
                start = last_index + 1
            created = [
                RubricIndicator(rubric=rubric, type=ind_type, indicator_text=line, index=last_index + i)
                for i, line in enumerate(new_lines, 1)
            ]
            RubricIndicator.objects.bulk_create(created)

            for ind in created:
                log_activity(request.user, ind, 'add', "Created rubric indicator via frontend")

            if created:
                messages.success(request, f"{len(created)} rubric indicator(s) added successfully!")
            if existing:
                messages.warning(request, f"{len(existing)} indicator(s) already exist and were skipped: "
                                          + "; ".join(sorted(existing)))
            return redirect('rubric-indicator-create')     # back to a fresh form (step 1)
    else:
        form = DormRubricIndCreateForm(user=request.user)

    return render(request, 'partials/gradebook/rubric_indicator_create.html', {'form': form})
    
    
@login_required
@role_required('Admission', 'Dorm Mentor', 'Teachers', 'Leaders')
def rubric_indicator_table(request):
    order_field, sort_by, sort_dir = get_sort_params(request, {
        'type':      'type',
        'rubric':    'rubric__index',          # rubric order as set up, not alphabetical
        'indicator': 'indicator_text',
        'index':     'index',
    }, default_sort='rubric', default_dir='asc')

    indc = RubricIndicator.objects.select_related('rubric')

    indc = apply_filters(indc, request, {
        'rubric': 'rubric_id',
        'type':   'type',
    })

    search_query = request.GET.get('q', '')
    if search_query:
        indc = indc.filter(
            Q(indicator_text__icontains=search_query) |
            Q(rubric__description__icontains=search_query)
        )

    # sorted column first, then the rubric's own indicator order as a tiebreaker
    indc = indc.order_by(order_field, 'rubric__index', 'index', 'id')

    pnation_indc = Paginator(indc, 20).get_page(request.GET.get('page'))

    return render(request, 'partials/gradebook/rubric_indicator_table.html', {
        'pnation_indc': pnation_indc,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'search_query': search_query,
        # options as {'id', 'label'}: Rubric.__str__ can be None, and `type` is a choice, not a model (no .id)
        'extra_filters': [
            {
                'label': 'Type',
                'param': 'type',
                'options': [{'id': key, 'label': label} for key, label in TEMPLATE_TYPE_CHOICES],
                'selected': request.GET.get('type', ''),
            },
            {
                'label': 'Rubric',
                'param': 'rubric',
                'options': [{'id': r.id, 'label': f"{r.get_type_display()} — {r.description or '-'}"}
                            for r in Rubric.objects.order_by('-type', 'index')],
                'selected': request.GET.get('rubric', ''),
            },
        ],
    })
    
    
@login_required
@role_required('Admission', 'Leaders')
def rubric_indicator_del(request, pk):
    indicator = get_object_or_404(RubricIndicator.objects.select_related('rubric'), pk=pk)

    # the students' rubric reports that have a scale for this indicator (their score must be recalculated after the delete)
    affected_ids = list(StudentDormDetailReport.objects.filter(rubric_indicator=indicator)
                        .values_list('dorm_id', flat=True).distinct())

    if request.method == 'POST':
        rubric = indicator.rubric
        log_activity(request.user, indicator, 'delete',
                     f"Deleted rubric indicator: {indicator.indicator_text} ({rubric.description or '-'})")

        with transaction.atomic():
            indicator.delete()      # CASCADE: also deletes every StudentDormDetailReport of this indicator

            # same formula as student_dorm_indicator_grading:
            # total of the saved scales / maximum score * 100   (maximum score = number of indicators * number of scales)
            total_scales = len(SCALE_CHOICES)
            n_indicators = RubricIndicator.objects.filter(rubric=rubric).count()     # counted AFTER the delete
            totals = dict(StudentDormDetailReport.objects.filter(dorm_id__in=affected_ids)
                          .values('dorm_id').annotate(total=Sum('scale'))
                          .values_list('dorm_id', 'total'))                         # 1 query for all students

            for report in StudentDormitoryReport.objects.filter(pk__in=affected_ids):
                total = totals.get(report.pk, 0)        # no scales left -> 0
                if n_indicators:
                    report.score = int(total / (n_indicators * total_scales) * 100 + 0.5)    # round half up
                else:
                    report.score = 0                    # the rubric has no indicators left
                report.save()       # .save(), not .update(): fires set_dorm_grade + set_dorm_desc

        messages.success(request, f"Rubric indicator deleted. Recalculated the score of {len(affected_ids)} student report(s).")
        return redirect('rubric-indicator-table')

    return render(request, 'partials/gradebook/grade_entry_delconf.html', {
        'indicator': indicator,
        'n_scored': len(affected_ids),
    })
    
@login_required
@role_required('Admission', 'Dorm Mentor', 'Teachers', 'Leaders')
def rubric_indicator_edit(request, pk):
    indicator = get_object_or_404(RubricIndicator.objects.select_related('rubric'), pk=pk)

    IndicatorForm = modelform_factory(
        RubricIndicator,
        fields=('type', 'rubric', 'index', 'indicator_text'),
    )

    # saved scales belong to the OLD rubric's student reports: moving the indicator would mix two rubrics' scores
    n_scored = StudentDormDetailReport.objects.filter(rubric_indicator=indicator).count()
    can_pick_type = (request.user.is_staff or request.user.is_superuser
                     or request.user.groups.filter(name='Admission').exists())

    if request.method == 'POST':
        form = IndicatorForm(request.POST, instance=indicator)
    else:
        form = IndicatorForm(instance=indicator)

    # set BEFORE is_valid(): a disabled field ignores what is POSTed and keeps the saved value
    if n_scored:
        form.fields['rubric'].disabled = True
        form.fields['type'].disabled = True
    if not can_pick_type:
        form.fields['type'].disabled = True

    form.fields['rubric'].queryset = Rubric.objects.order_by('-type', 'index')
    form.fields['rubric'].label_from_instance = lambda r: f"{r.get_type_display()} — {r.description or '-'}"

    if request.method == 'POST' and form.is_valid():
        form.save()
        log_activity(request.user, indicator, 'change', f"Updated rubric indicator: {indicator.indicator_text}")
        messages.success(request, "Rubric indicator updated successfully!")
        next_url = request.POST.get('next') or request.GET.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect('rubric-indicator-table')

    form.fields['type'].widget.attrs.update({'class': 'select select-bordered w-full'})
    form.fields['rubric'].widget.attrs.update({'class': 'select select-bordered w-full'})
    form.fields['index'].widget.attrs.update({'class': 'input input-bordered w-full'})
    form.fields['indicator_text'].widget.attrs.update({'class': 'textarea textarea-bordered w-full', 'rows': 3})

    return render(request, 'partials/gradebook/rubric_indicator_edit.html', {
        'form': form,
        'indicator': indicator,
        'n_scored': n_scored,
    })
    
    
