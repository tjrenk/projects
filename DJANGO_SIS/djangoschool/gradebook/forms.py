from django.db.models import Q, F
from django.shortcuts import get_object_or_404
from django import forms
from datetime import datetime
from django.utils import timezone
from slick_reporting.forms import BaseReportForm
from django.forms import modelform_factory, formset_factory, modelformset_factory, BaseFormSet
# from .models import GradeEntry, AssignmentHead, AssignmentDetail, StudentAttendance, ReportcardGrade, StudentReportcard, Subject, Course, LearningPeriod, AcademicYear, AssignmentType
# from admission.models import Class, ClassMember, GradeLevel, Teacher, AbstractClass, Student, SchoolLevel
from gradebook.models import *
from admission.models import *
import re
from django.utils.safestring import mark_safe
from django.urls import reverse_lazy

# Define grade choices
FINAL_GRADE_CHOICES = [
    ('A', 'A'),
    ('B', 'B'),
    ('C', 'C'),
    ('D', 'D'),
    ('E', 'E'),
]

ASSIGNMENT_CAT_BY_TYPE = {
    'SUMM': ['WR', 'PR'],
    'FORM': ['OB', 'OR', 'WR', 'PR'],
    'ACT': ['AC'],
}

# biar jadi text, bukan field yang gabisa diapa2in
class PlainTextWidget(forms.Widget):
    def render(self, name, value, attrs=None, renderer=None):
        # Render the value as a simple span or string
        # You can add style/classes here if needed
        return mark_safe(f'<span class="form-control-plaintext">{value or ""}</span>')



# Form Step 1
class GradeEntryForm(forms.ModelForm):
    cpmp_target = forms.ModelMultipleChoiceField(
        queryset=CapaianPemelajaranMataPelajaran.objects.all(),
        required=True,
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'custom-checkbox-list'}),
        label="Learning Outcomes"
    )

    is_activity = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    class Meta:
        model = GradeEntry
        fields = ["academic_year", "period", "teacher", "level", "subject", "course", "assignment_category", "assignment_type"]
        labels = {
            'course': "Course",
        }
        
    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        
        data = self.data
        initial = self.initial

        is_admin = user and (user.is_staff or user.is_superuser)
        teacher_obj = Teacher.objects.filter(user=user).first() if user else None

        logged_in_teacher = Teacher.objects.filter(user=user).first() if user else None

        # Default Logic for Logged-in Teacher
        if user and not self.is_bound and not is_admin:
            teacher_obj = Teacher.objects.filter(user=user).first()
            if teacher_obj:
                self.initial['teacher'] = teacher_obj.id

                # Match the is_activity filter used later for the actual field queryset
                # teacher_subjects = Subject.objects.filter(
                #     course__teacher=teacher_obj, is_activity=False
                # ).distinct()
                # print("teacher_subjects (unfiltered):",
                #       list(teacher_subjects.values('id', 'subject_name', 'is_activity')))
                # if teacher_subjects.count() == 1:
                #     self.initial['subject'] = teacher_subjects.first().id

            # Default to the most recent Academic Year and Period
            # curr_ay = AcademicYear.objects.order_by('-id').first()
            # if curr_ay:
            #     self.initial['academic_year'] = curr_ay.id
            # curr_period = LearningPeriod.objects.filter(Q(academic_year=curr_ay) & Q(period_name__icontains='semester')).order_by('-id').first()
            curr_period = LearningPeriod.objects.filter(
                Q(period_name__icontains='semester')).order_by('-id').first()
            if curr_period:
                self.initial['period'] = curr_period.id
        
        acayear = data.get('0-academic_year') or initial.get('academic_year')
        level = data.get('0-level') or initial.get('level')
        period = data.get('0-period') or initial.get('period')
        teacher = data.get('0-teacher') or initial.get('teacher')
        subject = data.get('0-subject') or initial.get('subject')
        course = data.get('0-course') or initial.get('course')
        assignment_type = data.get('0-assignment_type') or initial.get('assignment_type')
        assignment_cat = data.get('0-assignment_cat') or initial.get('assignment_cat')
        cpmp_target = data.get('0-cpmp_target') or initial.get('cpmp_target')
        is_activity = bool(data.get('0-is_activity') or initial.get('is_activity'))

        # 2. Logic: Period depends on Academic Year


        # niatnya mau set semuanya jadi kosong sebagai default value (value buat field yg ga ketouch)
        # self.fields['period'].queryset = LearningPeriod.objects.none()
        # self.fields['level'].queryset = GradeLevel.objects.none()
        # self.fields['teacher'].queryset = Teacher.objects.none()
        # self.fields['cpmp_target'].queryset = CapaianPemelajaranLulusan.objects.none()
        # self.fields['course'].queryset = Course.objects.none()
        # self.fields['assignment_type'].queryset = AssignmentType.objects.none()

        self.fields['cpmp_target'].label_from_instance = lambda obj: obj.text

        # 1. Logic: Period depends on Academic Year
        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.filter(academic_year_id=acayear, period_name__icontains='semester')
            if is_admin:
                self.fields['period'].queryset = LearningPeriod.objects.all()
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()

        # 2. Logic: Teacher — same pattern as CpmpCreateForm
        if is_admin:
            self.fields['teacher'].queryset = Teacher.objects.all()
        elif logged_in_teacher:
            self.fields['teacher'].queryset = Teacher.objects.filter(pk=logged_in_teacher.pk)
            if not self.is_bound:
                self.initial['teacher'] = logged_in_teacher.id
        else:
            self.fields['teacher'].queryset = Teacher.objects.none()

        # 3. Logic: Level depends on Teacher
        if teacher:
            self.fields['level'].queryset = GradeLevel.objects.select_related('school_level').filter(
                course__teacher__id=teacher
            ).distinct()
            if is_admin:
                self.fields['level'].queryset = GradeLevel.objects.select_related('school_level').all()
        else:
            self.fields['level'].queryset = GradeLevel.objects.none()

        # 4. Logic: Subject depends on Teacher + Level
        if teacher and level:
            self.fields['subject'].queryset = Subject.objects.filter(
                course__teacher__id=teacher, course__level_id=level, is_activity=bool(is_activity)
            ).distinct()
            if is_admin:
                self.fields['subject'].queryset = Subject.objects.filter(is_activity=bool(is_activity)).all()
        else:
            self.fields['subject'].queryset = Subject.objects.none()

        # 5. Logic: Learning Targets (CPMP) depend on Academic Year + Subject
        if acayear and subject:
            self.fields['cpmp_target'].queryset = CapaianPemelajaranMataPelajaran.objects.filter(
                academic_year_id=acayear, subject_id=subject, level_id=level
            )
            if is_admin:
                self.fields['cpmp_target'].queryset = CapaianPemelajaranMataPelajaran.objects.all()
        else:
            self.fields['cpmp_target'].queryset = CapaianPemelajaranMataPelajaran.objects.none()

        # 6. Logic: Course depends on Subject + Level
        if subject and level:
            self.fields['course'].queryset = Course.objects.filter(teacher_id=teacher, academic_year_id=acayear, subject_id=subject, level_id=level, is_activity=bool(is_activity))
            if is_admin:
                self.fields['course'].queryset = Course.objects.filter(
                    academic_year_id=acayear,
                    subject_id=subject,
                    level_id=level,
                    is_activity=bool(is_activity)
                )
        else:
            self.fields['course'].queryset = Course.objects.none()

        # if level:
        #     self.fields['course'].queryset = Course.objects.filter(teacher_id=teacher).distinct()
        # else:
        #     self.fields['course'].queryset = Course.objects.none()

        if course:
            self.fields['assignment_type'].label_from_instance = lambda obj: obj.name
            self.fields['assignment_type'].queryset = AssignmentType.objects.all()

        else:
            self.fields['assignment_type'].queryset = AssignmentType.objects.none()

        if assignment_type:
            at_obj = AssignmentType.objects.filter(pk=assignment_type).first()
            allowed_codes = ASSIGNMENT_CAT_BY_TYPE.get(at_obj.short_name, []) if at_obj else []
            self.fields['assignment_category'].choices = [('', '---------')] + [
                (val, label) for val, label in ASSIGNMENT_CAT_CHOICES if val in allowed_codes
            ]
        else:
            self.fields['assignment_category'].choices = [('', '---------')]

        if is_activity:
            self.fields['assignment_type'].required = False
            self.fields['assignment_type'].disabled = True
            self.fields['assignment_type'].widget.attrs['readonly'] = True
            self.fields['assignment_category'].required = False
            self.fields['assignment_category'].disabled = True
            self.fields['assignment_category'].widget.attrs['readonly'] = True
            self.fields['cpmp_target'].required = False
            self.fields['cpmp_target'].disabled = True
            self.fields['cpmp_target'].widget.attrs['readonly'] = True

        # --- HTMX Attributes ---
        # Update Academic Year to trigger Period update
        self.fields['academic_year'].widget.attrs.update({
            'id': 'acayear-select-ge',  # Vital for the listener
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-ge/',
            'hx-trigger': 'change',
            'hx-target': '#period-select-ge', # Updates Period normally
            'hx-swap': 'innerHTML',
        })

        # --- 2. PERIOD (Standard Chain) ---
        self.fields['period'].widget.attrs.update({
            'id': 'period-select-ge',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-teachers-ge/',
            'hx-trigger': 'change',
            'hx-target': '#teacher-select-ge',
            'hx-swap': 'innerHTML',
            'hx-include': '#period-select-ge' # Use ID selector for safety
        })


        self.fields['is_activity'].widget.attrs.update({
            'id': 'is-activity-checkbox-ge',
            'class': 'form-check-input',
            'hx-get': '/gradebook/get-subjects-ge/',
            'hx-trigger': 'change',
            'hx-target': '#subject-select-ge',
            'hx-swap': 'innerHTML',
            'hx-include': '#teacher-select-ge, #level-select-ge, #is-activity-checkbox-ge',
        })

        self.fields['level'].widget.attrs.update({
            'id': 'level-select-ge',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-subjects-ge/',
            'hx-trigger': 'change',
            'hx-target': '#subject-select-ge',
            'hx-swap': 'innerHTML',
            'hx-include': '#teacher-select-ge, #level-select-ge, #is-activity-checkbox-ge',
        })

        self.fields['subject'].widget.attrs.update({
            'id': 'subject-select-ge',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-courses-ge/',
            'hx-trigger': 'change',
            'hx-target': '#course-select-ge',
            'hx-swap': 'innerHTML',
            'hx-include': '#acayear-select-ge, #subject-select-ge, #level-select-ge, #teacher-select-ge, #is-activity-checkbox-ge',
        })


        # --- 4. COURSE (Triggers Assignment Type) ---
        self.fields['course'].widget.attrs.update({
            'id': 'course-select-ge',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-assignment-types-ge/', # Separate View
            'hx-trigger': 'change',
            'hx-target': '#assignment-type-select-ge',
            'hx-swap': 'innerHTML',
            # 'hx-include': '#acayear-select-ge, #subject-select-ge, #level-select-ge',
            'hx-include': '#acayear-select-ge, #subject-select-ge, #level-select-ge, #is-activity-checkbox-ge',
            # hx-include is not strictly needed if we just need the course ID
            # (htmx sends the trigger element's value by default)
        })

        self.fields['teacher'].widget.attrs.update({
            'id': 'teacher-select-ge',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-levels-ge/',
            'hx-trigger': 'load, change',
            'hx-target': '#level-select-ge',
            'hx-swap': 'innerHTML',
        })


        # --- 5. ASSIGNMENT TYPE ---
        self.fields['assignment_type'].widget.attrs.update({
            'id': 'assignment-type-select-ge',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-assignment-category-ge/',
            'hx-trigger': 'change',
            'hx-target': '#assignment-category-select-ge',
            'hx-swap': 'innerHTML',
            'hx-include': '#acayear-select-ge, #course-select-ge, #subject-select-ge, #level-select-ge,  #is-activity-checkbox-ge',
        })

        self.fields['assignment_category'].widget.attrs.update({
            'id': 'assignment-category-select-ge',
            'class': 'custom-select mb-4',
        })

        self.fields['cpmp_target'].widget.attrs.update({
            'id': 'cpmp-select-ge',
            'class': 'custom-select mb-4',
            'hx-include': '#acayear-select-ge, #assignment-type-select-ge'
        })

        
        # Ensure Teacher/Subject IDs match your previous setup
        self.fields['teacher'].widget.attrs['id'] = 'teacher-select-ge'
        self.fields['subject'].widget.attrs['id'] = 'subject-select-ge'

        # old code
        # self.fields['academic_year'].widget.attrs.update({
        #     'class': 'custom-select mb-4',
        #     'hx-get': '/gradebook/get-period-ge/',
        #     'hx-trigger': 'change',
        #     'hx-target': '#period-select-ge', # Make sure this matches the ID below
        #     'hx-swap': 'innerHTML',
        # })

        # # Update Period to trigger Teacher update
        # self.fields['period'].widget.attrs.update({
        #     'id': 'period-select-ge', # Set ID for target
        #     'class': 'custom-select mb-4',
        #     'hx-get': '/gradebook/get-teachers-ge/',
        #     'hx-trigger': 'change',
        #     'hx-target': '#teacher-select-ge',
        #     'hx-swap': 'innerHTML',
        # })

        # # Set ID for Teacher field so it can be targeted
        # self.fields['teacher'].widget.attrs.update({
        #     'id': 'teacher-select-ge',
        #     'class': 'custom-select mb-4',
        #     'hx-get': '/gradebook/get-subjects-ge/',
        #     'hx-trigger': 'change',
        #     'hx-target': '#subject-select-ge',
        #     'hx-swap': 'innerHTML',
        # })

        # self.fields['subject'].widget.attrs.update({
        #     'id': 'subject-select-ge',
        #     'class': 'custom-select mb-4',
        #     'hx-get': '/gradebook/get-courses-ge/',
        #     'hx-trigger': 'change',
        #     'hx-target': '#course-select-ge',
        #     'hx-swap': 'innerHTML',
        # })

        # self.fields['course'].widget.attrs.update({
        #     'id': 'course-select-ge',
        #     'class': 'custom-select mb-4',
        #     'hx-get': '/gradebook/get_assignment_types/',
        #     'hx-trigger': 'change',
        #     'hx-target': '#assignment-type-select-ge',
        #     'hx-swap': 'innerHTML',
        # })

        # self.fields['course'].widget.attrs['id'] = 'course-select-ge'
        # self.fields['level'].widget.attrs['id'] = 'level-select-ge'
        



# class ReportCardComment(forms.ModelForm):
#     class Meta:
#         model = ReportcardGrade
#         fields = ["teacher_notes"]

# class TeacherForm(forms.ModelForm):
#     class Meta:
#         model = Teacher
#         fields = ['user']

# Absensi
# class AttendanceForm(forms.ModelForm):

#     def __init__(self, *args, **kwargs):
#         user = kwargs.pop('user', None)
#         super().__init__(*args, **kwargs)
    
#     current_teacher = ClassMember.student
#     # filtered_students = Teacher.objects.filter(current_teacher)
#     kelas_obj = Teacher.objects.filter(user_id=1)
#     # kelas_teacher = kelas_obj.alast.is_home_room
#     student = forms.ModelChoiceField(
#         queryset=kelas_obj,
#         required=False,  # Make it optional (so you can search by project only)
#     )



#     # jgn lupa yg diatas
#     class Meta:
#         model = StudentAttendance
#         fields = ["attendance_date", "student", "attendance_type", "notes"]
#         widgets = {
#             'attendance_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})
#         }


