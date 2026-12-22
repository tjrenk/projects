from django.urls import path

from . import views

urlpatterns = [
    # MAIN ONES
    path("", views.gb_index, name="gb-index"),
    path("teachers", views.teacher_list, name="teacher-list"),
    path("course", views.course_list, name="course-list"),
    path("midterm_pdf", views.midterm_report, name="midterm_report"),
    path("midterm_pdf_real/<int:student_id>/", views.midterm_report_pdf, name="midterm_report_pdf"),
    path('attendance-list-homepage', views.attendance_list_admin, name='attendance-list-homepage'),

    # ATTENDANCE
    path("attendance", views.attendance, name="student-attendance"),
    path("get-period-attend", views.get_period_attend, name="get-period-attend"),
    path("get-level-attend", views.get_level_attend, name="get-level-attend"),
    path("get-kelas-attend", views.get_kelas_attend, name="get-kelas-attend"),
    path('get-students-attend', views.get_students_attend, name='gb-get-students-attend'),
    
    # GRADE ENTRY
    path("grade-entry", views.GradeEntryForm.as_view(), name="grade-entry"),
    path('grade-entry-table', views.ge_table, name='grade-entry-table'),
    path('ge-edit/<int:pk>', views.ge_edit, name='ge-edit'),
    path('ge-delete/<int:pk>', views.ge_del, name='ge-delete'),
    path('get-teachers-ge/',views.get_teachers, name='get_teachers-ge'),
    path('get-courses/', views.get_courses, name='get_courses'),
    path('get-period-ge/', views.get_period_ge, name='get_period_ge'),
    path('get-courses-ge/', views.get_courses_ge, name='get_courses_ge'),
    path('get-subjects-ge/', views.get_subjects_ge, name='get_subjects_ge'),
    path('get-kelas-ge/', views.get_kelas_ge, name='get_kelas_ge'),
    path('get-levels-ge/', views.get_levels_ge, name='get_levels_ge'),
    path('get-assignment-types-ge/', views.get_assignment_types_ge, name='get_assignment_types_ge'),
    path('get-cpmp-ge/', views.get_cpmp_target_ge, name='get-cpmp-ge'),
    path('get-assignment-category-ge/', views.get_assignment_category_ge, name='get_assignment_category_ge'),
    path('print-grade-list/<int:pk>', views.print_grade_list, name='print-grade-list'),

    # HOMEROOM TEACHER'S COMMENTS / REPORT CARD
    path("report-card", views.ReportCardForm.as_view(), name="report-card"),
    path('report-card-table', views.tc_table, name='report-card-table'),
    path('tc-view/<int:pk>', views.tc_view, name='tc-view'),
    path('tc-del/<int:pk>', views.tc_del, name='tc-del'),
    path('get-level-reportcard/', views.get_level_reportcard, name='get_level_reportcard'),
    path('get-period-reportcard/', views.get_period_reportcard, name='get_period_reportcard'), 

    # TEACHER'S COMMENTS PER SUBJECT
    path("rp-comment", views.RPCCommentsForm.as_view(), name="rp-comment"),
    path('teacher-notes-table', views.teacher_notes_table, name='teacher-notes-table'),
    path('teacher-notes-edit/<int:pk>', views.teacher_notes_edit, name='teacher-notes-edit'),
    path('teacher-notes-del/<int:pk>', views.teacher_notes_del, name='teacher-notes-del'),
    path("get-subjects-rpc/", views.get_subjects_rpc, name="get-subjects-rpc"),
    path("get-courses-rpc/", views.get_courses_rpc, name="get-courses-rpc"),

    # FINAL RPC NARRATION
    path("rp-narration-create", views.FinalRPCNarrationForm.as_view(), name="rp-narration-create"),
    path('rp-narration-table', views.rpc_narr_table, name='rp-narration-table'),
    path('rp-narration-edit/<int:pk>', views.rpc_narr_edit, name='rp-narration-edit'),
    path('rp-narration-del/<int:pk>', views.rpc_narr_del, name='rp-narration-del'),

    # BEHAVIOUR NARRATION TEMPLATE
    path("rb-narration-create", views.BehaviourNarrationWizard.as_view(), name="rb-narration-create"),
    path('rb-narration-table', views.behaviour_narr_table, name='rb-narration-table'),
    path('rb-narration-edit/<int:pk>', views.behaviour_narr_edit, name='rb-narration-edit'),
    path('rb-narration-del/<int:pk>', views.behaviour_narr_del, name='rb-narration-del'),

    # DORM NARRATION TEMPLATE
    path("dorm-narration-create", views.DormNarrationWizard.as_view(), name="dorm-narration-create"),
    path('dorm-narration-table', views.dorm_narr_table, name='dorm-narration-table'),
    path('dorm-narration-edit/<int:pk>', views.dorm_narr_edit, name='dorm-narration-edit'),
    path('dorm-narration-del/<int:pk>', views.dorm_narr_del, name='dorm-narration-del'),



    path('toggle-na-reason/', views.toggle_na_reason, name='toggle_na_reason'),

    # BEHAVIOUR RUBRIC ENTRY
    path('rubric-entry/', views.RubricEntryWizard.as_view(), name="rubric-entry"),
    path('student-behavior-grading/<int:pk>', views.student_behavior_grading, name='student-behavior-grading'),
    path('get-kelas-rubric/', views.get_kelas_rubric, name='get-kelas-rubric'),
    path('get-level-rubric/', views.get_levels_rubric, name='get-level-rubric'),
    path('get-teachers-rubric/', views.get_teachers_rubric, name='get-teachers-rubric'),
    path('rubric-table/', views.rb_table, name='rubric-table'),
    path('rubric-edit/<int:pk>', views.rb_edit, name='rubric-edit'),
    path('rubric-delete/<int:pk>', views.rb_del, name='rubric-delete'),
    path('rubric-pdf/<int:pk>', views.rb_pdf, name='rubric-pdf'),
    path('set-print-rubric-date/<int:pk>', views.set_print_rubric_date, name='set-print-rubric-date'),

    # DORMITORY RUBRIC ENTRY
    path('dorm-rubric-entry/', views.DormRubricEntryWizard.as_view(), name="dorm-rubric-entry"),
    path('student-dormitory-grading/<int:pk>', views.student_dormitory_grading, name='student-dormitory-grading'),
    path('get-kelas-dorm/', views.get_kelas_dorm, name='get-kelas-dorm'),
    path('get-levels-dorm/', views.get_levels_dorm, name='get-levels-dorm'),
    path('dorm-rubric-table/', views.dorm_table, name='dorm-rubric-table'),
    path('dorm-rubric-edit/<int:pk>', views.dorm_edit, name='dorm-rubric-edit'),
    path('dorm-rubric-delete/<int:pk>', views.dorm_del, name='dorm-rubric-delete'),
    path('dorm-rubric-pdf/<int:pk>', views.dorm_pdf, name='dorm-rubric-pdf'),
    path("dorm/<int:pk>/set-print-date/", views.set_print_dorm_date, name="set-print-dorm-date"),

    # DORMITORY RUBRIC INDICATOR GRADING ENTRY
    path('dorm-indicator-entry/', views.DormIndicatorEntryWizard.as_view(), name='dorm-indicator-entry'),
    path('dorm-indicator-grading/<int:pk>', views.student_dorm_indicator_grading, name='student-dorm-indicator-grading'),
    path('dorm-indicator-count/<int:pk>', views.dorm_indicator_count, name='dorm-indicator-count'),
    path('dorm-indicator-pdf/<int:pk>', views.dorm_indicator_pdf, name='dorm-indicator-pdf'),
    path("dorm-indicator/<int:pk>/set-print-date/", views.set_print_dorm_ind_date, name="set-print-dorm-ind-date"),
    
    # RUBRIC INDICATOR RECORD CRUD
    path('rubric-indicator-create/', views.rubric_indicator_create, name='rubric-indicator-create'),
    path('rubric-indicator-table/', views.rubric_indicator_table, name='rubric-indicator-table'),
    path('rubric-indicator-del/<int:pk>', views.rubric_indicator_del, name='rubric-indicator-del'),
    path('rubric-indicator-edit/<int:pk>', views.rubric_indicator_edit, name='rubric-indicator-edit'),
    
    
    # ACADEMIC RUBRIC INDICATOR GRADING ENTRY
    path('rubric-indicator-entry/', views.BehavIndicatorEntryWizard.as_view(), name='rubric-indicator-entry'),
    path('rubric-indicator-grading/<int:pk>', views.student_behav_indicator_grading, name='student-rubric-indicator-grading'),
    path('rubric-indicator-count/<int:pk>', views.behav_indicator_count, name='rubric-indicator-count'),
    path('rubric-indicator-pdf/<int:pk>', views.behav_indicator_pdf, name='rubric-indicator-pdf'),
    path("rubric-indicator/<int:pk>/set-print-date/", views.set_print_behav_acd_ind_date, name="set-print-behav-acd-ind-date"),
    path('get-kelas-behav-ind/', views.get_kelas_behav_ind, name='get-kelas-behav-ind'),

    # BEHAVIOUR DESCRIPTION TEMPLATE
    path("behaviour-narration", views.BehaviourNarrationWizard.as_view(), name="behaviour-narr"),
    path("behaviour-narration-table", views.behaviour_narr_table, name="behaviour-narr-table"),
    path("behaviour-narration-edit/<int:pk>", views.behaviour_narr_edit, name="behaviour-narr-edit"),
    path("behaviour-narration-del/<int:pk>", views.behaviour_narr_del, name="behaviour-narr-del"),

    # DORM DESCRIPTION TEMPLATE
    path("dorm-narration", views.DormNarrationWizard.as_view(), name="dorm-narr"),
    path("dorm-narration-table", views.dorm_narr_table, name="dorm-narr-table"),
    path("dorm-narration-edit/<int:pk>", views.dorm_narr_edit, name="dorm-narr-edit"),
    path("dorm-narration-del/<int:pk>", views.dorm_narr_del, name="dorm-narr-del"),

    # EXTRA REPORT
    path('extra-report/', views.ExtraReportWizard.as_view(), name='extra-report'),
    path('report_extrac/<int:pk>',views.student_act_extra_grading, name='report_extrac'),
    path('report_other/<int:pk>',views.student_act_other_grading, name='report_other'),
    path('get-period-extra/', views.get_period_extra, name='get-period-extra'),
    path('get-level-extra/', views.get_level_extra, name='get-level-extra'),
    path('get-kelas-extra/', views.get_kelas_extra, name='get-kelas-extra'),
    # path('get-extra-type/', views.get_extra_type, name='get-extra-type'),
    path('get-teachers-extra/', views.get_teachers_extra, name='get-teachers-extra'),
    path('report-extra-table', views.report_extra_table, name='report-extra-table'),
    path('report-extra-edit/<int:pk>', views.report_extra_edit, name='report-extra-edit'),
    path('report-extra-del/<int:pk>', views.report_extra_del, name='report-extra-del'),

    # EXTRA INFO
    # path('extra-info/', views.ExtraInfoWizard.as_view(), name='extra-info'),
    path('get-act-subj/', views.get_act_subj, name='get-act-subj'),
    
    # ACHIEVEMENTS (PRESTASI)
    path('report-card-ach/', views.ReportCardAchForm.as_view(), name='report-card-ach'),
    path('report-card-ach-grading/<int:pk>', views.student_achievement_grading, name='report-card-ach-grading'),
    path('achievement-row/', views.achievement_row, name='achievement-row'),
    
    # ACHIEVEMENTS (PRESTASI) CRUD
    path('achievement-table/', views.achievement_table, name='achievement-table'),
    path('achievement-edit/<int:pk>', views.achievement_edit, name='achievement-edit'),
    path('achievement-del/<int:pk>', views.achievement_del, name='achievement-del'),

    # GRADES WIZARD
    path('grades-wizard/', views.GradesWizard.as_view(), name='grades-wizard'),

    # TOTAL GRADES
    # path('total_grade/', views.TotalGrading.as_view(), name='total_grade'),
    path('get-subject-tgrade/', views.get_subject_totalg, name='get-subject-tgrade'),
    path('get-academic_year-tgrade/', views.get_academic_year_totalg, name='get-academic_year-tgrade'),
    path('get-period-tgrade/', views.get_period_tgrade, name='get-period_tgrade'),

    # REPORT CARD LEDGER
    path('rcard-ledger/', views.ReportCardGradeSummary.as_view(), name='rcard-ledger'),
    path('rcard-ledger-alt/', views.grade_ledger, name='rcard-ledger-alt'),
    path('get_period_ledger/', views.get_period_ledger, name='get_period_ledger'),
    path('get_period_rpledger/', views.get_period_rpledger, name='get_period_rpledger'),
    path('get_level_rpledger/', views.get_level_rpledger, name='get_level_rpledger'),
    # path('get_course_rpledger/', views.get_course_rpledger, name='get_course_rpledger'),
    path('get_kelas_rpledger/', views.get_kelas_rpledger, name='get_kelas_rpledger'),


    # FORMATIVE LEDGER
    path('assignment-ledger/', views.AssignmentGradeLedger.as_view(), name='assignment-ledger'),
    path('get-course-ledger/', views.get_course_ledger, name='get-course-ledger'),


    # CHARACTER DEVELOPMENT GRADE ENTRY
    path('personal-dev/', views.PersonalDevWizard.as_view(), name='personal-dev'),
    path('get-period-pd/', views.get_period_pd, name='get_period_pd'),
    path('get-kelas-pd/', views.get_kelas_pd, name='get_kelas_pd'),
    path('get-levels-pd/', views.get_levels_pd, name='get_levels_pd'),
    path('get-student-pd/', views.get_student_pd, name='get_student_pd'),
    path('pdev-table/', views.pdev_table, name='pdev-table'),
    path('pdev-edit/<int:pk>', views.pdev_edit, name='pdev-edit'),
    path('pdev-print/<int:pk>', views.print_pdev_pdf, name='pdev-print'),
    path('pdev-del/<int:pk>', views.pdev_del, name='pdev-del'),
    path("pdev/<int:pk>/set-print-date/", views.set_print_pdev_date, name="set-print-pdev-date"),
    

    # LEAVE THIS COMMENTED, JUST IN CASE
    # path('reportcard_summary/', views.report_card_summary, name='reportcard_summary'),
    # path("finished-screen", views.finished, name="finished-screen")
    # path("grade-entry", views.grade_entry, name="grade-entry"),

    # FINAL AND MID REPORTCARD CALCULATION
    path('get-period-grades/', views.get_period_grades, name='get_period_grades'),
    path('get-level-grades/', views.get_level_grades, name='get_level_grades'),
    path('assignm_avg/', views.assignm_avg, name='assignm_avg'),
    path('assignment-avg-wizard/', views.AssignmentAvgWizard.as_view(), name='assignment-avg-wizard'),
    path('get-period-assignment-avg/', views.get_period_assignment_avg, name='get-period-assignment-avg'),
    path('get-subjects-assignment-avg/', views.get_subjects_assignment_avg, name='get-subjects-assignment-avg'),
    path('get-courses-assignment-avg/', views.get_courses_assignment_avg, name='get-courses-assignment-avg'),
    path('save_grade_avg/', views.save_assignment_results, name='save_grade_avg'),
    # bulk + mass version below
    path('save_grade_avg_bulkmass/', views.save_assignment_results_bulk, name='save_grade_avg_bulkmass'),

    # REPORT CARD
    path('midterm-report-pdf/<int:pk>', views.print_midterm_report, name='midterm-report-pdf'),
    path('midterm-report-select/', views.midterm_report_select, name='midterm-report-select'),
    path('set-print-rpc-date/<int:pk>', views.set_print_rpc_date, name='set-print-rpc-date'),

    # STUDENT TRANSCRIPTS
    path('student-transcript-pdf/<int:pk>', views.print_student_transcript, name='student-transcript-pdf'),
    path('student-transcript-select/', views.student_transcript_select, name='student-transcript-select'),

    # LESSON PLAN EDIT IN A SEPERATE VIEW
    path('cpmp-create/', views.cpmp_create, name='cpmp-create'),
    path('cpmp-edit/', views.get_cpmp_edit, name='cpmp-edit'),
    path('cpmp-delete/<int:pk>/', views.delete_cpmp_single, name='delete_cpmp_single'),
    path('cpmp-save/', views.save_cpmp_list, name='save_cpmp_list'),
    path('get-subjects-cpmp/', views.get_subjects_cpmp, name='get-subjects-cpmp'),

    # EXPERIMENTAL: EDIT LESSON PLAN DIRECTLY IN GRADE ENTRY
    path('cpmp-row-ge/<int:pk>', views.cpmp_row_ge, name='cpmp-row-ge'),
    path('cpmp-edit-ge/<int:pk>', views.cpmp_edit_ge, name='cpmp-edit-ge'),
    path('cpmp-delete-ge/<int:pk>', views.cpmp_delete_ge, name='cpmp-delete-ge'),

    # ATTENDANCE CROSSTAB LEDGER
    path('class-attendance-ledger/', views.ClassAttendanceLedger, name='class-attendance-ledger'),
    path('class-attendance-ledger-pdf/', views.class_attendance_ledger_pdf, name='class-attendance-ledger-pdf'),

    path('assignment-monitor/', views.HomeroomAssignmentMonitor.as_view(), name='assignment_monitor'),
    path('hr-monitor-table/', views.hr_monitor_table, name='hr-monitor-table'),
    path('hr-monitor-pdf/', views.hr_monitor_pdf, name='hr-monitor-pdf'),
    path('get_subjects_ledger/', views.get_subjects_ledger, name='get-subjects-ledger'),
]



