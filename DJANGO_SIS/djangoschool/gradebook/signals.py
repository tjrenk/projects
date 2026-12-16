from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver
from gradebook.models import *
from admission.models import *

from django.db.models.functions import Replace
from django.db.models import Value
from django.db.models import ExpressionWrapper, F, TextField, CharField

# def new_subject(sender, instance, created, **kwargs):
#     if created:
#         print(f"Subject baru disimpan: {instance.subject_name} ({instance.short_name})")

def make_shortname(sender, instance, *args, **kwargs):
    if not instance.short_name:
        instance.short_name = instance.subject_name.replace(" ","")[:3].upper()

def new_grade_entry(sender, instance, created, **kwargs):
    if created:
        new_assignmenth_data = AssignmentHead(
            assignment_id = instance.assignment_type_id,
            course_id = instance.course_id,
            date = instance.assignment_date,
            topic = instance.assignment_topic
        )
        new_assignmenth_data.save()
        id_headnya = new_assignmenth_data.pk

        assign_head = AssignmentHead.objects.get(pk=id_headnya)
        course = assign_head.course
        students_in_course = CourseMember.objects.filter(
            course=course,
            is_active=True  # Usually, you only want to enroll active students
        )
        new_assignment_details = [
            AssignmentDetail(
                assignment_head=assign_head,
                student=member.student,
                is_active=member.is_active,
                na_date=member.na_date,
                na_reason=member.na_reason
            )
            for member in students_in_course
        ]
        assign_head = AssignmentHead.objects.get(pk=id_headnya)
        course = assign_head.course

        students_in_course = CourseMember.objects.filter(
            course=course,
            is_active=True  # Usually, you only want to enroll active students
        )
        print(students_in_course)
        new_assignment_details = [
            AssignmentDetail(
                assignment_head=assign_head,
                student=member.student,
                is_active=member.is_active,
                na_date=member.na_date,
                na_reason=member.na_reason
            )
            for member in students_in_course
        ]

        AssignmentDetail.objects.bulk_create(
            new_assignment_details,
            ignore_conflicts=True
        )

        #delete entry form record just saved
        idnya = instance.id
        print(f"idnya: {idnya}")
        try:
            record=GradeEntry.objects.get(pk=idnya)
            record.delete()
            print (f"Record for {idnya} is deleted")
        except GradeEntry.DoesNotExist:
            print (f"GradeEntry for {idnya} does not exist")

# def set_final_grade(sender, instance, **kwargs):
#     if not instance.final_grade:
#         if (instance.final_score > 92):
#             instance.final_grade = "A"
#         elif (instance.final_score > 85 and instance.final_score < 93):
#             instance.final_grade = "B"
#         elif (instance.final_score > 81 and instance.final_score < 86):
#             instance.final_grade = "C"
#         elif (instance.final_score > 69 and instance.final_score < 82):
#             instance.final_grade = "D"
#         else:
#             instance.final_grade = "E"

def calc_letter_grade(score):
    if score is None:
        return None
    # 93-100
    if 92 < score:
        return "A"
    # 86 - 92
    elif 85 < score < 93:
        return "B"
    # 82 - 85
    elif 81 < score < 86:
        return "C"
    # 70 - 81
    elif 69 < score < 82:
        return "D"
    # 0 - 69
    else:
        return "E"

# def set_final_grade(sender, instance, **kwargs):
#     if not instance.final_grade:
#         if (instance.final_score > 92):
#             instance.final_grade = "A"
#         elif (85 < instance.final_score < 93):
#             instance.final_grade = "B"
#         elif (81 < instance.final_score < 86):
#             instance.final_grade = "C"
#         elif (69 < instance.final_score < 82):
#             instance.final_grade = "D"
#         else:
#             instance.final_grade = "E"

def set_final_grade(sender, instance, **kwargs):
    grade = calc_letter_grade(instance.final_score)
    if grade:
        instance.final_grade = grade