class AttendanceForm(forms.ModelForm):
    field_order = [
        'academic_year', 'level', 'kelas',
        'attendance_date', 'student', 'attendance_type', 'notes',
    ]
    academic_year = forms.ModelChoiceField(
        queryset=AcademicYear.objects.all(),
        widget=forms.Select(attrs={'class': 'form-select'})
    )

    level = forms.ModelChoiceField(
        queryset=GradeLevel.objects.all(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    kelas = forms.ModelChoiceField(
        queryset=Class.objects.none(),  # starts empty, populated by HTMX
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Homeroom Class'
    )

    class Meta:
        model = StudentAttendance
        fields = ["attendance_date", "student", "attendance_type", "notes"]
        widgets = {
            'attendance_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control cally bg-base-100 border border-base-300 rounded-box'})
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        data = self.data
        initial = self.initial

        acayear = data.get('0-academic_year') or initial.get('academic_year')
        period = data.get('0-period') or initial.get('period')
        level = data.get('0-level') or initial.get('level')
        classes = Class.objects.all()
        students = Student.objects.none()

        is_staff = user and (user.is_staff or user.is_superuser)

        if not is_staff:
            classes = classes.filter(teacher__user=user)

        # self.fields['kelas'].queryset = classes
        # if is_staff:
        #     self.fields['level'].queryset = GradeLevel.objects.all()
        #     self.fields['kelas'].queryset = Class.objects.all()
        # else:
        #     self.fields['level'].queryset = GradeLevel.objects.filter(pk__in=classes.values('level_id'))
        # self.fields['level'].queryset = GradeLevel.objects.all()
        # self.fields['kelas'].queryset = classes.filter(level=level)

        # teachers start on their own class and level
        home = classes.first() if not is_staff else None
        level_id = self.data.get('level') or (home.level_id if home else None)
        kelas_id = self.data.get('kelas') or (home.id if home else None)

        if home:
            self.fields['level'].initial = home.level_id
            self.fields['kelas'].initial = home.id

        self.fields['level'].queryset = GradeLevel.objects.all()
        self.fields['kelas'].queryset = (
            classes.filter(level_id=level_id) if level_id else Class.objects.none()
        )

        if kelas_id:
            students = Student.objects.filter(
                classmember__kelas__in=classes.filter(pk=kelas_id),
                classmember__is_active=True,
            ).select_related('registration_data').distinct()
        self.fields['student'].queryset = students

        #
        # self.fields['academic_year'].widget.attrs.update({
        #     'id': 'acayear-select-attend',  # Vital for the listener
        #     # 'class': 'custom-select mb-4',
        #     'hx-get': '/gradebook/get-level-attend',
        #     'hx-trigger': 'change',
        #     'hx-target': '#level-select-attend', # Updates Period normally
        #     'hx-swap': 'innerHTML',
        # })

        self.fields['level'].widget.attrs.update({
            'id': 'level-select-attend',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-kelas-attend',
            'hx-trigger': 'change',
            'hx-target': '#kelas-select-attend',
            'hx-swap': 'innerHTML',
        })

        # self.fields['kelas'].widget.attrs.update({
        #     'id': 'kelas-select-attend',
        #     'class': 'custom-select mb-4',
        # })
        self.fields['kelas'].widget.attrs.update({
            'id': 'kelas-select-attend',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-students-attend',
            'hx-trigger': 'change',
            'hx-target': '#id_student',
            'hx-swap': 'innerHTML',
        })
        
        # ganti queryset
        # self.fields['student'].queryset = Student.objects.filter(id__in=student_ids)
        # if teacher_classes:
        #     self.fields['student'].queryset = Student.objects.filter(id__in=student_ids)
        # else:
        #     self.fields['student'].queryset = Student.objects.all()


# Form Step 2
class AssignmentHeadForm(forms.ModelForm):
    class Meta:
        model = AssignmentHead
        fields = ['date', 'topic', 'max_score'] 
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'topic': forms.TextInput()
        }

        # labels = {
        #     'date': 'Tanggal',
        #     'topic': 'Topik',
        #     'max_score': 'Nilai Maksimal'
        # }

    def clean_date(self):
        tgl_ulangan = self.cleaned_data['date']
        today = timezone.localdate()

        # 1. deteksi term aktif: term yang rentang tanggalnya mencakup hari ini
        term_aktif = LearningPeriod.objects.filter(
            period_name__istartswith='term', date_start__lte=today, date_end__gte=today,
        ).first()
        if not term_aktif:
            raise forms.ValidationError("Tidak ada term yang aktif hari ini.")

        # 2. batas tanggal term aktif
        batas_awal, batas_akhir = term_aktif.date_start, term_aktif.date_end

        # 3. cek tanggal ulangan ada di dalam rentang tsb
        if not (batas_awal <= tgl_ulangan <= batas_akhir):
            # 5. gagal: notice tanggal tidak valid (wizard tetap di step 2)
            raise forms.ValidationError(
                f"Tanggal tidak valid, harus antara {batas_awal:%d/%m/%Y} dan {batas_akhir:%d/%m/%Y}.")

        # 4. lolos: kembalikan tanggalnya, wizard lanjut & nanti disimpan di done()
        return tgl_ulangan


class AssignmentHeadEditForm(forms.ModelForm):
    subject = forms.ModelChoiceField(
        queryset=Subject.objects.all(),
        required=False,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'})
    )

    class Meta:
        model = AssignmentHead
        # lupa dibuang sebelumnya, max_score dan course harus dihilangin biar pas edit bisa kesimpen (dikiranya dua2nya nggak ada isi mumpung kedua field itu required)
        # fields = ['date', 'max_score', 'assignment', 'category', 'course', 'cpmp_target', 'topic']
        fields = ['date', 'assignment', 'category', 'cpmp_target', 'topic']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date', 'class': 'input input-bordered input-sm w-full'}),
            # 'max_score': forms.NumberInput(attrs={'class': 'input input-bordered input-sm w-24'}),
            'assignment': forms.Select(attrs={'class': 'select select-bordered select-sm w-full'}),
            'category': forms.Select(attrs={'class': 'select select-bordered select-sm w-full'}),
            # 'course': forms.Select(attrs={'class': 'select select-bordered select-sm w-full'}),
            'cpmp_target': forms.SelectMultiple(attrs={'class': 'select select-bordered select-sm w-full h-24', 'style': 'height: 10rem; min-height: 6rem; resize: vertical;'}),
            'topic': forms.TextInput(attrs={'class': 'input input-ghost'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['cpmp_target'].label_from_instance = lambda obj: obj.text

        course_id = self.data.get(self.add_prefix('course')) or self.initial.get('course') or self.instance.course_id
        course = Course.objects.filter(pk=course_id).first()

        subject_id = self.data.get(self.add_prefix('subject')) or self.initial.get('subject') or getattr(course,
                                                                                                         'subject_id',
                                                                                                         None)
        self.initial.setdefault('subject', subject_id)

        # self.fields['course'].queryset = Course.objects.filter(
        #     subject_id=subject_id) if subject_id else Course.objects.none()
        self.fields['cpmp_target'].queryset = (
            CapaianPemelajaranMataPelajaran.objects.filter(
                subject_id=subject_id, academic_year_id=course.academic_year_id, level_id=course.level_id
            ) if course else CapaianPemelajaranMataPelajaran.objects.none()
        )
        # self.fields['course'].widget.attrs.update({
        #     'hx-get': '/gradebook/get-cpmp-target-for-head/',
        #     'hx-trigger': 'change',
        #     'hx-target': '#cpmp-target-edit-wrapper',
        #     'hx-swap': 'innerHTML',
        #     'hx-include': 'this',
        # })


# Form Step 3 (Detail per Siswa)
class AssignmentDetailItemForm(forms.ModelForm):
    student_name = forms.CharField(
        required=False, 
        widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'border-none outline-none focus:ring-0'})
    )

    student_nisn = forms.CharField(
        required=False,
        # widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext'})
        widget=PlainTextWidget
    )

    class Meta:
        model = AssignmentDetail
        # YOU MUST INCLUDE 'student' HERE
        fields = ['student', 'score', 'is_active', 'na_reason', 'na_date']
        widgets = {
            'student': forms.HiddenInput(),
            'na_reason': forms.Textarea(attrs={'class': 'form-control', 'rows': 2})
        }

    def __init__(self, *args, **kwargs):
        student_obj = kwargs.pop('student', None)
        super().__init__(*args, **kwargs)


        # 1. SETUP STUDENT NAME (Keep your existing logic)
        student_obj = None
        if self.instance and hasattr(self.instance, 'student'):
            student_obj = self.instance.student
        elif self.initial.get('student'):
            from admission.models import Student
            try:
                student_obj = Student.objects.get(pk=self.initial['student'])
            except Student.DoesNotExist:
                pass
        
        if student_obj:
            self.fields['student_name'].initial = str(student_obj)
            
        # 2. DETERMINE IS_ACTIVE STATUS (The Fix)
        # Default to True (active) unless we find otherwise
        if self.is_bound:
            # CASE A: User clicked Save/Next. Look at POST data.
            # We construct the HTML name of the checkbox: "{prefix}-is_active"
            checkbox_name = f"{self.prefix}-is_active"
            
            # In HTML, an unchecked box sends NO data. A checked box sends data.
            # So, if the key exists in self.data, it is True. If missing, it is False.
            self.current_is_active = checkbox_name in self.data
        else:
            # CASE B: First page load. Look at Database/Initial.
            if self.instance and self.instance.pk:
                self.current_is_active = self.instance.is_active
            else:
                self.current_is_active = self.initial.get('is_active', True)
    


        # 3. Calculate the Name
        if student_obj:
            # Access the related Registration table
            # We use getattr in case the relationship is missing (prevents crash)
            reg_data = getattr(student_obj, 'registration_data', None)
            
            if reg_data:
                first = reg_data.first_name or ""
                middle = reg_data.middle_name or ""
                last = reg_data.last_name or ""
                
                # Logic: If middle name exists, add it with spaces
                full_name = f"{first} {middle} {last}".strip()
                
                # Assign to the readonly field
                self.fields['student_name'].initial = full_name
            self.fields['student_nisn'].initial = student_obj.nisn

    def clean(self):
        cleaned_data = super().clean()
        is_active = cleaned_data.get('is_active')
        na_reason = cleaned_data.get('na_reason')

            # Logic: If inactive (False) AND reason is empty, raise error
        if is_active is False and not na_reason:
            self.add_error('na_reason', "Reason is required when item is inactive.")

        if is_active:
            cleaned_data['na_reason'] = ""


        return cleaned_data
        

        

# Membuat FormSet Factory
class AssignmentDetailFormSet(BaseFormSet):

    class Meta:
        widgets={
            'score': forms.NumberInput(attrs={'class': 'form-control'}),
            'na_reason': forms.TextInput(attrs={'class': 'form-control'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
    def __init__(self, *args, max_score=None, is_active=True, form_kwargs_list=None, **kwargs):
        form_kwargs_list = kwargs.pop('form_kwargs_list', [])
        super().__init__(*args, **kwargs)
        self.max_score = max_score
        self.is_active = is_active
        if form_kwargs_list:
            self.form_kwargs_list = form_kwargs_list


        # THIS ONE BELOW IS OLD, UNCOMMENTED INCASE NEW ONE WORKS EVEN WORSE
        #
        #
        # for i, form_kwargs in enumerate(form_kwargs_list):
        #     if i < len(self.forms):
        #         self.forms[i].form_index = form_kwargs.get('form_index', i)
        #         # Add HTMX attributes
        #         self.forms[i].fields['na_reason'].widget.attrs.update({
        #             'hx-get': '/gradebook/toggle-na-reason/',
        #             'hx-target': f'#na_reason_td_{self.forms[i].form_index}',
        #             'hx-swap': 'innerHTML',
        #             'hx-include': f'[name="form-{self.forms[i].form_index}-na_reason"], [name="form-{self.forms[i].form_index}-is_active"]',
        #             'hx-trigger': 'change',
        #             'id': f'na_reason_input_{self.forms[i].form_index}',
        #             'class': 'form-control textarea textarea-bordered w-full min-w-24 focus:outline-0 transition-all focus:outline-offset-0'
        #         })
        #         self.forms[i].fields['is_active'].widget.attrs.update({
        #             'hx-get': '/gradebook/toggle-na-reason/',
        #             'hx-target': f'#na_reason_td_{self.forms[i].form_index}',
        #             'hx-swap': 'innerHTML',
        #             'hx-include': f'[name="form-{self.forms[i].form_index}-na_reason"], [name="form-{self.forms[i].form_index}-is_active"]',
        #             'hx-trigger': 'change',
        #             'id': f'is_active_{self.forms[i].form_index}'
        #         })

        for i, form_kwargs in enumerate(form_kwargs_list):
            if i < len(self.forms):
                idx = i

                self.forms[i].fields['is_active'].widget.attrs.update({
                    'hx-get': '/gradebook/toggle-na-reason/',
                    'hx-target': 'closest tr',  # Target the whole row
                    'hx-swap': 'outerHTML',  # Replace the whole row
                    'hx-trigger': 'change',
                    # 'closest tr' includes all inputs inside that row automatically
                    'hx-include': 'closest tr',
                })

    
    def clean(self):
        super().clean()
        if self.max_score is not None:
            for form in self.forms:
                if form.cleaned_data and form.cleaned_data.get('score') is not None:
                    if form.cleaned_data['score'] > self.max_score:
                        form.add_error('score', f"Score cannot exceed {self.max_score}.")

        if self.is_active is not True:
            for form in self.forms:
                if form.cleaned_data is not None:
                    form.cleaned_data['na_reason'] = ""

AssignmentDetailFormSet = formset_factory(AssignmentDetailItemForm, formset=AssignmentDetailFormSet, extra=0)


class StudentReportcardForm(forms.ModelForm):
    academic_year = forms.ModelChoiceField(
        queryset=AcademicYear.objects.all(),
        widget=forms.Select(attrs={'class': 'form-select'})
        # label='Tahun Ajaran'
    )

    period = forms.ModelChoiceField(
        queryset=LearningPeriod.objects.all(),
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'period-select'})
        # label='Periode Pembelajaran / Semester'
    )

    is_mid = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        label="Mid?",
    )

    level = forms.ModelChoiceField(
        queryset=GradeLevel.objects.all(),
        required=False,
        # widget=forms.Select(attrs={'class': 'form-select', 'id': 'level-select'})
        widget=forms.HiddenInput(), # ngga bisa dibuat hidden
        # label='Level Pembelajaran'
    )

    kelas = forms.ModelChoiceField(
        queryset=Class.objects.all(),
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'kelas-select'}),
        label='Class'
    )

    class Meta:
        model = StudentReportcard
        fields = ["academic_year", "period", "is_mid", "level"]
        widgets = {
            'student': forms.Select(attrs={'class': 'form-select select2'}), # Assuming you use select2
            'level': forms.HiddenInput() # ngga bisa dibuat hidden
        }
        # labels = {
        #     'academic_year': 'Tahun Ajaran',
        #     'period': 'Periode Pembelajaran / Semester',
        #     'is_mid': 'Tengah Semester',
        #     'level': 'Level Pembelajaran'
        # }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        data = self.data
        initial = self.initial

        is_staff = user and (user.is_staff or user.is_superuser)

        acayear = data.get('0-academic_year') or initial.get('academic_year')
        period = data.get('0-period') or initial.get('period')

        homeroom_class = None
        if not is_staff and user:
            homeroom_class = Class.objects.filter(teacher__user=user).first()
            # if homeroom_class:
            #     self.fields['kelas'].initial = homeroom_class.id
            #     self.fields['kelas'].required = False
            if homeroom_class:
                kelas_field = self.fields['kelas']
                kelas_field.queryset = Class.objects.filter(pk=homeroom_class.pk)  # only their class
                kelas_field.initial = homeroom_class.pk
                kelas_field.disabled = True

        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.filter(academic_year=acayear)
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()

        if homeroom_class and homeroom_class.level:
            # Homeroom teacher — lock level to their class's own level, hide the field
            self.fields['level'].initial = homeroom_class.level.id
            self.fields['level'].queryset = GradeLevel.objects.filter(pk=homeroom_class.level.id)
            self.fields['level'].widget = forms.HiddenInput()
        elif period:
            self.fields['level'].queryset = GradeLevel.objects.all()
        else:
            self.fields['level'].queryset = GradeLevel.objects.none()

        self.fields['academic_year'].widget.attrs.update({
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-reportcard/',
            'hx-trigger': 'change',
            'hx-target': '#period-select',
            'hx-swap': 'innerHTML',
            'hx-include': '[name="1-period"]'
        })

        self.fields['period'].widget.attrs.update({
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-level-reportcard/',
            'hx-trigger': 'change',
            'hx-target': '#level-select',
            'hx-swap': 'innerHTML',
            'hx-include': '[name="1-level"]'
        })

        if not (homeroom_class and homeroom_class.level):
            self.fields['level'].widget.attrs['id'] = 'level-select'

