import json
import csv
import random
from datetime import datetime, timedelta
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator
from django.db.models import Q, Count, Sum
from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError
from .models import (
    SystemConfiguration, Class, Subject, Staff, Student, Fee, Payment, Result, StudentFeePayment,
    Exam, Test, Quiz, Question, ExamAttempt, TestAttempt, QuizAttempt, AcademicSession, StudentAnswer, Term, ConnectedDevice,
    PaymentConfiguration, ImportExportLog, Timetable, TimetableEntry
)
from .utils import DocumentParser, get_device_info, calculate_analytics


def update_device_status(request, status, student=None, exam=None, test=None, progress=0):
    """Update device status for tracking"""
    try:
        device_info = get_device_info(request)
        device, created = ConnectedDevice.objects.get_or_create(
            ip_address=device_info['ip_address'],
            defaults={
                'device_name': device_info['device_name'],
                'user_agent': device_info['user_agent'],
                'status': status,
                'is_active': True
            }
        )
        
        if not created:
            device.status = status
            device.current_student = student
            device.current_exam = exam
            device.current_test = test
            device.progress_percentage = progress
            device.last_activity = timezone.now()
            device.is_active = True
            
            # Increment completed count when exam/test is completed
            if status == 'exam_completed':
                device.completed_count += 1
                # Reset for next exam
                device.current_exam = None
                device.current_test = None
                device.progress_percentage = 0
                device.status = 'logged_in'  # Back to logged in state
            
            device.save()
            
    except Exception as e:
        print(f"Error updating device status: {e}")


def disconnect_device_session(device_id):
    """Disconnect a device and clear its session"""
    try:
        device = ConnectedDevice.objects.get(id=device_id)
        device.is_active = False
        device.status = 'disconnected'
        device.current_student = None
        device.current_exam = None
        device.current_test = None
        device.progress_percentage = 0
        device.save()
        return True
    except ConnectedDevice.DoesNotExist:
        return False


def is_admin(user):
    """Check if user is admin/superuser"""
    return user.is_authenticated and user.is_superuser


def is_staff_member(user):
    """Check if user is staff member"""
    return user.is_authenticated and hasattr(user, 'staff')


# ============================================================================
# STUDENT CBT PORTAL VIEWS
# ============================================================================

def student_portal(request):
    """Main student portal showing available assessments"""
    # Track connected device
    device_info = get_device_info(request)
    device, created = ConnectedDevice.objects.get_or_create(
        ip_address=device_info['ip_address'],
        defaults={
            'device_name': f"{device_info['device_type']} Device",
            'user_agent': device_info['user_agent']
        }
    )
    if not created:
        device.last_activity = timezone.now()
        device.is_active = True
        device.save()
    
    # Get system configuration
    config = SystemConfiguration.objects.first()
    if not config:
        config = SystemConfiguration.objects.create()
    
    # Get available assessments
    available_exams = Exam.objects.filter(is_available=True).order_by('-created_at')
    available_tests = Test.objects.filter(is_available=True).order_by('-created_at')
    available_quizzes = Quiz.objects.filter(is_available=True).order_by('-created_at')
    
    context = {
        'config': config,
        'available_exams': available_exams,
        'available_tests': available_tests,
        'available_quizzes': available_quizzes,
    }
    return render(request, 'core/student/portal.html', context)


def exam_login(request, exam_id):
    """Student login for specific exam"""
    exam = get_object_or_404(Exam, id=exam_id, is_available=True)
    
    if request.method == 'POST':
        candidate_number = request.POST.get('candidate_number')
        password = request.POST.get('password')
        
        try:
            student = Student.objects.get(
                student_id=candidate_number,
                password=password,
                is_active=True
            )
            
            # Check if student is assigned to this subject
            if not student.subjects.filter(id=exam.subject.id).exists():
                messages.error(request, 'You are not assigned to this subject.')
                return render(request, 'core/student/login.html', {'assessment': exam, 'type': 'exam'})
            
            # Check if student has already taken this exam
            if ExamAttempt.objects.filter(student=student, exam=exam).exists():
                messages.error(request, 'You have already taken this exam.')
                return render(request, 'core/student/login.html', {'assessment': exam, 'type': 'exam'})
            
            # Check connection limits
            config = SystemConfiguration.objects.first()
            if config:
                active_connections = ConnectedDevice.objects.filter(is_active=True).count()
                if active_connections >= config.max_pc_connections:
                    messages.error(request, f'Maximum number of connections ({config.max_pc_connections}) reached. Please try again later.')
                    return render(request, 'core/student/login.html', {'assessment': exam, 'type': 'exam'})
            
            # Store student info in session
            request.session['student_id'] = student.id
            request.session['assessment_type'] = 'exam'
            request.session['assessment_id'] = exam.id
            
            # Update device status to logged in
            update_device_status(request, 'logged_in', student=student, exam=exam)
            
            return redirect('core:exam_dashboard', exam_id=exam.id)
            
        except Student.DoesNotExist:
            messages.error(request, 'Invalid candidate number or password.')
    
    return render(request, 'core/student/login.html', {'assessment': exam, 'type': 'exam'})


def test_login(request, test_id):
    """Student login for specific test"""
    test = get_object_or_404(Test, id=test_id, is_available=True)
    
    if request.method == 'POST':
        candidate_number = request.POST.get('candidate_number')
        password = request.POST.get('password')
        
        try:
            student = Student.objects.get(
                student_id=candidate_number,
                password=password,
                is_active=True
            )
            
            # Check if student is assigned to this subject
            if not student.subjects.filter(id=test.subject.id).exists():
                messages.error(request, 'You are not assigned to this subject.')
                return render(request, 'core/student/login.html', {'assessment': test, 'type': 'test'})
            
            # Check if student has already taken this test
            if TestAttempt.objects.filter(student=student, test=test).exists():
                messages.error(request, 'You have already taken this test.')
                return render(request, 'core/student/login.html', {'assessment': test, 'type': 'test'})
            
            # Check connection limits
            config = SystemConfiguration.objects.first()
            if config:
                active_connections = ConnectedDevice.objects.filter(is_active=True).count()
                if active_connections >= config.max_pc_connections:
                    messages.error(request, f'Maximum number of connections ({config.max_pc_connections}) reached. Please try again later.')
                    return render(request, 'core/student/login.html', {'assessment': test, 'type': 'test'})
            
            # Store student info in session
            request.session['student_id'] = student.id
            request.session['assessment_type'] = 'test'
            request.session['assessment_id'] = test.id
            
            # Update device status to logged in
            update_device_status(request, 'logged_in', student=student, test=test)
            
            return redirect('core:test_dashboard', test_id=test.id)
            
        except Student.DoesNotExist:
            messages.error(request, 'Invalid candidate number or password.')
    
    return render(request, 'core/student/login.html', {'assessment': test, 'type': 'test'})


def quiz_login(request, quiz_id):
    """Student login for specific quiz"""
    quiz = get_object_or_404(Quiz, id=quiz_id, is_available=True)
    
    if request.method == 'POST':
        candidate_number = request.POST.get('candidate_number')
        password = request.POST.get('password')
        
        try:
            student = Student.objects.get(
                student_id=candidate_number,
                password=password,
                is_active=True
            )
            
            # Check if student is assigned to this subject
            if not student.subjects.filter(id=quiz.subject.id).exists():
                messages.error(request, 'You are not assigned to this subject.')
                return render(request, 'core/student/login.html', {'assessment': quiz, 'type': 'quiz'})
            
            # Check if student has already taken this quiz
            if QuizAttempt.objects.filter(student=student, quiz=quiz).exists():
                messages.error(request, 'You have already taken this quiz.')
                return render(request, 'core/student/login.html', {'assessment': quiz, 'type': 'quiz'})
            
            # Check connection limits
            config = SystemConfiguration.objects.first()
            if config:
                active_connections = ConnectedDevice.objects.filter(is_active=True).count()
                if active_connections >= config.max_pc_connections:
                    messages.error(request, f'Maximum number of connections ({config.max_pc_connections}) reached. Please try again later.')
                    return render(request, 'core/student/login.html', {'assessment': quiz, 'type': 'quiz'})
            
            # Store student info in session
            request.session['student_id'] = student.id
            request.session['assessment_type'] = 'quiz'
            request.session['assessment_id'] = quiz.id
            
            return redirect('core:quiz_dashboard', quiz_id=quiz.id)
            
        except Student.DoesNotExist:
            messages.error(request, 'Invalid candidate number or password.')
    
    return render(request, 'core/student/login.html', {'assessment': quiz, 'type': 'quiz'})


def exam_dashboard(request, exam_id):
    """Pre-exam dashboard showing exam details"""
    if 'student_id' not in request.session:
        return redirect('core:exam_login', exam_id=exam_id)
    
    student = get_object_or_404(Student, id=request.session['student_id'])
    exam = get_object_or_404(Exam, id=exam_id)
    config = SystemConfiguration.objects.first()
    
    context = {
        'student': student,
        'exam': exam,
        'config': config,
        'assessment_type': 'Exam'
    }
    return render(request, 'core/student/dashboard.html', context)


def test_dashboard(request, test_id):
    """Pre-test dashboard showing test details"""
    if 'student_id' not in request.session:
        return redirect('core:test_login', test_id=test_id)
    
    student = get_object_or_404(Student, id=request.session['student_id'])
    test = get_object_or_404(Test, id=test_id)
    config = SystemConfiguration.objects.first()
    
    context = {
        'student': student,
        'test': test,
        'config': config,
        'assessment_type': 'Test'
    }
    return render(request, 'core/student/dashboard.html', context)


def quiz_dashboard(request, quiz_id):
    """Pre-quiz dashboard showing quiz details"""
    if 'student_id' not in request.session:
        return redirect('core:quiz_login', quiz_id=quiz_id)
    
    student = get_object_or_404(Student, id=request.session['student_id'])
    quiz = get_object_or_404(Quiz, id=quiz_id)
    config = SystemConfiguration.objects.first()
    
    context = {
        'student': student,
        'quiz': quiz,
        'config': config,
        'assessment_type': 'Quiz'
    }
    return render(request, 'core/student/dashboard.html', context)


def start_exam(request, exam_id):
    """Start exam and create attempt"""
    if 'student_id' not in request.session:
        return redirect('core:exam_login', exam_id=exam_id)
    
    student = get_object_or_404(Student, id=request.session['student_id'])
    exam = get_object_or_404(Exam, id=exam_id)
    
    # Check if exam is active
    if not exam.is_active:
        messages.error(request, 'This exam is not currently active.')
        return redirect('core:exam_dashboard', exam_id=exam_id)
    
    # Create exam attempt
    attempt, created = ExamAttempt.objects.get_or_create(
        student=student,
        exam=exam,
        defaults={
            'total_questions': exam.total_questions_needed,
            'start_time': timezone.now()
        }
    )
    
    if not created and attempt.is_completed:
        messages.error(request, 'You have already completed this exam.')
        return redirect('core:student_portal')
    
    # Update device status to exam started
    update_device_status(request, 'exam_started', student=student, exam=exam, progress=5)
    
    return redirect('core:take_exam', attempt_id=attempt.id)


def start_test(request, test_id):
    """Start test and create attempt"""
    if 'student_id' not in request.session:
        return redirect('core:test_login', test_id=test_id)
    
    student = get_object_or_404(Student, id=request.session['student_id'])
    test = get_object_or_404(Test, id=test_id)
    
    # Check if test is active
    if not test.is_available:
        messages.error(request, 'This test is not currently active.')
        return redirect('core:test_dashboard', test_id=test_id)
    
    # Create test attempt
    attempt, created = TestAttempt.objects.get_or_create(
        student=student,
        test=test,
        defaults={
            'total_questions': test.total_questions_needed,
            'start_time': timezone.now()
        }
    )
    
    if not created and attempt.is_completed:
        messages.error(request, 'You have already completed this test.')
        return redirect('core:student_portal')
    
    # Update device status to exam started
    update_device_status(request, 'exam_started', student=student, test=test, progress=5)
    
    return redirect('core:take_test', attempt_id=attempt.id)


def start_quiz(request, quiz_id):
    """Start quiz and create attempt"""
    if 'student_id' not in request.session:
        return redirect('core:quiz_login', quiz_id=quiz_id)
    
    student = get_object_or_404(Student, id=request.session['student_id'])
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    # Check if quiz is active
    if not quiz.is_active:
        messages.error(request, 'This quiz is not currently active.')
        return redirect('core:quiz_dashboard', quiz_id=quiz_id)
    
    # Create quiz attempt
    attempt, created = QuizAttempt.objects.get_or_create(
        student=student,
        quiz=quiz,
        defaults={
            'total_questions': quiz.total_questions_needed,
            'start_time': timezone.now()
        }
    )
    
    if not created and attempt.is_completed:
        messages.error(request, 'You have already completed this quiz.')
        return redirect('core:student_portal')
    
    return redirect('core:take_quiz', attempt_id=attempt.id)


def take_exam(request, attempt_id):
    """Live exam interface"""
    attempt = get_object_or_404(ExamAttempt, id=attempt_id)
    
    if 'student_id' not in request.session or request.session['student_id'] != attempt.student.id:
        return redirect('core:student_portal')
    
    if attempt.is_completed:
        messages.info(request, 'You have already completed this exam.')
        return redirect('core:student_portal')
    
    # Get questions for this exam (shuffled)
    all_questions = list(Question.objects.filter(exam=attempt.exam).order_by('question_number'))
    
    # Shuffle and select required number of questions
    if len(all_questions) > attempt.exam.total_questions_needed:
        selected_questions = random.sample(all_questions, attempt.exam.total_questions_needed)
        selected_questions.sort(key=lambda x: x.question_number)
    else:
        selected_questions = all_questions
    
    # Get current question (default to first)
    current_question_num = int(request.GET.get('q', 1))
    if current_question_num < 1 or current_question_num > len(selected_questions):
        current_question_num = 1
    
    current_question = selected_questions[current_question_num - 1]
    
    # Get student's previous answers
    student_answers = {}
    for answer in StudentAnswer.objects.filter(exam_attempt=attempt):
        student_answers[answer.question.id] = {
            'selected_answer': answer.selected_answer,
            'is_marked_for_review': answer.is_marked_for_review
        }
    
    # Calculate time remaining
    elapsed_time = timezone.now() - attempt.start_time
    total_duration = timedelta(minutes=attempt.exam.duration_minutes)
    time_remaining = total_duration - elapsed_time
    
    if time_remaining.total_seconds() <= 0:
        # Time's up, auto-submit
        return redirect('core:submit_assessment')
    
    context = {
        'attempt': attempt,
        'current_question': current_question,
        'current_question_num': current_question_num,
        'total_questions': len(selected_questions),
        'questions': selected_questions,
        'student_answers': student_answers,
        'time_remaining_seconds': int(time_remaining.total_seconds()),
        'assessment_type': 'exam'
    }
    
    return render(request, 'core/student/take_assessment.html', context)


def take_test(request, attempt_id):
    """Live test interface"""
    attempt = get_object_or_404(TestAttempt, id=attempt_id)
    
    if 'student_id' not in request.session or request.session['student_id'] != attempt.student.id:
        return redirect('core:student_portal')
    
    if attempt.is_completed:
        messages.info(request, 'You have already completed this test.')
        return redirect('core:student_portal')
    
    # Get questions for this test (shuffled)
    all_questions = list(Question.objects.filter(test=attempt.test).order_by('question_number'))
    
    # Shuffle and select required number of questions
    if len(all_questions) > attempt.test.total_questions_needed:
        selected_questions = random.sample(all_questions, attempt.test.total_questions_needed)
        selected_questions.sort(key=lambda x: x.question_number)
    else:
        selected_questions = all_questions
    
    # Get current question (default to first)
    current_question_num = int(request.GET.get('q', 1))
    if current_question_num < 1 or current_question_num > len(selected_questions):
        current_question_num = 1
    
    current_question = selected_questions[current_question_num - 1]
    
    # Get student's previous answers
    student_answers = {}
    for answer in StudentAnswer.objects.filter(test_attempt=attempt):
        student_answers[answer.question.id] = {
            'selected_answer': answer.selected_answer,
            'is_marked_for_review': answer.is_marked_for_review
        }
    
    # Calculate time remaining
    elapsed_time = timezone.now() - attempt.start_time
    total_duration = timedelta(minutes=attempt.test.duration_minutes)
    time_remaining = total_duration - elapsed_time
    
    if time_remaining.total_seconds() <= 0:
        # Time's up, auto-submit
        return redirect('core:submit_assessment')
    
    context = {
        'attempt': attempt,
        'current_question': current_question,
        'current_question_num': current_question_num,
        'total_questions': len(selected_questions),
        'questions': selected_questions,
        'student_answers': student_answers,
        'time_remaining_seconds': int(time_remaining.total_seconds()),
        'assessment_type': 'test'
    }
    
    return render(request, 'core/student/take_assessment.html', context)


def take_quiz(request, quiz_id):
    """Live quiz interface"""
    attempt = get_object_or_404(QuizAttempt, id=quiz_id)
    
    if 'student_id' not in request.session or request.session['student_id'] != attempt.student.id:
        return redirect('core:student_portal')
    
    if attempt.is_completed:
        messages.info(request, 'You have already completed this quiz.')
        return redirect('core:student_portal')
    
    # Get questions for this quiz (shuffled)
    all_questions = list(Question.objects.filter(quiz=attempt.quiz).order_by('question_number'))
    
    # Shuffle and select required number of questions
    if len(all_questions) > attempt.quiz.total_questions_needed:
        selected_questions = random.sample(all_questions, attempt.quiz.total_questions_needed)
        selected_questions.sort(key=lambda x: x.question_number)
    else:
        selected_questions = all_questions
    
    # Get current question (default to first)
    current_question_num = int(request.GET.get('q', 1))
    if current_question_num < 1 or current_question_num > len(selected_questions):
        current_question_num = 1
    
    current_question = selected_questions[current_question_num - 1]
    
    # Get student's previous answers
    student_answers = {}
    for answer in StudentAnswer.objects.filter(quiz_attempt=attempt):
        student_answers[answer.question.id] = {
            'selected_answer': answer.selected_answer,
            'is_marked_for_review': answer.is_marked_for_review
        }
    
    # Calculate time remaining
    elapsed_time = timezone.now() - attempt.start_time
    total_duration = timedelta(minutes=attempt.quiz.duration_minutes)
    time_remaining = total_duration - elapsed_time
    
    if time_remaining.total_seconds() <= 0:
        # Time's up, auto-submit
        return redirect('core:submit_assessment')
    
    context = {
        'attempt': attempt,
        'current_question': current_question,
        'current_question_num': current_question_num,
        'total_questions': len(selected_questions),
        'questions': selected_questions,
        'student_answers': student_answers,
        'time_remaining_seconds': int(time_remaining.total_seconds()),
        'assessment_type': 'quiz'
    }
    
    return render(request, 'core/student/take_assessment.html', context)


@csrf_exempt
@require_POST
def submit_answer(request):
    """Submit answer for a question via AJAX"""
    if 'student_id' not in request.session:
        return JsonResponse({'success': False, 'error': 'Not authenticated'})
    
    try:
        data = json.loads(request.body)
        question_id = data.get('question_id')
        selected_answer = data.get('selected_answer')
        is_marked_for_review = data.get('is_marked_for_review', False)
        assessment_type = data.get('assessment_type')
        attempt_id = data.get('attempt_id')
        
        question = get_object_or_404(Question, id=question_id)
        
        # Get the appropriate attempt
        if assessment_type == 'exam':
            attempt = get_object_or_404(ExamAttempt, id=attempt_id)
            student_answer, created = StudentAnswer.objects.get_or_create(
                exam_attempt=attempt,
                question=question,
                defaults={
                    'assessment_type': 'EXAM',
                    'selected_answer': selected_answer,
                    'is_marked_for_review': is_marked_for_review
                }
            )
        elif assessment_type == 'test':
            attempt = get_object_or_404(TestAttempt, id=attempt_id)
            student_answer, created = StudentAnswer.objects.get_or_create(
                test_attempt=attempt,
                question=question,
                defaults={
                    'assessment_type': 'TEST',
                    'selected_answer': selected_answer,
                    'is_marked_for_review': is_marked_for_review
                }
            )
        elif assessment_type == 'quiz':
            attempt = get_object_or_404(QuizAttempt, id=attempt_id)
            student_answer, created = StudentAnswer.objects.get_or_create(
                quiz_attempt=attempt,
                question=question,
                defaults={
                    'assessment_type': 'QUIZ',
                    'selected_answer': selected_answer,
                    'is_marked_for_review': is_marked_for_review
                }
            )
        
        if not created:
            student_answer.selected_answer = selected_answer
            student_answer.is_marked_for_review = is_marked_for_review
            student_answer.save()
        
        return JsonResponse({'success': True})
        
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})


@csrf_exempt
@require_POST
def submit_assessment(request):
    """Submit entire assessment"""
    if 'student_id' not in request.session:
        return redirect('core:student_portal')
    
    assessment_type = request.session.get('assessment_type')
    assessment_id = request.session.get('assessment_id')
    student_id = request.session.get('student_id')
    
    student = get_object_or_404(Student, id=student_id)
    
    if assessment_type == 'exam':
        exam = get_object_or_404(Exam, id=assessment_id)
        attempt = get_object_or_404(ExamAttempt, student=student, exam=exam)
        
        # Calculate score
        correct_answers = StudentAnswer.objects.filter(
            exam_attempt=attempt,
            is_correct=True
        ).count()
        
        attempt.correct_answers = correct_answers
        attempt.end_time = timezone.now()
        attempt.is_completed = True
        attempt.calculate_score()
        
    elif assessment_type == 'test':
        test = get_object_or_404(Test, id=assessment_id)
        attempt = get_object_or_404(TestAttempt, student=student, test=test)
        
        # Calculate score
        correct_answers = StudentAnswer.objects.filter(
            test_attempt=attempt,
            is_correct=True
        ).count()
        
        attempt.correct_answers = correct_answers
        attempt.end_time = timezone.now()
        attempt.is_completed = True
        attempt.calculate_score()
        
    elif assessment_type == 'quiz':
        quiz = get_object_or_404(Quiz, id=assessment_id)
        attempt = get_object_or_404(QuizAttempt, student=student, quiz=quiz)
        
        # Calculate score
        correct_answers = StudentAnswer.objects.filter(
            quiz_attempt=attempt,
            is_correct=True
        ).count()
        
        attempt.correct_answers = correct_answers
        attempt.end_time = timezone.now()
        attempt.is_completed = True
        attempt.calculate_score()
    
    # Update device status to completed
    update_device_status(request, 'exam_completed', student=student, progress=100)

    # Clear session
    request.session.flush()
    
    messages.success(request, f'Your {assessment_type} has been submitted successfully!')
    return redirect('core:student_portal')


