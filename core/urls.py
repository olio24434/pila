from django.urls import path
from . import views

app_name = 'core'

urlpatterns = [
    # Student CBT Portal
    path('', views.student_portal, name='student_portal'),
    path('exam/<int:exam_id>/', views.exam_login, name='exam_login'),
    path('test/<int:test_id>/', views.test_login, name='test_login'),
    path('quiz/<int:quiz_id>/', views.quiz_login, name='quiz_login'),
    path('exam/<int:exam_id>/dashboard/', views.exam_dashboard, name='exam_dashboard'),
    path('test/<int:test_id>/dashboard/', views.test_dashboard, name='test_dashboard'),
    path('quiz/<int:quiz_id>/dashboard/', views.quiz_dashboard, name='quiz_dashboard'),
    path('exam/<int:exam_id>/start/', views.start_exam, name='start_exam'),
    path('test/<int:test_id>/start/', views.start_test, name='start_test'),
    path('quiz/<int:quiz_id>/start/', views.start_quiz, name='start_quiz'),
    path('exam/take/<int:attempt_id>/', views.take_exam, name='take_exam'),
    path('test/<int:attempt_id>/take/', views.take_test, name='take_test'),
    path('quiz/<int:attempt_id>/take/', views.take_quiz, name='take_quiz'),
    path('submit-answer/', views.submit_answer, name='submit_answer'),
    path('submit-assessment/', views.submit_assessment, name='submit_assessment'),
    path('student-logout/', views.student_logout, name='student_logout'),
    
    # Staff Login
    path('staff-login/', views.staff_login, name='staff_login'),
    path('staff-logout/', views.staff_logout, name='staff_logout'),
    path('staff-dashboard/', views.staff_dashboard, name='staff_dashboard'),
    
    # Admin Interface
    path('admin/', views.admin_dashboard, name='admin_dashboard'),
    path('admin/login/', views.admin_login, name='admin_login'),
    path('admin/logout/', views.admin_logout, name='admin_logout'),
    path('admin/dashboard/', views.admin_dashboard, name='admin_dashboard_alt'),
    
    # Students Management
    path('students/', views.students_list, name='students_list'),
    path('students/add/', views.add_student, name='add_student'),
    path('students/<int:student_id>/', views.student_detail, name='student_detail'),
    path('students/<int:student_id>/update/', views.update_student, name='update_student'),
    path('students/<str:student_id>/deactivate/', views.deactivate_student, name='deactivate_student'),
    path('students/<str:student_id>/activate/', views.activate_student, name='activate_student'),
    path('students/<int:student_id>/assign-subject/', views.assign_student_subject, name='assign_student_subject'),
    path('students/<int:student_id>/subjects/', views.student_subjects_view, name='student_subjects_view'),
    path('students/<int:student_id>/export/', views.export_student_data, name='export_student_data'),
    path('students/<int:student_id>/edit-special/', views.edit_student_special, name='edit_student_special'),
    
    # Classes Management
    path('classes/', views.classes_list, name='classes_list'),
    path('classes/<int:class_id>/', views.class_detail, name='class_detail'),
    path('classes/<int:class_id>/toggle/', views.toggle_class_status, name='toggle_class_status'),
    path('classes/<int:class_id>/subjects/', views.class_subjects_view, name='class_subjects_view'),
    
    # Subjects Management
    path('subjects/', views.subjects_list, name='subjects_list'),
    path('subjects/add/', views.add_subject, name='add_subject'),
    path('subjects/<int:subject_id>/', views.subject_detail, name='subject_detail'),
    path('subjects/<int:subject_id>/edit/', views.edit_subject, name='edit_subject'),
    path('subjects/<int:subject_id>/delete/', views.delete_subject, name='delete_subject'),
    path('subjects/deletion-report/', views.subject_deletion_report, name='subject_deletion_report'),
    path('subjects/assign/', views.assign_subject_to_student, name='assign_subject_to_student'),
    path('subjects/remove-student/', views.remove_student_from_subject, name='remove_student_from_subject'),
    path('subjects/<int:subject_id>/export-students/', views.export_subject_students, name='export_subject_students'),
    
    # Exams Management
    path('exams/', views.exams_list, name='exams_list'),
    path('exams/add/', views.add_exam, name='add_exam'),
    path('exams/validate/', views.validate_exam_files, name='validate_exam_files'),
    path('exams/manage/', views.manage_exams, name='manage_exams'),
    path('exams/bulk-action/', views.bulk_exam_action, name='bulk_exam_action'),
    path('exams/<int:exam_id>/edit/', views.edit_exam, name='edit_exam'),
    path('exams/<int:exam_id>/edit-uploaded/', views.edit_uploaded_exam, name='edit_uploaded_exam'),
    path('exams/<int:exam_id>/delete/', views.delete_exam, name='delete_exam'),
    path('exams/<int:exam_id>/preview/', views.preview_exam, name='preview_exam'),
    path('exams/<int:exam_id>/toggle-availability/', views.toggle_exam_availability, name='toggle_exam_availability'),
    
    # API endpoints
    path('api/get-terms/<int:session_id>/', views.get_terms_by_session, name='get_terms_by_session'),
    
    # Tests Management
    path('tests/', views.tests_list, name='tests_list'),
    path('tests/add/', views.add_test, name='add_test'),
    path('tests/manage/', views.manage_tests, name='manage_tests'),
    path('tests/<int:test_id>/edit/', views.edit_test, name='edit_test'),
    path('tests/<int:test_id>/delete/', views.delete_test, name='delete_test'),
    path('tests/<int:test_id>/preview/', views.preview_test, name='preview_test'),
    path('tests/<int:test_id>/toggle-availability/', views.toggle_test_availability, name='toggle_test_availability'),
    path('tests/validate-files/', views.validate_test_files, name='validate_test_files'),
    path('tests/bulk-action/', views.bulk_test_action, name='bulk_test_action'),
    
    # Quizzes Management
    path('quizzes/', views.quizzes_list, name='quizzes_list'),
    path('quizzes/add/', views.add_quiz, name='add_quiz'),
    path('quizzes/manage/', views.manage_quizzes, name='manage_quizzes'),
    path('quizzes/<int:quiz_id>/edit/', views.edit_quiz, name='edit_quiz'),
    path('quizzes/<int:quiz_id>/delete/', views.delete_quiz, name='delete_quiz'),
    path('quizzes/<int:quiz_id>/preview/', views.preview_quiz, name='preview_quiz'),
    
    # Finance Management
    path('finance/', views.finance_dashboard, name='finance_dashboard'),
    path('finance/fees/', views.manage_fees, name='manage_fees'),
    path('finance/fees/add/', views.add_fee, name='add_fee'),
    path('finance/fees/<int:fee_id>/edit/', views.edit_fee, name='edit_fee'),
    path('finance/fees/<int:fee_id>/delete/', views.delete_fee, name='delete_fee'),
    path('get-fee/<int:fee_id>/', views.get_fee, name='get_fee'),
    path('finance/payments/<int:student_id>/', views.payment_details, name='payment_details'),
    path('finance/payments/<int:student_id>/update/', views.update_payment_status, name='update_payment_status'),
    path('finance/update-individual-payment/', views.update_individual_payment, name='update_individual_payment'),
    path('finance/bulk-update-payment/', views.bulk_update_payment_status, name='bulk_update_payment_status'),
    
    # Results Management
    path('results/', views.results_dashboard, name='results_dashboard'),
    path('results/export/', views.export_results, name='export_results'),
    path('results/student-results/', views.student_results, name='student_results'),
    path('results/student-lookup/<int:student_id>/', views.student_result_lookup, name='student_result_lookup'),
    path('results/answer-details/<int:result_id>/', views.result_answer_details, name='result_answer_details'),
    path('search-student/', views.search_student, name='search_student'),
    
    # Import/Export Management
    path('import-export/', views.import_export_dashboard, name='import_export_dashboard'),
    path('import-export/import/<str:data_type>/', views.import_data, name='import_data'),
    path('import-export/export/<str:data_type>/', views.export_data, name='export_data'),
    path('import-export/logs/', views.import_export_logs, name='import_export_logs'),
    path('import-export/log/<int:log_id>/', views.import_export_log_detail, name='import_export_log_detail'),
    
    # Timetable Management
    path('timetable/', views.timetable_dashboard, name='timetable_dashboard'),
    path('timetable/create/', views.create_timetable, name='create_timetable'),
    path('timetable/<int:timetable_id>/', views.timetable_detail, name='timetable_detail'),
    path('timetable/<int:timetable_id>/edit/', views.edit_timetable, name='edit_timetable'),
    path('timetable/<int:timetable_id>/delete/', views.delete_timetable, name='delete_timetable'),
    path('timetable/<int:timetable_id>/toggle-status/', views.toggle_timetable_status, name='toggle_timetable_status'),
    path('timetable/<int:timetable_id>/add-entry/', views.add_timetable_entry, name='add_timetable_entry'),
    path('timetable/entry/<int:entry_id>/edit/', views.edit_timetable_entry, name='edit_timetable_entry'),
    path('timetable/entry/<int:entry_id>/delete/', views.delete_timetable_entry, name='delete_timetable_entry'),
    path('timetable/entry/<int:entry_id>/toggle-availability/', views.toggle_entry_availability, name='toggle_entry_availability'),
    
    # Configuration
    path('configurations/', views.configurations, name='configurations'),
    path('configurations/update/', views.update_configuration, name='update_configuration'),
    path('configurations/update-current-session/', views.update_current_session, name='update_current_session'),
    path('configurations/add-past-session/', views.add_past_session, name='add_past_session'),
    path('configurations/delete-session/<int:session_id>/', views.delete_session, name='delete_session'),
    path('configurations/add-payment-config/', views.add_payment_config, name='add_payment_config'),
    path('configurations/delete-payment-config/<int:config_id>/', views.delete_payment_config, name='delete_payment_config'),
    path('get-payment-config/<int:config_id>/', views.get_payment_config, name='get_payment_config'),
    path('update-payment-config/', views.update_payment_config, name='update_payment_config'),
    path('configurations/sessions/', views.manage_sessions, name='manage_sessions'),
    path('configurations/terms/', views.manage_terms, name='manage_terms'),
    path('get-session-terms/<int:session_id>/', views.get_session_terms, name='get_session_terms'),
    path('get-term-details/<int:term_id>/', views.get_term_details, name='get_term_details'),
    path('manage-session-terms/', views.manage_session_terms, name='manage_session_terms'),
    
    # Settings
    path('settings/', views.settings_dashboard, name='settings_dashboard'),
    
    # Exam Control (START)
    path('start/', views.exam_control, name='exam_control'),
    path('start/toggle-availability/', views.toggle_assessment_availability, name='toggle_assessment_availability'),
    path('start/control-assessment/', views.control_assessment, name='control_assessment'),
    path('start/connected-devices/', views.connected_devices, name='connected_devices'),
    path('devices/<int:device_id>/disconnect/', views.disconnect_device, name='disconnect_device'),
    path('devices/bulk-disconnect/', views.bulk_disconnect_devices, name='bulk_disconnect_devices'),
    
    # Timetable Management
    path('timetable/', views.timetable_list, name='timetable_list'),
    path('timetable/add/', views.add_timetable, name='add_timetable'),
    path('timetable/<int:timetable_id>/', views.timetable_detail, name='timetable_detail'),
    path('timetable/<int:timetable_id>/add-entry/', views.add_timetable_entry, name='add_timetable_entry'),
    path('timetable/entry/<int:entry_id>/edit/', views.edit_timetable_entry, name='edit_timetable_entry'),
    path('timetable/entry/<int:entry_id>/delete/', views.delete_timetable_entry, name='delete_timetable_entry'),
    path('timetable/<int:timetable_id>/toggle-status/', views.toggle_timetable_status, name='toggle_timetable_status'),
    
    # AJAX endpoints
    path('ajax/get-subjects/', views.get_subjects_by_class, name='get_subjects_by_class'),
    path('ajax/get-class-subjects/<int:class_id>/', views.get_class_subjects, name='get_class_subjects'),
    path('ajax/search-students/', views.search_students, name='search_students'),
    path('ajax/get-student-details/', views.get_student_details, name='get_student_details'),
    path('ajax/check-exam-status/', views.check_exam_status, name='check_exam_status'),
    path('ajax/check-subject-code/', views.ajax_check_subject_code, name='ajax_check_subject_code'),
    path('ajax/search-subject/', views.ajax_search_subject, name='ajax_search_subject'),
    
    # Export Functions
    path('export/students/', views.export_students, name='export_students'),
    path('export/subjects/', views.export_subjects, name='export_subjects'),
    path('export/classes/', views.export_classes, name='export_classes'),
    path('export/payments/', views.export_payments, name='export_payments'),
]