class CourseByTeacher(forms.ModelForm):
    # subject = forms.ModelChoiceField(
    #     queryset=Subject.objects.all(),
    #     required=True
    # )
    
    # course = forms.ModelChoiceField(
    #     queryset=Course.objects.filter(subject=subject),
    #     required=False
    # )
    
    class Meta:
        model = GradeEntry
        fields = ["subject", "course"]
        labels = {
            'course': 'Course'
        }
        
    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        
        teacher_obj = None
        if user:
            teacher_obj = Teacher.objects.filter(user=user).first()

        data = self.data
        initial = self.initial
        
        # Get currently selected/initial subject ID
        # Using '1-' prefix for Wizard step 1
        subject_id = data.get('1-subject') or initial.get('subject')

        # Ambil data dari initial dictionary yang dikirim Wizard
        initial_score = self.initial.get('final_score')
        initial_grade = self.initial.get('final_grade')

        if initial_score is not None:
            # Set nilai ke widget secara langsung
            self.fields['final_score'].widget.attrs['value'] = initial_score

        if initial_grade:
            self.fields['final_grade'].initial = initial_grade

        if teacher_obj:
            # 1. Filter Subjects: Only subjects taught by this teacher
            subj_qs = Subject.objects.filter(course__teacher=teacher_obj).distinct()
            self.fields['subject'].queryset = subj_qs

            # Default Subject: If only 1 subject exists and no data is bound yet
            if not self.is_bound and subj_qs.count() == 1:
                self.initial['subject'] = subj_qs.first().id
                subject_id = self.initial['subject']

            # 2. Filter Courses: Only courses taught by this teacher for the chosen subject
            if subject_id:
                course_qs = Course.objects.filter(teacher=teacher_obj, subject_id=subject_id)
                self.fields['course'].queryset = course_qs
                
                # Default Course: If only 1 course exists for this subject
                if not self.is_bound and course_qs.count() == 1:
                    self.initial['course'] = course_qs.first().id
            else:
                self.fields['course'].queryset = Course.objects.none()
        else:
            # Fallback for admins or if no teacher profile is linked
            if subject_id:
                self.fields['course'].queryset = Course.objects.filter(subject_id=subject_id).distinct()
            else:
                self.fields['course'].queryset = Course.objects.none()

        self.fields['course'].required = False
        
        self.fields['subject'].widget.attrs.update({
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-courses/',
            'hx-trigger': 'change',
            'hx-target': '#course-select',
            'hx-swap': 'innerHTML',
            'hx-include': '[name="1-course"]'
        })
        self.fields['course'].widget.attrs.update({
            'class': 'custom-select mb-4',
            'id': 'course-select'
        })

    def clean(self):
        cleaned_data = super().clean()
        subject = cleaned_data.get('subject')
        course = cleaned_data.get('course')

        # Proteksi: Pastikan course yang dipilih memang milik subject tersebut
        if course and subject and course.subject != subject:
            raise forms.ValidationError("Invalid Course for the selected Subject.")
        return cleaned_data


class ReportCardGradeForm(forms.Form):  # plain Form, not ModelForm
    student_id = forms.IntegerField(widget=forms.HiddenInput())
    student_name = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'readonly': True})
    )
    is_mid = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(),
        label="Mid?",
    )
    ht_comment = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2})
    )

ReportCardGradeFormset = formset_factory(ReportCardGradeForm, extra=0)


# class RequestLogForm(BaseReportForm, forms.Form):
#     subject_name = forms.CharField(
#         required=False,
#         widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext fw-bold'})
#     )
#
#     student_name = forms.CharField(
#         required=False,
#         widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext fw-bold'})
#     )
#
#
#     # This must be required=False, as you haven't entered a score yet
#     final_score = forms.DecimalField(required=False, max_digits=5, decimal_places=2, initial=0)
#
#     # This must be required=False, as you haven't entered a grade yet
#     final_grade = forms.ChoiceField(choices=FINAL_GRADE_CHOICES, required=False)
#
#     # Hidden field for the Subject ID: MUST NOT BE required=True
#     subject = forms.ModelChoiceField(queryset=Subject.objects.all(), required=False)
#
#     teacher_notes = forms.CharField(
#         widget=forms.Textarea(attrs={'class': 'form-control', 'placeholder': 'Notes...'}),
#         required=False
#     )
#
#     def __init__(self, *args, subject_queryset=None, **kwargs):
#         object().__init__(*args, **kwargs)
#
#         # Apply a filtered queryset when provided (passed via formset form_kwargs)
#         if subject_queryset:
#             self.fields['subject'].queryset = subject_queryset
#         else:
#             self.fields['subject'].queryset = Subject.objects.all()
#
#         # UI tweaks
#         # Keep the subject value submitted: use readonly/display field for name
#         self.fields['subject'].widget.attrs.pop('disabled', None)
#         self.fields['subject'].widget.attrs['readonly'] = True
#         self.fields['subject'].widget.attrs['class'] = 'form-control bg-light'
#
#         self.fields['final_score'].widget.attrs.pop('disabled', None)
#         self.fields['final_score'].widget.attrs['readonly'] = True
#         self.fields['final_score'].widget.attrs['class'] = 'form-control bg-light'
#
#         self.fields['final_grade'].disabled = True
#         self.fields['final_grade'].widget.attrs['readonly'] = True
#         # self.fields['final_grade'].widget.attrs['class'] = 'form-control bg-light'
#
#         # Populate subject_name for display if initial data exists
#         if self.initial.get('subject'):
#             try:
#                 subj = Subject.objects.get(pk=self.initial['subject'])
#                 self.fields['subject_name'].initial = subj.subject_name
#             except Subject.DoesNotExist:
#                 pass
#
#         # Populate student_name for display if initial data exists
#         if self.initial.get('student_name'):
#             self.fields['student_name'].initial = self.initial['student_name']
#
#     class Meta:
#         model = ReportcardGrade
#         fields = ['student_name', 'subject', 'final_score', 'final_grade', 'teacher_notes']
#         widgets = {
#             'student_name': forms.Textarea(attrs={'class': 'form-control', 'rows': 1}),
#             'subject': forms.HiddenInput(),
#             'final_score': forms.NumberInput(attrs={'class': 'form-control'}),
#             'final_grade': forms.Select(attrs={'class': 'form-select'}),
#             'teacher_notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 1}),
#         }
#         exclude = ('reportcard',)


# Formset for ReportCardGradeForm
ReportCardGradeFormset = formset_factory(ReportCardGradeForm, extra=0)


class RequestLogForm(BaseReportForm, forms.Form):
    start_date = forms.DateField(
        required=False,
        label="Start Date",
        widget=forms.DateInput(attrs={"type": "hidden"}),
        initial=datetime.now
    )
    end_date = forms.DateField(required=False, label="End Date", widget=forms.DateInput({"type": "hidden"}), initial=datetime.now)

    academic_year = forms.ModelChoiceField(
        queryset = AcademicYear.objects.all(),
        required=False,
        widget=forms.RadioSelect(attrs={
            'class': 'form-control'
        })
    )

    period = forms.ModelChoiceField(
        queryset = LearningPeriod.objects.none(),
        required=False,
        widget=forms.RadioSelect(attrs={
            'class': 'form-control'
        })
    )

    level = forms.ModelChoiceField(
        queryset = GradeLevel.objects.none(),
        required=False,
        widget=forms.RadioSelect(attrs={
            'class': 'form-control'
        })
    )

    # course = forms.ModelChoiceField(
    #     queryset = Course.objects.none(),
    #     required=False,
    #     widget=forms.RadioSelect(attrs={
    #         'class': 'form-control'
    #     })
    # )
    kelas = forms.ModelChoiceField(
        queryset = Class.objects.none(),
        required=False,
        widget=forms.RadioSelect(attrs={
            'class': 'form-control'
        })
    )

    is_mid = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(),
        label="Mid?",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["start_date"].initial = datetime.date
        self.fields["end_date"].initial = datetime.date

        data = self.data
        initial = self.initial

        # no wizard prefix — this is a plain GET form
        acayear = data.get('academic_year') or initial.get('academic_year')
        period = data.get('period') or initial.get('period')
        level = data.get('level') or initial.get('level')
        kelas = data.get('kelas') or initial.get('kelas')

        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.filter(
                academic_year_id=acayear,
                period_name__icontains='semester'
            )
        else:
            # show all semesters as fallback so period is never empty
            self.fields['period'].queryset = LearningPeriod.objects.filter(
                academic_year_id=acayear,
                period_name__icontains='semester'
            )

        if period:
            self.fields['level'].queryset = GradeLevel.objects.all()
        else:
            # show all semesters as fallback so period is never empty
            self.fields['level'].queryset = GradeLevel.objects.none()

        # if level:
        #     self.fields['course'].queryset = Course.objects.filter(level=level)
        # else:
        #     # show all semesters as fallback so period is never empty
        #     self.fields['course'].queryset = Course.objects.none()
        if level:
            self.fields['kelas'].queryset = Class.objects.all()
        else:
            # show all semesters as fallback so period is never empty
            self.fields['kelas'].queryset = Class.objects.none()


        # self.fields["start_date"].widget.is_hidden = True
        # self.fields['period'].queryset = LearningPeriod.objects.all()


        self.fields['academic_year'].widget.attrs.update({
            'id': 'acayear-select-ledger',  # Vital for the listener
            # 'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get_period_rpledger/',
            'hx-trigger': 'change',
            'hx-target': '#period-select-ledger', # Updates Period normally
            'hx-swap': 'innerHTML',
        })

        self.fields['period'].widget.attrs.update({
            'id': 'period-select-ledger',
            # 'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get_level_rpledger/',
            'hx-trigger': 'change',
            'hx-target': '#level-select-ledger', # Updates Period normally
            'hx-swap': 'innerHTML',
        })

        self.fields['level'].widget.attrs.update({
            'id': 'level-select-ledger',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get_kelas_rpledger/',
            'hx-trigger': 'change',
            'hx-target': '#kelas-select-ledger',
            'hx-swap': 'innerHTML',
        })

        self.fields['kelas'].widget.attrs.update({
            'id': 'kelas-select-ledger',
            'class': 'custom-select mb-4',
        })


    def get_filters(self):
        academic_year = self.cleaned_data.get("academic_year")
        period = self.cleaned_data.get("period")
        level = self.cleaned_data.get("level")
        # course = self.cleaned_data.get("course")
        kelas = self.cleaned_data.get("kelas")
        is_mid = self.cleaned_data.get("is_mid")
        # return the filters to be used in the report
        # Note: the use of Q filters and kwargs filters
        filters = {}
        q_filters = []
        if not academic_year and not period:
            filters['id'] = -1 # Impossible ID, results in empty table
            return q_filters, filters
        
        if academic_year:
            filters["reportcard__academic_year"] = academic_year
            
        if period:
            filters["reportcard__period"] = period

        if level:
            filters["reportcard__level"] = level

        # if course:
        #     filters["reportcard__student__coursemember__course"] = course
        #     filters["reportcard__student__coursemember__is_active"] = True
        #     filters["subject"] = course.subject
        if kelas:
            filters["reportcard__student__classmember__kelas"] = kelas
            filters["reportcard__student__classmember__is_active"] = True

        # For Booleans, usually we only filter if the checkbox is checked, 
        # or you can force the filter regardless:
        if is_mid is not None:
            filters["reportcard__is_mid"] = is_mid

        return q_filters, filters

    def get_start_date(self):
        return self.cleaned_data["start_date"]

    def get_end_date(self):
        return self.cleaned_data["end_date"]
    

class AssignmentLedgerForm(BaseReportForm, forms.Form):

    start_date = forms.DateField(
        required=False,
        label="Start Date",
        widget=forms.DateInput(attrs={"type": "hidden"}),
        initial=datetime.now
    )
    end_date = forms.DateField(required=False, label="End Date", widget=forms.DateInput({"type": "hidden"}), initial=datetime.now)

    teacher = forms.ModelChoiceField(
        queryset=Teacher.objects.none(),
        required=False,
        widget=forms.RadioSelect(attrs={
            'class': 'form-check-input bootstrap-radio-class'
        })
    )

    course = forms.ModelChoiceField(
        queryset=Course.objects.none(),
        required=False,
        widget=forms.RadioSelect(attrs={
            'class': 'form-control'
        })
    )

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)  # pop FIRST
        super().__init__(*args, **kwargs)  # THEN call super

        self.fields["start_date"].initial = datetime.date
        self.fields["end_date"].initial = datetime.date

        data = self.data
        initial = self.initial

        is_admin = bool(user and user.is_staff)
        logged_in_teacher = Teacher.objects.filter(user=user).first() if user else None

        if is_admin:
            self.fields['teacher'].queryset = Teacher.objects.all()
        elif logged_in_teacher:
            self.fields['teacher'].queryset = Teacher.objects.filter(pk=logged_in_teacher.pk)
            if not self.is_bound:
                self.initial['teacher'] = logged_in_teacher.id
        else:
            self.fields['teacher'].queryset = Teacher.objects.none()

        teacher_id = data.get('teacher') or initial.get('teacher')

        if teacher_id:
            self.fields['course'].queryset = Course.objects.filter(teacher_id=teacher_id, is_activity=False)
        else:
            self.fields['course'].queryset = Course.objects.none()

        self.fields['teacher'].label_from_instance = lambda obj: f"{obj.first_name} {obj.last_name}"

        self.fields['teacher'].widget.attrs.update({
            'id': 'teacher-select-ledger',
            # 'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-course-ledger/',
            'hx-trigger': 'change',
            'hx-target': '#course-select-ledger',
            'hx-swap': 'innerHTML',
        })

        self.fields['course'].widget.attrs.update({
            'id': 'course-select-ledger',
            'class': 'custom-select mb-4',
        })

        self.fields['teacher'].widget.attrs.update({
            'id': 'teacher-select-ledger',
            # 'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-course-ledger/',
            'hx-trigger': 'change',
            'hx-target': '#course-select-ledger',
            'hx-swap': 'innerHTML',
        })

        self.fields['course'].widget.attrs.update({
            'id': 'course-select-ledger',
            'class': 'custom-select mb-4',
        })

    def get_filters(self):
        teacher = self.cleaned_data.get("teacher")
        course = self.cleaned_data.get("course")

        filters = {}
        q_filters = []

        if not course:
            filters['id'] = -1  # Impossible ID, results in empty table
            return q_filters, filters

        filters["assignment_head__course"] = course

        if teacher:
            filters["assignment_head__course__teacher"] = teacher

        return q_filters, filters

    def get_start_date(self):
        return self.cleaned_data["start_date"]

    def get_end_date(self):
        return self.cleaned_data["end_date"]