# pemetaan grading untuk nilai sikap
# def set_rubric_grade(sender, instance, **kwargs):
#     if not instance.grade:
#         if (instance.score > 92 and instance.score < 101):
#             instance.grade = "A"
#         elif (instance.score > 85 and instance.score < 93):
#             instance.grade = "B"
#         elif (instance.score > 81 and instance.score < 86):
#             instance.grade = "C"
#         elif (instance.score > 69 and instance.score < 82):
#             instance.grade = "D"
#         else:
#             instance.grade = "E"

# def set_rubric_grade(sender, instance, **kwargs):
#     old = sender.objects.filter(pk=instance.pk).only('score', 'grade').first() if instance.pk else None
#
#     if old is None:
#         if not instance.grade:
#             instance.grade = calc_letter_grade(instance.score)
#         return
#
#     was_auto = not old.grade or old.grade == calc_letter_grade(old.score)
#
#     if was_auto:
#         instance.grade = calc_letter_grade(instance.score)
def set_rubric_grade(sender, instance, **kwargs):
    # Nilai sikap & nilai asrama tidak punya input grade manual (form entry & edit
    # hanya mengisi score), jadi grade SELALU diturunkan dari score. Logika
    # "was_auto" yang lama membuat grade yang sudah tidak cocok dengan range
    # (data lama / edit lewat admin) terkunci selamanya.
    instance.grade = calc_letter_grade(instance.score)

def set_rubric_desc(sender, instance, **kwargs):
    def render_template_text(grade):
        template_text = ReportcardRubricTemplate.objects.filter(
            lookup_grade=grade,
            rubric=instance.rubric,
            type='B',
            academic_year__reportcardbehaviour=instance.behaviour_id,     # the report card's year, joined in SQL (no extra query)
        ).values_list('text', flat=True).first()
        if not template_text:
            return None
        student_name = f"{instance.student.registration_data.first_name} {instance.student.registration_data.last_name}"
        return template_text.replace("[Nama Siswa]", student_name)

    old = sender.objects.filter(pk=instance.pk).only('description', 'grade').first() if instance.pk else None

    if old is None:
        if not instance.description:
            instance.description = render_template_text(instance.grade)
        return

    if instance.description != old.description:
        return

    was_template_generated = not old.description or old.description == render_template_text(old.grade)

    if was_template_generated:
        new_text = render_template_text(instance.grade)
        if new_text:
            instance.description = new_text

# def set_dorm_grade(sender, instance, **kwargs):
#     # Nilai asrama tidak punya input grade manual (form entry & edit hanya
#     # mengisi score), jadi grade SELALU diturunkan dari score. Logika
#     # "was_auto" di set_rubric_grade membuat grade lama yang sudah tidak cocok
#     # dengan range (data lama / edit lewat admin) terkunci selamanya.
#     # instance.grade = calc_letter_grade(instance.score)
#     instance.grade = calc_letter_grade(instance.scale)
def set_dorm_grade(sender, instance, **kwargs):
    # nilai asrama per indikator: grade SELALU diturunkan dari scale (1-4), bukan dari score 0-100
    # instance.grade = {4: 'A', 3: 'B', 2: 'C', 1: 'D'}.get(int(instance.scale), '')
    percent = int(instance.score or 0) / len(SCALE_CHOICES)
    if percent >= 0.875:
        instance.grade = 'A'
    elif percent >= 0.625:
        instance.grade = 'B'
    elif percent >= 0.375:
        instance.grade = 'C'
    else:
        instance.grade = 'D'