def student_logout(request):
    """Student logout"""
    # Update device status to disconnected
    update_device_status(request, 'disconnected')
    
    request.session.flush()
    return redirect('core:student_portal')


# ============================================================================
# STAFF VIEWS
# ============================================================================

def staff_login(request):
    """Staff login page"""
    if request.method == 'POST':
        registration_id = request.POST.get('registration_id')
        password = request.POST.get('password')
        
        try:
            staff = Staff.objects.get(registration_id=registration_id, is_active=True)
            user = authenticate(request, username=staff.user.username, password=password)
            
            if user:
                login(request, user)
                return redirect('core:staff_dashboard')
            else:
                messages.error(request, 'Invalid credentials.')
                
        except Staff.DoesNotExist:
            messages.error(request, 'Invalid registration ID.')
    
    context = {
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/staff/login.html', context)


@login_required
@user_passes_test(is_staff_member)
def staff_dashboard(request):
    """Staff dashboard"""
    if not hasattr(request.user, 'staff'):
        return redirect('core:staff_login')
    
    staff = request.user.staff
    
    stats = {
        'total_students': Student.objects.filter(is_active=True).count(),
        'total_subjects': Subject.objects.filter(is_active=True).count(),
        'active_assessments': Exam.objects.filter(is_available=True).count() + Test.objects.filter(is_available=True).count(),
        'recent_results': 0,  # Implement based on your needs
    }
    
    # Mock recent activities
    recent_activities = [
        {
            'title': 'System Login',
            'description': 'Logged into staff portal',
            'timestamp': timezone.now(),
        }
    ]
    
    context = {
        'staff': staff,
        'stats': stats,
        'recent_activities': recent_activities,
        'config': SystemConfiguration.objects.first(),
        'current_date': timezone.now(),
    }
    
    return render(request, 'core/staff/dashboard.html', context)


def staff_logout(request):
    """Staff logout"""
    logout(request)
    return redirect('core:staff_login')


# ============================================================================
# ADMIN VIEWS
# ============================================================================

def admin_login(request):
    """Admin login page"""
    if request.user.is_authenticated and request.user.is_superuser:
        return redirect('core:admin_dashboard')
    
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        
        user = authenticate(request, username=username, password=password)
        if user and user.is_superuser:
            login(request, user)
            return redirect('core:admin_dashboard')
        else:
            messages.error(request, 'Invalid credentials or insufficient permissions.')
    
    return render(request, 'core/admin/admin_login.html')


def admin_logout(request):
    """Admin logout"""
    logout(request)
    messages.success(request, 'You have been logged out successfully.')
    return redirect('core:admin_login')


@login_required
@user_passes_test(is_admin)
def admin_dashboard(request):
    """Admin dashboard with analytics"""
    if not request.user.is_authenticated or not request.user.is_superuser:
        return redirect('core:admin_login')
    
    config = SystemConfiguration.objects.first()
    if not config:
        config = SystemConfiguration.objects.create()
    
    # Get basic counts
    total_students = Student.objects.filter(is_active=True).count()
    inactive_students = Student.objects.filter(is_active=False).count()
    total_subjects = Subject.objects.filter(is_active=True).count()
    total_exams = Exam.objects.count()
    total_tests = Test.objects.count()
    total_quizzes = Quiz.objects.count()
    
    # Get all classes for the modals
    classes = Class.objects.filter(is_active=True).order_by('name')
    subjects = Subject.objects.filter(is_active=True).order_by('name')
    
    # Get current session (manually set)
    current_session = AcademicSession.objects.filter(is_current=True).first()
    
    # AUTO-DETECT current term based on current date
    current_term = None
    if current_session:
        today = timezone.now().date()
        
        # Get all terms for the current session and find which one matches today's date
        terms = Term.objects.filter(session=current_session, is_active=True).order_by('start_date')
        
        for term in terms:
            if term.start_date <= today <= term.end_date:
                current_term = term
                break
        
        # If no term matches today's date, get the upcoming term or the most recent past term
        if not current_term:
            # Get upcoming term (starts in the future)
            upcoming_term = terms.filter(start_date__gt=today).order_by('start_date').first()
            if upcoming_term:
                current_term = upcoming_term
            else:
                # Get most recent past term
                past_term = terms.filter(end_date__lt=today).order_by('-end_date').first()
                if past_term:
                    current_term = past_term
                else:
                    # Fallback to first term if no other logic works
                    current_term = terms.first()
    
    # Get analytics
    analytics = calculate_analytics()
    
    context = {
        'config': config,
        'total_students': total_students,
        'inactive_students': inactive_students,
        'total_subjects': total_subjects,
        'total_exams': total_exams,
        'total_tests': total_tests,
        'total_quizzes': total_quizzes,
        'classes': classes,
        'subjects': subjects,
        'analytics': analytics,
        'current_session': current_session,
        'current_term': current_term,  # This is now auto-detected
    }
    return render(request, 'core/admin/dashboard.html', context)
    

# Placeholder views for other admin functions
@login_required
@user_passes_test(is_admin)
def students_list(request):
    """Students management page"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    # Get sorting parameter
    sort_by = request.GET.get('sort', 'name')
    if sort_by not in ['name', 'student_id', 'date_admitted']:
        sort_by = 'name'
    
    # Get all students with sorting
    students = Student.objects.all().order_by(sort_by)
    
    # Apply search filter
    search = request.GET.get('search')
    if search:
        students = students.filter(
            Q(name__icontains=search) | Q(student_id__icontains=search)
        )
    
    # Apply class filter
    class_filter = request.GET.get('class')
    if class_filter:
        students = students.filter(current_class__name=class_filter)
    
    # Configurable pagination
    per_page = request.GET.get('per_page', '50')
    if per_page == 'all':
        per_page = students.count()
    else:
        try:
            per_page = int(per_page)
            if per_page not in [50, 100, 200, 500, 1000, 5000]:
                per_page = 50
        except (ValueError, TypeError):
            per_page = 50
    
    paginator = Paginator(students, per_page)
    page_number = request.GET.get('page')
    students_page = paginator.get_page(page_number)
    
    # Get statistics
    stats = {
        'enrolled_count': Student.objects.filter(is_active=True).count(),
        'inactive_count': Student.objects.filter(is_active=False).count(),
    }
    
    context = {
        'students': students_page,
        'classes': Class.objects.filter(is_active=True),
        'stats': stats,
        'config': SystemConfiguration.objects.first(),
        'per_page_options': [50, 100, 200, 500, 1000, 5000, 'all'],
        'current_per_page': request.GET.get('per_page', '50'),
        'search_query': search,
        'class_filter': class_filter,
        'sort_by': sort_by,
    }
    
    return render(request, 'core/admin/students_list.html', context)


@login_required
@user_passes_test(is_admin)
def add_student(request):
    """Add new student"""
    if request.method == 'POST':
        try:
            name = request.POST.get('name')
            date_admitted = request.POST.get('date_admitted')
            class_admitted_to_id = request.POST.get('class_admitted_to')
            current_class_id = request.POST.get('current_class')
            profile_picture = request.FILES.get('profile_picture')
            
            # Validate required fields
            if not all([name, date_admitted, class_admitted_to_id, current_class_id]):
                messages.error(request, 'All fields are required.')
                return redirect('core:students_list')
            
            # Get class objects
            class_admitted_to = get_object_or_404(Class, id=class_admitted_to_id)
            current_class = get_object_or_404(Class, id=current_class_id)
            
            # Create student
            student = Student.objects.create(
                name=name,
                date_admitted=date_admitted,
                class_admitted_to=class_admitted_to,
                current_class=current_class,
                profile_picture=profile_picture,
                is_active=True
            )
            
            # Auto-assign subjects for current class
            class_subjects = Subject.objects.filter(class_offering=current_class, is_active=True)
            student.subjects.set(class_subjects)
            
            messages.success(request, f'Student {name} created successfully with ID: {student.student_id}')
            
        except Exception as e:
            messages.error(request, f'Error creating student: {str(e)}')
    
    return redirect('core:students_list')


@login_required
@user_passes_test(is_admin)
def student_detail(request, student_id):
    """Student detail/preview page"""
    student = get_object_or_404(Student, id=student_id)
    
    # Get student's subjects
    enrolled_subjects = student.subjects.filter(is_active=True).order_by('name')
    
    # Get student's exam attempts
    exam_attempts = ExamAttempt.objects.filter(
        student=student, 
        is_completed=True
    ).select_related('exam', 'exam__subject').order_by('-end_time')[:10]
    
    # Get student statistics
    total_subjects = enrolled_subjects.count()
    total_exams_taken = exam_attempts.count()
    average_score = exam_attempts.aggregate(avg_score=models.Avg('score'))['avg_score'] or 0
    
    # Get payment status
    payments = Payment.objects.filter(student=student).order_by('-created_at')[:5]
    
    context = {
        'student': student,
        'enrolled_subjects': enrolled_subjects,
        'exam_attempts': exam_attempts,
        'total_subjects': total_subjects,
        'total_exams_taken': total_exams_taken,
        'average_score': round(average_score, 2),
        'payments': payments,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/student_detail.html', context)


@login_required
@user_passes_test(is_admin)
def update_student(request, student_id):
    """Update student"""
    student = get_object_or_404(Student, student_id=student_id)
    
    if request.method == 'POST':
        try:
            student.name = request.POST.get('name', student.name)
            student.email = request.POST.get('email', student.email)
            student.phone = request.POST.get('phone', student.phone)
            student.address = request.POST.get('address', student.address)
            student.date_of_birth = request.POST.get('date_of_birth', student.date_of_birth)
            student.gender = request.POST.get('gender', student.gender)
            
            # Update class if provided
            class_id = request.POST.get('current_class')
            if class_id:
                new_class = get_object_or_404(Class, id=class_id)
                student.current_class = new_class
            
            student.save()
            messages.success(request, f'Student "{student.name}" updated successfully!')
            
        except Exception as e:
            messages.error(request, f'Error updating student: {str(e)}')
        
        return redirect('core:student_detail', student_id=student.id)
    
    # GET request - show edit form
    classes = Class.objects.filter(is_active=True).order_by('name')
    context = {
        'student': student,
        'classes': classes,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/update_student.html', context)


@login_required
@user_passes_test(is_admin)
def activate_student(request, student_id):
    """Activate a student"""
    student = get_object_or_404(Student, student_id=student_id)

    if request.method == 'POST':
        try:
            student.is_active = True
            student.deactivation_reason = None  # Clear deactivation reason
            student.save()
            
            # Return JSON response for AJAX calls
            if request.headers.get('Content-Type') == 'application/json' or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'success': True,
                    'message': f'Student "{student.name}" activated successfully!'
                })
            
            messages.success(request, f'Student "{student.name}" activated successfully!')
            return redirect('core:students_list')
            
        except Exception as e:
            # Return JSON error response for AJAX calls
            if request.headers.get('Content-Type') == 'application/json' or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'success': False,
                    'message': f'Error activating student: {str(e)}'
                })
            
            messages.error(request, f'Error activating student: {str(e)}')
            return redirect('core:students_list')
    
    return redirect('core:students_list')
    
    
    

@login_required
@user_passes_test(is_admin)
def deactivate_student(request, student_id):
    """Deactivate student"""
    student = get_object_or_404(Student, student_id=student_id)

    if request.method == 'POST':
        try:
            student.is_active = False
            student.deactivation_reason = request.POST.get('reason', '')
            student.save()
            
            # Return JSON response for AJAX calls
            if request.headers.get('Content-Type') == 'application/json' or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'success': True,
                    'message': f'Student "{student.name}" deactivated successfully!'
                })
            
            messages.success(request, f'Student "{student.name}" deactivated successfully!')
            return redirect('core:students_list')
            
        except Exception as e:
            # Return JSON error response for AJAX calls
            if request.headers.get('Content-Type') == 'application/json' or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'success': False,
                    'message': f'Error deactivating student: {str(e)}'
                })
            
            messages.error(request, f'Error updating student status: {str(e)}')
            return redirect('core:students_list')

    context = {
        'student': student,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/deactivate_student.html', context)


@login_required
@user_passes_test(is_admin)
def export_student_data(request, student_id):
    """Export individual student data"""
    student = get_object_or_404(Student, id=student_id)
    
    # Create CSV response
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="{student.student_id}_data.csv"'
    
    writer = csv.writer(response)
    
    # Write student basic information
    writer.writerow(['Student Data Export'])
    writer.writerow(['Generated on:', timezone.now().strftime('%Y-%m-%d %H:%M:%S')])
    writer.writerow([])
    
    # Personal Information
    writer.writerow(['PERSONAL INFORMATION'])
    writer.writerow(['Full Name:', student.name])
    writer.writerow(['Student ID:', student.student_id])
    writer.writerow(['Email:', student.email or 'Not provided'])
    writer.writerow(['Phone:', student.phone or 'Not provided'])
    writer.writerow(['Date of Birth:', student.date_of_birth.strftime('%Y-%m-%d') if student.date_of_birth else 'Not provided'])
    writer.writerow(['Gender:', student.get_gender_display() if student.gender else 'Not specified'])
    writer.writerow(['Address:', student.address or 'Not provided'])
    writer.writerow([])
    
    # Academic Information
    writer.writerow(['ACADEMIC INFORMATION'])
    writer.writerow(['Current Class:', student.current_class.name])
    writer.writerow(['Status:', 'Active' if student.is_active else 'Inactive'])
    writer.writerow(['Enrolled Date:', student.created_at.strftime('%Y-%m-%d')])
    writer.writerow([])
    
    # Enrolled Subjects
    writer.writerow(['ENROLLED SUBJECTS'])
    writer.writerow(['Subject Code', 'Subject Name', 'Class', 'Status'])
    for subject in student.subjects.all():
        writer.writerow([
            subject.code,
            subject.name,
            subject.class_offering.name,
            'Active' if subject.is_active else 'Inactive'
        ])
    writer.writerow([])
    
    # Exam Results
    writer.writerow(['EXAM RESULTS'])
    writer.writerow(['Exam Name', 'Subject', 'Score (%)', 'Grade', 'Date', 'Duration (min)'])
    exam_attempts = ExamAttempt.objects.filter(
        student=student, 
        is_completed=True
    ).select_related('exam', 'exam__subject').order_by('-end_time')
    
    for attempt in exam_attempts:
        writer.writerow([
            attempt.exam.name,
            attempt.exam.subject.name,
            attempt.score,
            attempt.get_grade(),
            attempt.end_time.strftime('%Y-%m-%d %H:%M'),
            attempt.time_taken
        ])
    writer.writerow([])
    
    # Payment Information
    writer.writerow(['PAYMENT INFORMATION'])
    writer.writerow(['Fee Type', 'Amount', 'Status', 'Date'])
    payments = Payment.objects.filter(student=student).order_by('-created_at')
    
    for payment in payments:
        writer.writerow([
            payment.fee_type.name,
            f"₦{payment.amount}",
            'Paid' if payment.is_paid else 'Unpaid',
            payment.created_at.strftime('%Y-%m-%d')
        ])
    
    return response


@login_required
@user_passes_test(is_admin)
def edit_student_special(request, student_id):
    """Special edit student with advanced interface"""
    student = get_object_or_404(Student, id=student_id)
    
    if request.method == 'POST':
        try:
            student.name = request.POST.get('name', student.name)
            student.email = request.POST.get('email', student.email)
            student.phone = request.POST.get('phone', student.phone)
            student.address = request.POST.get('address', student.address)
            student.date_of_birth = request.POST.get('date_of_birth', student.date_of_birth)
            student.gender = request.POST.get('gender', student.gender)

            # Update class if provided
            class_id = request.POST.get('current_class')
            if class_id:
                new_class = get_object_or_404(Class, id=class_id)
                student.current_class = new_class

            student.save()
            messages.success(request, f'Student "{student.name}" updated successfully using special editor!')

        except Exception as e:
            messages.error(request, f'Error updating student: {str(e)}')

        return redirect('core:student_detail', student_id=student.id)

    # --- Precompute all counts safely ---
    completed_exams_count = student.examattempt_set.filter(is_completed=True).count() if hasattr(student, 'examattempt_set') else 0
    paid_payments_count = student.payment_set.filter(is_paid=True).count() if hasattr(student, 'payment_set') else 0
    active_subjects_count = student.subjects.filter(is_active=True).count() if hasattr(student, 'subjects') else 0
    total_results_count = student.result_set.count() if hasattr(student, 'result_set') else 0

    classes = Class.objects.filter(is_active=True).order_by('name')
    has_subjects = student.subjects.exists()

    context = {
        'student': student,
        'classes': classes,
        'config': SystemConfiguration.objects.first(),
        'completed_exams_count': completed_exams_count,
        'paid_payments_count': paid_payments_count,
        'active_subjects_count': active_subjects_count,
        'total_results_count': total_results_count,
        "has_subjects": has_subjects,
        
    }
    return render(request, 'core/admin/student_edit_special.html', context)

@login_required
@user_passes_test(is_admin)
def assign_student_subject(request, student_id):
    """Assign subject to student"""
    student = get_object_or_404(Student, id=student_id)
    
    if request.method == 'POST':
        try:
            subject_ids = request.POST.getlist('subject_ids')
            
            if not subject_ids:
                messages.error(request, 'Please select at least one subject.')
                return redirect('core:student_detail', student_id=student.id)
            
            subjects = Subject.objects.filter(id__in=subject_ids, is_active=True)
            
            # Add subjects to student
            for subject in subjects:
                if not student.subjects.filter(id=subject.id).exists():
                    student.subjects.add(subject)
            
            messages.success(request, f'{subjects.count()} subject(s) assigned to {student.name} successfully!')
            
        except Exception as e:
            messages.error(request, f'Error assigning subjects: {str(e)}')
        
        return redirect('core:student_detail', student_id=student.id)
    
    # GET request - show assignment form
    available_subjects = Subject.objects.filter(is_active=True).exclude(
        enrolled_students=student
    ).order_by('name')
    
    context = {
        'student': student,
        'available_subjects': available_subjects,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/assign_student_subject.html', context)


@login_required
@user_passes_test(is_admin)
def classes_list(request):
    """Classes management page"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    # Get all classes with student and subject counts
    classes = []
    for class_obj in Class.objects.all():
        student_count = Student.objects.filter(current_class=class_obj, is_active=True).count()
        subject_count = Subject.objects.filter(class_offering=class_obj, is_active=True).count()
        
        classes.append({
            'id': class_obj.id,
            'name': class_obj.name,
            'is_active': class_obj.is_active,
            'student_count': student_count,
            'subject_count': subject_count,
        })
    
    # Get statistics
    stats = {
        'active_count': Class.objects.filter(is_active=True).count(),
        'inactive_count': Class.objects.filter(is_active=False).count(),
        'total_students': Student.objects.filter(is_active=True).count(),
    }
    
    context = {
        'classes': classes,
        'stats': stats,
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/classes_list.html', context)


@login_required
@user_passes_test(is_admin)
def class_detail(request, class_id):
    """Class detail page"""
    class_obj = get_object_or_404(Class, id=class_id)
    students = Student.objects.filter(current_class=class_obj).order_by('name')
    subjects = Subject.objects.filter(class_offering=class_obj, is_active=True).order_by('name')
    
    # Get class statistics
    total_students = students.count()
    total_subjects = subjects.count()
    active_students = students.filter(is_active=True).count()
    
    # Get recent exam attempts from students in this class
    recent_attempts = ExamAttempt.objects.filter(
        student__current_class=class_obj,
        is_completed=True
    ).select_related('student', 'exam').order_by('-end_time')[:10]
    
    # Return JSON for AJAX requests
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        students_data = []
        for student in students:
            students_data.append({
                'id': student.id,
                'name': student.name,
                'student_id': student.student_id,
                'is_active': student.is_active,
                'date_admitted': student.date_admitted.strftime('%Y-%m-%d'),
                'current_class_name': student.current_class.get_name_display()
            })
        
        subjects_data = []
        for subject in subjects:
            subjects_data.append({
                'id': subject.id,
                'name': subject.name,
                'code': subject.code,
                'enrolled_count': subject.get_enrolled_students_count()
            })
        
        return JsonResponse({
            'success': True,
            'class': {
                'id': class_obj.id,
                'name': class_obj.get_name_display(),
                'is_active': class_obj.is_active
            },
            'students': students_data,
            'subjects': subjects_data,
            'stats': {
                'total_students': total_students,
                'active_students': active_students,
                'total_subjects': total_subjects
            }
        })
    
    context = {
        'class_obj': class_obj,
        'students': students,
        'subjects': subjects,
        'total_students': total_students,
        'total_subjects': total_subjects,
        'active_students': active_students,
        'recent_attempts': recent_attempts,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/class_detail.html', context)


@login_required
@user_passes_test(is_admin)
def toggle_class_status(request, class_id):
    """Toggle class active status"""
    return JsonResponse({'success': True})


@login_required
@user_passes_test(is_admin)
def subjects_list(request):
    """Subjects management page"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    # Get all subjects with student counts
    subjects = []
    for subject in Subject.objects.all().select_related('class_offering'):
        student_count = subject.enrolled_students.filter(is_active=True).count()
        subjects.append({
            'id': subject.id,
            'name': subject.name,
            'code': subject.code,
            'class_offering': subject.class_offering,
            'is_active': subject.is_active,
            'student_count': student_count,
        })
    
    # Get statistics
    stats = {
        'all_count': Subject.objects.count(),
        'active_count': Subject.objects.filter(is_active=True).count(),
        'inactive_count': Subject.objects.filter(is_active=False).count(),
    }
    
    context = {
        'subjects': subjects,
        'classes': Class.objects.filter(is_active=True),
        'stats': stats,
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/subjects_list.html', context)


@login_required
@user_passes_test(is_admin)
def add_subject(request):
    """Add new subject"""
    if request.method == 'POST':
        try:
            name = request.POST.get('name')
            code = request.POST.get('code')
            class_offering_id = request.POST.get('class_offering')
            
            # Validate required fields
            if not all([name, code, class_offering_id]):
                messages.error(request, 'All fields are required.')
                return redirect('core:subjects_list')
            
            # Check if subject code already exists
            if Subject.objects.filter(code=code).exists():
                messages.error(request, f'Subject with code {code} already exists.')
                return redirect('core:subjects_list')
            
            # Get class object
            class_offering = get_object_or_404(Class, id=class_offering_id)
            
            # Create subject
            subject = Subject.objects.create(
                name=name,
                code=code,
                class_offering=class_offering,
                is_active=True
            )
            
            # Auto-assign to all students in the class
            students_in_class = Student.objects.filter(current_class=class_offering, is_active=True)
            subject.enrolled_students.set(students_in_class)
            
            messages.success(request, f'Subject {name} created successfully and assigned to {students_in_class.count()} students.')
            
        except Exception as e:
            messages.error(request, f'Error creating subject: {str(e)}')
    
    return redirect('core:subjects_list')


@login_required
@user_passes_test(is_admin)
def subject_detail(request, subject_id):
    """Subject detail/preview page"""
    subject = get_object_or_404(Subject, id=subject_id)
    
    # Get enrolled students
    enrolled_students = subject.enrolled_students.filter(is_active=True).order_by('name')
    
    # Get subject statistics
    total_students = enrolled_students.count()
    total_exams = Exam.objects.filter(subject=subject).count()
    total_tests = Test.objects.filter(subject=subject).count()
    total_quizzes = Quiz.objects.filter(subject=subject).count()
    
    # Get recent exam results
    recent_attempts = ExamAttempt.objects.filter(
        exam__subject=subject, 
        is_completed=True
    ).select_related('student', 'exam').order_by('-end_time')[:10]
    
    context = {
        'subject': subject,
        'enrolled_students': enrolled_students,
        'total_students': total_students,
        'total_exams': total_exams,
        'total_tests': total_tests,
        'total_quizzes': total_quizzes,
        'recent_attempts': recent_attempts,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/subject_detail.html', context)


@login_required
@user_passes_test(is_admin)
def edit_subject(request, subject_id):
    """Edit subject"""
    subject = get_object_or_404(Subject, id=subject_id)
    
    if request.method == 'POST':
        try:
            subject.name = request.POST.get('name', subject.name)
            subject.code = request.POST.get('code', subject.code)
            
            # Check if code is unique (excluding current subject)
            if Subject.objects.filter(code=subject.code).exclude(id=subject.id).exists():
                messages.error(request, f'Subject with code {subject.code} already exists.')
                return redirect('core:subject_detail', subject_id=subject.id)
            
            subject.save()
            messages.success(request, f'Subject "{subject.name}" updated successfully!')
            
        except Exception as e:
            messages.error(request, f'Error updating subject: {str(e)}')
        
        return redirect('core:subject_detail', subject_id=subject.id)
    
    # GET request - show edit form
    classes = Class.objects.filter(is_active=True).order_by('name')
    context = {
        'subject': subject,
        'classes': classes,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/edit_subject.html', context)


@login_required
@user_passes_test(is_admin)
def delete_subject(request, subject_id):
    """Delete subject with affected students report"""
    subject = get_object_or_404(Subject, id=subject_id)
    
    if request.method == 'POST':
        try:
            # Get affected students before deletion
            affected_students = list(subject.enrolled_students.filter(is_active=True).values(
                'id', 'student_id', 'name'
            ))
            
            subject_name = subject.name
            subject_code = subject.code
            subject.delete()
            
            # Store affected students info in session for the report
            request.session['deleted_subject_report'] = {
                'subject_name': subject_name,
                'subject_code': subject_code,
                'affected_students': affected_students,
                'deleted_at': timezone.now().isoformat()
            }
            
            # Return JSON for AJAX requests
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'success': True,
                    'message': f'Subject "{subject_name}" deleted successfully!'
                })
            
            messages.success(request, f'Subject "{subject_name}" deleted successfully!')
            return redirect('core:subject_deletion_report')
            
        except Exception as e:
            # Return JSON for AJAX requests
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'success': False,
                    'error': f'Error deleting subject: {str(e)}'
                })
            
            messages.error(request, f'Error deleting subject: {str(e)}')
            return redirect('core:subject_detail', subject_id=subject.id)
    
    # GET request - show confirmation
    affected_students = subject.enrolled_students.filter(is_active=True)
    context = {
        'subject': subject,
        'affected_students': affected_students,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/delete_subject.html', context)


@login_required
@user_passes_test(is_admin)
def assign_subject_to_student(request):
    """Assign subject to student"""
    if request.method == 'POST':
        try:
            student_id = request.POST.get('student_id')
            subject_id = request.POST.get('subject_id')
            
            if not all([student_id, subject_id]):
                messages.error(request, 'Both student and subject are required.')
                return redirect('core:subjects_list')
            
            # Try to get student by student_id first, then by id
            try:
                student = Student.objects.get(student_id=student_id)
            except Student.DoesNotExist:
                try:
                    student = Student.objects.get(id=student_id)
                except Student.DoesNotExist:
                    messages.error(request, f'Student with ID "{student_id}" not found.')
                    return redirect('core:subjects_list')
            subject = get_object_or_404(Subject, id=subject_id)
            
            # Check if student's class matches subject's class
            if student.current_class != subject.class_offering:
                messages.warning(request, 
                    f'Warning: {student.name} is in {student.current_class.get_name_display()} '
                    f'but {subject.name} is for {subject.class_offering.get_name_display()}. '
                    f'Assignment completed anyway.')
            
            # Check if already assigned
            if student.subjects.filter(id=subject.id).exists():
                messages.warning(request, f'{student.name} is already assigned to {subject.name}.')
            else:
                student.subjects.add(subject)
                messages.success(request, f'{student.name} assigned to {subject.name} successfully!')
            
        except Subject.DoesNotExist:
            messages.error(request, 'Subject not found.')
        except Exception as e:
            messages.error(request, f'Error assigning subject: {str(e)}')
    
    return redirect('core:subjects_list')


@login_required
@user_passes_test(is_admin)
def remove_student_from_subject(request):
    """Remove student from subject"""
    if request.method == 'POST':
        try:
            import json
            data = json.loads(request.body)
            student_id = data.get('student_id')
            subject_id = data.get('subject_id')
            
            if not all([student_id, subject_id]):
                return JsonResponse({
                    'success': False,
                    'message': 'Student ID and Subject ID are required.'
                })
            
            student = get_object_or_404(Student, id=student_id)
            subject = get_object_or_404(Subject, id=subject_id)
            
            # Remove student from subject
            if student.subjects.filter(id=subject.id).exists():
                student.subjects.remove(subject)
                return JsonResponse({
                    'success': True,
                    'message': f'{student.name} removed from {subject.name} successfully!'
                })
            else:
                return JsonResponse({
                    'success': False,
                    'message': f'{student.name} is not enrolled in {subject.name}.'
                })
                
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error removing student: {str(e)}'
            })
    
    return JsonResponse({'success': False, 'message': 'Invalid request method.'})


@login_required
@user_passes_test(is_admin)
def export_subject_students(request, subject_id):
    """Export students enrolled in a subject"""
    subject = get_object_or_404(Subject, id=subject_id)
    
    # Create the HttpResponse object with CSV header
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="{subject.code}_students.csv"'
    
    writer = csv.writer(response)
    writer.writerow(['Student ID', 'Name', 'Current Class', 'Email', 'Phone', 'Status'])
    
    # Get enrolled students
    students = subject.enrolled_students.filter(is_active=True).order_by('name')
    
    for student in students:
        writer.writerow([
            student.student_id,
            student.name,
            student.current_class.get_name_display(),
            student.email or 'N/A',
            student.phone or 'N/A',
            'Active' if student.is_active else 'Inactive'
        ])
    
    return response


@login_required
@user_passes_test(is_admin)
def subject_deletion_report(request):
    """Show report of affected students after subject deletion"""
    report_data = request.session.get('deleted_subject_report')
    
    if not report_data:
        messages.error(request, 'No deletion report found.')
        return redirect('core:subjects_list')
    
    # Clear the session data after displaying
    del request.session['deleted_subject_report']
    
    context = {
        'report_data': report_data,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/subject_deletion_report.html', context)


@login_required
@user_passes_test(is_admin)
def exams_list(request):
    """Exams management page"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    exams = Exam.objects.all().select_related('subject', 'subject__class_offering')
    
    stats = {
        'all_count': exams.count(),
        'upcoming_count': exams.filter(is_available=True).count(),
        'available_count': exams.filter(is_available=True).count(),
    }
    sessions = AcademicSession.objects.all().order_by('-start_date')
    
    
    context = {
        'exams': exams,
        'classes': Class.objects.filter(is_active=True),
        'stats': stats,
        'sessions': sessions,
        'config': SystemConfiguration.objects.first(),
        'current_year': timezone.now().year,
    }
    
    return render(request, 'core/admin/exams_list.html', context)


@login_required
@user_passes_test(is_admin)
def add_exam(request):
    """Add new exam with proper field names"""
    if request.method == 'POST':
        try:
            name = request.POST.get('name')
            duration_minutes = request.POST.get('duration_minutes')
            exam_type = request.POST.get('exam_type')
            year = request.POST.get('year')
            session_id = request.POST.get('session_id')  # Changed from 'session'
            term_id = request.POST.get('term_id')        # Changed from 'term'
            class_id = request.POST.get('class_id')
            subject_id = request.POST.get('subject_id')
            total_questions_in_bank = request.POST.get('total_questions_in_bank')
            total_questions_needed = request.POST.get('total_questions_needed')
            grading_base = request.POST.get('grading_base', 100)
            exam_file = request.FILES.get('exam_file')
            
            print("=== DEBUG: Form Data ===")
            print(f"Name: {name}")
            print(f"Session ID: {session_id}")
            print(f"Term ID: {term_id}")
            print(f"Class ID: {class_id}")
            print(f"Subject ID: {subject_id}")
            print(f"Year: {year}")
            
            # Validate required fields - match the actual form field names
            required_fields = {
                'name': name,
                'duration_minutes': duration_minutes,
                'exam_type': exam_type,
                'year': year,
                'session_id': session_id,  # Changed to match form field name
                'term_id': term_id,        # Changed to match form field name
                'class_id': class_id,
                'subject_id': subject_id,
                'total_questions_in_bank': total_questions_in_bank,
                'total_questions_needed': total_questions_needed,
                'exam_file': exam_file
            }
            
            missing_fields = [field for field, value in required_fields.items() if not value]
            if missing_fields:
                messages.error(request, f'Missing required fields: {", ".join(missing_fields)}')
                return redirect('core:exams_list')
            
            # Get class and subject objects
            class_level = get_object_or_404(Class, id=class_id)
            subject = get_object_or_404(Subject, id=subject_id)
            session = get_object_or_404(AcademicSession, id=session_id)
            term = get_object_or_404(Term, id=term_id)
            
            # Use session name as year if year is not provided
            if not year:
                year = session.name.split('/')[0]  # Get first part of "2024/2025"
            
            # Validate questions needed vs bank
            questions_in_bank = int(total_questions_in_bank)
            questions_needed = int(total_questions_needed)
            
            if questions_needed > questions_in_bank:
                messages.error(request, 'Questions to display cannot exceed total questions in bank.')
                return redirect('core:exams_list')
            
            # Create exam
            exam = Exam.objects.create(
                name=name,
                exam_type=exam_type,
                duration_minutes=int(duration_minutes),
                year=year,
                session=session,
                term=term,
                class_level=class_level,
                subject=subject,
                total_questions_in_bank=questions_in_bank,
                total_questions_needed=questions_needed,
                grading_base=int(grading_base),
                questions_file=exam_file,
                is_available=False,
                is_active=False
            )
            
            # Parse the exam file and create questions
            try:
                import tempfile
                import os
                
                # Save the uploaded file temporarily
                with tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(exam_file.name)[1]) as temp_file:
                    for chunk in exam_file.chunks():
                        temp_file.write(chunk)
                    temp_file_path = temp_file.name
                
                # Parse questions from the combined file
                from .utils import DocumentParser
                questions_data = DocumentParser.parse_combined_exam_file(temp_file_path)
                
                # Validate we have enough questions
                if len(questions_data) < questions_needed:
                    exam.delete()  # Delete the exam if not enough questions
                    messages.error(request, 
                        f'File contains {len(questions_data)} questions, but {questions_needed} questions are needed.'
                    )
                    return redirect('core:exams_list')
                
                # Create Question objects
                created_count = 0
                for question_data in questions_data:
                    # Only create up to the needed number of questions
                    if created_count >= questions_needed:
                        break
                        
                    Question.objects.create(
                        assessment_type='EXAM',
                        exam=exam,
                        question_number=question_data['number'],
                        question_text=question_data['text'],
                        option_a=question_data['options']['A'],
                        option_b=question_data['options']['B'],
                        option_c=question_data['options']['C'],
                        option_d=question_data['options']['D'],
                        correct_answer=question_data['correct_answer']
                    )
                    created_count += 1
                
                # Clean up temporary file
                os.unlink(temp_file_path)
                
                messages.success(request, 
                    f'Exam "{name}" created successfully with {created_count} questions!'
                )
                
            except Exception as parse_error:
                # If parsing fails, delete the exam and show error
                exam.delete()
                error_message = f'Error parsing exam file: {str(parse_error)}'
                if "Missing required columns" in str(parse_error):
                    error_message += "\n\nPlease ensure your Excel file has these columns: S/N, Questions, Option A, Option B, Option C, Option D, Correct Option"
                messages.error(request, error_message)
            
        except Exception as e:
            messages.error(request, f'Error creating exam: {str(e)}')
    
    return redirect('core:exams_list')



@login_required
@user_passes_test(is_admin)
def validate_exam_files(request):
    """Validate combined exam files via AJAX"""
    if request.method == 'POST':
        try:
            from .utils import DocumentParser
            import tempfile
            import os
            
            exam_file = request.FILES.get('exam_file')
            total_questions_needed = int(request.POST.get('total_questions_needed', 0))
            
            if not exam_file or not total_questions_needed:
                return JsonResponse({
                    'success': False,
                    'message': 'Exam file and total questions needed are required.'
                })
            
            # Validate file extensions
            valid_extensions = ['.csv', '.xlsx', '.xls']
            exam_ext = os.path.splitext(exam_file.name)[1].lower()
            
            if exam_ext not in valid_extensions:
                return JsonResponse({
                    'success': False,
                    'message': 'Please upload CSV or Excel files only.'
                })
            
            # Save file temporarily
            with tempfile.NamedTemporaryFile(delete=False, suffix=exam_ext) as temp_file:
                for chunk in exam_file.chunks():
                    temp_file.write(chunk)
                temp_file_path = temp_file.name
            
            try:
                # Parse the combined file
                questions_data = DocumentParser.parse_combined_exam_file(temp_file_path)
                
                # Validate counts
                if len(questions_data) < total_questions_needed:
                    return JsonResponse({
                        'success': False,
                        'message': f'Exam file contains {len(questions_data)} questions, but you specified {total_questions_needed} questions needed'
                    })
                
                return JsonResponse({
                    'success': True,
                    'data': {
                        'total_questions_uploaded': len(questions_data),
                        'total_questions_needed': total_questions_needed,
                        'validation_passed': True,
                        'message': 'File validated successfully!'
                    }
                })
                
            except ValidationError as e:
                return JsonResponse({
                    'success': False,
                    'message': str(e),
                    'data': {
                        'total_questions_uploaded': len(questions_data) if 'questions_data' in locals() else 0,
                        'total_questions_needed': total_questions_needed,
                        'validation_passed': False
                    }
                })
            
            finally:
                # Clean up temporary file
                try:
                    os.unlink(temp_file_path)
                except:
                    pass
                    
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error validating files: {str(e)}'
            })
    
    return JsonResponse({'success': False, 'message': 'Invalid request method.'})


