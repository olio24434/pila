#!/usr/bin/env python
"""
Script to show the populated test data in the Django education management system.
Run this after running: python manage.py populate_test_data --clear
"""

import os
import sys
import django

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'edumanageng.settings')
django.setup()

from core.models import (
    SystemConfiguration, AcademicSession, Term, Class, Subject, Student,
    Fee, PaymentConfiguration, Exam, Test, Question, Result
)

def show_data_summary():
    """Show summary of populated data"""
    print("=" * 60)
    print("EDUCATION MANAGEMENT SYSTEM - POPULATED TEST DATA SUMMARY")
    print("=" * 60)
    
    # System Configuration
    config = SystemConfiguration.objects.first()
    if config:
        print(f"\n🏫 SCHOOL: {config.school_name}")
        print(f"   School Code: {config.school_code}")
        print(f"   Currency: {config.currency_symbol}")
    
    # Academic Sessions
    sessions = AcademicSession.objects.all()
    print(f"\n📅 ACADEMIC SESSIONS ({sessions.count()}):")
    for session in sessions:
        status = "✅ ACTIVE" if session.is_active else "⏸️  INACTIVE"
        print(f"   • {session.name} ({session.start_date} to {session.end_date}) {status}")
    
    # Terms
    terms = Term.objects.all()
    print(f"\n📆 TERMS ({terms.count()}):")
    for session in sessions:
        session_terms = terms.filter(session=session)
        print(f"   {session.name}:")
        for term in session_terms:
            status = "✅" if term.is_active else "⏸️"
            print(f"     • {term.get_name_display()} {status}")
    
    # Classes
    classes = Class.objects.all()
    print(f"\n🎓 CLASSES ({classes.count()}):")
    for cls in classes:
        student_count = cls.students.count()
        print(f"   • {cls.get_name_display()} ({student_count} students)")
    
    # Subjects
    subjects = Subject.objects.all()
    print(f"\n📚 SUBJECTS ({subjects.count()}):")
    for subject in subjects:
        print(f"   • {subject.code} - {subject.name} (Class: {subject.class_offering.get_name_display()})")
    
    # Students
    students = Student.objects.all()
    print(f"\n👥 STUDENTS ({students.count()}):")
    for student in students[:10]:  # Show first 10
        print(f"   • {student.student_id} - {student.name} (Class: {student.current_class.get_name_display()})")
    if students.count() > 10:
        print(f"   ... and {students.count() - 10} more students")
    
    # Fees
    fees = Fee.objects.all()
    print(f"\n💰 FEES ({fees.count()}):")
    for fee in fees:
        print(f"   • {fee.name}: {fee.amount}")
    
    # Payment Configurations
    payment_configs = PaymentConfiguration.objects.all()
    print(f"\n💳 PAYMENT CONFIGURATIONS ({payment_configs.count()}):")
    for config in payment_configs[:5]:  # Show first 5
        fee_count = config.fees.count()
        print(f"   • {config.session.name} - {config.term.get_name_display()} ({fee_count} fees)")
    if payment_configs.count() > 5:
        print(f"   ... and {payment_configs.count() - 5} more configurations")
    
    # Exams
    exams = Exam.objects.all()
    print(f"\n📝 EXAMS ({exams.count()}):")
    for exam in exams:
        status = "✅ Available" if exam.is_available else "❌ Not Available"
        question_count = exam.question_set.count()
        print(f"   • {exam.name} ({exam.duration_minutes}min, {question_count} questions) {status}")
    
    # Tests
    tests = Test.objects.all()
    print(f"\n📋 TESTS ({tests.count()}):")
    for test in tests:
        status = "✅ Available" if test.is_available else "❌ Not Available"
        question_count = test.question_set.count()
        print(f"   • {test.name} ({test.duration_minutes}min, {question_count} questions) {status}")
    
    # Questions
    questions = Question.objects.all()
    print(f"\n❓ QUESTIONS ({questions.count()}):")
    exam_questions = questions.filter(assessment_type='EXAM').count()
    test_questions = questions.filter(assessment_type='TEST').count()
    print(f"   • Exam Questions: {exam_questions}")
    print(f"   • Test Questions: {test_questions}")
    
    # Results
    results = Result.objects.all()
    print(f"\n📊 RESULTS ({results.count()}):")
    exam_results = results.filter(assessment_type='exam').count()
    test_results = results.filter(assessment_type='test').count()
    print(f"   • Exam Results: {exam_results}")
    print(f"   • Test Results: {test_results}")
    
    print("\n" + "=" * 60)
    print("✅ DATA POPULATION COMPLETED SUCCESSFULLY!")
    print("=" * 60)
    
    print("\n🚀 NEXT STEPS:")
    print("1. Start the Django server: python manage.py runserver 0.0.0.0:8000")
    print("2. Access admin panel: http://localhost:8000/admin/")
    print("3. Login with superuser credentials")
    print("4. Test all the fixed features and new functionality")
    
    print("\n📋 STUDENT LOGIN CREDENTIALS:")
    print("   Student IDs: STU2001 to STU2020")
    print("   Passwords: student001 to student020")
    
    print("\n🔧 MANAGEMENT COMMANDS:")
    print("   • Populate data: python manage.py populate_test_data --clear")
    print("   • Show data: python show_populated_data.py")

if __name__ == "__main__":
    show_data_summary()