class HomeroomAssignmentMonitorForm(BaseReportForm, forms.Form):

    start_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "hidden"}),
        initial=datetime.now
    )
    end_date = forms.DateField(required=False, widget=forms.DateInput({"type": "hidden"}), initial=datetime.now)

    academic_year = forms.ModelChoiceField(
        queryset=AcademicYear.objects.all(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    level = forms.ModelChoiceField(
        queryset=GradeLevel.objects.all(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    period = forms.ModelChoiceField(
        queryset=LearningPeriod.objects.all(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    teacher = forms.ModelChoiceField(
        queryset=Teacher.objects.all(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    subject = forms.ModelChoiceField(
        queryset=Subject.objects.all(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["start_date"].initial = datetime.date
        self.fields["end_date"].initial = datetime.date

        acayear = self.data.get('academic_year') or self.initial.get('academic_year')
        teacher_id = self.data.get('teacher') or self.initial.get('teacher')

        self.fields['period'].queryset = LearningPeriod.objects.filter(
            academic_year_id=acayear,
            period_name__icontains='semester'
        ) if acayear else LearningPeriod.objects.none()

        self.fields['subject'].queryset = Subject.objects.filter(
            course__teacher_id=teacher_id, is_activity=False
        ).distinct() if teacher_id else Subject.objects.filter(is_activity=False).all()

        self.fields['academic_year'].widget.attrs.update({
            'id': 'acayear-select-homeroom-monitor',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get_period_ledger/',
            'hx-trigger': 'change',
            'hx-target': '#period-select-homeroom-monitor',
            'hx-swap': 'innerHTML',
        })
        self.fields['period'].widget.attrs.update({
            'id': 'period-select-homeroom-monitor',
            'class': 'custom-select mb-4',
        })

        self.fields['teacher'].widget.attrs.update({
            'id': 'teacher-select-homeroom-monitor',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get_subjects_ledger/',
            'hx-trigger': 'change',
            'hx-target': '#subject-select-homeroom-monitor',
            'hx-swap': 'innerHTML',
        })
        self.fields['subject'].widget.attrs.update({
            'id': 'subject-select-homeroom-monitor',
            'class': 'custom-select mb-4',
        })

    def get_filters(self):
        academic_year = self.cleaned_data.get("academic_year")
        level = self.cleaned_data.get("level")
        period = self.cleaned_data.get("period")
        teacher = self.cleaned_data.get("teacher")
        subject = self.cleaned_data.get("subject")

        filters = {}
        q_filters = []

        if not academic_year:
            filters['id'] = -1  # impossible ID, empty table until a year is picked
            return q_filters, filters

        filters["course__academic_year"] = academic_year
        filters["course__is_activity"] = False

        if level:
            filters["course__level"] = level
        if period:
            filters["date__range"] = (period.date_start, period.date_end)
        if teacher:
            filters["course__teacher"] = teacher
        if subject:
            filters["course__subject"] = subject

        return q_filters, filters

    def get_start_date(self):
        return self.cleaned_data["start_date"]

    def get_end_date(self):
        return self.cleaned_data["end_date"]


class HomeroomAssignmentMonitorFormLegacy(forms.Form):
    academic_year = forms.ModelChoiceField(
        queryset=AcademicYear.objects.all(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    level = forms.ModelChoiceField(
        queryset=GradeLevel.objects.all(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    period = forms.ModelChoiceField(
        queryset=LearningPeriod.objects.all(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        acayear = self.data.get('academic_year') or self.initial.get('academic_year')

        self.fields['period'].queryset = LearningPeriod.objects.filter(
            academic_year_id=acayear,
            period_name__icontains='semester'
        ) if acayear else LearningPeriod.objects.none()

        # self.fields['academic_year'].widget.attrs.update({
        #     'id': 'acayear-select-homeroom-monitor',
        #     'class': 'custom-select mb-4',
        #     'hx-get': '/gradebook/get_period_ledger/',
        #     'hx-trigger': 'change',
        #     'hx-target': '#period-select-homeroom-monitor',
        #     'hx-swap': 'innerHTML',
        # })
        # self.fields['period'].widget.attrs.update({
        #     'id': 'period-select-homeroom-monitor',
        #     'class': 'form-check-input mb-2',
        # })





# ============================================================================
# RUBRIC ENTRY (Student Behavior Form)
# ============================================================================

class RubricEntryForm(forms.ModelForm):
    """Step 0: Select academic year, period, teacher, and class"""
    
    teacher = forms.ModelChoiceField(
        queryset=Teacher.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        # label='Nama Guru'
    )

# filter by hr class
    kelas = forms.ModelChoiceField(
        queryset=Class.objects.none(),  # starts empty, populated by HTMX
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Homeroom Class'
    )
    class Meta:
        model = ReportcardBehaviour
        fields = ['academic_year', 'period', 'level', 'is_mid']
        labels = {
            'is_mid': 'Mid?',
        }
        # widget = {
        #     'is_mid': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        # }
    
    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        data = self.data
        initial = self.initial

        is_staff = user.is_staff
        is_admin = user and (user.is_staff or user.is_superuser)
        logged_in_teacher = Teacher.objects.filter(user=user).first() if user else None

        # Default Logic: only the teacher gets auto-filled (non-admin, first load)
        if user and not self.is_bound and not is_admin:
            if logged_in_teacher:
                self.initial['teacher'] = logged_in_teacher.id

        acayear = data.get('0-academic_year') or initial.get('academic_year')
        teacher = data.get('0-teacher') or initial.get('teacher')
        level = data.get('0-level') or initial.get('level')

        # Period depends on Academic Year
        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.filter(academic_year_id=acayear, period_name__icontains='semester')
            if is_admin:
                self.fields['period'].queryset = LearningPeriod.objects.filter(period_name__icontains='semester').all()
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()

        # Teacher: admin picks anyone, a teacher only gets themselves
        if is_admin:
            self.fields['teacher'].queryset = Teacher.objects.filter(
                pk__in=Class.objects.values('teacher_id')
            )
        elif logged_in_teacher:
            self.fields['teacher'].queryset = Teacher.objects.filter(pk=logged_in_teacher.pk)
        else:
            self.fields['teacher'].queryset = Teacher.objects.none()

        # Level: admin sees all, a teacher only sees levels of their own homeroom classes
        # if is_admin:
        #     self.fields['level'].queryset = GradeLevel.objects.all()
        # elif logged_in_teacher:
        #     self.fields['level'].queryset = GradeLevel.objects.filter(class__teacher=logged_in_teacher).distinct()
        # else:
        #     self.fields['level'].queryset = GradeLevel.objects.none()
        if teacher:
            self.fields['level'].queryset = GradeLevel.objects.filter(class__teacher_id=teacher).distinct()
        else:
            self.fields['level'].queryset = GradeLevel.objects.none()

        # Homeroom Class depends on Teacher + Level
        if teacher and level:
            if is_staff:
                self.fields['kelas'].queryset = Class.objects.filter(teacher_id=teacher, level_id=level)
            else:
                self.fields['kelas'].queryset = Class.objects.filter(teacher_id=teacher, level_id=level)
                self.fields['kelas'].disabled = True
                self.fields['kelas'].widget.attrs['readonly'] = True
        else:
            self.fields['kelas'].queryset = Class.objects.none()

        # some optional workaround idk
        homeroom_class = None
        if not is_admin and logged_in_teacher:
            homeroom_class = Class.objects.filter(teacher=logged_in_teacher).first()

        if is_admin:
            # admin: normal cascading via HTMX
            if teacher and level:
                self.fields['kelas'].queryset = Class.objects.filter(teacher_id=teacher, level_id=level)
        elif homeroom_class:
            # homeroom teacher: locked to their own class (and its level)
            kelas_field = self.fields['kelas']
            kelas_field.queryset = Class.objects.filter(pk=homeroom_class.pk)
            kelas_field.initial = homeroom_class.pk
            kelas_field.disabled = True

            self.fields['level'].queryset = GradeLevel.objects.filter(pk=homeroom_class.level_id)
            self.fields['level'].initial = homeroom_class.level_id

        # HTMX Attributes for dynamic cascading
        self.fields['academic_year'].widget.attrs.update({
            'id': 'rubric-acayear-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-ge/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-period-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['period'].widget.attrs.update({
            'id': 'rubric-period-select',
            'class': 'custom-select mb-4',
            # reuses GE's Teachers field partial
            # 'hx-get': '/gradebook/get-teachers-ge/',
            'hx-get': '/gradebook/get-teachers-rubric/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-teacher-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['teacher'].widget.attrs.update({
            'id': 'rubric-teacher-select',
            'class': 'custom-select mb-4',
        })
        # Admin changes teacher -> reload Homeroom Class
        if is_admin:
            self.fields['teacher'].widget.attrs.update({
                'hx-get': '/gradebook/get-level-rubric/',
                'hx-trigger': 'change',
                'hx-target': '#rubric-level-select',
                'hx-swap': 'innerHTML',
            })

        self.fields['level'].widget.attrs.update({
            'id': 'rubric-level-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-kelas-rubric/',
            'hx-trigger': 'change, levelsLoaded from:body',
            'hx-target': '#rubric-kelas-select',
            'hx-swap': 'innerHTML',
            'hx-include': '#rubric-teacher-select',
        })

        self.fields['kelas'].widget.attrs.update({
            'id': 'rubric-kelas-select',
            'class': 'custom-select mb-4',
        })


# Form Step 1: Student List (reuse AssignmentDetailItemForm structure)
class StudentListItemForm(forms.ModelForm):
    student_name = forms.CharField(
        required=False, 
        widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext'})
    )

    student_nisn = forms.CharField(
        required=False,
        # widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext'})
        widget=PlainTextWidget
    )
    
    is_graded = forms.BooleanField(required=False, disabled=True)
    
    class Meta:
        model = AssignmentDetail
        # YOU MUST INCLUDE 'student' HERE
        fields = ['student', 'score']
        widgets = {
            'student': forms.HiddenInput(),
        }

    def __init__(self, *args, **kwargs):
        student_obj = kwargs.pop('student', None)
        super().__init__(*args, **kwargs)

        # 1. SETUP STUDENT NAME (Keep your existing logic)
        student_obj = None
        if self.instance and hasattr(self.instance, 'student'):
            student_obj = self.instance.student
        elif self.initial.get('student'):
            from admission.models import Student
            try:
                student_obj = Student.objects.get(pk=self.initial['student'])
            except Student.DoesNotExist:
                pass
        
        if student_obj:
            self.fields['student_name'].initial = str(student_obj)

        self.fields['is_graded'].initial = self.initial.get('is_graded', False)
            
        # 2. DETERMINE IS_ACTIVE STATUS (The Fix)
        # Default to True (active) unless we find otherwise
        if self.is_bound:
            # CASE A: User clicked Save/Next. Look at POST data.
            # We construct the HTML name of the checkbox: "{prefix}-is_active"
            checkbox_name = f"{self.prefix}-is_active"
            
            # In HTML, an unchecked box sends NO data. A checked box sends data.
            # So, if the key exists in self.data, it is True. If missing, it is False.
            self.current_is_active = checkbox_name in self.data
        else:
            # CASE B: First page load. Look at Database/Initial.
            if self.instance and self.instance.pk:
                self.current_is_active = self.instance.is_active
            else:
                self.current_is_active = self.initial.get('is_active', True)
    


        # 3. Calculate the Name
        if student_obj:
            # Access the related Registration table
            # We use getattr in case the relationship is missing (prevents crash)
            reg_data = getattr(student_obj, 'registration_data', None)
            
            if reg_data:
                first = reg_data.first_name or ""
                middle = reg_data.middle_name or ""
                last = reg_data.last_name or ""
                
                # Logic: If middle name exists, add it with spaces
                full_name = f"{first} {middle} {last}".strip()
                
                # Assign to the readonly field
                self.fields['student_name'].initial = full_name
            self.fields['student_nisn'].initial = student_obj.nisn

    def clean(self):
        cleaned_data = super().clean()
        is_active = cleaned_data.get('is_active')
        na_reason = cleaned_data.get('na_reason')

            # Logic: If inactive (False) AND reason is empty, raise error
        if is_active is False and not na_reason:
            self.add_error('na_reason', "Reason is required when item is inactive.")
            
        return cleaned_data


class StudentListForm(StudentListItemForm):
    """Uses AssignmentDetail model to track student rubric scores"""


    
    def __init__(self, *args, **kwargs):
        # Pop custom wizard kwargs
        kelas = kwargs.pop('kelas', None)
        form_kwargs_list = kwargs.pop('form_kwargs_list', None)
        # Call parent init with remaining kwargs
        super().__init__(*args, **kwargs)
        # kelas is now available if needed for additional logic


# Custom FormSet Base for StudentListForm (accepts wizard kwargs)
class StudentListFormSetBase(BaseFormSet):
    """Custom formset that accepts kelas and form_kwargs_list from RubricEntryWizard"""
    
    def __init__(self, *args, kelas=None, form_kwargs_list=None, **kwargs):
        # Extract custom kwargs before parent init
        kelas = kwargs.pop('kelas', kelas)
        form_kwargs_list = kwargs.pop('form_kwargs_list', form_kwargs_list)
        super().__init__(*args, **kwargs)
        
        # Store for reference
        self.kelas = kelas
        self.form_kwargs_list = form_kwargs_list or []
        
        # Pass form_index to each form if provided
        for i, form_kwargs in enumerate(self.form_kwargs_list):
            if i < len(self.forms):
                self.forms[i].form_index = form_kwargs.get('form_index', i)


# ============================================================================
# BEHAVIOR GRADING (Student Rubric/Indicator Scoring)
# ============================================================================

# class BehaviorGradingForm(forms.ModelForm):
#     """Form for grading individual rubric indicators (1-4 scale)"""
    
#     indicator_text = forms.CharField(
#         required=False,
#         widget=forms.TextInput(attrs={
#             'readonly': 'readonly',
#             'class': 'form-control-plaintext',
#             'style': 'font-weight: bold;'
#         })
#     )
    
#     class Meta:
#         model = StudentRubrics
#         fields = ['indicator', 'score']
#         widgets = {
#             'indicator': forms.HiddenInput(),
#             'score': forms.RadioSelect(attrs={'class': 'form-check-input'}),
#         }

#     def __init__(self, *args, **kwargs):
#         indicator_obj = kwargs.pop('indicator', None)
#         super().__init__(*args, **kwargs)
        
#         # Set initial indicator text for display
#         if indicator_obj:
#             self.fields['indicator_text'].initial = indicator_obj.indicator_text
#         elif self.initial.get('indicator'):
#             try:
#                 indicator = RubricIndicator.objects.get(pk=self.initial['indicator'])
#                 self.fields['indicator_text'].initial = indicator.indicator_text
#             except RubricIndicator.DoesNotExist:
#                 pass


# class BehaviorGradingFormSet(BaseFormSet):
#     """Formset for grading multiple indicators at once"""
#     pass


# # FormSet for Behavior Grading
# BehaviorGradingFormSet = formset_factory(BehaviorGradingForm, formset=BehaviorGradingFormSet, extra=0)


# EXTRA REPORT FORM
EXTRA_GRADE_TYPE_CHOICES = [
    ("EK", "Ekstrakurikuler"),
    ("PD", "Pengembangan Diri"),
    ("P", "Prestasi"),
]
class ExtraGradeItemForm(forms.ModelForm):
    teacher = forms.ModelChoiceField(
        queryset=Teacher.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'})
    )

    kelas = forms.ModelChoiceField(
        queryset=Course.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Extracurricular Class'
    )

    act_subj = forms.ModelChoiceField(
        queryset=Subject.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'})
    )



    class Meta:
        model = ReportcardBehaviour
        fields = ['academic_year', 'period', 'level']

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)


        data = self.data
        initial = self.initial

        is_admin = user and (user.is_staff or user.is_superuser)

        if user and not self.is_bound and not is_admin:
            teacher_obj = Teacher.objects.filter(user=user).first()
            if teacher_obj:
                self.initial['teacher'] = teacher_obj.id

                # Filter and potentially default Subject
                teacher_subjects = Subject.objects.filter(course__teacher=teacher_obj).distinct()
                if teacher_subjects.count() == 1:
                    self.initial['subject'] = teacher_subjects.first().id

        acayear = data.get('0-academic_year') or initial.get('academic_year')
        level = data.get('0-level') or initial.get('level')
        period = data.get('0-period') or initial.get('period')
        teacher = data.get('0-teacher') or initial.get('teacher')
        kelas = data.get('0-kelas') or initial.get('kelas')
        act_subj = data.get('0-act_subj') or initial.get('act_subj')

        # Period depends on Academic Year
        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.filter(academic_year_id=acayear,
                                                                           period_name__icontains='semester')
            if user.is_staff:
                self.fields['period'].queryset = LearningPeriod.objects.all()
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()

        # Teacher depends on Period
        if period:
            self.fields['teacher'].queryset = Teacher.objects.all()
        else:
            self.fields['teacher'].queryset = Teacher.objects.none()

        # Kelas depends on Teacher (FK relationship in admission.models.Class)
        if teacher:
            self.fields['kelas'].queryset = Course.objects.filter(level_id=level)
        else:
            self.fields['kelas'].queryset = Course.objects.none()

        # HTMX Attributes for dynamic cascading
        self.fields['academic_year'].widget.attrs.update({
            'id': 'rubric-acayear-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-extra/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-period-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['period'].widget.attrs.update({
            'id': 'rubric-period-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-teachers-extra/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-teacher-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['level'].widget.attrs.update({
            'id': 'rubric-level-select',
            'class': 'custom-select mb-4',
            'hx-target': '#rubric-kelas-select',
            'hx-trigger': 'change',
            'hx-target': '#rubric-kelas-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['teacher'].widget.attrs.update({
            'id': 'rubric-teacher-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-kelas-extra/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-kelas-select',
            'hx-swap': 'innerHTML',
            'hx-include': '#rubric-level-select',
        })

        self.fields['kelas'].widget.attrs.update({
            'id': 'rubric-kelas-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-act-subj/',
            'hx-trigger': 'change',
            'hx-target': '#extra-type-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['act_subj'].widget.attrs.update({
            'id': 'extra-type-select',
            'class': 'custom-select mb-4',
            'hx-include': '#rubric-kelas-select',
        })

class ExtraGradeForm(forms.Form):
    student_id = forms.IntegerField(widget=forms.HiddenInput())
    student_nisn = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'readonly': True,
        })
    )
    student_name = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'readonly': True,
        })
    )
    extra_score = forms.IntegerField(
        required=False,
        initial=0,
        widget=forms.NumberInput(attrs={'class': 'form-control score-input'})
    )
    extra_description = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'})
    )
    extra_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 1})
    )

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)


ExtraGradeFormSet = formset_factory(ExtraGradeForm, extra=0)


class ExtraGradeListForm(ExtraGradeItemForm):
    student_name = forms.CharField(
        required=False, 
        widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext'})
    )

    student_nisn = forms.CharField(
        required=False,
        # widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext'})
        widget=PlainTextWidget
    )

    is_graded = forms.BooleanField(required=False, disabled=True)

    class Meta:
        model = AssignmentDetail
        # YOU MUST INCLUDE 'student' HERE
        fields = ['student', 'score']
        widgets = {
            'student': forms.HiddenInput(),
        }

    def __init__(self, *args, **kwargs):
        student_obj = kwargs.pop('student', None)
        super().__init__(*args, **kwargs)

        # 1. SETUP STUDENT NAME (Keep your existing logic)
        student_obj = None
        if self.instance and hasattr(self.instance, 'student'):
            student_obj = self.instance.student
        elif self.initial.get('student'):
            from admission.models import Student
            try:
                student_obj = Student.objects.get(pk=self.initial['student'])
            except Student.DoesNotExist:
                pass
        
        if student_obj:
            self.fields['student_name'].initial = str(student_obj)
            
        # 2. DETERMINE IS_ACTIVE STATUS (The Fix)
        # Default to True (active) unless we find otherwise
        if self.is_bound:
            # CASE A: User clicked Save/Next. Look at POST data.
            # We construct the HTML name of the checkbox: "{prefix}-is_active"
            checkbox_name = f"{self.prefix}-is_active"
            
            # In HTML, an unchecked box sends NO data. A checked box sends data.
            # So, if the key exists in self.data, it is True. If missing, it is False.
            self.current_is_active = checkbox_name in self.data
        else:
            # CASE B: First page load. Look at Database/Initial.
            if self.instance and self.instance.pk:
                self.current_is_active = self.instance.is_active
            else:
                self.current_is_active = self.initial.get('is_active', True)
    


        # 3. Calculate the Name
        if student_obj:
            # Access the related Registration table
            # We use getattr in case the relationship is missing (prevents crash)
            reg_data = getattr(student_obj, 'registration_data', None)
            
            if reg_data:
                first = reg_data.first_name or ""
                middle = reg_data.middle_name or ""
                last = reg_data.last_name or ""
                
                # Logic: If middle name exists, add it with spaces
                full_name = f"{first} {middle} {last}".strip()
                
                # Assign to the readonly field
                self.fields['student_name'].initial = full_name
            self.fields['student_nisn'].initial = student_obj.nisn

    def clean(self):
        cleaned_data = super().clean()
        is_active = cleaned_data.get('is_active')
        na_reason = cleaned_data.get('na_reason')

            # Logic: If inactive (False) AND reason is empty, raise error
        if is_active is False and not na_reason:
            self.add_error('na_reason', "Reason is required when item is inactive.")
            
        return cleaned_data


class StudentListExtraGForm(ExtraGradeItemForm):
    """Uses AssignmentDetail model to track student rubric scores"""
    
    def __init__(self, *args, **kwargs):
        # Pop custom wizard kwargs
        kelas = kwargs.pop('kelas', None)
        form_kwargs_list = kwargs.pop('form_kwargs_list', None)
        # Call parent init with remaining kwargs
        super().__init__(*args, **kwargs)
        # kelas is now available if needed for additional logic


# Custom FormSet Base for StudentListForm (accepts wizard kwargs)
class StudentListExtraGFormSetBase(BaseFormSet):
    """Custom formset that accepts kelas and form_kwargs_list from RubricEntryWizard"""
    
    def __init__(self, *args, kelas=None, form_kwargs_list=None, **kwargs):
        # Extract custom kwargs before parent init
        kelas = kwargs.pop('kelas', kelas)
        form_kwargs_list = kwargs.pop('form_kwargs_list', form_kwargs_list)
        super().__init__(*args, **kwargs)
        
        # Store for reference
        self.kelas = kelas
        self.form_kwargs_list = form_kwargs_list or []
        
        # Pass form_index to each form if provided
        for i, form_kwargs in enumerate(self.form_kwargs_list):
            if i < len(self.forms):
                self.forms[i].form_index = form_kwargs.get('form_index', i)




class StudentsExamGradesEntry(forms.ModelForm):
    subject = forms.ModelChoiceField(
        queryset=Subject.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'})
    )

    is_mid = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(),
        label="Mid?",
    )


    class Meta:
        model = ReportcardBehaviour
        fields = ['academic_year', 'period', 'level']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        data = self.data
        initial = self.initial

        acayear = data.get('0-academic_year') or initial.get('academic_year')
        level = data.get('0-level') or initial.get('level')
        period = data.get('0-period') or initial.get('period')
        subject = data.get('0-subject') or initial.get('subject')
        is_mid = data.get('0-is_mid') or initial.get('is_mid')

        # Period depends on Academic Year
        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.filter(academic_year_id=acayear)
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()

        # Teacher depends on Period
        if period:
            self.fields['teacher'].queryset = Teacher.objects.all()
        else:
            self.fields['teacher'].queryset = Teacher.objects.none()

        # Kelas depends on Teacher (FK relationship in admission.models.Class)
        # if teacher:
        #     self.fields['kelas'].queryset = Teacher.objects.all()
        # else:
        #     self.fields['kelas'].queryset = Teacher.objects.none()

        # HTMX Attributes for dynamic cascading
        self.fields['academic_year'].widget.attrs.update({
            'id': 'rubric-acayear-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-ge/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-period-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['period'].widget.attrs.update({
            'id': 'rubric-period-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-teachers-ge/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-teacher-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['level'].widget.attrs.update({
            'id': 'rubric-level-select',
            'class': 'custom-select mb-4',
        })

        self.fields['teacher'].widget.attrs.update({
            'id': 'rubric-teacher-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-kelas-ge/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-kelas-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['kelas'].widget.attrs.update({
            'id': 'rubric-kelas-select',
            'class': 'custom-select mb-4',
        })

        self.fields['extra_type'].widget.attrs.update({
            'id': 'extra-type-select',
            'class': 'custom-select mb-4',
        })



class GradesSelectionForm(forms.ModelForm):
    subject = forms.ModelChoiceField(
        queryset=Subject.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'})
    )

    is_mid = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        label="Mid?",
    )

    class Meta:
        model = StudentReportcard
        fields = ['academic_year', 'period', 'level']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        data = self.data
        initial = self.initial

        acayear = data.get('0-academic_year') or initial.get('academic_year')
        level = data.get('0-level') or initial.get('level')
        period = data.get('0-period') or initial.get('period')
        subject = data.get('0-subject') or initial.get('subject')
        is_mid = data.get('0-is_mid') or initial.get('is_mid')

        # Period depends on Academic Year
        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.filter(academic_year_id=acayear)
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()

        # Level can be all, but perhaps filter if needed
        self.fields['level'].queryset = GradeLevel.objects.all()

        # HTMX Attributes for dynamic cascading
        self.fields['academic_year'].widget.attrs.update({
            'id': 'grades-acayear-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-grades/',
            'hx-trigger': 'change',
            'hx-target': '#grades-period-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['period'].widget.attrs.update({
            'id': 'grades-period-select',
            'class': 'custom-select mb-4',
        })

        self.fields['level'].widget.attrs.update({
            'class': 'custom-select mb-4',
        })

        self.fields['subject'].widget.attrs.update({
            'class': 'custom-select mb-4',
        })

        self.fields['is_mid'].widget.attrs.update({
            'class': 'form-check-input',
        })

EXTRA_INFO_TYPE_CHOICES = [
    ("PD", "Pengembangan Diri"),
    ("P", "Prestasi"),
]

class ExtraInfoItemForm(forms.ModelForm):
    teacher = forms.ModelChoiceField(
        queryset=Teacher.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'})
    )

    kelas = forms.ModelChoiceField(
        queryset=Class.objects.none(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Class'
    )

    extra_type = forms.ChoiceField(
        choices=EXTRA_INFO_TYPE_CHOICES,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'})
    )

    class Meta:
        model = ReportcardBehaviour
        fields = ['academic_year', 'period', 'level']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        data = self.data
        initial = self.initial

        acayear = data.get('0-academic_year') or initial.get('academic_year')
        level = data.get('0-level') or initial.get('level')
        period = data.get('0-period') or initial.get('period')
        teacher = data.get('0-teacher') or initial.get('teacher')
        kelas = data.get('0-kelas') or initial.get('kelas')
        ext_type = data.get('0-extra_type') or initial.get('extra_type')

        # Period depends on Academic Year
        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.filter(academic_year_id=acayear)
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()
# a
        # Teacher depends on Period
        if period:
            self.fields['teacher'].queryset = Teacher.objects.all()
        else:
            self.fields['teacher'].queryset = Teacher.objects.none()

        # Kelas depends on Teacher (FK relationship in admission.models.Class)
        if teacher:
            self.fields['kelas'].queryset = Class.objects.all()
        else:
            self.fields['kelas'].queryset = Class.objects.none()

        # HTMX Attributes for dynamic cascading
        self.fields['academic_year'].widget.attrs.update({
            'id': 'rubric-acayear-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-ge/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-period-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['period'].widget.attrs.update({
            'id': 'rubric-period-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-teachers-ge/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-teacher-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['level'].widget.attrs.update({
            'id': 'rubric-level-select',
            'class': 'custom-select mb-4',
        })

        self.fields['teacher'].widget.attrs.update({
            'id': 'rubric-teacher-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-kelas-ge/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-kelas-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['kelas'].widget.attrs.update({
            'id': 'rubric-kelas-select',
            'class': 'custom-select mb-4',
        })

        self.fields['extra_type'].widget.attrs.update({
            'id': 'extra-type-select',
            'class': 'custom-select mb-4',
        })


class ExtraInfoListForm(ExtraInfoItemForm):
    student_name = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext'})
    )

    student_nisn = forms.CharField(
        required=False,
        # widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext'})
        widget=PlainTextWidget
    )

    is_graded = forms.BooleanField(required=False, disabled=True)

    class Meta:
        model = AssignmentDetail
        # YOU MUST INCLUDE 'student' HERE
        fields = ['student', 'score']
        widgets = {
            'student': forms.HiddenInput(),
        }

    def __init__(self, *args, **kwargs):
        student_obj = kwargs.pop('student', None)
        super().__init__(*args, **kwargs)

        # 1. SETUP STUDENT NAME (Keep your existing logic)
        student_obj = None
        if self.instance and hasattr(self.instance, 'student'):
            student_obj = self.instance.student
        elif self.initial.get('student'):
            from admission.models import Student
            try:
                student_obj = Student.objects.get(pk=self.initial['student'])
            except Student.DoesNotExist:
                pass

        if student_obj:
            self.fields['student_name'].initial = str(student_obj)

        # 2. DETERMINE IS_ACTIVE STATUS (The Fix)
        # Default to True (active) unless we find otherwise
        if self.is_bound:
            # CASE A: User clicked Save/Next. Look at POST data.
            # We construct the HTML name of the checkbox: "{prefix}-is_active"
            checkbox_name = f"{self.prefix}-is_active"

            # In HTML, an unchecked box sends NO data. A checked box sends data.
            # So, if the key exists in self.data, it is True. If missing, it is False.
            self.current_is_active = checkbox_name in self.data
        else:
            # CASE B: First page load. Look at Database/Initial.
            if self.instance and self.instance.pk:
                self.current_is_active = self.instance.is_active
            else:
                self.current_is_active = self.initial.get('is_active', True)

        # 3. Calculate the Name
        if student_obj:
            # Access the related Registration table
            # We use getattr in case the relationship is missing (prevents crash)
            reg_data = getattr(student_obj, 'registration_data', None)

            if reg_data:
                first = reg_data.first_name or ""
                middle = reg_data.middle_name or ""
                last = reg_data.last_name or ""

                # Logic: If middle name exists, add it with spaces
                full_name = f"{first} {middle} {last}".strip()

                # Assign to the readonly field
                self.fields['student_name'].initial = full_name
            self.fields['student_nisn'].initial = student_obj.nisn

    def clean(self):
        cleaned_data = super().clean()
        is_active = cleaned_data.get('is_active')
        na_reason = cleaned_data.get('na_reason')

        # Logic: If inactive (False) AND reason is empty, raise error
        if is_active is False and not na_reason:
            self.add_error('na_reason', "Reason is required when item is inactive.")

        return cleaned_data




class TotalGradesForm(forms.ModelForm):
    subject = forms.ModelChoiceField(
        queryset=Subject.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'})
    )

    academic_year = forms.ModelChoiceField(
        queryset=AcademicYear.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'})
    )

    period = forms.ModelChoiceField(
        queryset=LearningPeriod.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'})
    )

    is_mid = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        label="Mid?",
    )

    class Meta:
        model = ReportcardBehaviour
        fields = ['subject', 'academic_year', 'period']

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)


        data = self.data
        initial = self.initial

        if user and not self.is_bound:
            teacher_obj = Teacher.objects.filter(user=user).first()
            if teacher_obj:
                self.initial['teacher'] = teacher_obj.id

                # Filter and potentially default Subject
                teacher_subjects = Subject.objects.filter(course__teacher=teacher_obj).distinct()
                if teacher_subjects.count() == 1:
                    self.initial['subject'] = teacher_subjects.first().id

            # Default to the most recent Academic Year and Period
            curr_ay = AcademicYear.objects.order_by('-id').first()
            if curr_ay:
                self.initial['academic_year'] = curr_ay.id
                curr_period = LearningPeriod.objects.filter(academic_year=curr_ay).order_by('-id').first()
                if curr_period:
                    self.initial['period'] = curr_period.id


        subject = data.get('0-subject') or initial.get('subject')
        acayear = data.get('0-academic_year') or initial.get('academic_year')
        period = data.get('0-period') or initial.get('period')
        is_mid = data.get('0-is_mid') or initial.get('is_mid')

        self.fields['subject'].queryset = Subject.objects.all()

        # Period depends on Academic Year
        if subject:
            self.fields['academic_year'].queryset = AcademicYear.objects.all()
        else:
            self.fields['academic_year'].queryset = AcademicYear.objects.all()


        # Teacher depends on Period
        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.all()
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()




        # HTMX Attributes for dynamic cascading
        self.fields['subject'].widget.attrs.update({
            'id': 'rubric-subject-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-academic_year-tgrade/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-teacher-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['academic_year'].widget.attrs.update({
            'id': 'rubric-acayear-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-tgrade/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-period-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['period'].widget.attrs.update({
            'id': 'rubric-period-select',
            'class': 'custom-select mb-4',
        })

        self.fields['is_mid'].widget.attrs.update({
            'id': 'rubric-level-select',
            'class': 'form-check-input',
        })