@login_required
@user_passes_test(is_admin)
def edit_exam(request, exam_id):
    """Edit exam"""
    exam = get_object_or_404(Exam, id=exam_id)
    
    if request.method == 'POST':
        try:
            exam.name = request.POST.get('name', exam.name)
            exam.duration_minutes = int(request.POST.get('duration_minutes', exam.duration_minutes))
            exam.exam_type = request.POST.get('exam_type', exam.exam_type)
            exam.year = request.POST.get('year', exam.year)
            exam.total_questions_in_bank = int(request.POST.get('total_questions_in_bank', exam.total_questions_in_bank))
            exam.total_questions_needed = int(request.POST.get('total_questions_needed', exam.total_questions_needed))
            exam.grading_base = int(request.POST.get('grading_base', exam.grading_base))
            
            # Update files if provided
            if request.FILES.get('questions_file'):
                exam.questions_file = request.FILES.get('questions_file')
            if request.FILES.get('answers_file'):
                exam.answers_file = request.FILES.get('answers_file')
            
            exam.save()
            messages.success(request, f'Exam "{exam.name}" updated successfully!')
            
        except Exception as e:
            messages.error(request, f'Error updating exam: {str(e)}')
        
        return redirect('core:preview_exam', exam_id=exam.id)
    
    # GET request - show edit form
    classes = Class.objects.filter(is_active=True).order_by('name')
    subjects = Subject.objects.filter(is_active=True).order_by('name')
    config = SystemConfiguration.objects.first()
    
    context = {
        'exam': exam,
        'classes': classes,
        'subjects': subjects,
        'config': config,
        'current_year': timezone.now().year,
    }
    return render(request, 'core/admin/edit_exam.html', context)


@login_required
@user_passes_test(is_admin)
def edit_uploaded_exam(request, exam_id):
    """Edit uploaded exam questions and answers"""
    exam = get_object_or_404(Exam, id=exam_id)
    questions = Question.objects.filter(exam=exam).order_by('question_number')
    
    if request.method == 'POST':
        # Handle form submission for updating questions
        for question in questions:
            question_key = f'question_{question.id}'
            if question_key in request.POST:
                question.text = request.POST.get(question_key)
                
                # Update options
                for option_letter in ['A', 'B', 'C', 'D']:
                    option_key = f'option_{question.id}_{option_letter}'
                    if option_key in request.POST:
                        option = Option.objects.filter(question=question, letter=option_letter).first()
                        if option:
                            option.text = request.POST.get(option_key)
                            option.save()
                
                # Update correct answer
                correct_answer_key = f'correct_{question.id}'
                if correct_answer_key in request.POST:
                    new_correct_letter = request.POST.get(correct_answer_key)
                    # Remove old correct answer
                    Option.objects.filter(question=question, is_correct=True).update(is_correct=False)
                    # Set new correct answer
                    Option.objects.filter(question=question, letter=new_correct_letter).update(is_correct=True)
                
                question.save()
        
        messages.success(request, f'Exam "{exam.name}" questions updated successfully!')
        return redirect('core:edit_uploaded_exam', exam_id=exam.id)
    
    # Prepare questions with their options
    questions_data = []
    for question in questions:
        options = Option.objects.filter(question=question).order_by('letter')
        correct_option = options.filter(is_correct=True).first()
        questions_data.append({
            'question': question,
            'options': options,
            'correct_letter': correct_option.letter if correct_option else 'A'
        })
    
    context = {
        'exam': exam,
        'questions_data': questions_data,
        'config': SystemConfiguration.objects.first()
    }
    return render(request, 'core/admin/edit_uploaded_exam.html', context)


@login_required
@user_passes_test(is_admin)
def delete_exam(request, exam_id):
    """Delete exam"""
    exam = get_object_or_404(Exam, id=exam_id)
    
    if request.method == 'POST':
        try:
            # Check if exam has completed attempts
            if exam.examattempt_set.filter(is_completed=True).exists():
                return JsonResponse({
                    'success': False,
                    'message': 'Cannot delete exam that has completed attempts'
                })
            
            exam_name = exam.name
            exam.delete()
            return JsonResponse({
                'success': True,
                'message': f'Exam "{exam_name}" deleted successfully!'
            })
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error deleting exam: {str(e)}'
            })
    
    # GET request - show confirmation
    context = {
        'exam': exam,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/delete_exam.html', context)


@login_required
@user_passes_test(is_admin)
def manage_exams(request):
    """Manage exams - bulk operations"""
    exams = Exam.objects.all().select_related('subject', 'class_level', 'session', 'term')
    classes = Class.objects.filter(is_active=True).order_by('name')
    subjects = Subject.objects.filter(is_active=True).order_by('name')
    sessions = AcademicSession.objects.filter(is_active=True).order_by('-name')
    
    context = {
        'exams': exams,
        'classes': classes,
        'subjects': subjects,
        'sessions': sessions,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/manage_exams.html', context)


@login_required
@user_passes_test(is_admin)
@require_POST
def bulk_exam_action(request):
    """Bulk actions for exams"""
    try:
        data = json.loads(request.body)
        action = data.get('action')
        exam_ids = data.get('exam_ids', [])
        
        if not exam_ids:
            return JsonResponse({
                'success': False,
                'message': 'No exams selected'
            })
        
        exams = Exam.objects.filter(id__in=exam_ids)
        count = exams.count()
        
        if action == 'make_available':
            exams.update(is_available=True)
            message = f'{count} exam(s) made available successfully'
        elif action == 'hide':
            exams.update(is_available=False)
            message = f'{count} exam(s) hidden successfully'
        elif action == 'delete':
            # Check if any exam has completed attempts
            exams_with_attempts = exams.filter(examattempt__is_completed=True).distinct()
            if exams_with_attempts.exists():
                return JsonResponse({
                    'success': False,
                    'message': 'Cannot delete exams that have completed attempts'
                })
            exams.delete()
            message = f'{count} exam(s) deleted successfully'
        else:
            return JsonResponse({
                'success': False,
                'message': 'Invalid action'
            })
        
        return JsonResponse({
            'success': True,
            'message': message
        })
        
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        })


@login_required
def get_terms_by_session(request, session_id):
    """Get terms for a specific session"""
    try:
        session = get_object_or_404(AcademicSession, id=session_id)
        terms = Term.objects.filter(session=session).order_by('name')
        
        terms_data = [
            {
                'id': term.id,
                'name': term.name
            }
            for term in terms
        ]
        
        return JsonResponse({
            'success': True,
            'terms': terms_data
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        })