def set_dorm_desc(sender, instance, **kwargs):
    def render_template_text(grade):
        template_text = ReportcardRubricTemplate.objects.filter(
            lookup_grade=grade,
            rubric=instance.rubric_indicator.rubric_id,
            type='D',
            # academic_year__reportcarddormitory=instance.behaviour_id,     # the report card's year, joined in SQL (no extra query)
            academic_year__reportcarddormitory__studentdormitoryreport=instance.dorm_id,  # the report card's year, joined in SQL (no extra query)
        ).values_list('text', flat=True).first()
        if not template_text:
            return None
        # student_name = f"{instance.student.registration_data.first_name} {instance.student.registration_data.last_name}"
        # return template_text.replace("[Nama Siswa]", student_name)
        reg = instance.dorm.student.registration_data
        return template_text.replace("[Nama Siswa]", f"{reg.first_name} {reg.last_name}")

    old = sender.objects.filter(pk=instance.pk).only('description', 'grade').first() if instance.pk else None

    if old is None:
        if not instance.description:
            instance.description = render_template_text(instance.grade)
        return

    if instance.description != old.description:
        return

    was_template_generated = not old.description or old.description == render_template_text(old.grade)

    if was_template_generated:
        new_text = render_template_text(instance.grade)
        if new_text:
            instance.description = new_text

def set_final_narr_desc(sender, instance, **kwargs):
    set_final_grade(sender, instance)          # letter always follows the score

    def render_template_text(final_grade):
        template_text = ReportcardNarrationTemplate.objects.filter(
            lookup_grade=final_grade,
            subject=instance.subject,
            level_id=instance.reportcard.level_id
        ).values_list('text', flat=True).first()
        if not template_text:
            return None
        student_name = f"{instance.reportcard.student.registration_data.first_name} {instance.reportcard.student.registration_data.last_name}"
        return template_text.replace("[Nama Siswa]", student_name)

    old = sender.objects.filter(pk=instance.pk).only('teacher_notes', 'final_grade').first() if instance.pk else None

    # new row: fill from the template if there's no narration yet
    if old is None:
        if not instance.teacher_notes:
            instance.teacher_notes = render_template_text(instance.final_grade)
        return

    # the text itself was edited in this save: keep what the teacher wrote
    if instance.teacher_notes != old.teacher_notes:
        return

    # letter moved to another grade (old letter known) => the old narration no longer fits, use the new template
    # no narration yet => fill it
    letter_changed = bool(old.final_grade) and instance.final_grade != old.final_grade
    if letter_changed or not old.teacher_notes:
        new_text = render_template_text(instance.final_grade)
        if new_text:
            instance.teacher_notes = new_text

def set_extra_grade(sender, instance, **kwargs):
    if not instance.extra_description:
        if (instance.extra_score > 92 and instance.extra_score < 101):
            instance.extra_description = "A"
        elif (instance.extra_score > 85 and instance.extra_score < 93):
            instance.extra_description = "B"
        elif (instance.extra_score > 81 and instance.extra_score < 86):
            instance.extra_description = "C"
        elif (instance.extra_score > 69 and instance.extra_score < 82):
            instance.extra_description = "D"
        else:
            instance.extra_description = "E"

# def set_rubric_desc(sender, instance, **kwargs):
#     if not instance.description:
#         if instance.grade == "A":
#             # Filter:
#             # Lookup Grade depends on the grade gotten
#             # Rubric FK = Rubric's Description Field
#             instance.description = ReportcardRubricTemplate.objects.filter(lookup_grade='A', rubric__type=instance.rubric.description).values_list('text', flat=True).annotate(description=Replace('text', Value('[Nama Siswa]'), Value(str(instance.student)), output_field=CharField())).first()
#             # instance.description = ReportcardRubricTemplate.objects.filter(lookup_grade='A',
#             #                                                                rubric__type=instance.rubric.type).update(
#             #     text=Replace('text', Value('[Nama Siswa]'), Value(str(instance.student.registration_data.first_name))))
#         elif instance.grade == "B":
#             instance.description = ReportcardRubricTemplate.objects.filter(lookup_grade='B', rubric__type=instance.rubric.description).values_list('text', flat=True).annotate(description=Replace('text', Value('[Nama Siswa]'), Value(str(instance.student)), output_field=CharField())).first()
#         elif instance.grade == "C":
#             instance.description = ReportcardRubricTemplate.objects.filter(lookup_grade='C', rubric__type=instance.rubric.description).values_list('text', flat=True).annotate(description=Replace('text', Value('[Nama Siswa]'), Value(str(instance.student)), output_field=CharField())).first()
#         elif instance.grade == "D":
#             instance.description = ReportcardRubricTemplate.objects.filter(lookup_grade='D', rubric__type=instance.rubric.description).values_list('text', flat=True).annotate(description=Replace('text', Value('[Nama Siswa]'), Value(str(instance.student)), output_field=CharField())).first()
#         else:
#             instance.description = ReportcardRubricTemplate.objects.filter(lookup_grade='E', rubric__type=instance.rubric.description).values_list('text', flat=True).annotate(description=Replace('text', Value('[Nama Siswa]'), Value(str(instance.student)), output_field=CharField())).first()