class TotalGradesTestList(TotalGradesForm):
    student_name = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext'})
    )

    student_nisn = forms.CharField(
        required=False,
        # widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext'})
        widget=PlainTextWidget
    )

    is_graded = forms.BooleanField(required=False, disabled=True)

    class Meta:
        model = AssignmentDetail
        # YOU MUST INCLUDE 'student' HERE
        fields = ['student', 'score']
        widgets = {
            'student': forms.HiddenInput(),
        }

    def __init__(self, *args, **kwargs):
        student_obj = kwargs.pop('student', None)
        super().__init__(*args, **kwargs)

        # 1. SETUP STUDENT NAME (Keep your existing logic)
        student_obj = None
        if self.instance and hasattr(self.instance, 'student'):
            student_obj = self.instance.student
        elif self.initial.get('student'):
            from admission.models import Student
            try:
                student_obj = Student.objects.get(pk=self.initial['student'])
            except Student.DoesNotExist:
                pass

        if student_obj:
            self.fields['student_name'].initial = str(student_obj)

        # 2. DETERMINE IS_ACTIVE STATUS (The Fix)
        # Default to True (active) unless we find otherwise
        if self.is_bound:
            # CASE A: User clicked Save/Next. Look at POST data.
            # We construct the HTML name of the checkbox: "{prefix}-is_active"
            checkbox_name = f"{self.prefix}-is_active"

            # In HTML, an unchecked box sends NO data. A checked box sends data.
            # So, if the key exists in self.data, it is True. If missing, it is False.
            self.current_is_active = checkbox_name in self.data
        else:
            # CASE B: First page load. Look at Database/Initial.
            if self.instance and self.instance.pk:
                self.current_is_active = self.instance.is_active
            else:
                self.current_is_active = self.initial.get('is_active', True)

        # 3. Calculate the Name
        if student_obj:
            # Access the related Registration table
            # We use getattr in case the relationship is missing (prevents crash)
            reg_data = getattr(student_obj, 'registration_data', None)

            if reg_data:
                first = reg_data.first_name or ""
                middle = reg_data.middle_name or ""
                last = reg_data.last_name or ""

                # Logic: If middle name exists, add it with spaces
                full_name = f"{first} {middle} {last}".strip()

                # Assign to the readonly field
                self.fields['student_name'].initial = full_name
            self.fields['student_nisn'].initial = student_obj.nisn

    def clean(self):
        cleaned_data = super().clean()
        is_active = cleaned_data.get('is_active')
        na_reason = cleaned_data.get('na_reason')

        # Logic: If inactive (False) AND reason is empty, raise error
        if is_active is False and not na_reason:
            self.add_error('na_reason', "Reason is required when item is inactive.")

        return cleaned_data