@login_required
@user_passes_test(is_admin)
@require_POST
def toggle_exam_availability(request, exam_id):
    """Toggle exam availability"""
    exam = get_object_or_404(Exam, id=exam_id)
    
    try:
        exam.is_available = not exam.is_available
        exam.save()
        
        return JsonResponse({
            'success': True,
            'is_available': exam.is_available,
            'message': f'Exam {"made available" if exam.is_available else "hidden"} successfully'
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        })


@login_required
@user_passes_test(is_admin)
def preview_exam(request, exam_id):
    """Preview exam with mock student interface"""
    exam = get_object_or_404(Exam, id=exam_id)
    
    # Get all questions for the exam
    questions = Question.objects.filter(exam=exam).order_by('question_number')
    
    if not questions.exists():
        messages.error(request, 'No questions found for this exam. Please upload questions first.')
        return redirect('core:exams_list')
    
    # Create mock student data for preview
    mock_student = {
        'name': 'John Doe (Preview)',
        'student_id': '1234567890',
        'current_class': exam.class_level.name
    }
    
    # Create mock attempt data
    mock_attempt = {
        'student': mock_student,
        'exam': exam,
        'start_time': timezone.now(),
        'is_completed': False,
        'total_questions': questions.count()
    }
    
    # Get current question (default to first)
    current_question_num = int(request.GET.get('q', 1))
    if current_question_num < 1:
        current_question_num = 1
    elif current_question_num > questions.count():
        current_question_num = questions.count()
    
    try:
        current_question = questions[current_question_num - 1]
    except IndexError:
        current_question = questions.first()
        current_question_num = 1
    
    # Mark correct answer for preview
    correct_answer = current_question.correct_answer
    
    context = {
        'exam': exam,
        'attempt': mock_attempt,
        'current_question': current_question,
        'current_question_num': current_question_num,
        'total_questions': questions.count(),
        'assessment_type': 'exam',
        'is_preview': True,
        'correct_answer': correct_answer,
        'duration_seconds': exam.duration_minutes * 60,
        'questions_list': list(range(1, questions.count() + 1)),
    }
    return render(request, 'core/admin/preview_exam.html', context)


@login_required
@user_passes_test(is_admin)
def tests_list(request):
    """Tests management page"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    tests = Test.objects.all().select_related('subject', 'class_level')
    
    stats = {
        'all_count': tests.count(),
        'available_count': tests.filter(is_available=True).count(),
        'completed_count': TestAttempt.objects.filter(is_completed=True).count(),
    }
    
    context = {
        'tests': tests,
        'classes': Class.objects.filter(is_active=True),
        'sessions': AcademicSession.objects.filter(is_active=True).order_by('-name'),
        'stats': stats,
        'config': SystemConfiguration.objects.first(),
        'current_year': timezone.now().year,
        'sessions': AcademicSession.objects.all().order_by('-start_date'),  # Show ALL sessions
    }
    
    return render(request, 'core/admin/tests_list.html', context)


@login_required
@user_passes_test(is_admin)
def add_test(request):
    """Add new test"""
    if request.method == 'POST':
        try:
            name = request.POST.get('name')
            duration_minutes = request.POST.get('duration_minutes')
            year = request.POST.get('year')
            session_id = request.POST.get('session')
            term_id = request.POST.get('term')
            class_level_id = request.POST.get('class_level')
            subject_id = request.POST.get('subject')
            total_questions_in_bank = request.POST.get('total_questions_in_bank')
            total_questions_needed = request.POST.get('total_questions_needed')
            grading_base = request.POST.get('grading_base', 100)
            test_file = request.FILES.get('test_file')
            
            # Validate required fields
            if not all([name, duration_minutes, year, session_id, term_id, class_level_id, subject_id, 
                       total_questions_in_bank, total_questions_needed, test_file]):
                return JsonResponse({
                    'success': False,
                    'message': 'All fields are required.'
                })
            
            # Get related objects
            session = get_object_or_404(AcademicSession, id=session_id)
            term = get_object_or_404(Term, id=term_id)
            class_level = get_object_or_404(Class, id=class_level_id)
            subject = get_object_or_404(Subject, id=subject_id)
            
            # Validate questions needed vs bank
            questions_in_bank = int(total_questions_in_bank)
            questions_needed = int(total_questions_needed)
            
            if questions_needed > questions_in_bank:
                return JsonResponse({
                    'success': False,
                    'message': 'Questions to display cannot exceed total questions in bank.'
                })
            
            # Create test
            test = Test.objects.create(
                name=name,
                duration_minutes=int(duration_minutes),
                year=year,
                session=session,
                term=term,
                class_level=class_level,
                subject=subject,
                total_questions_in_bank=questions_in_bank,
                total_questions_needed=questions_needed,
                grading_base=int(grading_base),
                questions_file=test_file,  # Store the combined file as questions_file
                is_available=False
            )
            
            # Parse the combined test file and create questions
            try:
                # Save the uploaded file temporarily
                import tempfile
                import os
                
                with tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(test_file.name)[1]) as temp_file:
                    for chunk in test_file.chunks():
                        temp_file.write(chunk)
                    temp_file_path = temp_file.name
                
                # Parse questions and answers from the combined file
                from .utils import DocumentParser
                questions_data = DocumentParser.parse_combined_exam_file(temp_file_path)
                
                # Create Question objects for test
                for question_data in questions_data:
                    Question.objects.create(
                        assessment_type='TEST',
                        test=test,
                        question_number=question_data['number'],
                        question_text=question_data['text'],
                        option_a=question_data['options']['A'],
                        option_b=question_data['options']['B'],
                        option_c=question_data['options']['C'],
                        option_d=question_data['options']['D'],
                        correct_answer=question_data['correct_answer']
                    )
                
                # Clean up temporary file
                os.unlink(temp_file_path)
                
            except Exception as parse_error:
                # If parsing fails, delete the test and show error
                test.delete()
                return JsonResponse({
                    'success': False,
                    'message': f'Error parsing test file: {str(parse_error)}'
                })
            
            return JsonResponse({
                'success': True,
                'message': f'Test "{name}" created successfully!',
                'test_id': test.id
            })
            
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error creating test: {str(e)}'
            })
    
    return JsonResponse({
        'success': False,
        'message': 'Invalid request method.'
    })


@login_required
@user_passes_test(is_admin)
def edit_test(request, test_id):
    """Edit test"""
    test = get_object_or_404(Test, id=test_id)
    
    if request.method == 'POST':
        try:
            test.name = request.POST.get('name', test.name)
            test.duration_minutes = int(request.POST.get('duration_minutes', test.duration_minutes))
            test.year = request.POST.get('year', test.year)
            test.total_questions_in_bank = int(request.POST.get('total_questions_in_bank', test.total_questions_in_bank))
            test.total_questions_needed = int(request.POST.get('total_questions_needed', test.total_questions_needed))
            test.grading_base = int(request.POST.get('grading_base', test.grading_base))
            
            # Update files if provided
            if request.FILES.get('questions_file'):
                test.questions_file = request.FILES.get('questions_file')
            if request.FILES.get('answers_file'):
                test.answers_file = request.FILES.get('answers_file')
            
            test.save()
            messages.success(request, f'Test "{test.name}" updated successfully!')
            
        except Exception as e:
            messages.error(request, f'Error updating test: {str(e)}')
        
        return redirect('core:preview_test', test_id=test.id)
    
    # GET request - show edit form
    classes = Class.objects.filter(is_active=True).order_by('name')
    subjects = Subject.objects.filter(is_active=True).order_by('name')
    config = SystemConfiguration.objects.first()
    
    context = {
        'test': test,
        'classes': classes,
        'subjects': subjects,
        'config': config,
        'current_year': timezone.now().year,
    }
    return render(request, 'core/admin/edit_test.html', context)


@login_required
@user_passes_test(is_admin)
def delete_test(request, test_id):
    """Delete test"""
    test = get_object_or_404(Test, id=test_id)
    
    if request.method == 'POST':
        try:
            # Check if test has completed attempts
            if test.testattempt_set.filter(is_completed=True).exists():
                return JsonResponse({
                    'success': False,
                    'message': 'Cannot delete test that has completed attempts'
                })
            
            test_name = test.name
            test.delete()
            return JsonResponse({
                'success': True,
                'message': f'Test "{test_name}" deleted successfully!'
            })
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error deleting test: {str(e)}'
            })
    
    # GET request - show confirmation
    context = {
        'test': test,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/delete_test.html', context)


@login_required
@user_passes_test(is_admin)
def preview_test(request, test_id):
    """Preview test"""
    test = get_object_or_404(Test, id=test_id)
    
    # Get test statistics
    attempts = TestAttempt.objects.filter(test=test)
    completed_attempts = attempts.filter(is_completed=True)
    
    stats = {
        'total_attempts': attempts.count(),
        'completed_attempts': completed_attempts.count(),
        'average_score': completed_attempts.aggregate(avg_score=models.Avg('score'))['avg_score'] or 0,
        'highest_score': completed_attempts.aggregate(max_score=models.Max('score'))['max_score'] or 0,
    }
    
    config = SystemConfiguration.objects.first()
    if not config:
        config = SystemConfiguration.objects.create()
    
    context = {
        'test': test,
        'stats': stats,
        'config': config,
    }
    return render(request, 'core/admin/preview_test.html', context)


@login_required
@user_passes_test(is_admin)
def manage_tests(request):
    """Manage tests - bulk operations"""
    tests = Test.objects.all().select_related('subject', 'class_level', 'session', 'term')
    classes = Class.objects.filter(is_active=True).order_by('name')
    subjects = Subject.objects.filter(is_active=True).order_by('name')
    sessions = AcademicSession.objects.filter(is_active=True).order_by('-name')
    
    context = {
        'tests': tests,
        'classes': classes,
        'subjects': subjects,
        'sessions': sessions,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/manage_tests.html', context)


@login_required
@user_passes_test(is_admin)
def validate_test_files(request):
    """Validate test files before creation"""
    if request.method == 'POST':
        try:
            test_file = request.FILES.get('test_file')
            total_questions_in_bank = int(request.POST.get('total_questions_in_bank', 0))
            total_questions_needed = int(request.POST.get('total_questions_needed', 0))
            
            if not test_file:
                return JsonResponse({
                    'success': False,
                    'message': 'Test file is required'
                })
            
            # Validate file extensions
            valid_extensions = ['.csv', '.xlsx', '.xls']
            test_ext = os.path.splitext(test_file.name)[1].lower()
            
            if test_ext not in valid_extensions:
                return JsonResponse({
                    'success': False,
                    'message': 'Please upload CSV or Excel files only.'
                })
            
            # Create temporary file for validation
            import tempfile
            import os
            
            with tempfile.NamedTemporaryFile(delete=False, suffix=test_ext) as temp_file:
                for chunk in test_file.chunks():
                    temp_file.write(chunk)
                temp_file_path = temp_file.name
            
            try:
                # Use DocumentParser to validate files
                from .utils import DocumentParser
                questions_data = DocumentParser.parse_combined_exam_file(temp_file_path)
                
                # Validate counts
                if len(questions_data) < total_questions_in_bank:
                    return JsonResponse({
                        'success': False,
                        'message': f'Test file contains {len(questions_data)} questions, but you specified {total_questions_in_bank} questions in bank'
                    })
                
                if total_questions_needed > total_questions_in_bank:
                    return JsonResponse({
                        'success': False,
                        'message': 'Questions needed cannot exceed total questions in bank'
                    })
                
                return JsonResponse({
                    'success': True,
                    'questions_count': len(questions_data),
                    'questions_needed': total_questions_needed,
                    'message': 'Test file validated successfully'
                })
                
            finally:
                # Clean up temporary file
                try:
                    os.unlink(temp_file_path)
                except:
                    pass
                    
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Validation error: {str(e)}'
            })
    
    return JsonResponse({
        'success': False,
        'message': 'Invalid request method'
    })


@login_required
@user_passes_test(is_admin)
def toggle_test_availability(request, test_id):
    """Toggle test availability"""
    test = get_object_or_404(Test, id=test_id)
    
    if request.method == 'POST':
        try:
            test.is_available = not test.is_available
            test.save()
            
            status = "available" if test.is_available else "hidden"
            return JsonResponse({
                'success': True,
                'message': f'Test is now {status}',
                'is_available': test.is_available
            })
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error updating test: {str(e)}'
            })
    
    return JsonResponse({
        'success': False,
        'message': 'Invalid request method'
    })


@login_required
@user_passes_test(is_admin)
def bulk_test_action(request):
    """Handle bulk actions on tests"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            action = data.get('action')
            test_ids = data.get('test_ids', [])
            
            if not action or not test_ids:
                return JsonResponse({
                    'success': False,
                    'message': 'Action and test IDs are required'
                })
            
            tests = Test.objects.filter(id__in=test_ids)
            
            if action == 'make_available':
                tests.update(is_available=True)
                message = f'{tests.count()} test(s) made available'
                
            elif action == 'hide':
                tests.update(is_available=False)
                message = f'{tests.count()} test(s) hidden'
                
            elif action == 'delete':
                # Check for completed attempts
                tests_with_attempts = []
                for test in tests:
                    if test.testattempt_set.filter(is_completed=True).exists():
                        tests_with_attempts.append(test.name)
                
                if tests_with_attempts:
                    return JsonResponse({
                        'success': False,
                        'message': f'Cannot delete tests with completed attempts: {", ".join(tests_with_attempts)}'
                    })
                
                count = tests.count()
                tests.delete()
                message = f'{count} test(s) deleted'
                
            else:
                return JsonResponse({
                    'success': False,
                    'message': 'Invalid action'
                })
            
            return JsonResponse({
                'success': True,
                'message': message
            })
            
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error performing bulk action: {str(e)}'
            })
    
    return JsonResponse({
        'success': False,
        'message': 'Invalid request method'
    })


@login_required
@user_passes_test(is_admin)
def quizzes_list(request):
    """Quizzes management page"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    quizzes = Quiz.objects.all().select_related('subject', 'subject__class_offering')
    
    stats = {
        'all_count': quizzes.count(),
        'available_count': quizzes.filter(is_available=True).count(),
        'completed_count': QuizAttempt.objects.filter(is_completed=True).count(),
    }
    
    context = {
        'quizzes': quizzes,
        'classes': Class.objects.filter(is_active=True),
        'stats': stats,
        'config': SystemConfiguration.objects.first(),
        'current_year': timezone.now().year,
    }
    
    return render(request, 'core/admin/quizzes_list.html', context)


@login_required
@user_passes_test(is_admin)
def add_quiz(request):
    """Add new quiz"""
    if request.method == 'POST':
        try:
            name = request.POST.get('name')
            duration_minutes = request.POST.get('duration_minutes')
            year = request.POST.get('year')
            class_id = request.POST.get('class_id')
            subject_id = request.POST.get('subject_id')
            total_questions_in_bank = request.POST.get('total_questions_in_bank')
            total_questions_needed = request.POST.get('total_questions_needed')
            grading_base = request.POST.get('grading_base', 100)
            questions_file = request.FILES.get('questions_file')
            answers_file = request.FILES.get('answers_file')
            
            # Validate required fields
            if not all([name, duration_minutes, year, class_id, subject_id, 
                       total_questions_in_bank, total_questions_needed, questions_file, answers_file]):
                messages.error(request, 'All fields are required.')
                return redirect('core:quizzes_list')
            
            # Get class and subject objects
            class_level = get_object_or_404(Class, id=class_id)
            subject = get_object_or_404(Subject, id=subject_id)
            
            # Create quiz
            quiz = Quiz.objects.create(
                name=name,
                duration_minutes=int(duration_minutes),
                year=year,
                class_level=class_level,
                subject=subject,
                total_questions_in_bank=int(total_questions_in_bank),
                total_questions_needed=int(total_questions_needed),
                grading_base=int(grading_base),
                questions_file=questions_file,
                answers_file=answers_file,
                is_available=False,
                is_active=False
            )
            
            messages.success(request, f'Quiz "{name}" created successfully!')
            
        except Exception as e:
            messages.error(request, f'Error creating quiz: {str(e)}')
    
    return redirect('core:quizzes_list')


@login_required
@user_passes_test(is_admin)
def edit_quiz(request, quiz_id):
    """Edit quiz"""
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    if request.method == 'POST':
        try:
            quiz.name = request.POST.get('name', quiz.name)
            quiz.duration_minutes = int(request.POST.get('duration_minutes', quiz.duration_minutes))
            quiz.year = request.POST.get('year', quiz.year)
            quiz.total_questions_in_bank = int(request.POST.get('total_questions_in_bank', quiz.total_questions_in_bank))
            quiz.total_questions_needed = int(request.POST.get('total_questions_needed', quiz.total_questions_needed))
            quiz.grading_base = int(request.POST.get('grading_base', quiz.grading_base))
            
            # Update files if provided
            if request.FILES.get('questions_file'):
                quiz.questions_file = request.FILES.get('questions_file')
            if request.FILES.get('answers_file'):
                quiz.answers_file = request.FILES.get('answers_file')
            
            quiz.save()
            messages.success(request, f'Quiz "{quiz.name}" updated successfully!')
            
        except Exception as e:
            messages.error(request, f'Error updating quiz: {str(e)}')
        
        return redirect('core:preview_quiz', quiz_id=quiz.id)
    
    # GET request - show edit form
    classes = Class.objects.filter(is_active=True).order_by('name')
    subjects = Subject.objects.filter(is_active=True).order_by('name')
    config = SystemConfiguration.objects.first()
    
    context = {
        'quiz': quiz,
        'classes': classes,
        'subjects': subjects,
        'config': config,
        'current_year': timezone.now().year,
    }
    return render(request, 'core/admin/edit_quiz.html', context)


@login_required
@user_passes_test(is_admin)
def delete_quiz(request, quiz_id):
    """Delete quiz"""
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    if request.method == 'POST':
        try:
            quiz_name = quiz.name
            quiz.delete()
            messages.success(request, f'Quiz "{quiz_name}" deleted successfully!')
        except Exception as e:
            messages.error(request, f'Error deleting quiz: {str(e)}')
        
        return redirect('core:quizzes_list')
    
    # GET request - show confirmation
    context = {
        'quiz': quiz,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/delete_quiz.html', context)


@login_required
@user_passes_test(is_admin)
def preview_quiz(request, quiz_id):
    """Preview quiz"""
    quiz = get_object_or_404(Quiz, id=quiz_id)
    
    # Get quiz statistics
    attempts = QuizAttempt.objects.filter(quiz=quiz)
    completed_attempts = attempts.filter(is_completed=True)
    
    stats = {
        'total_attempts': attempts.count(),
        'completed_attempts': completed_attempts.count(),
        'average_score': completed_attempts.aggregate(avg_score=models.Avg('score'))['avg_score'] or 0,
        'highest_score': completed_attempts.aggregate(max_score=models.Max('score'))['max_score'] or 0,
    }
    
    config = SystemConfiguration.objects.first()
    if not config:
        config = SystemConfiguration.objects.create()
    
    context = {
        'quiz': quiz,
        'stats': stats,
        'config': config,
    }
    return render(request, 'core/admin/preview_quiz.html', context)


@login_required
@user_passes_test(is_admin)
def manage_quizzes(request):
    """Manage quizzes - bulk operations"""
    quizzes = Quiz.objects.all().select_related('subject', 'class_level')
    classes = Class.objects.filter(is_active=True).order_by('name')
    subjects = Subject.objects.filter(is_active=True).order_by('name')
    
    context = {
        'quizzes': quizzes,
        'classes': classes,
        'subjects': subjects,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/manage_quizzes.html', context)


@login_required
@user_passes_test(is_admin)
def finance_dashboard(request):
    """Finance management page with session and term filtering"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    # Get current session and term or use filters - FIXED
    current_session = AcademicSession.objects.filter(is_active=True).order_by('-start_date').first()
    current_term = Term.objects.filter(is_active=True).order_by('-start_date').first()
    
    # Handle session/term selection from request
    selected_session_id = request.GET.get('session')
    selected_term_name = request.GET.get('term')
    
    if selected_session_id:
        try:
            selected_session = AcademicSession.objects.get(id=selected_session_id)
        except AcademicSession.DoesNotExist:
            selected_session = current_session
    else:
        selected_session = current_session
    
    if selected_term_name:
        try:
            selected_term = Term.objects.filter(name=selected_term_name).first()
            if not selected_term:
                # Create a mock term object for filtering
                selected_term = type('Term', (), {'name': selected_term_name})()
        except:
            selected_term = current_term
    else:
        selected_term = current_term
    
    # Get students and their payment status
    students = Student.objects.filter(is_active=True).select_related('current_class')
    fees = Fee.objects.filter(is_active=True)
    
    # Calculate payment statistics
    paid_students = 0
    unpaid_students = 0
    total_expected_revenue = 0
    total_collected_revenue = 0
    
    # Prepare student data for template
    student_data = []
    
    for student in students:
        student_total_expected = 0
        student_total_paid = 0
        
        for fee in fees:
            expected_amount = fee.amount
            student_total_expected += expected_amount
            
            # Check if student has paid this fee for selected session/term
            payment = None
            if selected_session and selected_term:
                payment = StudentFeePayment.objects.filter(
                    student=student,
                    fee=fee,
                    session=selected_session,
                    term=selected_term
                ).first()
            
            paid_amount = payment.amount_paid if payment and payment.is_paid else 0
            student_total_paid += paid_amount
        
        # Determine overall payment status
        if student_total_paid >= student_total_expected:
            payment_status = 'paid'
            paid_students += 1
        elif student_total_paid > 0:
            payment_status = 'partial'
            unpaid_students += 1
        else:
            payment_status = 'unpaid'
            unpaid_students += 1
        
        total_expected_revenue += student_total_expected
        total_collected_revenue += student_total_paid
        
        student_data.append({
            'id': student.id,
            'name': student.name,
            'student_id': student.student_id,
            'current_class': student.current_class,
            'payment_status': payment_status,
            'total_fees': student_total_expected,
            'total_paid': student_total_paid,
            'balance': student_total_expected - student_total_paid
        })
    
    collection_rate = (total_collected_revenue / total_expected_revenue * 100) if total_expected_revenue > 0 else 0
    
    stats = {
        'total_expected_revenue': total_expected_revenue,
        'total_collected_revenue': total_collected_revenue,
        'outstanding_balance': total_expected_revenue - total_collected_revenue,
        'paid_students': paid_students,
        'unpaid_students': unpaid_students,
        'total_students': students.count(),
        'collection_rate': round(collection_rate, 1),
    }
    
    context = {
        'students': student_data,  # Changed from student_payment_data to students
        'sessions': AcademicSession.objects.filter(is_active=True).order_by('-start_date'),
        'terms': Term.objects.filter(is_active=True).order_by('session', 'name'),
        'selected_session': selected_session,
        'selected_term': selected_term,
        'current_session': current_session,
        'current_term': current_term,
        'fees': fees,
        'stats': stats,
        'config': SystemConfiguration.objects.first(),
        'classes': Class.objects.filter(is_active=True),  # Add classes for filter
    }
    
    return render(request, 'core/admin/finance_dashboard.html', context)