# def set_rubric_desc(sender, instance, **kwargs):
#     if not instance.description:
#         template_text = ReportcardRubricTemplate.objects.filter(
#             lookup_grade=instance.grade,
#             rubric=instance.rubric
#         ).values_list('text', flat=True).first()
#
#         if template_text:
#             student_name = f"{instance.student.registration_data.first_name} {instance.student.registration_data.last_name}"
#             instance.description = template_text.replace("[Nama Siswa]", student_name)

def tambah_record_rubriksiswa(sender, instance, created, **kwargs):
    if created:
        id_nilai_rapor = instance.id
        
        pass

# def student_id_gen(sender, instance, **kwargs):
#     if not instance.id_number:
#         current_ay = AcademicYear.objects.order_by('-year').first()
#         ay_year = int(current_ay.year) if current_ay else datetime.now().year
#
#         batch_number = ay_year - 2022
#         batch_str = f"{batch_number:02d}"
#         year_str = f"{ay_year % 100:02d}"
#         prefix = f"{batch_str}{year_str}"
#
#         # Get existing id_numbers with this prefix, extract their sequence part
#         existing_ids = Student.objects.filter(
#             id_number__startswith=prefix
#         ).values_list('id_number', flat=True)
#
#         max_seq = 0
#         for id_number in existing_ids:
#             seq_part = id_number[len(prefix):]  # whatever comes after the prefix
#             if seq_part.isdigit():
#                 max_seq = max(max_seq, int(seq_part))
#
#         seq_str = f"{max_seq + 1:02d}"
#         instance.id_number = f"{prefix}{seq_str}"



#untuk tabel subject saat hendak dan setelah disimpan
pre_save.connect(make_shortname, Subject)
# post_save.connect(new_subject, Subject)

#untuk tabel GradeEntry setelah guru mengisi form isi nilai
post_save.connect(new_grade_entry, GradeEntry)

#konversi nilai raport ke huruf
pre_save.connect(set_final_grade, ReportcardGrade)
post_save.connect(set_final_grade, ReportcardGrade)

#buat record rubrik untuk tiap 1 nilai raport
# post_save.connect(tambah_record_rubriksiswa, ReportcardGrade)

# konversi nilai sikap ke huruf
pre_save.connect(set_rubric_grade, StudentBehaviourReport)
post_save.connect(set_rubric_grade, StudentBehaviourReport)

pre_save.connect(set_rubric_desc, StudentBehaviourReport)
post_save.connect(set_rubric_desc, StudentBehaviourReport)

# nilai asrama
# pre_save.connect(set_rubric_grade, StudentDormitoryReport)
# post_save.connect(set_rubric_grade, StudentDormitoryReport)

# pre_save.connect(set_dorm_grade, StudentDormitoryReport)
# post_save.connect(set_dorm_grade, StudentDormitoryReport)

# pre_save.connect(set_dorm_desc, StudentDormitoryReport)
# post_save.connect(set_dorm_desc, StudentDormitoryReport)

pre_save.connect(set_dorm_grade, StudentDormDetailReport)
post_save.connect(set_dorm_grade, StudentDormDetailReport)

pre_save.connect(set_dorm_desc, StudentDormDetailReport)
post_save.connect(set_dorm_desc, StudentDormDetailReport)

pre_save.connect(set_final_narr_desc, ReportcardGrade)
post_save.connect(set_final_narr_desc, ReportcardGrade)

pre_save.connect(set_extra_grade, StudentReportExtra)

# pre_save.connect(student_id_gen, Student)