# FormSet for Total Grading Step 1
TotalGradesFormSet = formset_factory(TotalGradesTestList, formset=StudentListFormSetBase, extra=0)


class AssignmentAvgForm(forms.Form):
    academic_year = forms.ModelChoiceField(
        queryset=AcademicYear.objects.all(),
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
    )
    level = forms.ModelChoiceField(
        queryset=GradeLevel.objects.all(),
        widget=forms.Select(attrs={
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-subjects-assignment-avg/',
            'hx-trigger': 'change',
            'hx-target': '#assignment-avg-subject-select',
            'hx-swap': 'innerHTML',
        }),
    )

    # subject = forms.ModelChoiceField(
    #     queryset=Subject.objects.none(),
    #     required=False,
    #     widget=forms.Select(attrs={
    #         'id': 'assignment-avg-subject-select',
    #         'class': 'custom-select mb-4',
    #         'hx-get': '/gradebook/get-courses-assignment-avg/',
    #         'hx-trigger': 'change',
    #         'hx-target': '#assignment-avg-course-select',
    #         'hx-swap': 'innerHTML',
    #         'hx-include': '#assignment-avg-acayear-select',
    #     }),
    # )

    # multiple select version; feel free to uncomment when the backend (views.py) part of the stuff is done
    subject = forms.ModelMultipleChoiceField(
        queryset=Subject.objects.none(),
        required=False,
        widget=forms.SelectMultiple(attrs={
            'id': 'assignment-avg-subject-select',
            'class': 'custom-select mb-4',
            'style': 'height: 16rem; min-height: 6rem; resize: vertical;',
            'hx-get': '/gradebook/get-courses-assignment-avg/',
            'hx-trigger': 'change',
            'hx-target': '#assignment-avg-course-select',
            'hx-swap': 'innerHTML',
            'hx-include': '#assignment-avg-acayear-select',
        }),
        label="Subject (ctrl + click to select more than one)"
    )
    course = forms.ModelChoiceField(
        queryset=Course.objects.none(),
        required=False,
        # widget=forms.HiddenInput(attrs={
        #     'id': 'assignment-avg-course-select',
        #     'class': 'custom-select mb-4',
        # }),
        widget=forms.HiddenInput(),
    )
    period = forms.ModelChoiceField(
        queryset=LearningPeriod.objects.none(),
        label="Period",
        widget=forms.Select(attrs={
            'id': 'assignment-avg-period-select',
            'class': 'custom-select mb-4',
        })
    )
    is_mid = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        label="Mid?",
    )


    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        data = self.data
        initial = self.initial

        acayear_id = data.get('0-academic_year') or initial.get('academic_year')
        level_id = data.get('0-level') or initial.get('level')
        subject_id = data.get('0-subject') or initial.get('subject')

        # Subject depends on Level
        self.fields['subject'].queryset = Subject.objects.all() if level_id else Subject.objects.none()

        # Course depends on Subject (+ Academic Year, to only show relevant classes)
        if subject_id:
            course_qs = Course.objects.filter(subject_id=subject_id)
            if acayear_id:
                course_qs = course_qs.filter(academic_year_id=acayear_id)
            self.fields['course'].queryset = course_qs.select_related('subject', 'teacher')
        else:
            self.fields['course'].queryset = Course.objects.none()

        # Period depends on Academic Year only — NOT on subject/course
        if acayear_id:
            self.fields['period'].queryset = LearningPeriod.objects.filter(
                academic_year_id=acayear_id, period_name__icontains='semester'
            )
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()

        # academic_year is the ONLY field allowed to touch period's HTMX wiring
        self.fields['academic_year'].widget.attrs.update({
            'id': 'assignment-avg-acayear-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-assignment-avg/',
            'hx-trigger': 'change',
            'hx-target': '#assignment-avg-period-select',
            'hx-swap': 'innerHTML',
        })

class RPCPrintDate(forms.Form):
    date = forms.DateField(
        required=True,
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
    )


PDRPT_CHOICES = [
    (1, "Belum Melakukan"),
    (2, "Sudah Melakukan"),
    (3, "Biasa Melakukan"),
]

# Easy to update — just add/remove fields here
PERSONAL_DEV_FIELDS = {
    'I. CARE': ['care1', 'care2', 'care3'],
    'II. RESPECT': ['respect1', 'respect2', 'respect3', 'respect4'],
    'III. RESPONSIBILITY': ['responsibility1', 'responsibility2', 'responsibility3', 'responsibility4'],
    'IV. EXCELLENCE': ['excellence1', 'excellence2', 'excellence3', 'excellence4'],
}

# deskripsi / narasi tiap bagian / group
PERSONAL_DEV_DESCRIPTIONS = {
    'I. CARE': "Menunjukan sikap ramah, peduli, rendah hati kepada teman, orang tua, guru dan tamu sekolah",
    'II. RESPECT': "Menghargai teman, guru, orang tua dan tamu sekolah",
    'III. RESPONSIBILITY': "Melaksanakan perencanaan dan pelaksanaan kegiatan sehari - hari secara mandiri dengan pengawasan",
    'IV. EXCELLENCE': "Melakukan kegiatan sekolah / sehari – hari yang berfokus pada pencapaian tujuan Akademik dan Karakter",
}

class PersonalDevSelectForm(forms.Form):
    academic_year = forms.ModelChoiceField(
        queryset=AcademicYear.objects.all(),
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Academic Year'
    )
    period = forms.ModelChoiceField(
        queryset=LearningPeriod.objects.none(),
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Period'
    )
    level = forms.ModelChoiceField(
        queryset=GradeLevel.objects.none(),
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Grade Level'
    )
    kelas = forms.ModelChoiceField(
        queryset=Class.objects.none(),
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Class'
    )
    is_mid = forms.BooleanField(
        required=False,
        # widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        widget=forms.HiddenInput(),
        label="Mid?"
    )
    student = forms.ModelChoiceField(
        queryset=ClassMember.objects.none(),
        # widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Student',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = kwargs.pop('user', None)
        data = self.data
        initial = self.initial

        is_admin = user and (user.is_staff or user.is_superuser)
        logged_in_teacher = Teacher.objects.filter(user=user).first() if user else None
        # counselor = User.groups.filter(name="Counselor").exists()

        acayear = data.get('0-academic_year') or initial.get('academic_year')
        period = data.get('0-period') or initial.get('period')
        level = data.get('0-level') or initial.get('level')
        kelas = data.get('0-kelas') or initial.get('kelas')
        is_mid = data.get('0-is_mid') or initial.get('is_mid')

        # self.fields['student'].label_from_instance = lambda obj: (
        #     f"{obj.student.registration_data.first_name} "
        #     f"{obj.student.registration_data.last_name} "
        #     f"({obj.academic_year} / {obj.period.period_name})"
        # )

        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.filter(
                academic_year_id=acayear,
                period_name__icontains='semester'
            )
            self.fields['level'].queryset = GradeLevel.objects.all()
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()
            self.fields['level'].queryset = GradeLevel.objects.none()

        # dead code - will delete soon
        if level:
            self.fields['kelas'].queryset = Class.objects.filter(level=level)
            # self.fields['student'].label_from_instance = lambda obj: obj.student.registration_data.first_name
        else:
            self.fields['kelas'].queryset = Class.objects.none()

        if is_admin:
            self.fields['student'].queryset = ClassMember.objects.all()
        # elif logged_in_teacher:
        #     self.fields['student'].queryset = ClassMember.objects.filter(
        #         kelas__teacher=logged_in_teacher,
        #         is_active=True,
        #     )
        # elif user == counselor:
        #     self.fields['student'].queryset = ClassMember.objects.filter(
        #         kelas=kelas,
        #         is_active=True,
        #     )
        else:
            # self.fields['student'].queryset = ClassMember.objects.none()
            self.fields['student'].queryset = ClassMember.objects.filter(
                kelas=kelas,
                is_active=True,
            )

        # if kelas:
        #     self.fields['student'].queryset = StudentReportcard.objects.filter(
        #         student__classmember__kelas_id=kelas,
        #         student__classmember__is_active=True,
        #     ).select_related('student__registration_data').distinct()
        # else:
        #     self.fields['student'].queryset = StudentReportcard.objects.none()

        # HTMX cascade
        self.fields['academic_year'].widget.attrs.update({
            'id': 'pd-acayear-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-pd/',
            'hx-trigger': 'change',
            'hx-target': '#pd-period-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['period'].widget.attrs.update({
            'id': 'pd-period-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-levels-pd/',
            'hx-trigger': 'change',
            'hx-target': '#pd-level-select',
            'hx-swap': 'innerHTML',
            'hx-include': '#pd-acayear-select',  # add this
        })

        self.fields['level'].widget.attrs.update({
            'id': 'pd-level-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-kelas-pd/',
            'hx-trigger': 'change',
            'hx-target': '#pd-kelas-select',
            'hx-swap': 'innerHTML',
            'hx-include': '#pd-acayear-select',
        })
        self.fields['kelas'].widget.attrs.update({
            'id': 'pd-kelas-select',
            'hx-get': '/gradebook/get-student-pd/',
            'hx-trigger': 'change',
            'hx-target': '#pd-student-select',
            'hx-swap': 'innerHTML',
            'hx-include': '#pd-acayear-select, #pd-level-select',
        })

        self.fields['is_mid'].widget.attrs.update({
            'id': 'pd-is-mid',
            'class': 'form-control',
            'hx-get': '/gradebook/get-student-pd/',
            'hx-trigger': 'change',
            'hx-target': '#pd-student-select',
            'hx-swap': 'innerHTML',
            # 'hx-include': '#pd-acayear-select, #pd-kelas-select, #pd-is-mid, #pd-period-select',   # include itself
            'hx-include': '#pd-acayear-select, #pd-level-select, #pd-is-mid, #pd-period-select',
        })

        self.fields['student'].widget.attrs.update({
            'id': 'pd-student-select',
            'class': 'custom-select mb-4',
            'hx-include': '#pd-acayear-select, #pd-level-select, #pd-student-select, #pd-is-mid, #pd-period-select',
        })


class PersonalDevGradeForm(forms.ModelForm):
    class Meta:
        model = ReportcardPersonalDev
        # exclude the FK — handled in done()
        exclude = ['reporcard']
        widgets = {
            # RadioSelect for all choice fields — easy to change per field if needed
            field: forms.RadioSelect(attrs={'class': 'radio radio-primary'})
            for field in [
                'care1', 'care2', 'care3',
                'respect1', 'respect2', 'respect3', 'respect4',
                'responsibility1', 'responsibility2', 'responsibility3', 'responsibility4',
                'excellence1', 'excellence2', 'excellence3', 'excellence4',
            ]
        }


    def __init__(self, *args, **kwargs):
        existing_instance = kwargs.pop('existing_instance', None)
        super().__init__(*args, **kwargs)


        self.fields['care1'].label = 'Menyapa orang lain (teman, guru, dan staff sekolah) dengan sopan'
        self.fields['care2'].label = 'Menunjukkan sikap rendah hati (tidak pamer / sombong)'
        self.fields['care3'].label = 'Memiliki inisiatif untuk membantu orang lain'

        self.fields['respect1'].label = 'Menghormati orang lain (teman, guru, karyawan dan tamu sekolah)'
        self.fields['respect2'].label = 'Bersedia mendengarkan pendapat orang lain'
        self.fields['respect3'].label = 'Menggunakan kata - kata yang positif saat berinteraksi sosial'
        self.fields['respect4'].label = 'Memperlakukan orang lain dengan baik'

        self.fields['responsibility1'].label = 'Inisiatif mengerjakan tugas sekolah secara mandiri'
        self.fields['responsibility2'].label = 'Mampu bekerja sama dalam kelompok'
        self.fields['responsibility3'].label = 'Kooperatif dalam menjalankan tugas dari guru'
        self.fields['responsibility4'].label = 'Mandiri mengatur waktu belajar secara mandiri'

        self.fields['excellence1'].label = 'Melakukan perencanaan capaian target secara bertahap'
        self.fields['excellence2'].label = 'Melaksanaan tindakan sesuai perencanaan yang telah dibuat'
        self.fields['excellence3'].label = 'Menunjukkan perubahan sikap / perilaku dalam kegiatan sekolah'
        self.fields['excellence4'].label = 'Terlibat aktif dalam segala kegiatan sekolah'



        # If an existing record is found, pre-fill
        if existing_instance:
            for field_name in self.fields:
                self.initial[field_name] = getattr(existing_instance, field_name)
                self.fields[field_name].widget.attrs.update({
                    'class': 'radio radio-primary'
                })


class CpmpCreateForm(forms.ModelForm):
    # BACKUP, takutnya dibutuhkan

    # teacher = forms.ModelChoiceField(
    #     queryset=Teacher.objects.all(),
    #     required=True,
    #     widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
    #     label='Teacher'
    # )

    text = forms.CharField(
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 6,
            'placeholder': 'Enter one learning target per line...'
        }),
        label='Learning Targets (one per line)'
    )

    # skrg kalo mau input data nilai ekskul, skip buat data LO (Learning Outcome) baru
    # tapi ini dicomment out buat keperluan debugging / siapa tahu perlu

    # is_activity = forms.BooleanField(
    #     required=False,
    #     widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    # )

    class Meta:
        model = CapaianPemelajaranMataPelajaran
        fields = ['academic_year', 'level', 'subject', 'text']  # cpl_root removed (point 5)
        widgets = {
            'academic_year': forms.Select(attrs={'class': 'custom-select mb-4'}),
            'level': forms.Select(attrs={'class': 'custom-select mb-4'}),
            'subject': forms.Select(attrs={'class': 'custom-select mb-4'}),
            'text': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        # Point 1 — move Teacher between Level and Subject.
        # 'teacher' isn't a real model field so it can't go in Meta.fields;
        # order_fields() is the clean way to reposition it after the fact.
        self.order_fields(['academic_year', 'level', 'teacher', 'is_activity', 'subject', 'text'])

        data = self.data
        initial = self.initial

        is_admin = user and (user.is_staff or user.is_superuser)
        logged_in_teacher = Teacher.objects.filter(user=user).first() if user else None

        level = data.get('level') or initial.get('level')

        is_activity = data.get('is_activity') or initial.get('is_activity')
        is_activity = bool(is_activity) and is_activity not in ('false', 'False', '0')

        self.fields['subject'].queryset = Subject.objects.filter(is_activity=is_activity)

        # Point 4 — always show Teacher, but restrict its own options
        # BACKUP
        # if is_admin:
        #     self.fields['teacher'].queryset = Teacher.objects.all()
        # elif logged_in_teacher:
        #     self.fields['teacher'].queryset = Teacher.objects.filter(pk=logged_in_teacher.pk)
        #     if not self.is_bound:
        #         self.initial['teacher'] = logged_in_teacher.id
        # else:
        #     self.fields['teacher'].queryset = Teacher.objects.none()
        #
        # teacher_id = data.get('teacher') or initial.get('teacher')

        # Point 2/3 — Subject actually cascades off Teacher now
        # if teacher_id:
        #     self.fields['subject'].queryset = Subject.objects.filter(
        #         course__teacher_id=teacher_id
        #     ).distinct()
        # else:
        #     self.fields['subject'].queryset = Subject.objects.none()

        # HTMX — reuse the existing Grade Entry endpoint, same filter logic
        # self.fields['teacher'].widget.attrs.update({
        #     'id': 'teacher-select-ge',
        #     'class': 'custom-select mb-4',
        #     'hx-get': '/gradebook/get-subjects-cpmp/',
        #     'hx-trigger': 'change',
        #     'hx-target': '#subject-select-cpmp',
        #     'hx-swap': 'innerHTML',
        # })

        if is_admin:
            self.fields['subject'].queryset = Subject.objects.filter(
                is_activity=is_activity
            ).distinct()
        elif logged_in_teacher:
            self.fields['subject'].queryset = Subject.objects.filter(
                course__teacher=logged_in_teacher, course__level_id=level
                , is_activity=is_activity
            ).distinct()
        else:
            self.fields['subject'].queryset = Subject.objects.none()

        # self.fields['is_activity'].widget.attrs.update({
        #     'id': 'is-activity-checkbox-cpmp',
        #     'class': 'form-check-input',
        #     'hx-get': '/gradebook/get-subjects-cpmp/',
        #     'hx-trigger': 'change',
        #     'hx-target': '#subject-select-cpmp',
        #     'hx-swap': 'innerHTML',
        #     'hx-include': '#is-activity-checkbox-cpmp, #level-select-cpmp',
        # })

        self.fields['level'].widget.attrs.update({
            'id': 'level-select-cpmp',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-subjects-cpmp/',
            'hx-trigger': 'change',
            'hx-target': '#subject-select-cpmp',
            'hx-swap': 'innerHTML',
            'hx-include': '#is-activity-checkbox-cpmp, #level-select-cpmp',
        })

        self.fields['subject'].widget.attrs.update({
            'id': 'subject-select-cpmp',
            'class': 'custom-select mb-4',
        })

class GetRPCAcademicComments(forms.ModelForm):
    is_mid = forms.BooleanField(
        required=False,
        # uncomment below to debug
        # widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        widget=forms.HiddenInput(),
        label=''
    )

    class Meta:
        model = GradeEntry
        fields = ["academic_year", "period", "teacher", "level", "subject", "course"]
        labels = {
            'course': "Course",
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        data = self.data
        initial = self.initial

        is_admin = user and (user.is_staff or user.is_superuser)
        teacher_obj = Teacher.objects.filter(user=user).first() if user else None

        logged_in_teacher = Teacher.objects.filter(user=user).first() if user else None

        # Default Logic for Logged-in Teacher
        if user and not self.is_bound and not is_admin:
            teacher_obj = Teacher.objects.filter(user=user).first()
            if teacher_obj:
                self.initial['teacher'] = teacher_obj.id

                # Match the is_activity filter used later for the actual field queryset
                # teacher_subjects = Subject.objects.filter(
                #     course__teacher=teacher_obj, is_activity=False
                # ).distinct()
                # print("teacher_subjects (unfiltered):",
                #       list(teacher_subjects.values('id', 'subject_name', 'is_activity')))
                # if teacher_subjects.count() == 1:
                #     self.initial['subject'] = teacher_subjects.first().id

            # Default to the most recent Academic Year and Period
            # curr_ay = AcademicYear.objects.order_by('-id').first()
            # if curr_ay:
            #     self.initial['academic_year'] = curr_ay.id
            # curr_period = LearningPeriod.objects.filter(Q(academic_year=curr_ay) & Q(period_name__icontains='semester')).order_by('-id').first()
            curr_period = LearningPeriod.objects.filter(
                Q(period_name__icontains='semester')).order_by('-id').first()
            if curr_period:
                self.initial['period'] = curr_period.id

        acayear = data.get('0-academic_year') or initial.get('academic_year')
        level = data.get('0-level') or initial.get('level')
        period = data.get('0-period') or initial.get('period')
        teacher = data.get('0-teacher') or initial.get('teacher')
        subject = data.get('0-subject') or initial.get('subject')
        course = data.get('0-course') or initial.get('course')

        # 2. Logic: Period depends on Academic Year

        # buat validasi
        # 1. Logic: Period depends on Academic Year
        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.filter(academic_year_id=acayear,
                                                                           period_name__icontains='semester')
            if is_admin:
                self.fields['period'].queryset = LearningPeriod.objects.all()
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()

        # 2. Logic: Teacher — same pattern as CpmpCreateForm
        if is_admin:
            self.fields['teacher'].queryset = Teacher.objects.all()
        elif logged_in_teacher:
            self.fields['teacher'].queryset = Teacher.objects.filter(pk=logged_in_teacher.pk)
            if not self.is_bound:
                self.initial['teacher'] = logged_in_teacher.id
        else:
            self.fields['teacher'].queryset = Teacher.objects.none()

        # 3. Logic: Level depends on Teacher
        if teacher:
            self.fields['level'].queryset = GradeLevel.objects.select_related('school_level').filter(
                course__teacher__id=teacher
            ).distinct()
            if is_admin:
                self.fields['level'].queryset = GradeLevel.objects.select_related('school_level').all()
        else:
            self.fields['level'].queryset = GradeLevel.objects.none()

        # 4. Logic: Subject depends on Teacher + Level
        # if teacher and level:
        #     self.fields['subject'].queryset = Subject.objects.filter(
        #         course__teacher__id=teacher, course__level_id=level, is_activity=False
        #     ).distinct()
        #     if is_admin:
        #         self.fields['subject'].queryset = Subject.objects.filter(is_activity=False).all()
        # else:
        #     self.fields['subject'].queryset = Subject.objects.none()

        # this one's not dependent by is_activity anymore
        if teacher and level:
            self.fields['subject'].queryset = Subject.objects.filter(
                course__teacher__id=teacher, course__level_id=level
            ).distinct()
            if is_admin:
                self.fields['subject'].queryset = Subject.objects.all()
        else:
            self.fields['subject'].queryset = Subject.objects.none()

        # 5. Logic: Course depends on Subject + Level
        if subject and level:
            self.fields['course'].queryset = Course.objects.filter(teacher_id=teacher, academic_year_id=acayear,
                                                                   subject_id=subject, level_id=level)
            if is_admin:
                self.fields['course'].queryset = Course.objects.all()
        else:
            self.fields['course'].queryset = Course.objects.none()

        # if level:
        #     self.fields['course'].queryset = Course.objects.filter(teacher_id=teacher).distinct()
        # else:
        #     self.fields['course'].queryset = Course.objects.none()

        # --- HTMX Attributes ---
        # Update Academic Year to trigger Period update
        self.fields['academic_year'].widget.attrs.update({
            'id': 'acayear-select-ge',  # Vital for the listener
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-ge/',
            'hx-trigger': 'change',
            'hx-target': '#period-select-ge',  # Updates Period normally
            'hx-swap': 'innerHTML',
        })

        # --- 2. PERIOD (Standard Chain) ---
        self.fields['period'].widget.attrs.update({
            'id': 'period-select-ge',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-teachers-ge/',
            'hx-trigger': 'change',
            'hx-target': '#teacher-select-ge',
            'hx-swap': 'innerHTML',
            'hx-include': '#period-select-ge'  # Use ID selector for safety
        })

        self.fields['subject'].widget.attrs.update({
            'id': 'subject-select-ge',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-courses-rpc/',
            'hx-trigger': 'change',
            'hx-target': '#course-select-ge',
            'hx-swap': 'innerHTML',
            'hx-include': '#acayear-select-ge, #subject-select-ge, #level-select-ge, #teacher-select-ge',
        })

        self.fields['level'].widget.attrs.update({
            'id': 'level-select-ge',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-subjects-rpc/',
            'hx-trigger': 'change',
            'hx-target': '#subject-select-ge',
            'hx-swap': 'innerHTML',
            'hx-include': '#teacher-select-ge, #level-select-ge',
        })

        # --- 4. COURSE (Triggers Assignment Type) ---
        self.fields['course'].widget.attrs.update({
            'id': 'course-select-ge',
            'class': 'custom-select mb-4',
            'hx-include': '#acayear-select-ge, #subject-select-ge, #level-select-ge',
            # hx-include is not strictly needed if we just need the course ID
            # (htmx sends the trigger element's value by default)
        })

        self.fields['teacher'].widget.attrs.update({
            'id': 'teacher-select-ge',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-levels-ge/',
            'hx-trigger': 'load, change',
            'hx-target': '#level-select-ge',
            'hx-swap': 'innerHTML',
        })


        # Ensure Teacher/Subject IDs match your previous setup
        self.fields['teacher'].widget.attrs['id'] = 'teacher-select-ge'
        self.fields['subject'].widget.attrs['id'] = 'subject-select-ge'


class RPCAcademicComments(forms.Form):  # plain Form, not ModelForm
    student_id = forms.IntegerField(widget=forms.HiddenInput())
    reportcard_grade_id = forms.IntegerField(widget=forms.HiddenInput())
    student_name = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'readonly': True, 'style': 'border: none;'})
    )
    final_score = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'readonly': True, 'style': 'border: none;'})
    )
    final_grade = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'readonly': True, 'style': 'border: none;'})
    )
    teacher_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2})
    )