@login_required
@user_passes_test(is_admin)
def bulk_update_payment_status(request):
    """Handle bulk payment status updates"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            student_ids = data.get('student_ids', [])
            status = data.get('status')
            session_id = data.get('session_id')
            term_name = data.get('term')

            if not all([student_ids, status, session_id, term_name]):
                return JsonResponse({
                    'success': False,
                    'message': 'All fields are required'
                })

            # Get session and term
            try:
                session = AcademicSession.objects.get(id=session_id)
                term = Term.objects.filter(name=term_name).first()
                if not term:
                    return JsonResponse({
                        'success': False,
                        'message': 'Invalid term selected'
                    })
            except AcademicSession.DoesNotExist:
                return JsonResponse({
                    'success': False,
                    'message': 'Invalid session selected'
                })

            # Get students and fees
            students = Student.objects.filter(id__in=student_ids)
            fees = Fee.objects.filter(is_active=True)

            updated_count = 0

            for student in students:
                for fee in fees:
                    # Get or create payment record
                    payment, created = StudentFeePayment.objects.get_or_create(
                        student=student,
                        fee=fee,
                        session=session,
                        term=term,
                        defaults={
                            'amount_paid': fee.amount if status == 'paid' else 0,
                            'is_paid': status == 'paid',
                            # payment_date will be auto-set by auto_now_add
                        }
                    )

                    if not created:
                        # Update existing payment
                        payment.amount_paid = fee.amount if status == 'paid' else 0
                        payment.is_paid = status == 'paid'
                        
                        # For unpaid status, we don't modify payment_date at all
                        # For paid status, we don't need to modify payment_date either
                        # since it's already set by auto_now_add when created
                        
                        payment.save()

                    updated_count += 1

            return JsonResponse({
                'success': True,
                'message': f'Updated payment status for {students.count()} student(s)'
            })

        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error updating payment status: {str(e)}'
            })

    return JsonResponse({
        'success': False,
        'message': 'Invalid request method'
    })






@login_required
@user_passes_test(is_admin)
def payment_details(request, student_id):
    """Get payment details for a specific student"""
    student = get_object_or_404(Student, id=student_id)
    session_id = request.GET.get('session')
    term_name = request.GET.get('term')

    session = None
    term = None

    if session_id:
        try:
            session = AcademicSession.objects.get(id=session_id)
        except AcademicSession.DoesNotExist:
            pass

    if term_name:
        term = Term.objects.filter(name=term_name).first()

    # Get fees and payments
    fees = Fee.objects.filter(is_active=True)
    payment_details = []

    total_due = 0
    total_paid = 0
    total_balance = 0

    for fee in fees:
        payment = None
        if session and term:
            payment = StudentFeePayment.objects.filter(
                student=student,
                fee=fee,
                session=session,
                term=term
            ).first()

        amount_due = fee.amount
        amount_paid = payment.amount_paid if payment else 0
        balance = amount_due - amount_paid

        total_due += amount_due
        total_paid += amount_paid
        total_balance += balance

        payment_details.append({
            'fee': fee,
            'payment': payment,
            'amount_due': amount_due,
            'amount_paid': amount_paid,
            'is_paid': payment.is_paid if payment else False,
            'payment_date': payment.payment_date if payment else None,
            'balance': balance
        })

    # Get all sessions and terms for the dropdowns
    sessions = AcademicSession.objects.filter(is_active=True).order_by('-start_date')
    terms = Term.objects.all().order_by('id')

    context = {
        'student': student,
        'session': session,
        'term': term,
        'sessions': sessions,
        'terms': terms,
        'payment_details': payment_details,
        'config': SystemConfiguration.objects.first(),
        'total_due': total_due,
        'total_paid': total_paid,
        'total_balance': total_balance,
    }

    return render(request, 'core/admin/student_payment_details.html', context)

@login_required
@user_passes_test(is_admin)
def update_individual_payment(request):
    """Update individual payment status for a specific fee"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            student_id = data.get('student_id')
            fee_id = data.get('fee_id')
            status = data.get('status')
            session_id = data.get('session_id')
            term_name = data.get('term')

            if not all([student_id, fee_id, status, session_id, term_name]):
                return JsonResponse({
                    'success': False,
                    'message': 'All fields are required'
                })

            # Get objects
            student = get_object_or_404(Student, id=student_id)
            fee = get_object_or_404(Fee, id=fee_id)
            session = get_object_or_404(AcademicSession, id=session_id)
            term = Term.objects.filter(name=term_name).first()
            
            if not term:
                return JsonResponse({
                    'success': False,
                    'message': 'Invalid term selected'
                })

            # Get or create payment record
            payment, created = StudentFeePayment.objects.get_or_create(
                student=student,
                fee=fee,
                session=session,
                term=term,
                defaults={
                    'amount_paid': fee.amount if status == 'paid' else 0,
                    'is_paid': status == 'paid',
                    # payment_date auto-set by auto_now_add
                }
            )

            if not created:
                # Update existing payment
                payment.amount_paid = fee.amount if status == 'paid' else 0
                payment.is_paid = status == 'paid'
                # Don't modify payment_date for unpaid status
                payment.save()

            return JsonResponse({
                'success': True,
                'message': f'Payment status updated for {fee.name}'
            })

        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error updating payment status: {str(e)}'
            })

    return JsonResponse({
        'success': False,
        'message': 'Invalid request method'
    })

@login_required
@user_passes_test(is_admin)
def manage_fees(request):
    """Manage fees"""
    return render(request, 'core/admin/manage_fees.html')


@login_required
@user_passes_test(is_admin)
def add_fee(request):
    """Add new fee"""
    if request.method == 'POST':
        try:
            name = request.POST.get('name')
            amount = request.POST.get('amount')
            description = request.POST.get('description', '')
            
            if not name or not amount:
                return JsonResponse({'success': False, 'message': 'Name and amount are required'})
            
            fee = Fee.objects.create(
                name=name,
                amount=float(amount),
                description=description
            )
            
            messages.success(request, f'Fee "{name}" added successfully!')
            return redirect('core:configurations')
            
        except Exception as e:
            messages.error(request, f'Error adding fee: {str(e)}')
            return redirect('core:configurations')
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})


@login_required
@user_passes_test(is_admin)
def edit_fee(request, fee_id):
    """Edit fee"""
    if request.method == 'POST':
        try:
            fee = get_object_or_404(Fee, id=fee_id)
            name = request.POST.get('name')
            amount = request.POST.get('amount')
            description = request.POST.get('description', '')
            
            if not name or not amount:
                return JsonResponse({'success': False, 'message': 'Name and amount are required'})
            
            fee.name = name
            fee.amount = float(amount)
            fee.description = description
            fee.save()
            
            return JsonResponse({'success': True, 'message': f'Fee "{name}" updated successfully!'})
            
        except Exception as e:
            return JsonResponse({'success': False, 'message': str(e)})
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})


@login_required
@user_passes_test(is_admin)
def delete_fee(request, fee_id):
    """Delete fee"""
    if request.method == 'POST':
        try:
            fee = get_object_or_404(Fee, id=fee_id)
            fee_name = fee.name
            fee.delete()
            
            return JsonResponse({'success': True, 'message': f'Fee "{fee_name}" deleted successfully!'})
            
        except Exception as e:
            return JsonResponse({'success': False, 'message': str(e)})
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})


@login_required
@user_passes_test(is_admin)
def get_fee(request, fee_id):
    """Get fee data for editing"""
    try:
        fee = get_object_or_404(Fee, id=fee_id)
        
        fee_data = {
            'id': fee.id,
            'name': fee.name,
            'amount': float(fee.amount),
            'description': fee.description or '',
        }
        
        return JsonResponse({
            'success': True,
            'fee': fee_data
        })
        
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


@login_required
@user_passes_test(is_admin)
def student_payments(request, student_id):
    """Student payment details with fee management"""
    student = get_object_or_404(Student, id=student_id)
    
    # Get current session and term or use filters
    current_session = AcademicSession.objects.filter(is_current=True).first()
    current_term = Term.objects.filter(is_current=True).first()
    
    # Handle session/term selection from request
    selected_session_id = request.GET.get('session')
    selected_term_id = request.GET.get('term')
    
    if selected_session_id:
        try:
            selected_session = AcademicSession.objects.get(id=selected_session_id)
        except AcademicSession.DoesNotExist:
            selected_session = current_session
    else:
        selected_session = current_session
    
    if selected_term_id:
        try:
            selected_term = Term.objects.get(id=selected_term_id)
        except Term.DoesNotExist:
            selected_term = current_term
    else:
        selected_term = current_term
    
    # Get all sessions and terms for dropdowns
    sessions = AcademicSession.objects.filter(is_active=True).order_by('-start_date')
    terms = Term.objects.filter(is_active=True).order_by('session', 'name')
    
    # Filter terms by selected session if available
    if selected_session:
        available_terms = terms.filter(session=selected_session)
    else:
        available_terms = terms
    
    # Get all fees and student's payment status
    fees = Fee.objects.filter(is_active=True)
    fee_payments = []
    total_expected = 0
    total_paid = 0
    
    for fee in fees:
        expected_amount = fee.amount
        total_expected += expected_amount
        
        # Check if student has paid this fee for selected session/term
        payment = None
        if selected_session and selected_term:
            payment = StudentFeePayment.objects.filter(
                student=student,
                fee=fee,
                session=selected_session,
                term=selected_term
            ).first()
        
        paid_amount = payment.amount_paid if payment and payment.is_paid else 0
        total_paid += paid_amount
        
        fee_payments.append({
            'fee': fee,
            'expected': expected_amount,
            'paid': paid_amount,
            'balance': expected_amount - paid_amount,
            'is_paid': payment.is_paid if payment else False,
            'payment': payment,
            'payment_date': payment.payment_date if payment else None
        })
    
    # Calculate overall payment status
    balance = total_expected - total_paid
    if balance <= 0:
        payment_status = 'paid'
    elif total_paid > 0:
        payment_status = 'partial'
    else:
        payment_status = 'unpaid'
    
    context = {
        'student': student,
        'fee_payments': fee_payments,
        'sessions': sessions,
        'terms': available_terms,
        'selected_session': selected_session,
        'selected_term': selected_term,
        'current_session': current_session,
        'current_term': current_term,
        'total_expected': total_expected,
        'total_paid': total_paid,
        'balance': balance,
        'payment_status': payment_status,
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/student_payments.html', context)


@login_required
@user_passes_test(is_admin)
def update_payment_status(request, student_id):
    """Update payment status for a student's fee"""
    if request.method == 'POST':
        try:
            student = get_object_or_404(Student, id=student_id)
            fee_id = request.POST.get('fee_id')
            session_id = request.POST.get('session_id')
            term_id = request.POST.get('term_id')
            is_paid = request.POST.get('is_paid') == 'true'
            amount_paid = request.POST.get('amount_paid', 0)
            
            fee = get_object_or_404(Fee, id=fee_id)
            session = get_object_or_404(AcademicSession, id=session_id)
            term = get_object_or_404(Term, id=term_id)
            
            # Get or create payment record
            payment, created = StudentFeePayment.objects.get_or_create(
                student=student,
                fee=fee,
                session=session,
                term=term,
                defaults={
                    'amount_paid': float(amount_paid) if amount_paid else fee.amount,
                    'is_paid': is_paid
                }
            )
            
            if not created:
                payment.is_paid = is_paid
                payment.amount_paid = float(amount_paid) if amount_paid else fee.amount
                payment.save()
            
            messages.success(request, f'Payment status updated for {fee.name}')
            return JsonResponse({'success': True, 'message': 'Payment status updated successfully'})
            
        except Exception as e:
            return JsonResponse({'success': False, 'message': str(e)})
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})