RPCAcademicCommentsFormset = formset_factory(RPCAcademicComments, extra=0)


class GetCpmpListForEdit(forms.ModelForm):
    teacher = forms.ModelChoiceField(
        queryset=Teacher.objects.all(),
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Teacher'
    )

    is_activity = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )


    class Meta:
        model = CapaianPemelajaranMataPelajaran
        fields = ['academic_year', 'level', 'subject']  # cpl_root removed (point 5)
        widgets = {
            'academic_year': forms.Select(attrs={'class': 'custom-select mb-4'}),
            'level': forms.Select(attrs={'class': 'custom-select mb-4'}),
            'subject': forms.Select(attrs={'class': 'custom-select mb-4'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        # Point 1 — move Teacher between Level and Subject.
        # 'teacher' isn't a real model field so it can't go in Meta.fields;
        # order_fields() is the clean way to reposition it after the fact.
        self.order_fields(['academic_year', 'level', 'teacher', 'is_activity', 'subject', 'text'])

        data = self.data
        initial = self.initial

        is_admin = user and (user.is_staff or user.is_superuser)
        logged_in_teacher = Teacher.objects.filter(user=user).first() if user else None

        is_activity = data.get('is_activity') or initial.get('is_activity')
        is_activity = bool(is_activity) and is_activity not in ('false', 'False', '0')

        # Point 4 — always show Teacher, but restrict its own options
        if is_admin:
            self.fields['teacher'].queryset = Teacher.objects.all()
        elif logged_in_teacher:
            self.fields['teacher'].queryset = Teacher.objects.filter(pk=logged_in_teacher.pk)
            if not self.is_bound:
                self.initial['teacher'] = logged_in_teacher.id
        else:
            self.fields['teacher'].queryset = Teacher.objects.none()

        teacher_id = data.get('teacher') or initial.get('teacher')

        # Point 2/3 — Subject actually cascades off Teacher now
        if teacher_id:
            self.fields['subject'].queryset = Subject.objects.filter(
                course__teacher_id=teacher_id, is_activity=is_activity
            ).distinct()
        else:
            self.fields['subject'].queryset = Subject.objects.none()

        # HTMX — reuse the existing Grade Entry endpoint, same filter logic
        self.fields['teacher'].widget.attrs.update({
            'id': 'teacher-select-ge',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-subjects-ge/',
            'hx-trigger': 'change',
            'hx-target': '#subject-select-ge',
            'hx-swap': 'innerHTML',
            'hx-include': '#teacher-select-ge, #is-activity-checkbox-ge',
        })

        self.fields['is_activity'].widget.attrs.update({
            'id': 'is-activity-checkbox-ge',
            'class': 'form-check-input',
            'hx-get': '/gradebook/get-subjects-ge/',
            'hx-trigger': 'change',
            'hx-target': '#subject-select-ge',
            'hx-swap': 'innerHTML',
            'hx-include': '#teacher-select-ge, #is-activity-checkbox-ge',
        })

        self.fields['subject'].widget.attrs.update({
            'id': 'subject-select-ge',
            'class': 'custom-select mb-4',
        })

CpmpFormSet = modelformset_factory(
    CapaianPemelajaranMataPelajaran,
    fields=['academic_year', 'level', 'subject', 'text'],
    extra=0,
    widgets={
        'academic_year': forms.HiddenInput(),
        'level': forms.HiddenInput(),
        'subject': forms.HiddenInput(),
        'text': forms.TextInput(attrs={'class': 'input input-bordered input-sm w-full'}),
    },
)


class ClassAttendanceRecap(forms.Form):
    academic_year = forms.ModelChoiceField(
        queryset=AcademicYear.objects.all(),
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Academic Year'
    )
    period = forms.ModelChoiceField(
        queryset=LearningPeriod.objects.none(),
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Period'
    )
    level = forms.ModelChoiceField(
        queryset=GradeLevel.objects.none(),
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Grade Level'
    )
    kelas = forms.ModelChoiceField(
        queryset=Class.objects.all(),
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        required=False,
        label="Homeroom Class",
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        is_staff = user and (user.is_staff or user.is_superuser)

        classes = Class.objects.all()
        if not is_staff:
            classes = classes.filter(teacher__user=user)

        # teachers start on their own class and level
        home = classes.first() if not is_staff else None
        if home:
            self.fields['level'].initial = home.level_id
            self.fields['level'].disabled = True
            self.fields['level'].widget.attrs['readonly'] = True
            self.fields['kelas'].initial = home.id
            self.fields['kelas'].disabled = True
            self.fields['kelas'].widget.attrs['readonly'] = True

        year_id = self.data.get('academic_year')
        level_id = self.data.get('level') or (home.level_id if home else None)

        # period options follow the academic year
        self.fields['period'].queryset = (
            LearningPeriod.objects.filter(academic_year_id=year_id, period_name__icontains='semester') if year_id else LearningPeriod.objects.none()
        )
        self.fields['level'].queryset = GradeLevel.objects.all()
        self.fields['kelas'].queryset = (
            classes.filter(level_id=level_id) if level_id else Class.objects.none()
        )

        self.fields['academic_year'].widget.attrs.update({
            'id': 'attend-acayear-select',
            'hx-get': '/gradebook/get-period-attend',
            'hx-trigger': 'change',
            'hx-target': '#attend-period-select',
            'hx-swap': 'innerHTML',
        })
        self.fields['period'].widget.attrs.update({'id': 'attend-period-select'})
        self.fields['level'].widget.attrs.update({
            'id': 'attend-level-select',
            'hx-get': '/gradebook/get-kelas-attend',
            'hx-trigger': 'change',
            'hx-target': '#attend-kelas-select',
            'hx-swap': 'innerHTML',
        })
        self.fields['kelas'].widget.attrs.update({'id': 'attend-kelas-select'})

class DormitoryRubricEntryForm(forms.ModelForm):
    """Step 0: Select academic year, period, teacher, and class"""

    # commented out; diuncomment kalo ada mentor asrama yang juga guru (atau kalo mau direuse)
    # teacher = forms.ModelChoiceField(
    #     queryset=Teacher.objects.all(),
    #     required=True,
    #     widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
    #     # label='Nama Guru'
    # )

    # filter by course
    #     kelas = forms.ModelChoiceField(
    #         queryset=Course.objects.none(),  # starts empty, populated by HTMX
    #         required=True,
    #         widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
    #         label='Sub-level'
    #     )

    # filter by hr class
    kelas = forms.ModelChoiceField(
        queryset=Class.objects.none(),  # starts empty, populated by HTMX
        required=True,
        widget=forms.Select(attrs={'class': 'custom-select mb-4'}),
        label='Homeroom Class'
    )

    class Meta:
        model = ReportcardDormitory
        fields = ['academic_year', 'period', 'level', 'is_mid']
        labels = {
            'is_mid': 'Mid?',
        }
        # widget = {
        #     'is_mid': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        # }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        data = self.data
        initial = self.initial

        is_admin = user and (user.is_staff or user.is_superuser)
        logged_in_teacher = Teacher.objects.filter(user=user).first() if user else None

        # Default Logic: only the teacher gets auto-filled (non-admin, first load)
        if user and not self.is_bound and not is_admin:
            if logged_in_teacher:
                self.initial['teacher'] = logged_in_teacher.id

        acayear = data.get('0-academic_year') or initial.get('academic_year')
        period = data.get('0-period') or initial.get('period')
        teacher = data.get('0-teacher') or initial.get('teacher')
        level = data.get('0-level') or initial.get('level')

        # Period depends on Academic Year
        if acayear:
            self.fields['period'].queryset = LearningPeriod.objects.filter(academic_year_id=acayear, period_name__icontains='semester')
            if is_admin:
                self.fields['period'].queryset = LearningPeriod.objects.filter(period_name__icontains='semester').all()
        else:
            self.fields['period'].queryset = LearningPeriod.objects.none()

        # Teacher: admin picks anyone, a teacher only gets themselves
        # if is_admin:
        #     self.fields['teacher'].queryset = Teacher.objects.all()
        # elif logged_in_teacher:
        #     self.fields['teacher'].queryset = Teacher.objects.filter(pk=logged_in_teacher.pk)
        # else:
        #     self.fields['teacher'].queryset = Teacher.objects.none()

        # Level: admin sees all, a teacher only sees levels of their own homeroom classes
        if period:
            self.fields['level'].queryset = GradeLevel.objects.all()
        else:
            self.fields['level'].queryset = GradeLevel.objects.none()

        # Homeroom Class depends on Teacher + Level
        if level:
            self.fields['kelas'].queryset = Class.objects.filter(level=level)
        else:
            self.fields['kelas'].queryset = Class.objects.none()

        # HTMX Attributes for dynamic cascading
        self.fields['academic_year'].widget.attrs.update({
            'id': 'rubric-acayear-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-period-ge/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-period-select',
            'hx-swap': 'innerHTML',
        })

        self.fields['period'].widget.attrs.update({
            'id': 'rubric-period-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-levels-dorm/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-level-select',
            'hx-swap': 'innerHTML',
        })

        # self.fields['teacher'].widget.attrs.update({
        #     'id': 'rubric-teacher-select',
        #     'class': 'custom-select mb-4',
        # })
        # Admin changes teacher -> reload Homeroom Class
        # if is_admin:
        #     self.fields['teacher'].widget.attrs.update({
        #         'hx-get': '/gradebook/get-kelas-rubric/',
        #         'hx-trigger': 'change',
        #         'hx-target': '#rubric-kelas-select',
        #         'hx-swap': 'innerHTML',
        #         'hx-include': '#rubric-level-select',
        #     })

        self.fields['level'].widget.attrs.update({
            'id': 'rubric-level-select',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-kelas-dorm/',
            'hx-trigger': 'change',
            'hx-target': '#rubric-kelas-select',
            'hx-swap': 'innerHTML',
            # 'hx-include': '#rubric-teacher-select',
        })

        self.fields['kelas'].widget.attrs.update({
            'id': 'rubric-kelas-select',
            'class': 'custom-select mb-4',
        })

# Method 1: classic create form (copied from CPMP Create so itll work identically)
class RPNarrationCreateFormVar1(forms.ModelForm):
    class Meta:
        model = ReportcardNarrationTemplate
        fields = ['level', 'subject', 'text']  # cpl_root removed (point 5)
        widgets = {
            'level': forms.Select(attrs={'class': 'custom-select mb-4'}),
            'subject': forms.Select(attrs={'class': 'custom-select mb-4'}),
            'text': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        # Point 1 — move Teacher between Level and Subject.
        # 'teacher' isn't a real model field so it can't go in Meta.fields;
        # order_fields() is the clean way to reposition it after the fact.
        self.order_fields(['level', 'teacher', 'is_activity', 'subject', 'text'])

        data = self.data
        initial = self.initial

        is_admin = user and (user.is_staff or user.is_superuser)
        logged_in_teacher = Teacher.objects.filter(user=user).first() if user else None

        level = data.get('level') or initial.get('level')

        is_activity = data.get('is_activity') or initial.get('is_activity')
        is_activity = bool(is_activity) and is_activity not in ('false', 'False', '0')

        self.fields['subject'].queryset = Subject.objects.filter(is_activity=is_activity)

        # Point 4 — always show Teacher, but restrict its own options
        # BACKUP
        # if is_admin:
        #     self.fields['teacher'].queryset = Teacher.objects.all()
        # elif logged_in_teacher:
        #     self.fields['teacher'].queryset = Teacher.objects.filter(pk=logged_in_teacher.pk)
        #     if not self.is_bound:
        #         self.initial['teacher'] = logged_in_teacher.id
        # else:
        #     self.fields['teacher'].queryset = Teacher.objects.none()
        #
        # teacher_id = data.get('teacher') or initial.get('teacher')

        # Point 2/3 — Subject actually cascades off Teacher now
        # if teacher_id:
        #     self.fields['subject'].queryset = Subject.objects.filter(
        #         course__teacher_id=teacher_id
        #     ).distinct()
        # else:
        #     self.fields['subject'].queryset = Subject.objects.none()

        # HTMX — reuse the existing Grade Entry endpoint, same filter logic
        # self.fields['teacher'].widget.attrs.update({
        #     'id': 'teacher-select-ge',
        #     'class': 'custom-select mb-4',
        #     'hx-get': '/gradebook/get-subjects-cpmp/',
        #     'hx-trigger': 'change',
        #     'hx-target': '#subject-select-cpmp',
        #     'hx-swap': 'innerHTML',
        # })

        if is_admin:
            self.fields['subject'].queryset = Subject.objects.filter(
                is_activity=is_activity
            ).distinct()
        elif logged_in_teacher:
            self.fields['subject'].queryset = Subject.objects.filter(
                course__teacher=logged_in_teacher, course__level_id=level
                , is_activity=is_activity
            ).distinct()
        else:
            self.fields['subject'].queryset = Subject.objects.none()

        # self.fields['is_activity'].widget.attrs.update({
        #     'id': 'is-activity-checkbox-cpmp',
        #     'class': 'form-check-input',
        #     'hx-get': '/gradebook/get-subjects-cpmp/',
        #     'hx-trigger': 'change',
        #     'hx-target': '#subject-select-cpmp',
        #     'hx-swap': 'innerHTML',
        #     'hx-include': '#is-activity-checkbox-cpmp, #level-select-cpmp',
        # })

        self.fields['level'].widget.attrs.update({
            'id': 'level-select-cpmp',
            'class': 'custom-select mb-4',
            'hx-get': '/gradebook/get-subjects-cpmp/',
            'hx-trigger': 'change',
            'hx-target': '#subject-select-cpmp',
            'hx-swap': 'innerHTML',
            'hx-include': '#is-activity-checkbox-cpmp, #level-select-cpmp',
        })

        self.fields['subject'].widget.attrs.update({
            'id': 'subject-select-cpmp',
            'class': 'custom-select mb-4',
        })


# Method 2: formset version
class GetRPCAcademicNarration(forms.ModelForm):
    academic_year = forms.ModelChoiceField(queryset=AcademicYear.objects.none())
    period = forms.ModelChoiceField(queryset=LearningPeriod.objects.none())

    class Meta:
        model = ReportcardNarrationTemplate
        fields = ["level", "subject"]

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        is_admin = bool(user and (user.is_staff or user.is_superuser))
        teacher = Teacher.objects.filter(user=user).first() if user and user.is_authenticated else None

        # subject / level come from the logged-in teacher's courses (admins see everything)
        if is_admin:
            self.courses = Course.objects.all()
        elif teacher:
            self.courses = Course.objects.filter(teacher=teacher)
        else:
            self.courses = Course.objects.none()

        self.fields['level'].queryset = GradeLevel.objects.filter(course__in=self.courses).distinct()
        self.fields['subject'].queryset = Subject.objects.filter(course__in=self.courses).distinct()

        # academic year / period only offer what exists in StudentReportcard
        self.fields['academic_year'].queryset = AcademicYear.objects.filter(
            studentreportcard__isnull=False
        ).distinct()
        self.fields['period'].queryset = LearningPeriod.objects.filter(
            studentreportcard__isnull=False, period_name__icontains='semester'
        ).select_related('academic_year').distinct()

        for field in self.fields.values():
            field.widget.attrs['class'] = 'custom-select mb-4'

    def clean(self):
        cd = super().clean()
        ay, period = cd.get('academic_year'), cd.get('period')
        level, subject = cd.get('level'), cd.get('subject')

        if ay and period and period.academic_year_id != ay.id:
            self.add_error('period', "This period doesn't belong to the selected academic year.")
        if level and subject and not self.courses.filter(level=level, subject=subject).exists():
            self.add_error('subject', "No course for this subject at this level.")
        return cd



class RPCNarrationCreateFormFormset(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for code, label in GRADE_CHOICES:
            self.fields[f'text_{code}'] = forms.CharField(
                label=f"Grade {label}",
                widget=forms.Textarea(attrs={'rows': 4, 'class': 'textarea textarea-bordered w-full'}),
            )
        self.fields['overwrite'] = forms.BooleanField(
            required=False,
            initial=True,
            widget=forms.HiddenInput(),
            label=" ",
        )


class GetBehaviourRubricNarration(forms.Form):
    academic_year = forms.ModelChoiceField(queryset=AcademicYear.objects.all())
    # optional: period / level only narrow which blank narrations get filled (template-made ones always follow the texts)
    period = forms.ModelChoiceField(
        queryset=LearningPeriod.objects.filter(period_name__icontains='semester').select_related('academic_year'),
        required=False, empty_label="- all periods -",
    )
    level = forms.ModelChoiceField(queryset=GradeLevel.objects.all(), required=False, empty_label="- all levels -")
    rubric = forms.ModelChoiceField(queryset=Rubric.objects.order_by('type', 'index'))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Rubric.__str__ is its description, which can be NULL, so build the label ourselves
        self.fields['rubric'].label_from_instance = lambda r: f"{r.get_type_display()} - {(r.description or '')[:80]}"
        for field in self.fields.values():
            field.widget.attrs['class'] = 'custom-select mb-4'

    def clean(self):
        cd = super().clean()
        ay, period = cd.get('academic_year'), cd.get('period')
        if ay and period and period.academic_year_id != ay.id:
            self.add_error('period', "This period doesn't belong to the selected academic year.")
        return cd




class RubricBehaviourNarrationCreateFormFormset(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for code, label in GRADE_CHOICES:
            self.fields[f'text_{code}'] = forms.CharField(
                label=f"Grade {label}",
                widget=forms.Textarea(attrs={'rows': 4, 'class': 'textarea textarea-bordered w-full'}),
            )

class GetDormRubricNarration(GetBehaviourRubricNarration):
    pass


class RubricDormNarrationCreateFormFormset(RubricBehaviourNarrationCreateFormFormset):
    pass


DORM_CHOICES = [
    ("B", "Boys"),
    ("G", "Girls"),
]
class DormBehaviourRubricIndicatorSearch(forms.Form):
    """Step 0 of DormIndicatorEntryWizard. Period and level are required: the scores are stored
    under one ReportcardDormitory (academic year / period / level)."""
    academic_year = forms.ModelChoiceField(queryset=AcademicYear.objects.all())
    period = forms.ModelChoiceField(
        queryset=LearningPeriod.objects.filter(period_name__icontains='semester').select_related('academic_year'),
    )
    level = forms.ModelChoiceField(queryset=GradeLevel.objects.all())
    dorm = forms.ChoiceField(choices=DORM_CHOICES, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'custom-select mb-4'

    def clean(self):
        cd = super().clean()
        ay, period = cd.get('academic_year'), cd.get('period')
        if ay and period and period.academic_year_id != ay.id:
            self.add_error('period', "This period doesn't belong to the selected academic year.")
        return cd
        
        
class AcademicBehaviourRubricIndicatorSearch(forms.Form):
    """Step 0 of DormIndicatorEntryWizard. Period and level are required: the scores are stored
    under one ReportcardDormitory (academic year / period / level)."""
    academic_year = forms.ModelChoiceField(queryset=AcademicYear.objects.all())
    period = forms.ModelChoiceField(
        queryset=LearningPeriod.objects.filter(period_name__icontains='semester').select_related('academic_year'),
    )
    level = forms.ModelChoiceField(queryset=GradeLevel.objects.all())
    kelas = forms.ModelChoiceField(queryset=Class.objects.all())

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'custom-select mb-4'

        # selected level / year: from the submitted data (POST, '0-level') or from the initial (Back button)
        level = self.data.get(self.add_prefix('level')) or self.initial.get('level')
        academic_year = self.data.get(self.add_prefix('academic_year')) or self.initial.get('academic_year')

        kelas_field = self.fields['kelas']
        is_staff = user and (user.is_staff or user.is_superuser)
        homeroom_class = None
        if user and not is_staff:
            # newest year first: a teacher has one class per academic year (unique_class_data), we want the current one
            homeroom_class = Class.objects.filter(teacher__user=user).order_by('-academic_year__year').first()

        if homeroom_class:
            kelas_field.queryset = Class.objects.filter(pk=homeroom_class.pk)   # only their class
            kelas_field.initial = homeroom_class.pk
            kelas_field.disabled = True
        else:
            # staff: classes of the chosen level (and year), empty until a level is picked
            classes = Class.objects.filter(level=level) if level else Class.objects.none()
            if academic_year:
                classes = classes.filter(academic_year=academic_year)
            kelas_field.queryset = classes

            # HTMX: reload the class options whenever level / academic year changes
            for name in ('academic_year', 'level'):
                self.fields[name].widget.attrs.update({
                    'hx-get': reverse_lazy('get-kelas-behav-ind'),
                    'hx-target': '#id_0-kelas',
                    'hx-include': '#id_0-academic_year, #id_0-level',
                    'hx-trigger': 'change',
                })

    def clean(self):
        cd = super().clean()
        ay, period = cd.get('academic_year'), cd.get('period')
        if ay and period and period.academic_year_id != ay.id:
            self.add_error('period', "This period doesn't belong to the selected academic year.")
        return cd
        

class DormRubricIndCreateForm(forms.ModelForm):
    """Bulk add RubricIndicators (same idea as CpmpCreateForm): pick the rubric, type one indicator per line.
    Admission / staff also pick the type (B = academic behaviour, D = dormitory); everyone else gets it from their role."""
    indicator_text = forms.CharField(
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 10,
            'placeholder': 'Enter one rubric indicator per line...'
        }),
        label='Rubric Indicators (one per line)'
    )

    class Meta:
        model = RubricIndicator
        fields = ['type', 'rubric']
        labels = {'type': 'Nilai sikap'}
        widgets = {
            'type': forms.Select(attrs={'class': 'custom-select mb-4'}),
            'rubric': forms.Select(attrs={'class': 'custom-select mb-4'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        # Rubric.__str__ returns description, which can be empty -> show "Spiritual — ..." instead
        self.fields['rubric'].queryset = Rubric.objects.order_by('-type', 'index')
        self.fields['rubric'].label_from_instance = lambda r: f"{r.get_type_display()} — {r.description or '-'}"
        self.fields['type'].choices = [
            (value, 'Akademik' if value == 'B' else label)
            for value, label in self.fields['type'].choices
        ]

        # only Admission (and staff / superusers) choose academic vs dormitory; the rest is fixed by role
        can_pick_type = user and (user.is_staff or user.is_superuser
                                  or user.groups.filter(name='Admission').exists())
        if not can_pick_type:
            is_dorm = user and user.groups.filter(name='Dorm Mentor').exists()
            self.fields['type'].initial = 'D' if is_dorm else 'B'
            self.fields['type'].disabled = True     # disabled: Django ignores what is POSTed and keeps the initial value

    def clean_indicator_text(self):
        # one indicator per line: trim, drop empty lines and lines typed twice (keeps the typed order)
        lines = []
        for line in self.cleaned_data['indicator_text'].splitlines():
            line = line.strip()
            if line and line not in lines:
                lines.append(line)
        if not lines:
            raise forms.ValidationError("Enter at least one indicator.")
        return lines
        
class ReportCardAchSearch(AcademicBehaviourRubricIndicatorSearch):
    """Step 0 of ReportCardAchForm: same fields as academic behaviour + the mid/final switch,
    because StudentReportcard is saved per term."""
    is_mid = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(),
        label="Mid?",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['is_mid'].widget.attrs['class'] = 'form-check-input'     # not 'custom-select', it's a checkbox        


class ReportCardAchievementForm(forms.Form):  # plain Form, not ModelForm
    student_id = forms.IntegerField(widget=forms.HiddenInput())
    student_name = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'readonly': True})
    )
    extra_type = forms.CharField(widget=forms.HiddenInput())
    extra_description = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control'}),
        label="Achievement Name",
    )
    extra_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        label="Description"
    )
    is_mid = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(),
        label="Mid?",
    )

ReportCardAchievementFormset = formset_factory(ReportCardAchievementForm, extra=0)