@login_required
@user_passes_test(is_admin)
def results_dashboard(request):
    """Results management page with pagination and filtering"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    # Get filter parameters
    class_filter = request.GET.get('class')
    subject_filter = request.GET.get('subject')
    session_filter = request.GET.get('session')
    term_filter = request.GET.get('term')
    type_filter = request.GET.get('type')
    per_page = request.GET.get('per_page', '50')
    
    # Build results queryset
    results = Result.objects.select_related('student', 'subject', 'student__current_class').all()
    
    # Apply filters
    if class_filter:
        results = results.filter(student__current_class_id=class_filter)
    if subject_filter:
        results = results.filter(subject_id=subject_filter)
    if session_filter:
        results = results.filter(session_id=session_filter)
    if term_filter:
        results = results.filter(term_id=term_filter)
    if type_filter:
        results = results.filter(assessment_type=type_filter)
    
    # Order by most recent
    results = results.order_by('-created_at', 'student__name')
    
    # Handle pagination
    try:
        per_page_int = int(per_page) if per_page != 'all' else None
    except ValueError:
        per_page_int = 50
    
    if per_page_int:
        paginator = Paginator(results, per_page_int)
        page_number = request.GET.get('page')
        page_obj = paginator.get_page(page_number)
        results_list = page_obj
    else:
        results_list = results
        page_obj = None
    
    # Get filter options
    classes = Class.objects.filter(is_active=True)
    subjects = Subject.objects.filter(is_active=True)
    sessions = AcademicSession.objects.filter(is_active=True).order_by('-start_date')
    terms = Term.objects.filter(is_active=True).order_by('session', 'name')
    
    # Get recent results (last 5)
    recent_results = Result.objects.select_related('student', 'subject').order_by('-created_at')[:5]
    
    # Calculate statistics
    total_results = results.count()
    avg_score = results.aggregate(avg_score=models.Avg('score'))['avg_score'] or 0
    
    # Grade distribution
    grade_distribution = {}
    for result in results:
        grade = result.grade
        grade_distribution[grade] = grade_distribution.get(grade, 0) + 1
    
    context = {
        'results': results_list,
        'page_obj': page_obj,
        'recent_results': recent_results,
        'classes': classes,
        'subjects': subjects,
        'sessions': sessions,
        'terms': terms,
        'selected_class': class_filter,
        'selected_subject': subject_filter,
        'selected_session': session_filter,
        'selected_term': term_filter,
        'selected_type': type_filter,
        'per_page': per_page,
        'total_results': total_results,
        'avg_score': round(avg_score, 2),
        'grade_distribution': grade_distribution,
        'config': SystemConfiguration.objects.first(),
        'pagination_options': ['50', '100', '200', '500', '1000', '5000', 'all'],
        'assessment_types': ['exam', 'test', 'quiz', 'assignment'],
    }
    
    return render(request, 'core/admin/results_dashboard.html', context)


@login_required
@user_passes_test(is_admin)
def export_results(request):
    """Export results to CSV with customized filename"""
    # Get filter parameters (same as results_dashboard)
    class_filter = request.GET.get('class')
    subject_filter = request.GET.get('subject')
    session_filter = request.GET.get('session')
    term_filter = request.GET.get('term')
    type_filter = request.GET.get('type')
    per_page = request.GET.get('per_page', '50')
    
    # Build results queryset with same filters
    results = Result.objects.select_related('student', 'subject', 'student__current_class').all()
    
    # Apply filters
    if class_filter:
        results = results.filter(student__current_class_id=class_filter)
    if subject_filter:
        results = results.filter(subject_id=subject_filter)
    if session_filter:
        results = results.filter(session_id=session_filter)
    if term_filter:
        results = results.filter(term_id=term_filter)
    if type_filter:
        results = results.filter(assessment_type=type_filter)
    
    # Order by most recent
    results = results.order_by('-created_at', 'student__name')
    
    # Apply pagination limit if not 'all'
    if per_page != 'all':
        try:
            per_page_int = int(per_page)
            results = results[:per_page_int]
        except ValueError:
            results = results[:50]
    
    # Generate filename based on filters
    filename_parts = ['results']
    
    if class_filter:
        try:
            class_obj = Class.objects.get(id=class_filter)
            filename_parts.append(f'class_{class_obj.name.replace(" ", "_")}')
        except Class.DoesNotExist:
            pass
    
    if subject_filter:
        try:
            subject_obj = Subject.objects.get(id=subject_filter)
            filename_parts.append(f'subject_{subject_obj.name.replace(" ", "_")}')
        except Subject.DoesNotExist:
            pass
    
    if session_filter:
        try:
            session_obj = AcademicSession.objects.get(id=session_filter)
            filename_parts.append(f'session_{session_obj.name.replace(" ", "_").replace("/", "_")}')
        except AcademicSession.DoesNotExist:
            pass
    
    if term_filter:
        try:
            term_obj = Term.objects.get(id=term_filter)
            filename_parts.append(f'term_{term_obj.get_name_display().replace(" ", "_")}')
        except Term.DoesNotExist:
            pass
    
    if type_filter:
        filename_parts.append(f'type_{type_filter}')
    
    if per_page != 'all':
        filename_parts.append(f'limit_{per_page}')
    
    # Add timestamp
    from datetime import datetime
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename_parts.append(timestamp)
    
    filename = '_'.join(filename_parts) + '.csv'
    
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    writer = csv.writer(response)
    writer.writerow([
        'Student Name', 'Student ID', 'Class', 'Subject', 'Session', 'Term', 
        'Assessment Type', 'Score', 'Grade', 'Date Created'
    ])
    
    for result in results:
        writer.writerow([
            result.student.name,
            result.student.student_id,
            result.student.current_class.name if result.student.current_class else 'N/A',
            result.subject.name,
            result.session.name if hasattr(result, 'session') and result.session else 'N/A',
            result.term.get_name_display() if hasattr(result, 'term') and result.term else 'N/A',
            result.assessment_type if hasattr(result, 'assessment_type') else 'N/A',
            result.score,
            result.grade,
            result.created_at.strftime('%Y-%m-%d %H:%M:%S') if hasattr(result, 'created_at') else 'N/A'
        ])
    
    return response


@login_required
@user_passes_test(is_admin)
def student_results(request):
    """Student Results page - detailed view of all student results"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    # Get filter parameters
    class_filter = request.GET.get('class')
    subject_filter = request.GET.get('subject')
    session_filter = request.GET.get('session')
    term_filter = request.GET.get('term')
    type_filter = request.GET.get('type')
    student_search = request.GET.get('student_search', '').strip()
    
    # Build results queryset with detailed information
    results = Result.objects.select_related(
        'student', 'subject', 'student__current_class'
    ).prefetch_related('student__results').all()
    
    # Apply filters
    if class_filter:
        results = results.filter(student__current_class_id=class_filter)
    if subject_filter:
        results = results.filter(subject_id=subject_filter)
    if session_filter:
        results = results.filter(session_id=session_filter)
    if term_filter:
        results = results.filter(term_id=term_filter)
    if type_filter:
        results = results.filter(assessment_type=type_filter)
    if student_search:
        results = results.filter(
            Q(student__student_id__icontains=student_search) |
            Q(student__name__icontains=student_search)
        )
    
    # Order by student name, then by date
    results = results.order_by('student__name', '-created_at')
    
    # Pagination
    paginator = Paginator(results, 50)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    # Get filter options
    classes = Class.objects.filter(is_active=True)
    subjects = Subject.objects.filter(is_active=True)
    sessions = AcademicSession.objects.filter(is_active=True).order_by('-start_date')
    terms = Term.objects.filter(is_active=True).order_by('session', 'name')
    
    context = {
        'results': page_obj,
        'classes': classes,
        'subjects': subjects,
        'sessions': sessions,
        'terms': terms,
        'selected_class': class_filter,
        'selected_subject': subject_filter,
        'selected_session': session_filter,
        'selected_term': term_filter,
        'selected_type': type_filter,
        'student_search': student_search,
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/student_results.html', context)


@login_required
@user_passes_test(is_admin)
def student_result_lookup(request, student_id):
    """Individual student result lookup page"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    try:
        student = Student.objects.get(id=student_id)
    except Student.DoesNotExist:
        messages.error(request, 'Student not found.')
        return redirect('core:results_dashboard')
    
    # Get filter parameters
    session_filter = request.GET.get('session')
    term_filter = request.GET.get('term')
    subject_filter = request.GET.get('subject')
    type_filter = request.GET.get('type')
    
    # Get student results
    results = Result.objects.filter(student=student).select_related('subject')
    
    # Apply filters
    if session_filter:
        results = results.filter(session_id=session_filter)
    if term_filter:
        results = results.filter(term_id=term_filter)
    if subject_filter:
        results = results.filter(subject_id=subject_filter)
    if type_filter:
        results = results.filter(assessment_type=type_filter)
    
    # Order by most recent
    results = results.order_by('-created_at')
    
    # Get filter options
    classes = Class.objects.filter(is_active=True)
    subjects = Subject.objects.filter(is_active=True)
    sessions = AcademicSession.objects.filter(is_active=True).order_by('-start_date')
    terms = Term.objects.filter(is_active=True).order_by('session', 'name')
    
    # Calculate statistics
    total_results = results.count()
    avg_score = results.aggregate(avg_score=models.Avg('score'))['avg_score'] or 0
    
    context = {
        'student': student,
        'results': results,
        'classes': classes,
        'subjects': subjects,
        'sessions': sessions,
        'terms': terms,
        'selected_session': session_filter,
        'selected_term': term_filter,
        'selected_subject': subject_filter,
        'selected_type': type_filter,
        'total_results': total_results,
        'avg_score': round(avg_score, 2),
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/student_result_lookup.html', context)


@login_required
@user_passes_test(is_admin)
def result_answer_details(request, result_id):
    """Get detailed answer information for a result"""
    try:
        result = get_object_or_404(Result, id=result_id)
        
        # Get the exam/test attempt to find the answers
        attempt = None
        if result.assessment_type == 'exam':
            attempt = ExamAttempt.objects.filter(
                student=result.student,
                exam__subject=result.subject,
                exam__session=result.session,
                exam__term=result.term
            ).first()
        elif result.assessment_type == 'test':
            attempt = TestAttempt.objects.filter(
                student=result.student,
                test__subject=result.subject,
                test__session=result.session,
                test__term=result.term
            ).first()
        
        if not attempt:
            messages.error(request, 'No attempt found for this result')
            return redirect('core:student_results')
        
        # Get all answers for this attempt
        if result.assessment_type == 'exam':
            answers = StudentAnswer.objects.filter(exam_attempt=attempt).select_related('question')
            questions = Question.objects.filter(exam=attempt.exam, assessment_type='EXAM').order_by('id')
        else:
            answers = StudentAnswer.objects.filter(test_attempt=attempt).select_related('question')
            questions = Question.objects.filter(test=attempt.test, assessment_type='TEST').order_by('id')
        
        # Create answer lookup
        answer_lookup = {answer.question.id: answer for answer in answers}
        
        # Calculate correct answers
        correct_answers = sum(1 for answer in answers if answer.selected_answer == answer.question.correct_answer)
        total_questions = questions.count()
        
        context = {
            'result': result,
            'attempt': attempt,
            'questions': questions,
            'answer_lookup': answer_lookup,
            'correct_answers': correct_answers,
            'total_questions': total_questions,
            'config': SystemConfiguration.objects.first(),
        }
        
        return render(request, 'core/admin/result_answer_details.html', context)
        
    except Exception as e:
        messages.error(request, f'Error loading answer details: {str(e)}')
        return redirect('core:student_results')


def search_student(request):
    """AJAX endpoint to search for students"""
    student_id = request.GET.get('student_id', '').strip()
    
    if not student_id:
        return JsonResponse({'success': False, 'message': 'Student ID is required'})
    
    try:
        student = Student.objects.select_related('current_class').get(student_id=student_id)
        return JsonResponse({
            'success': True,
            'student': {
                'id': student.id,
                'name': student.name,
                'student_id': student.student_id,
                'class_name': student.current_class.name if student.current_class else 'No Class'
            }
        })
    except Student.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Student not found'})


@login_required
@user_passes_test(is_admin)
def import_export_dashboard(request):
    """Import/Export dashboard"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    # Get recent logs
    recent_logs = ImportExportLog.objects.select_related(
        'session_filter', 'term_filter', 'class_filter', 'subject_filter'
    ).order_by('-created_at')[:10]
    
    # Get filter options
    sessions = AcademicSession.objects.filter(is_active=True).order_by('-start_date')
    terms = Term.objects.filter(is_active=True).order_by('session', 'name')
    classes = Class.objects.filter(is_active=True)
    subjects = Subject.objects.filter(is_active=True)
    
    context = {
        'recent_logs': recent_logs,
        'sessions': sessions,
        'terms': terms,
        'classes': classes,
        'subjects': subjects,
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/import_export_dashboard.html', context)


@login_required
@user_passes_test(is_admin)
def import_data(request, data_type):
    """Import data from file"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    if request.method == 'POST':
        # Handle file upload and import
        uploaded_file = request.FILES.get('import_file')
        session_id = request.POST.get('session')
        term_id = request.POST.get('term')
        class_id = request.POST.get('class')
        subject_id = request.POST.get('subject')
        duplicate_action = request.POST.get('duplicate_action', 'skip')
        
        if not uploaded_file:
            messages.error(request, 'Please select a file to import.')
            return redirect('core:import_export_dashboard')
        
        # Create import log
        import_log = ImportExportLog.objects.create(
            operation='import',
            data_type=data_type,
            file_name=uploaded_file.name,
            session_filter_id=session_id if session_id else None,
            term_filter_id=term_id if term_id else None,
            class_filter_id=class_id if class_id else None,
            subject_filter_id=subject_id if subject_id else None,
            created_by=request.user
        )
        
        try:
            # Process import based on data type
            success_count, error_count, errors = process_import(uploaded_file, data_type, import_log, duplicate_action)
            
            import_log.success_records = success_count
            import_log.error_records = error_count
            import_log.processed_records = success_count + error_count
            import_log.total_records = success_count + error_count
            import_log.status = 'completed' if error_count == 0 else 'failed'
            import_log.error_details = '\n'.join(errors) if errors else ''
            import_log.completed_at = timezone.now()
            import_log.save()
            
            if error_count == 0:
                messages.success(request, f'Successfully imported {success_count} {data_type} records.')
            else:
                messages.warning(request, f'Import completed with {error_count} errors. {success_count} records imported successfully.')
            
        except Exception as e:
            import_log.status = 'failed'
            import_log.error_details = str(e)
            import_log.completed_at = timezone.now()
            import_log.save()
            messages.error(request, f'Import failed: {str(e)}')
        
        return redirect('core:import_export_dashboard')
    
    # GET request - show import form
    context = {
        'data_type': data_type,
        'data_type_display': data_type.title(),
        'sessions': AcademicSession.objects.filter(is_active=True).order_by('-start_date'),
        'terms': Term.objects.filter(is_active=True).order_by('session', 'name'),
        'classes': Class.objects.filter(is_active=True),
        'subjects': Subject.objects.filter(is_active=True),
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/import_data.html', context)


@login_required
@user_passes_test(is_admin)
def export_data(request, data_type):
    """Export data to file"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    # Get filter parameters
    session_id = request.GET.get('session')
    term_id = request.GET.get('term')
    class_id = request.GET.get('class')
    subject_id = request.GET.get('subject')
    
    # Create export log
    export_log = ImportExportLog.objects.create(
        operation='export',
        data_type=data_type,
        session_filter_id=session_id if session_id else None,
        term_filter_id=term_id if term_id else None,
        class_filter_id=class_id if class_id else None,
        subject_filter_id=subject_id if subject_id else None,
        created_by=request.user
    )
    
    try:
        # Process export based on data type
        response, record_count = process_export(data_type, export_log)
        
        export_log.total_records = record_count
        export_log.processed_records = record_count
        export_log.success_records = record_count
        export_log.status = 'completed'
        export_log.completed_at = timezone.now()
        export_log.save()
        
        return response
        
    except Exception as e:
        export_log.status = 'failed'
        export_log.error_details = str(e)
        export_log.completed_at = timezone.now()
        export_log.save()
        messages.error(request, f'Export failed: {str(e)}')
        return redirect('core:import_export_dashboard')


@login_required
@user_passes_test(is_admin)
def import_export_logs(request):
    """View import/export logs"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    # Get filter parameters
    operation_filter = request.GET.get('operation')
    data_type_filter = request.GET.get('data_type')
    status_filter = request.GET.get('status')
    
    # Build logs queryset
    logs = ImportExportLog.objects.select_related(
        'session_filter', 'term_filter', 'class_filter', 'subject_filter', 'created_by'
    ).all()
    
    # Apply filters
    if operation_filter:
        logs = logs.filter(operation=operation_filter)
    if data_type_filter:
        logs = logs.filter(data_type=data_type_filter)
    if status_filter:
        logs = logs.filter(status=status_filter)
    
    # Pagination
    paginator = Paginator(logs, 50)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'logs': page_obj,
        'operation_filter': operation_filter,
        'data_type_filter': data_type_filter,
        'status_filter': status_filter,
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/import_export_logs.html', context)


@login_required
@user_passes_test(is_admin)
def import_export_log_detail(request, log_id):
    """View detailed import/export log"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    try:
        log = ImportExportLog.objects.select_related(
            'session_filter', 'term_filter', 'class_filter', 'subject_filter', 'created_by'
        ).get(id=log_id)
    except ImportExportLog.DoesNotExist:
        messages.error(request, 'Log not found.')
        return redirect('core:import_export_logs')
    
    context = {
        'log': log,
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/import_export_log_detail.html', context)



def process_import(uploaded_file, data_type, import_log, duplicate_action='skip'):
    """Process import file based on data type"""
    # Remove pandas import and use tablib instead
    import tablib
    
    try:
        # Read file based on extension
        if uploaded_file.name.endswith('.csv'):
            dataset = tablib.Dataset().load(uploaded_file.read().decode('utf-8'), format='csv')
        elif uploaded_file.name.endswith(('.xlsx', '.xls')):
            dataset = tablib.Dataset().load(uploaded_file.read(), format='xlsx')
        else:
            raise ValueError("Unsupported file format. Please use CSV or Excel files.")
        
        success_count = 0
        error_count = 0
        errors = []
        
        # Process based on data type
        if data_type == 'students':
            success_count, error_count, errors = import_students(dataset, import_log, duplicate_action)
        elif data_type == 'classes':
            success_count, error_count, errors = import_classes(dataset, import_log, duplicate_action)
        elif data_type == 'subjects':
            success_count, error_count, errors = import_subjects(dataset, import_log, duplicate_action)
        elif data_type == 'results':
            success_count, error_count, errors = import_results(dataset, import_log, duplicate_action)
        else:
            raise ValueError(f"Import not implemented for {data_type}")
        
        return success_count, error_count, errors
        
    except Exception as e:
        raise e


def process_export(data_type, export_log):
    """Process export based on data type"""
    import tablib
    from datetime import datetime
    
    # Build filename
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"{data_type}_export_{timestamp}.csv"
    
    # Get data based on type
    if data_type == 'students':
        data, headers, record_count = export_students(export_log)
    elif data_type == 'classes':
        data, headers, record_count = export_classes(export_log)
    elif data_type == 'subjects':
        data, headers, record_count = export_subjects(export_log)
    elif data_type == 'results':
        data, headers, record_count = export_results_data(export_log)
    else:
        raise ValueError(f"Export not implemented for {data_type}")
    
    # Create dataset
    dataset = tablib.Dataset()
    dataset.headers = headers
    for row in data:
        dataset.append(row)
    
    # Create CSV response
    response = HttpResponse(dataset.csv, content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    
    return response, record_count


def import_students(dataset, import_log, duplicate_action='skip'):
    """Import students from Dataset"""
    success_count = 0
    error_count = 0
    errors = []
    
    required_columns = ['name', 'student_id']
    
    # Check required columns
    if not dataset.headers:
        raise ValueError("No headers found in the file")
    
    missing_columns = [col for col in required_columns if col not in dataset.headers]
    if missing_columns:
        raise ValueError(f"Missing required columns: {', '.join(missing_columns)}")
    
    for index, row in enumerate(dataset):
        try:
            # Convert row to dictionary
            row_dict = dict(zip(dataset.headers, row))
            
            # Check if student already exists
            existing_student = Student.objects.filter(student_id=row_dict['student_id']).first()
            if existing_student:
                if duplicate_action == 'skip':
                    errors.append(f"Row {index + 1}: Student with ID {row_dict['student_id']} already exists - skipped")
                    error_count += 1
                    continue
                elif duplicate_action == 'override':
                    # Update existing student
                    existing_student.name = row_dict['name']
                    existing_student.email = row_dict.get('email', '')
                    existing_student.phone = row_dict.get('phone', '')
                    existing_student.address = row_dict.get('address', '')
                    if 'class_name' in row_dict and row_dict['class_name']:
                        current_class, _ = Class.objects.get_or_create(
                            name=row_dict['class_name'],
                            defaults={'is_active': True}
                        )
                        existing_student.current_class = current_class
                    existing_student.save()
                    success_count += 1
                    continue
            
            # Get or create class if specified
            current_class = None
            if 'class_name' in row_dict and row_dict['class_name']:
                current_class, _ = Class.objects.get_or_create(
                    name=row_dict['class_name'],
                    defaults={'is_active': True}
                )
            
            # Create student
            Student.objects.create(
                name=row_dict['name'],
                student_id=row_dict['student_id'],
                current_class=current_class,
                email=row_dict.get('email', ''),
                phone=row_dict.get('phone', ''),
                address=row_dict.get('address', ''),
                is_active=True
            )
            success_count += 1
            
        except Exception as e:
            errors.append(f"Row {index + 1}: {str(e)}")
            error_count += 1
    
    return success_count, error_count, errors


def import_classes(dataset, import_log, duplicate_action='skip'):
    """Import classes from Dataset"""
    success_count = 0
    error_count = 0
    errors = []
    
    required_columns = ['name']
    
    # Check required columns
    if not dataset.headers:
        raise ValueError("No headers found in the file")
    
    missing_columns = [col for col in required_columns if col not in dataset.headers]
    if missing_columns:
        raise ValueError(f"Missing required columns: {', '.join(missing_columns)}")
    
    for index, row in enumerate(dataset):
        try:
            row_dict = dict(zip(dataset.headers, row))
            
            # Check if class already exists
            if Class.objects.filter(name=row_dict['name']).exists():
                errors.append(f"Row {index + 1}: Class {row_dict['name']} already exists")
                error_count += 1
                continue
            
            # Create class
            Class.objects.create(
                name=row_dict['name'],
                description=row_dict.get('description', ''),
                is_active=True
            )
            success_count += 1
            
        except Exception as e:
            errors.append(f"Row {index + 1}: {str(e)}")
            error_count += 1
    
    return success_count, error_count, errors


def import_subjects(dataset, import_log, duplicate_action='skip'):
    """Import subjects from Dataset"""
    success_count = 0
    error_count = 0
    errors = []
    
    required_columns = ['name', 'code']
    
    # Check required columns
    if not dataset.headers:
        raise ValueError("No headers found in the file")
    
    missing_columns = [col for col in required_columns if col not in dataset.headers]
    if missing_columns:
        raise ValueError(f"Missing required columns: {', '.join(missing_columns)}")
    
    for index, row in enumerate(dataset):
        try:
            row_dict = dict(zip(dataset.headers, row))
            
            # Check if subject already exists
            if Subject.objects.filter(code=row_dict['code']).exists():
                errors.append(f"Row {index + 1}: Subject with code {row_dict['code']} already exists")
                error_count += 1
                continue
            
            # Create subject
            Subject.objects.create(
                name=row_dict['name'],
                code=row_dict['code'],
                description=row_dict.get('description', ''),
                is_active=True
            )
            success_count += 1
            
        except Exception as e:
            errors.append(f"Row {index + 1}: {str(e)}")
            error_count += 1
    
    return success_count, error_count, errors


def import_results(dataset, import_log, duplicate_action='skip'):
    """Import results from Dataset"""
    success_count = 0
    error_count = 0
    errors = []
    
    required_columns = ['student_id', 'subject_code', 'score', 'assessment_type']
    
    # Check required columns
    if not dataset.headers:
        raise ValueError("No headers found in the file")
    
    missing_columns = [col for col in required_columns if col not in dataset.headers]
    if missing_columns:
        raise ValueError(f"Missing required columns: {', '.join(missing_columns)}")
    
    for index, row in enumerate(dataset):
        try:
            row_dict = dict(zip(dataset.headers, row))
            
            # Get student
            try:
                student = Student.objects.get(student_id=row_dict['student_id'])
            except Student.DoesNotExist:
                errors.append(f"Row {index + 1}: Student with ID {row_dict['student_id']} not found")
                error_count += 1
                continue
            
            # Get subject
            try:
                subject = Subject.objects.get(code=row_dict['subject_code'])
            except Subject.DoesNotExist:
                errors.append(f"Row {index + 1}: Subject with code {row_dict['subject_code']} not found")
                error_count += 1
                continue
            
            # Calculate grade
            score = float(row_dict['score'])
            config = SystemConfiguration.objects.first()
            if config:
                if score >= config.grade_a_min:
                    grade = 'A'
                elif score >= config.grade_b_min:
                    grade = 'B'
                elif score >= config.grade_c_min:
                    grade = 'C'
                elif score >= config.grade_d_min:
                    grade = 'D'
                else:
                    grade = 'F'
            else:
                grade = 'A' if score >= 75 else 'B' if score >= 60 else 'C' if score >= 50 else 'D' if score >= 40 else 'F'
            
            # Create result
            Result.objects.create(
                student=student,
                subject=subject,
                assessment_type=row_dict['assessment_type'],
                score=score,
                grade=grade,
                session=import_log.session_filter,
                term=import_log.term_filter
            )
            success_count += 1
            
        except Exception as e:
            errors.append(f"Row {index + 1}: {str(e)}")
            error_count += 1
    
    return success_count, error_count, errors


def export_students(export_log):
    """Export students data"""
    students = Student.objects.select_related('current_class').all()
    
    # Apply filters
    if export_log.class_filter:
        students = students.filter(current_class=export_log.class_filter)
    
    headers = ['name', 'student_id', 'class_name', 'email', 'phone', 'address', 'is_active', 'created_at']
    data = []
    for student in students:
        data.append([
            student.name,
            student.student_id,
            student.current_class.name if student.current_class else '',
            student.email,
            student.phone,
            student.address,
            student.is_active,
            student.created_at.strftime('%Y-%m-%d %H:%M:%S')
        ])
    
    return data, headers, len(data)


def export_classes(export_log):
    """Export classes data"""
    classes = Class.objects.all()
    
    headers = ['name', 'description', 'is_active', 'created_at']
    data = []
    for cls in classes:
        data.append([
            cls.name,
            cls.description,
            cls.is_active,
            cls.created_at.strftime('%Y-%m-%d %H:%M:%S')
        ])
    
    return data, headers, len(data)


def export_subjects(export_log):
    """Export subjects data"""
    subjects = Subject.objects.all()
    
    headers = ['name', 'code', 'description', 'is_active', 'created_at']
    data = []
    for subject in subjects:
        data.append([
            subject.name,
            subject.code,
            subject.description,
            subject.is_active,
            subject.created_at.strftime('%Y-%m-%d %H:%M:%S')
        ])
    
    return data, headers, len(data)


def export_results_data(export_log):
    """Export results data"""
    results = Result.objects.select_related('student', 'subject', 'session', 'term').all()
    
    # Apply filters
    if export_log.session_filter:
        results = results.filter(session=export_log.session_filter)
    if export_log.term_filter:
        results = results.filter(term=export_log.term_filter)
    if export_log.class_filter:
        results = results.filter(student__current_class=export_log.class_filter)
    if export_log.subject_filter:
        results = results.filter(subject=export_log.subject_filter)
    
    headers = ['student_name', 'student_id', 'subject_name', 'subject_code', 'assessment_type', 
               'score', 'grade', 'session', 'term', 'created_at']
    data = []
    for result in results:
        data.append([
            result.student.name,
            result.student.student_id,
            result.subject.name,
            result.subject.code,
            result.assessment_type,
            result.score,
            result.grade,
            result.session.name if result.session else '',
            result.term.name if result.term else '',
            result.created_at.strftime('%Y-%m-%d %H:%M:%S')
        ])
    
    return data, headers, len(data)

@login_required
@user_passes_test(is_admin)
def timetable_dashboard(request):
    """Timetable dashboard - placeholder for now"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    context = {
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/timetable_dashboard.html', context)


@login_required
@user_passes_test(is_admin)
def create_timetable(request):
    """Create timetable - placeholder for now"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    messages.info(request, 'Timetable creation feature coming soon!')
    return redirect('core:timetable_dashboard')


@login_required
@user_passes_test(is_admin)
def timetable_detail(request, timetable_id):
    """Timetable detail - placeholder for now"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    messages.info(request, 'Timetable detail feature coming soon!')
    return redirect('core:timetable_dashboard')


@login_required
@user_passes_test(is_admin)
def edit_timetable(request, timetable_id):
    """Edit timetable - placeholder for now"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    messages.info(request, 'Timetable editing feature coming soon!')
    return redirect('core:timetable_dashboard')


@login_required
@user_passes_test(is_admin)
def delete_timetable(request, timetable_id):
    """Delete timetable - placeholder for now"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    messages.info(request, 'Timetable deletion feature coming soon!')
    return redirect('core:timetable_dashboard')


@login_required
@user_passes_test(is_admin)
def toggle_timetable_status(request, timetable_id):
    """Toggle timetable status - placeholder for now"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    messages.info(request, 'Timetable status toggle feature coming soon!')
    return redirect('core:timetable_dashboard')


@login_required
@user_passes_test(is_admin)
def add_timetable_entry(request, timetable_id):
    """Add timetable entry - placeholder for now"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    messages.info(request, 'Timetable entry creation feature coming soon!')
    return redirect('core:timetable_dashboard')


@login_required
@user_passes_test(is_admin)
def edit_timetable_entry(request, entry_id):
    """Edit timetable entry - placeholder for now"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    messages.info(request, 'Timetable entry editing feature coming soon!')
    return redirect('core:timetable_dashboard')


@login_required
@user_passes_test(is_admin)
def delete_timetable_entry(request, entry_id):
    """Delete timetable entry - placeholder for now"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    messages.info(request, 'Timetable entry deletion feature coming soon!')
    return redirect('core:timetable_dashboard')


@login_required
@user_passes_test(is_admin)
def toggle_entry_availability(request, entry_id):
    """Toggle entry availability - placeholder for now"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    messages.info(request, 'Entry availability toggle feature coming soon!')
    return redirect('core:timetable_dashboard')


@login_required
@user_passes_test(is_admin)
def configurations(request):
    """System configurations page"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    config = SystemConfiguration.objects.first()
    if not config:
        config = SystemConfiguration.objects.create()

    # Get current session and terms
    current_session = AcademicSession.objects.filter(is_active=True).first()
    
    # Get terms for current session
    term1 = term2 = term3 = None
    if current_session:
        terms = Term.objects.filter(session=current_session).order_by('name')
        for term in terms:
            if term.name == '1st Term':
                term1 = term
            elif term.name == '2nd Term':
                term2 = term
            elif term.name == '3rd Term':
                term3 = term

    # Get past sessions
    past_sessions = AcademicSession.objects.all().order_by('-start_date')
    all_sessions = AcademicSession.objects.all().order_by('-start_date')
    
    # Get fees and payment configurations
    fees = Fee.objects.all()
    payment_configs = PaymentConfiguration.objects.all().order_by('-session__start_date', 'term__id')

    # Get all terms for payment configuration
    all_terms = Term.objects.all().order_by('id')

    context = {
        'config': config,
        'fees': fees,
        'current_session': current_session,
        'term1': term1,
        'term2': term2,
        'term3': term3,
        'past_sessions': past_sessions,
        'all_sessions': all_sessions,
        'all_terms': all_terms,
        'payment_configs': payment_configs,
    }
    
    return render(request, 'core/admin/configurations.html', context)


@login_required
@user_passes_test(is_admin)
def update_configuration(request):
    """Update system configuration"""
    if request.method == 'POST':
        try:
            config = SystemConfiguration.objects.first()
            if not config:
                config = SystemConfiguration.objects.create()
            
            # Update basic settings
            config.school_name = request.POST.get('school_name', config.school_name)
            config.school_code = request.POST.get('school_code', config.school_code)
            config.id_count_start = int(request.POST.get('id_count_start', config.id_count_start))
            config.max_pc_connections = int(request.POST.get('max_pc_connections', config.max_pc_connections))
            
            # Update checkbox settings
            config.show_fee_status = request.POST.get('show_fee_status') == 'on'
            config.auto_promote = request.POST.get('auto_promote') == 'on'
            
            # Update session date if provided
            session_date = request.POST.get('current_session_date')
            if session_date:
                from datetime import datetime
                config.current_session_date = datetime.strptime(session_date, '%Y-%m-%d').date()
            
            # Update grading system
            config.grade_a_min = int(request.POST.get('grade_a_min', config.grade_a_min))
            config.grade_a_max = int(request.POST.get('grade_a_max', config.grade_a_max))
            config.grade_b_min = int(request.POST.get('grade_b_min', config.grade_b_min))
            config.grade_b_max = int(request.POST.get('grade_b_max', config.grade_b_max))
            config.grade_c_min = int(request.POST.get('grade_c_min', config.grade_c_min))
            config.grade_c_max = int(request.POST.get('grade_c_max', config.grade_c_max))
            config.grade_d_min = int(request.POST.get('grade_d_min', config.grade_d_min))
            config.grade_d_max = int(request.POST.get('grade_d_max', config.grade_d_max))
            config.grade_e_min = int(request.POST.get('grade_e_min', config.grade_e_min))
            config.grade_e_max = int(request.POST.get('grade_e_max', config.grade_e_max))
            config.grade_f_min = int(request.POST.get('grade_f_min', config.grade_f_min))
            config.grade_f_max = int(request.POST.get('grade_f_max', config.grade_f_max))
            
            config.save()
            
            messages.success(request, 'Configuration updated successfully!')
            return JsonResponse({'success': True, 'message': 'Configuration updated successfully!'})
            
        except Exception as e:
            messages.error(request, f'Error updating configuration: {str(e)}')
            return JsonResponse({'success': False, 'message': str(e)})
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})


@login_required
@user_passes_test(is_admin)
def update_current_session(request):
    """Update current session and term configuration"""
    if request.method == 'POST':
        try:
            # Get or create current session
            session_name = request.POST.get('session_name')
            session_start = request.POST.get('session_start_date')
            session_end = request.POST.get('session_end_date')
            
            # Update or create session and set as current
            current_session, created = AcademicSession.objects.get_or_create(
                name=session_name,
                defaults={
                    'start_date': session_start,
                    'end_date': session_end,
                    'is_active': True,
                    'is_current': True  # Set as current
                }
            )
            
            if not created:
                current_session.start_date = session_start
                current_session.end_date = session_end
                current_session.is_current = True  # Set as current
                current_session.save()
            
            # Deactivate other sessions (remove current flag)
            AcademicSession.objects.exclude(id=current_session.id).update(is_current=False)
            
            # Update terms - FIXED: Now properly setting is_current flag
            term_data = [
                ('1st', request.POST.get('term1_start_date'), request.POST.get('term1_end_date'), True),  # 1st term is current
                ('2nd', request.POST.get('term2_start_date'), request.POST.get('term2_end_date'), False),
                ('3rd', request.POST.get('term3_start_date'), request.POST.get('term3_end_date'), False),
            ]
            
            # First, remove current flag from all terms
            Term.objects.filter(session=current_session).update(is_current=False)
            
            for term_name, start_date, end_date, is_current in term_data:
                if start_date and end_date:
                    term, created = Term.objects.get_or_create(
                        session=current_session,
                        name=term_name,
                        defaults={
                            'start_date': start_date,
                            'end_date': end_date,
                            'is_active': True,
                            'is_current': is_current  # Set current flag
                        }
                    )
                    
                    if not created:
                        term.start_date = start_date
                        term.end_date = end_date
                        term.is_current = is_current  # Set current flag
                        term.save()
            
            # Update auto promote setting
            config = SystemConfiguration.objects.first()
            if config:
                config.auto_promote = request.POST.get('auto_promote') == 'on'
                config.current_session_date = session_end  # Update the promotion date
                config.save()
            
            return JsonResponse({
                'success': True,
                'message': 'Session configuration updated successfully!'
            })
            
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error updating session configuration: {str(e)}'
            })
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})

@login_required
@user_passes_test(is_admin)
def add_past_session(request):
    """Add past session data"""
    if request.method == 'POST':
        try:
            session_name = request.POST.get('session_name')
            session_start = request.POST.get('session_start_date')
            session_end = request.POST.get('session_end_date')
            
            # Create past session
            past_session = AcademicSession.objects.create(
                name=session_name,
                start_date=session_start,
                end_date=session_end,
                is_active=False
            )
            
            # Create terms for past session
            term_data = [
                ('1st Term', request.POST.get('past_term1_start'), request.POST.get('past_term1_end')),
                ('2nd Term', request.POST.get('past_term2_start'), request.POST.get('past_term2_end')),
                ('3rd Term', request.POST.get('past_term3_start'), request.POST.get('past_term3_end')),
            ]
            
            for term_name, start_date, end_date in term_data:
                if start_date and end_date:
                    Term.objects.create(
                        session=past_session,
                        name=term_name,
                        start_date=start_date,
                        end_date=end_date,
                        is_active=False
                    )
            
            messages.success(request, f'Past session {session_name} added successfully!')
            return redirect('core:configurations')
            
        except Exception as e:
            messages.error(request, f'Error adding past session: {str(e)}')
            return redirect('core:configurations')
    
    return redirect('core:configurations')


@login_required
@user_passes_test(is_admin)
def delete_session(request, session_id):
    """Delete a session"""
    if request.method == 'POST':
        try:
            session = get_object_or_404(AcademicSession, id=session_id)
            
            if session.is_active:
                return JsonResponse({
                    'success': False,
                    'message': 'Cannot delete active session'
                })
            
            session_name = session.name
            session.delete()
            
            return JsonResponse({
                'success': True,
                'message': f'Session {session_name} deleted successfully'
            })
            
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error deleting session: {str(e)}'
            })
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})


@login_required
@user_passes_test(is_admin)
def add_payment_config(request):
    """Add payment configuration for session/term"""
    if request.method == 'POST':
        try:
            session_id = request.POST.get('session_id')
            term_id = request.POST.get('term_id')
            fee_ids = request.POST.getlist('fees')

            if not session_id or not term_id:
                messages.error(request, 'Session and term are required')
                return redirect('core:configurations')

            session = get_object_or_404(AcademicSession, id=session_id)
            term = get_object_or_404(Term, id=term_id)

            # Check if configuration already exists
            config, created = PaymentConfiguration.objects.get_or_create(
                session=session,
                term=term,
                defaults={'is_active': True}
            )

            if not created:
                messages.warning(request, f'Payment configuration for {session.name} - {term.name} already exists')
            else:
                # Add selected fees
                if fee_ids:
                    fees = Fee.objects.filter(id__in=fee_ids)
                    config.fees.set(fees)
                
                messages.success(request, f'Payment configuration created for {session.name} - {term.name}')
            
        except Exception as e:
            messages.error(request, f'Error adding payment configuration: {str(e)}')
            return redirect('core:configurations')
    
    return redirect('core:configurations')


@login_required
@user_passes_test(is_admin)
def delete_payment_config(request, config_id):
    """Delete payment configuration"""
    if request.method == 'POST':
        try:
            config = get_object_or_404(PaymentConfiguration, id=config_id)
            session_name = config.session.name
            term_name = config.term.name
            config.delete()
            
            return JsonResponse({
                'success': True,
                'message': f'Payment configuration for {session_name} - {term_name} deleted successfully'
            })
            
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error deleting payment configuration: {str(e)}'
            })
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})


@login_required
@user_passes_test(is_admin)
def get_payment_config(request, config_id):
    """Get payment configuration data for editing"""
    try:
        config = get_object_or_404(PaymentConfiguration, id=config_id)
        all_fees = Fee.objects.all()
        
        config_data = {
            'id': config.id,
            'session_name': config.session.name,
            'term_name': config.term.name,
            'fee_ids': list(config.fees.values_list('id', flat=True)),
        }
        
        fees_data = []
        for fee in all_fees:
            fees_data.append({
                'id': fee.id,
                'name': fee.name,
                'amount': str(fee.amount),
                'description': fee.description or '',
            })
        
        return JsonResponse({
            'success': True,
            'config': config_data,
            'all_fees': fees_data
        })
        
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


@login_required
@user_passes_test(is_admin)
def update_payment_config(request):
    """Update payment configuration"""
    if request.method == 'POST':
        try:
            config_id = request.POST.get('config_id')
            fee_ids = request.POST.getlist('fees')
            
            config = get_object_or_404(PaymentConfiguration, id=config_id)
            
            # Clear existing fees and add new ones
            config.fees.clear()
            if fee_ids:
                fees = Fee.objects.filter(id__in=fee_ids)
                config.fees.set(fees)
            
            return JsonResponse({
                'success': True,
                'message': f'Payment configuration for {config.session.name} - {config.term.name} updated successfully!'
            })
            
        except Exception as e:
            return JsonResponse({'success': False, 'message': str(e)})
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})


@login_required
@user_passes_test(is_admin)
def manage_sessions(request):
    """Manage academic sessions"""
    if request.method == 'POST':
        try:
            action = request.POST.get('action')
            
            if action == 'create':
                name = request.POST.get('name')
                start_date = request.POST.get('start_date')
                end_date = request.POST.get('end_date')
                is_current = request.POST.get('is_current') == 'on'
                
                session = AcademicSession.objects.create(
                    name=name,
                    start_date=start_date,
                    end_date=end_date,
                    is_current=is_current
                )
                
                # Create default terms for the session
                from datetime import datetime, timedelta
                start = datetime.strptime(start_date, '%Y-%m-%d').date()
                end = datetime.strptime(end_date, '%Y-%m-%d').date()
                
                # Calculate term dates (roughly divide the session into 3 terms)
                duration = (end - start).days
                term_duration = duration // 3
                
                terms_data = [
                    ('1st', start, start + timedelta(days=term_duration)),
                    ('2nd', start + timedelta(days=term_duration + 1), start + timedelta(days=2 * term_duration)),
                    ('3rd', start + timedelta(days=2 * term_duration + 1), end),
                ]
                
                for term_name, term_start, term_end in terms_data:
                    Term.objects.create(
                        session=session,
                        name=term_name,
                        start_date=term_start,
                        end_date=term_end
                    )
                
                messages.success(request, f'Academic session "{name}" created successfully with default terms!')
                
            elif action == 'set_current':
                session_id = request.POST.get('session_id')
                session = get_object_or_404(AcademicSession, id=session_id)
                session.is_current = True
                session.save()
                messages.success(request, f'"{session.name}" set as current session!')
                
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
    
    sessions = AcademicSession.objects.all().order_by('-start_date')
    context = {
        'sessions': sessions,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/manage_sessions.html', context)


@login_required
@user_passes_test(is_admin)
def manage_terms(request):
    """Manage academic terms"""
    if request.method == 'POST':
        try:
            action = request.POST.get('action')

            if action == 'add':
                session_id = request.POST.get('session_id')
                term_name = request.POST.get('term_name')
                start_date = request.POST.get('start_date')
                end_date = request.POST.get('end_date')
                is_active = request.POST.get('is_active') == 'on'

                session = get_object_or_404(AcademicSession, id=session_id)
                
                # Check if term already exists for this session
                if Term.objects.filter(session=session, name=term_name).exists():
                    return JsonResponse({
                        'success': False,
                        'message': f'{term_name} term already exists for {session.name}'
                    })

                term = Term.objects.create(
                    session=session,
                    name=term_name,
                    start_date=start_date,
                    end_date=end_date,
                    is_active=is_active
                )
                
                return JsonResponse({
                    'success': True,
                    'message': f'{term_name} term created successfully'
                })

            elif action == 'edit':
                term_id = request.POST.get('term_id')
                term_name = request.POST.get('term_name')
                start_date = request.POST.get('start_date')
                end_date = request.POST.get('end_date')
                is_active = request.POST.get('is_active') == 'on'

                term = get_object_or_404(Term, id=term_id)
                term.name = term_name
                term.start_date = start_date
                term.end_date = end_date
                term.is_active = is_active
                term.save()
                
                return JsonResponse({
                    'success': True,
                    'message': f'{term_name} term updated successfully'
                })

            elif action == 'activate':
                term_id = request.POST.get('term_id')
                term = get_object_or_404(Term, id=term_id)
                term.is_active = True
                term.save()
                
                return JsonResponse({
                    'success': True,
                    'message': f'{term.name} term activated successfully'
                })

            elif action == 'deactivate':
                term_id = request.POST.get('term_id')
                term = get_object_or_404(Term, id=term_id)
                term.is_active = False
                term.save()
                
                return JsonResponse({
                    'success': True,
                    'message': f'{term.name} term deactivated successfully'
                })

            elif action == 'delete':
                term_id = request.POST.get('term_id')
                term = get_object_or_404(Term, id=term_id)
                term_name = term.name
                term.delete()
                
                return JsonResponse({
                    'success': True,
                    'message': f'{term_name} term deleted successfully'
                })
            
            elif action == 'set_current':
                term_id = request.POST.get('term_id')
                term = get_object_or_404(Term, id=term_id)
                term.is_current = True
                term.save()
                messages.success(request, f'"{term}" set as current term!')
                
        except Exception as e:
            return JsonResponse({
                'success': False,
                'message': f'Error: {str(e)}'
            })

    # Handle GET request
    selected_session = None
    terms = []
    sessions = AcademicSession.objects.all().order_by('-start_date')
    
    session_id = request.GET.get('session')
    if session_id:
        try:
            selected_session = AcademicSession.objects.get(id=session_id)
            terms = Term.objects.filter(session=selected_session).order_by('name')
        except AcademicSession.DoesNotExist:
            pass
    
    context = {
        'sessions': sessions,
        'selected_session': selected_session,
        'terms': terms,
        'config': SystemConfiguration.objects.first(),
    }
    return render(request, 'core/admin/manage_terms.html', context)


@login_required
@user_passes_test(is_admin)
def get_term_details(request, term_id):
    """Get details for a specific term"""
    try:
        term = get_object_or_404(Term, id=term_id)
        
        term_data = {
            'id': term.id,
            'name': term.name,
            'session_id': term.session.id,
            'start_date': term.start_date.strftime('%Y-%m-%d') if term.start_date else '',
            'end_date': term.end_date.strftime('%Y-%m-%d') if term.end_date else '',
            'is_active': term.is_active,
        }
        
        return JsonResponse({
            'success': True,
            'term': term_data
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': f'Error loading term details: {str(e)}'
        })


@login_required
@user_passes_test(is_admin)
def get_session_terms(request, session_id):
    """Get terms for a specific session"""
    try:
        session = get_object_or_404(AcademicSession, id=session_id)
        terms = Term.objects.filter(session=session).order_by('name')
        
        terms_data = []
        for term in terms:
            terms_data.append({
                'id': term.id,
                'name': term.name,
                'start_date': term.start_date.strftime('%Y-%m-%d') if term.start_date else '',
                'end_date': term.end_date.strftime('%Y-%m-%d') if term.end_date else '',
            })
        
        session_data = {
            'id': session.id,
            'name': session.name,
        }
        
        return JsonResponse({
            'success': True,
            'session': session_data,
            'terms': terms_data
        })
        
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


@login_required
@user_passes_test(is_admin)
def manage_session_terms(request):
    """Manage terms for a session"""
    if request.method == 'POST':
        try:
            session_id = request.POST.get('session_id')
            session = get_object_or_404(AcademicSession, id=session_id)
            
            # Process each term (1st, 2nd, 3rd)
            for i in range(1, 4):
                term_name = f'{i}{"st" if i == 1 else "nd" if i == 2 else "rd"}'
                term_id = request.POST.get(f'term_{i}_id')
                start_date = request.POST.get(f'term_{i}_start')
                end_date = request.POST.get(f'term_{i}_end')
                
                if start_date and end_date:
                    from datetime import datetime
                    start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
                    end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
                    
                    if term_id:
                        # Update existing term
                        term = get_object_or_404(Term, id=term_id)
                        term.start_date = start_date
                        term.end_date = end_date
                        term.save()
                    else:
                        # Create new term
                        Term.objects.create(
                            name=term_name,
                            session=session,
                            start_date=start_date,
                            end_date=end_date
                        )
            
            return JsonResponse({'success': True, 'message': 'Terms updated successfully!'})
            
        except Exception as e:
            return JsonResponse({'success': False, 'message': str(e)})
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})


@login_required
@user_passes_test(is_admin)
def settings_dashboard(request):
    """Settings page"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    import sys
    import django
    import platform
    from datetime import datetime
    
    # Mock settings data
    settings_data = {
        'session_timeout': 30,
        'password_policy': 'medium',
        'force_https': False,
        'smtp_server': '',
        'smtp_port': 587,
        'email_username': '',
        'use_tls': True,
        'backup_frequency': 'weekly',
        'backup_retention': 30,
    }
    
    system_info = {
        'django_version': django.get_version(),
        'python_version': platform.python_version(),
        'database_info': 'SQLite',
        'server_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'uptime': '2 days, 5 hours',
    }
    
    context = {
        'settings': type('Settings', (), settings_data)(),
        'config': SystemConfiguration.objects.first(),
        **system_info,
    }
    
    return render(request, 'core/admin/settings_dashboard.html', context)



@login_required
@user_passes_test(is_admin)
def exam_control(request):
    """Exam control center (START) with real-time functionality"""
    if not request.user.is_superuser:
        return redirect('admin:login')
    
    # Handle POST requests for settings updates
    if request.method == 'POST':
        try:
            action = request.POST.get('action')
            config = SystemConfiguration.objects.first()
            if not config:
                config = SystemConfiguration.objects.create()
            
            if action == 'update_mobile_settings':
                allow_mobile = request.POST.get('allow_mobile_connections') == 'on'
                max_mobile_connections = int(request.POST.get('max_mobile_connections', 10))
                
                config.allow_mobile_connections = allow_mobile
                config.max_mobile_connections = max_mobile_connections
                config.save()
                
                messages.success(request, 'Mobile connection settings updated successfully!')
                
            elif action == 'update_connection_limit':
                max_connections = int(request.POST.get('max_pc_connections', 50))
                config.max_pc_connections = max_connections
                config.save()
                
                messages.success(request, 'Connection limit updated successfully!')
                
            elif action == 'toggle_assessment':
                assessment_type = request.POST.get('assessment_type')
                assessment_id = request.POST.get('assessment_id')
                is_available = request.POST.get('is_available') == 'true'
                
                if assessment_type == 'exam':
                    assessment = get_object_or_404(Exam, id=assessment_id)
                elif assessment_type == 'test':
                    assessment = get_object_or_404(Test, id=assessment_id)
                elif assessment_type == 'quiz':
                    assessment = get_object_or_404(Quiz, id=assessment_id)
                else:
                    raise ValueError('Invalid assessment type')
                
                assessment.is_available = is_available
                assessment.save()
                
                status = 'enabled' if is_available else 'disabled'
                messages.success(request, f'{assessment_type.title()} "{assessment.name}" {status} successfully!')
                
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
        
        return redirect('core:exam_control')
    
    # Get server information - Use user specified IP
    server_ip = '102.89.69.141:8000'
    
    # Get configuration
    config = SystemConfiguration.objects.first()
    if not config:
        config = SystemConfiguration.objects.create()
    
    # Get real-time connected devices
    connected_devices = ConnectedDevice.objects.filter(is_active=True).order_by('-connected_at')
    
    # Get filter options
    classes = Class.objects.filter(is_active=True).order_by('name')
    sessions = AcademicSession.objects.filter(is_active=True).order_by('-start_date')
    terms = Term.objects.filter(is_active=True).order_by('session', 'name')
    
    # Get all assessments with their current status
    exams = []
    for exam in Exam.objects.all().select_related('subject', 'class_level'):
        total_questions = Question.objects.filter(exam=exam).count()
        exams.append({
            'id': exam.id,
            'name': exam.name,
            'subject_name': exam.subject.name,
            'class_name': exam.class_level.get_name_display(),
            'class_id': exam.class_level.id,
            'session_id': getattr(exam, 'session_id', ''),
            'term_id': getattr(exam, 'term_id', ''),
            'duration_minutes': exam.duration_minutes,
            'total_questions': total_questions,
            'total_questions_needed': exam.total_questions_needed,
            'is_available': exam.is_available,
            'is_active': exam.is_active,
            'is_paused': exam.is_paused,
            'created_at': exam.created_at,
            'exam_type': exam.get_exam_type_display(),
        })
    
    tests = []
    for test in Test.objects.all().select_related('subject', 'class_level'):
        total_questions = Question.objects.filter(test=test).count()
        tests.append({
            'id': test.id,
            'name': test.name,
            'subject_name': test.subject.name,
            'class_name': test.class_level.get_name_display(),
            'class_id': test.class_level.id,
            'session_id': getattr(test, 'session_id', ''),
            'term_id': getattr(test, 'term_id', ''),
            'duration_minutes': test.duration_minutes,
            'total_questions': total_questions,
            'total_questions_needed': test.total_questions_needed,
            'is_available': test.is_available,
            'is_active': test.is_available,
            'is_paused': test.is_paused,
            'created_at': test.created_at,
        })
    
    quizzes = []
    for quiz in Quiz.objects.all().select_related('subject', 'class_level'):
        total_questions = Question.objects.filter(quiz=quiz).count()
        quizzes.append({
            'id': quiz.id,
            'name': quiz.name,
            'subject_name': quiz.subject.name,
            'class_name': quiz.class_level.get_name_display(),
            'class_id': quiz.class_level.id,
            'session_id': getattr(quiz, 'session_id', ''),
            'term_id': getattr(quiz, 'term_id', ''),
            'duration_minutes': quiz.duration_minutes,
            'total_questions': total_questions,
            'total_questions_needed': quiz.total_questions_needed,
            'is_available': quiz.is_available,
            'is_active': quiz.is_active,
            'is_paused': quiz.is_paused,
            'created_at': quiz.created_at,
        })
    
    # Calculate statistics
    total_assessments = len(exams) + len(tests) + len(quizzes)
    active_assessments = sum([
        len([e for e in exams if e['is_available']]),
        len([t for t in tests if t['is_available']]),
        len([q for q in quizzes if q['is_available']])
    ])
    
    # Get active exam attempts
    active_exam_attempts = ExamAttempt.objects.filter(is_completed=False).count()
    active_test_attempts = TestAttempt.objects.filter(is_completed=False).count()
    active_quiz_attempts = QuizAttempt.objects.filter(is_completed=False).count()
    total_active_attempts = active_exam_attempts + active_test_attempts + active_quiz_attempts
    
    context = {
        'server_ip': server_ip,
        'connected_devices': connected_devices,
        'total_connections': len(connected_devices),
        'max_connections': config.max_pc_connections,
        'max_pc_connections': config.max_pc_connections,
        'allow_mobile_connections': getattr(config, 'allow_mobile_connections', False),
        'max_mobile_connections': getattr(config, 'max_mobile_connections', 10),
        'classes': classes,
        'sessions': sessions,
        'terms': terms,
        'exams': exams,
        'tests': tests,
        'quizzes': quizzes,
        'total_assessments': total_assessments,
        'active_assessments': active_assessments,
        'total_active_attempts': total_active_attempts,
        'active_exam_attempts': active_exam_attempts,
        'active_test_attempts': active_test_attempts,
        'active_quiz_attempts': active_quiz_attempts,
        'config': config,
    }
    
    return render(request, 'core/admin/exam_control.html', context)


@login_required
@user_passes_test(is_admin)
def bulk_disconnect_devices(request):
    """Bulk disconnect selected devices"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            device_ids = data.get('device_ids', [])
            
            if not device_ids:
                return JsonResponse({'success': False, 'error': 'No devices selected'})
            
            # Disconnect devices
            disconnected_count = ConnectedDevice.objects.filter(
                id__in=device_ids, 
                is_active=True
            ).update(is_active=False)
            
            return JsonResponse({
                'success': True, 
                'message': f'{disconnected_count} device(s) disconnected successfully'
            })
            
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})
    
    return JsonResponse({'success': False, 'error': 'Invalid request method'})


@login_required
@user_passes_test(is_admin)
def toggle_assessment_availability(request):
    """Toggle assessment availability"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            assessment_type = data.get('type')
            assessment_id = data.get('id')
            is_available = data.get('is_available', False)
            
            if assessment_type == 'exam':
                assessment = get_object_or_404(Exam, id=assessment_id)
            elif assessment_type == 'test':
                assessment = get_object_or_404(Test, id=assessment_id)
            elif assessment_type == 'quiz':
                assessment = get_object_or_404(Quiz, id=assessment_id)
            else:
                return JsonResponse({'success': False, 'error': 'Invalid assessment type'})
            
            assessment.is_available = is_available
            assessment.save()
            
            return JsonResponse({
                'success': True, 
                'message': f'{assessment_type.title()} availability updated successfully'
            })
            
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})
    
    return JsonResponse({'success': False, 'error': 'Invalid request method'})


@login_required
@user_passes_test(is_admin)
def class_subjects_view(request, class_id):
    """View all subjects in a specific class with management options"""
    class_obj = get_object_or_404(Class, id=class_id)
    
    if request.method == 'POST':
        try:
            action = request.POST.get('action')
            
            if action == 'add_subject':
                subject_id = request.POST.get('subject_id')
                subject = get_object_or_404(Subject, id=subject_id)
                
                # Add subject to class (assuming many-to-many relationship)
                class_obj.subjects.add(subject)
                messages.success(request, f'Subject "{subject.name}" added to {class_obj.name}')
                
            elif action == 'remove_subject':
                subject_id = request.POST.get('subject_id')
                subject = get_object_or_404(Subject, id=subject_id)
                
                class_obj.subjects.remove(subject)
                messages.success(request, f'Subject "{subject.name}" removed from {class_obj.name}')
                
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
        
        return redirect('core:class_subjects_view', class_id=class_id)
    
    # Get subjects in this class
    class_subjects = class_obj.subjects.all() if hasattr(class_obj, 'subjects') else Subject.objects.filter(classes=class_obj)
    
    # Get available subjects not in this class
    available_subjects = Subject.objects.exclude(id__in=class_subjects.values_list('id', flat=True))
    
    context = {
        'class_obj': class_obj,
        'class_subjects': class_subjects,
        'available_subjects': available_subjects,
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/class_subjects.html', context)


@login_required
@user_passes_test(is_admin)
def student_subjects_view(request, student_id):
    """View all subjects enrolled by a student with management options"""
    student = get_object_or_404(Student, id=student_id)
    
    if request.method == 'POST':
        try:
            action = request.POST.get('action')
            
            if action == 'add_subject':
                subject_id = request.POST.get('subject_id')
                subject = get_object_or_404(Subject, id=subject_id)
                
                # Add subject to student
                student.subjects.add(subject)
                messages.success(request, f'Subject "{subject.name}" added to {student.name}')
                
            elif action == 'remove_subject':
                subject_id = request.POST.get('subject_id')
                subject = get_object_or_404(Subject, id=subject_id)
                
                student.subjects.remove(subject)
                messages.success(request, f'Subject "{subject.name}" removed from {student.name}')
                
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
        
        return redirect('core:student_subjects_view', student_id=student_id)
    
    # Get subjects enrolled by this student
    student_subjects = student.subjects.all()
    
    # Get available subjects for the student's class
    if student.current_class:
        available_subjects = Subject.objects.filter(classes=student.current_class).exclude(
            id__in=student_subjects.values_list('id', flat=True)
        )
    else:
        available_subjects = Subject.objects.exclude(id__in=student_subjects.values_list('id', flat=True))
    
    context = {
        'student': student,
        'student_subjects': student_subjects,
        'available_subjects': available_subjects,
        'subject_count': student_subjects.count(),
        'config': SystemConfiguration.objects.first(),
    }
    
    return render(request, 'core/admin/student_subjects.html', context)


@login_required
@user_passes_test(is_admin)
def export_students(request):
    """Export students data to CSV"""
    response = HttpResponse(content_type='text/csv')
    
    # Get current session for filename
    config = SystemConfiguration.objects.first()
    current_session = getattr(config, 'current_session', 'current')
    
    response['Content-Disposition'] = f'attachment; filename="students_export_{current_session}_{timezone.now().strftime("%Y%m%d_%H%M%S")}.csv"'
    
    writer = csv.writer(response)
    writer.writerow([
        'Student ID', 'Name', 'Email', 'Phone', 'Date of Birth', 'Gender',
        'Address', 'Current Class', 'Guardian Name', 'Guardian Phone',
        'Guardian Email', 'Is Active', 'Date Joined', 'Session'
    ])
    
    # Get students based on session filter if provided
    students = Student.objects.all().select_related('current_class')
    session_filter = request.GET.get('session')
    if session_filter:
        students = students.filter(session=session_filter)
    
    for student in students:
        writer.writerow([
            student.student_id,
            student.name,
            student.email,
            student.phone,
            student.date_of_birth,
            student.gender,
            student.address,
            student.current_class.name if student.current_class else '',
            student.guardian_name,
            student.guardian_phone,
            student.guardian_email,
            'Yes' if student.is_active else 'No',
            student.date_joined.strftime('%Y-%m-%d'),
            getattr(student, 'session', current_session)
        ])
    
    return response


@login_required
@user_passes_test(is_admin)
def export_subjects(request):
    """Export subjects data to CSV"""
    response = HttpResponse(content_type='text/csv')
    
    config = SystemConfiguration.objects.first()
    current_session = getattr(config, 'current_session', 'current')
    
    response['Content-Disposition'] = f'attachment; filename="subjects_export_{current_session}_{timezone.now().strftime("%Y%m%d_%H%M%S")}.csv"'
    
    writer = csv.writer(response)
    writer.writerow([
        'Subject Code', 'Subject Name', 'Description', 'Classes', 'Is Active', 'Created Date'
    ])
    
    subjects = Subject.objects.all().prefetch_related('classes')
    
    for subject in subjects:
        classes_list = ', '.join([cls.name for cls in subject.classes.all()])
        writer.writerow([
            subject.code,
            subject.name,
            subject.description,
            classes_list,
            'Yes' if subject.is_active else 'No',
            subject.created_at.strftime('%Y-%m-%d')
        ])
    
    return response


@login_required
@user_passes_test(is_admin)
def export_classes(request):
    """Export classes data to CSV"""
    response = HttpResponse(content_type='text/csv')
    
    config = SystemConfiguration.objects.first()
    current_session = getattr(config, 'current_session', 'current')
    
    response['Content-Disposition'] = f'attachment; filename="classes_export_{current_session}_{timezone.now().strftime("%Y%m%d_%H%M%S")}.csv"'
    
    writer = csv.writer(response)
    writer.writerow([
        'Class Name', 'Description', 'Student Count', 'Is Active', 'Created Date'
    ])
    
    classes = Class.objects.all().annotate(student_count=Count('students'))
    
    for cls in classes:
        writer.writerow([
            cls.name,
            cls.description,
            cls.student_count,
            'Yes' if cls.is_active else 'No',
            cls.created_at.strftime('%Y-%m-%d')
        ])
    
    return response


@login_required
@user_passes_test(is_admin)
def export_payments(request):
    """Export payment data to CSV"""
    response = HttpResponse(content_type='text/csv')
    
    config = SystemConfiguration.objects.first()
    current_session = getattr(config, 'current_session', 'current')
    
    # Get filter parameters
    session_filter = request.GET.get('session', current_session)
    term_filter = request.GET.get('term', '')
    
    filename_parts = ['payments_export']
    if session_filter:
        filename_parts.append(f'session_{session_filter}')
    if term_filter:
        filename_parts.append(f'term_{term_filter}')
    filename_parts.append(timezone.now().strftime("%Y%m%d_%H%M%S"))
    
    response['Content-Disposition'] = f'attachment; filename={"_".join(filename_parts)}.csv'
    
    writer = csv.writer(response)
    writer.writerow([
        'Student ID', 'Student Name', 'Class', 'Session', 'Term',
        'Fee Type', 'Amount', 'Status', 'Date Paid', 'Recorded By'
    ])
    
    # Get payments based on filters
    payments = Payment.objects.all().select_related('student', 'student__current_class', 'fee_type')
    
    if session_filter:
        payments = payments.filter(session=session_filter)
    if term_filter:
        payments = payments.filter(term=term_filter)
    
    for payment in payments:
        writer.writerow([
            payment.student.student_id,
            payment.student.name,
            payment.student.current_class.name if payment.student.current_class else '',
            payment.session,
            payment.term,
            payment.fee_type.name if payment.fee_type else '',
            payment.amount,
            payment.status,
            payment.date_paid.strftime('%Y-%m-%d') if payment.date_paid else '',
            payment.recorded_by.username if payment.recorded_by else ''
        ])
    
    return response


@login_required
@user_passes_test(is_admin)
def control_assessment(request):
    """Control assessment (start/pause/stop)"""
    return JsonResponse({'success': True})


@login_required
@user_passes_test(is_admin)
def connected_devices(request):
    """Get connected devices data for AJAX"""
    try:
        devices = ConnectedDevice.objects.filter(is_active=True).order_by('-connected_at')
        
        devices_data = []
        for device in devices:
            device_data = {
                'id': device.id,
                'device_name': device.device_name,
                'ip_address': device.ip_address,
                'connected_at': device.connected_at.strftime('%H:%M:%S'),
                'status': device.status,
                'progress_percentage': device.progress_percentage,
                'completed_count': device.completed_count,
                'current_student': None
            }
            
            if device.current_student:
                device_data['current_student'] = {
                    'student_id': device.current_student.student_id,
                    'name': device.current_student.name
                }
            
            devices_data.append(device_data)
        
        return JsonResponse({
            'success': True,
            'devices': devices_data
        })
        
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        })


@login_required
@user_passes_test(is_admin)
def disconnect_device(request, device_id):
    """Disconnect a specific device"""
    if request.method == 'POST':
        success = disconnect_device_session(device_id)
        if success:
            return JsonResponse({
                'success': True,
                'message': 'Device disconnected successfully'
            })
        else:
            return JsonResponse({
                'success': False,
                'error': 'Device not found'
            })
    
    return JsonResponse({
        'success': False,
        'error': 'Invalid request method'
    })


# AJAX endpoints
def get_subjects_by_class(request):
    class_id = request.GET.get('class_id')
    if not class_id:
        return JsonResponse({'subjects': []})
    
    subjects = Subject.objects.filter(class_offering_id=class_id, is_active=True)
    data = [{'id': s.id, 'name': s.name} for s in subjects]
    return JsonResponse({'subjects': data})


def get_class_subjects(request, class_id):
    """Get subjects for a specific class - used by tests page"""
    try:
        subjects = Subject.objects.filter(class_offering_id=class_id, is_active=True)
        data = [{'id': s.id, 'name': s.name, 'code': s.code} for s in subjects]
        return JsonResponse({'subjects': data})
    except Exception as e:
        return JsonResponse({'subjects': [], 'error': str(e)})


def search_students(request):
    """Search students by ID or name"""
    query = request.GET.get('q', '').strip()
    if not query:
        return JsonResponse({'students': []})
    
    # Search by student ID or name
    students = Student.objects.filter(
        Q(student_id__icontains=query) | Q(name__icontains=query),
        is_active=True
    ).select_related('current_class')[:10]  # Limit to 10 results
    
    student_data = []
    for student in students:
        student_data.append({
            'id': student.id,
            'name': student.name,
            'student_id': student.student_id,
            'current_class_name': student.current_class.get_name_display(),
            'current_class_id': student.current_class.id,
        })
    
    return JsonResponse({'students': student_data})


def get_student_details(request):
    """Get student details"""
    student_id = request.GET.get('student_id')
    if not student_id:
        return JsonResponse({'success': False, 'error': 'Student ID is required'})
    
    try:
        student = Student.objects.get(student_id=student_id)
        return JsonResponse({
            'success': True,
            'student': {
                'id': student.id,
                'name': student.name,
                'student_id': student.student_id,
                'current_class_id': student.current_class.id,
                'current_class_name': student.current_class.name,
                'date_admitted': student.date_admitted.strftime('%Y-%m-%d'),
                'is_active': student.is_active,
            }
        })
    except Student.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Student not found'})


def check_exam_status(request):
    """Check exam status for live updates"""
    return JsonResponse({'status': 'active'})


@login_required
@user_passes_test(is_admin)
def ajax_check_subject_code(request):
    """Check if subject code already exists"""
    code = request.GET.get('code', '').strip()
    if not code:
        return JsonResponse({'exists': False})
    
    exists = Subject.objects.filter(code__iexact=code).exists()
    return JsonResponse({'exists': exists})


@login_required
@user_passes_test(is_admin)
def ajax_search_subject(request):
    """Search for subject by code"""
    code = request.GET.get('code', '').strip()
    if not code:
        return JsonResponse({'success': False, 'error': 'Subject code is required'})
    
    try:
        subject = Subject.objects.get(code__iexact=code)
        return JsonResponse({
            'success': True,
            'subject': {
                'id': subject.id,
                'name': subject.name,
                'code': subject.code,
                'class_name': subject.class_offering.get_name_display(),
                'class_id': subject.class_offering.id,
                'is_active': subject.is_active
            }
        })
    except Subject.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Subject not found'})


# ============================================================================
# TIMETABLE VIEWS
# ============================================================================

@login_required
@user_passes_test(is_admin)
def timetable_list(request):
    """List all timetables"""
    timetables = Timetable.objects.all().select_related('session', 'term')
    sessions = AcademicSession.objects.filter(is_active=True).order_by('-start_date')
    terms = Term.objects.filter(is_active=True).order_by('session', 'name')
    
    context = {
        'timetables': timetables,
        'sessions': sessions,
        'terms': terms,
    }
    return render(request, 'core/admin/timetable_list.html', context)


@login_required
@user_passes_test(is_admin)
def add_timetable(request):
    """Add new timetable"""
    if request.method == 'POST':
        try:
            name = request.POST.get('name')
            description = request.POST.get('description', '')
            session_id = request.POST.get('session')
            term_id = request.POST.get('term')
            
            if not all([name, session_id, term_id]):
                messages.error(request, 'Name, Session, and Term are required')
                return redirect('core:timetable_list')
            
            session = get_object_or_404(AcademicSession, id=session_id)
            term = get_object_or_404(Term, id=term_id)
            
            timetable = Timetable.objects.create(
                name=name,
                description=description,
                session=session,
                term=term
            )
            
            messages.success(request, f'Timetable "{timetable.name}" created successfully')
            return redirect('core:timetable_detail', timetable_id=timetable.id)
            
        except Exception as e:
            messages.error(request, f'Error creating timetable: {str(e)}')
            return redirect('core:timetable_list')
    
    return redirect('core:timetable_list')


@login_required
@user_passes_test(is_admin)
def timetable_detail(request, timetable_id):
    """View timetable details and manage entries"""
    timetable = get_object_or_404(Timetable, id=timetable_id)
    entries = timetable.entries.all().select_related('subject', 'exam', 'test').order_by('date', 'start_time')
    subjects = Subject.objects.filter(is_active=True).order_by('name')
    
    # Group entries by date for better display
    entries_by_date = {}
    for entry in entries:
        date_str = entry.date.strftime('%Y-%m-%d')
        if date_str not in entries_by_date:
            entries_by_date[date_str] = []
        entries_by_date[date_str].append(entry)
    
    context = {
        'timetable': timetable,
        'entries': entries,
        'entries_by_date': entries_by_date,
        'subjects': subjects,
    }
    return render(request, 'core/admin/timetable_detail.html', context)


@login_required
@user_passes_test(is_admin)
def add_timetable_entry(request, timetable_id):
    """Add entry to timetable"""
    timetable = get_object_or_404(Timetable, id=timetable_id)
    
    if request.method == 'POST':
        try:
            subject_id = request.POST.get('subject')
            assessment_type = request.POST.get('assessment_type')
            date = request.POST.get('date')
            start_time = request.POST.get('start_time')
            end_time = request.POST.get('end_time')
            duration_minutes = request.POST.get('duration_minutes')
            
            if not all([subject_id, assessment_type, date, start_time, end_time, duration_minutes]):
                messages.error(request, 'All fields are required')
                return redirect('core:timetable_detail', timetable_id=timetable.id)
            
            subject = get_object_or_404(Subject, id=subject_id)
            
            # Check if subject already exists on this date
            existing_entry = TimetableEntry.objects.filter(
                timetable=timetable,
                subject=subject,
                date=date
            ).first()
            
            if existing_entry:
                messages.error(request, f'Subject {subject.code} already scheduled on {date}')
                return redirect('core:timetable_detail', timetable_id=timetable.id)
            
            # Check for questions
            has_questions = False
            questions_count = 0
            related_exam = None
            related_test = None
            
            if assessment_type == 'exam':
                related_exam = Exam.objects.filter(subject=subject).first()
                if related_exam:
                    questions_count = Question.objects.filter(exam=related_exam).count()
                    has_questions = questions_count > 0
            elif assessment_type == 'test':
                related_test = Test.objects.filter(subject=subject).first()
                if related_test:
                    questions_count = Question.objects.filter(test=related_test, assessment_type='TEST').count()
                    has_questions = questions_count > 0
            
            entry = TimetableEntry.objects.create(
                timetable=timetable,
                subject=subject,
                assessment_type=assessment_type,
                date=date,
                start_time=start_time,
                end_time=end_time,
                duration_minutes=int(duration_minutes),
                has_questions=has_questions,
                questions_count=questions_count,
                exam=related_exam,
                test=related_test
            )
            
            messages.success(request, f'Entry added for {subject.code} on {date}')
            return redirect('core:timetable_detail', timetable_id=timetable.id)
            
        except Exception as e:
            messages.error(request, f'Error adding entry: {str(e)}')
            return redirect('core:timetable_detail', timetable_id=timetable.id)
    
    return redirect('core:timetable_detail', timetable_id=timetable.id)


@login_required
@user_passes_test(is_admin)
def edit_timetable_entry(request, entry_id):
    """Edit timetable entry"""
    entry = get_object_or_404(TimetableEntry, id=entry_id)
    
    if request.method == 'POST':
        try:
            entry.date = request.POST.get('date')
            entry.start_time = request.POST.get('start_time')
            entry.end_time = request.POST.get('end_time')
            entry.duration_minutes = int(request.POST.get('duration_minutes'))
            entry.is_available = request.POST.get('is_available') == 'on'
            entry.auto_activate = request.POST.get('auto_activate') == 'on'
            entry.save()
            
            messages.success(request, 'Timetable entry updated successfully')
            return redirect('core:timetable_detail', timetable_id=entry.timetable.id)
            
        except Exception as e:
            messages.error(request, f'Error updating entry: {str(e)}')
            return redirect('core:timetable_detail', timetable_id=entry.timetable.id)
    
    return redirect('core:timetable_detail', timetable_id=entry.timetable.id)


@login_required
@user_passes_test(is_admin)
def delete_timetable_entry(request, entry_id):
    """Delete timetable entry"""
    entry = get_object_or_404(TimetableEntry, id=entry_id)
    timetable_id = entry.timetable.id
    
    if request.method == 'POST':
        try:
            entry.delete()
            messages.success(request, 'Timetable entry deleted successfully')
        except Exception as e:
            messages.error(request, f'Error deleting entry: {str(e)}')
    
    return redirect('core:timetable_detail', timetable_id=timetable_id)


@login_required
@user_passes_test(is_admin)
def toggle_timetable_status(request, timetable_id):
    """Toggle timetable active status"""
    timetable = get_object_or_404(Timetable, id=timetable_id)
    
    if request.method == 'POST':
        try:
            timetable.is_active = not timetable.is_active
            timetable.save()
            
            status = 'activated' if timetable.is_active else 'deactivated'
            messages.success(request, f'Timetable "{timetable.name}" {status} successfully')
            
        except Exception as e:
            messages.error(request, f'Error updating timetable: {str(e)}')
    
    return redirect('core:timetable_list')
