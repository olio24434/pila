import re
import tempfile
import os
from django.core.exceptions import ValidationError
import tablib


class DocumentParser:
    """Utility class for parsing exam questions and answers from CSV and Excel files"""
    
    @staticmethod
    def parse_questions(file_path):
        """
        Parse questions from a CSV or Excel file
        Expected format with columns:
        Question 1, Option A, Option B, Option C, Option D, Correct Option
        """
        try:
            # Determine file type and read accordingly
            if file_path.endswith('.csv'):
                with open(file_path, 'r', encoding='utf-8') as f:
                    dataset = tablib.Dataset().load(f.read(), format='csv')
            elif file_path.endswith(('.xlsx', '.xls')):
                with open(file_path, 'rb') as f:
                    dataset = tablib.Dataset().load(f.read(), format='xlsx')
            else:
                raise ValidationError("Unsupported file format. Please use CSV or Excel files.")
            
            # Validate required columns
            required_columns = ['Question 1', 'Option A', 'Option B', 'Option C', 'Option D', 'Correct Option']
            if not dataset.headers:
                raise ValidationError("No headers found in the file. Please ensure the first row contains column names.")
            
            missing_columns = [col for col in required_columns if col not in dataset.headers]
            if missing_columns:
                raise ValidationError(f"Missing required columns: {', '.join(missing_columns)}")
            
            questions = []
            
            for index, row in enumerate(dataset):
                question_number = index + 1
                
                # Convert row to dictionary
                row_dict = dict(zip(dataset.headers, row))
                
                question_text = str(row_dict.get('Question 1', '')).strip()
                
                # Skip empty rows
                if not question_text or question_text.lower() in ['nan', 'none', '']:
                    continue
                
                question = {
                    'number': question_number,
                    'text': question_text,
                    'options': {
                        'A': str(row_dict.get('Option A', '')).strip(),
                        'B': str(row_dict.get('Option B', '')).strip(),
                        'C': str(row_dict.get('Option C', '')).strip(),
                        'D': str(row_dict.get('Option D', '')).strip()
                    }
                }
                
                # Validate question has all options
                if DocumentParser._is_question_complete(question):
                    questions.append(question)
            
            return questions
            
        except Exception as e:
            error_msg = f"Error parsing questions file: {str(e)}"
            if "File is not a zip file" in str(e):
                error_msg += "\n\nThe file appears to be corrupted or not a valid Excel file."
            elif "No such file" in str(e):
                error_msg += "\n\nFile not found. Please ensure the file was uploaded correctly."
            elif "Missing required columns" in str(e):
                error_msg += "\n\nPlease ensure your file has the required columns: Question 1, Option A, Option B, Option C, Option D, Correct Option"
            raise ValidationError(error_msg)
    
    @staticmethod
    def parse_answers(file_path):
        """
        Parse answers from a CSV or Excel file
        Expected format with columns:
        Question 1, Correct Option (single letter: A, B, C, or D)
        """
        try:
            # Determine file type and read accordingly
            if file_path.endswith('.csv'):
                with open(file_path, 'r', encoding='utf-8') as f:
                    dataset = tablib.Dataset().load(f.read(), format='csv')
            elif file_path.endswith(('.xlsx', '.xls')):
                with open(file_path, 'rb') as f:
                    dataset = tablib.Dataset().load(f.read(), format='xlsx')
            else:
                raise ValidationError("Unsupported file format. Please use CSV or Excel files.")
            
            # Validate required columns
            required_columns = ['Question 1', 'Correct Option']
            if not dataset.headers:
                raise ValidationError("No headers found in the file. Please ensure the first row contains column names.")
            
            missing_columns = [col for col in required_columns if col not in dataset.headers]
            if missing_columns:
                raise ValidationError(f"Missing required columns: {', '.join(missing_columns)}")
            
            answers = {}
            
            for index, row in enumerate(dataset):
                question_number = index + 1
                
                # Convert row to dictionary
                row_dict = dict(zip(dataset.headers, row))
                
                correct_option = str(row_dict.get('Correct Option', '')).strip().upper()
                
                # Skip empty rows
                if not correct_option or correct_option.lower() in ['nan', 'none', '']:
                    continue
                
                # Validate correct option is a single letter A, B, C, or D
                if correct_option in ['A', 'B', 'C', 'D']:
                    answers[question_number] = correct_option
                else:
                    raise ValidationError(f"Invalid correct option '{correct_option}' for question {question_number}. Must be A, B, C, or D.")
            
            return answers
            
        except Exception as e:
            error_msg = f"Error parsing answers file: {str(e)}"
            if "File is not a zip file" in str(e):
                error_msg += "\n\nThe file appears to be corrupted or not a valid Excel file."
            elif "No such file" in str(e):
                error_msg += "\n\nFile not found. Please ensure the file was uploaded correctly."
            elif "Missing required columns" in str(e):
                error_msg += "\n\nPlease ensure your file has the required columns: Question 1, Correct Option"
            raise ValidationError(error_msg)
    
    @staticmethod
    def _is_question_complete(question):
        """Check if a question has all required options (A, B, C, D) with non-empty values"""
        required_options = {'A', 'B', 'C', 'D'}
        if not required_options.issubset(set(question['options'].keys())):
            return False
        
        # Check that all options have non-empty values
        for option_letter in required_options:
            option_value = question['options'][option_letter]
            if not option_value or option_value.lower() in ['nan', 'none', '']:
                return False
        
        return True
    

    @staticmethod
    def parse_combined_exam_file(file_path):
        """
        Parse questions and answers from a single Excel/CSV file
        Enhanced to handle various Excel formats
        """
        try:
            # Determine file type and read accordingly
            if file_path.endswith('.csv'):
                with open(file_path, 'r', encoding='utf-8') as f:
                    dataset = tablib.Dataset().load(f.read(), format='csv')
            elif file_path.endswith(('.xlsx', '.xls')):
                with open(file_path, 'rb') as f:
                    dataset = tablib.Dataset().load(f.read(), format='xlsx')
            else:
                raise ValidationError("Unsupported file format. Please use CSV or Excel files.")
            
            # More flexible header matching for your Excel structure
            header_mapping = {}
            actual_headers = [str(h).strip() for h in dataset.headers] if dataset.headers else []
            
            if not actual_headers:
                raise ValidationError("No headers found in the file. Please ensure the first row contains column names.")
            
            # Map expected columns to actual headers (case insensitive, partial matching)
            expected_columns = {
                'S/N': ['s/n', 'sn', 'serial', 'number', 'no', '#'],
                'Questions': ['questions', 'question', 'question text', 'question 1'],
                'Option A': ['option a', 'a', 'a)', 'optiona'],
                'Option B': ['option b', 'b', 'b)', 'optionb'],
                'Option C': ['option c', 'c', 'c)', 'optionc'],
                'Option D': ['option d', 'd', 'd)', 'optiond'],
                'Correct Option': ['correct option', 'correct', 'answer', 'correct answer', 'key']
            }
            
            # Find matching headers
            for expected, variations in expected_columns.items():
                for actual_header in actual_headers:
                    if any(variation in actual_header.lower() for variation in variations):
                        header_mapping[expected] = actual_header
                        break
            
            # Check for missing columns
            missing_columns = [col for col in expected_columns.keys() if col not in header_mapping]
            if missing_columns:
                raise ValidationError(
                    f"Missing required columns: {', '.join(missing_columns)}. "
                    f"Found headers: {', '.join(actual_headers)}"
                )
            
            questions = []
            
            for index, row in enumerate(dataset):
                # Convert row to dictionary using original headers
                row_dict = dict(zip(actual_headers, row))
                
                # Extract question number
                sn_value = str(row_dict.get(header_mapping['S/N'], '')).strip()
                question_number = index + 1  # Default to row number
                
                # Try to extract number from S/N field
                if sn_value and sn_value.isdigit():
                    question_number = int(sn_value)
                elif sn_value:
                    # Extract first number found
                    import re
                    numbers = re.findall(r'\d+', sn_value)
                    if numbers:
                        question_number = int(numbers[0])
                
                # Extract question text
                question_text = str(row_dict.get(header_mapping['Questions'], '')).strip()
                
                # Skip empty rows
                if not question_text or question_text.lower() in ['nan', 'none', '']:
                    continue
                
                # Extract options
                option_a = str(row_dict.get(header_mapping['Option A'], '')).strip()
                option_b = str(row_dict.get(header_mapping['Option B'], '')).strip()
                option_c = str(row_dict.get(header_mapping['Option C'], '')).strip()
                option_d = str(row_dict.get(header_mapping['Option D'], '')).strip()
                
                # Extract correct answer
                correct_option_raw = str(row_dict.get(header_mapping['Correct Option'], '')).strip().upper()
                
                # Clean and validate correct option
                correct_option = None
                if correct_option_raw:
                    # Look for A, B, C, or D
                    import re
                    matches = re.findall(r'[ABCD]', correct_option_raw)
                    if matches:
                        correct_option = matches[0]
                
                if not correct_option or correct_option not in ['A', 'B', 'C', 'D']:
                    raise ValidationError(
                        f"Invalid correct option '{correct_option_raw}' for question {question_number}. "
                        f"Must be A, B, C, or D."
                    )
                
                question = {
                    'number': question_number,
                    'text': question_text,
                    'options': {
                        'A': option_a,
                        'B': option_b,
                        'C': option_c,
                        'D': option_d
                    },
                    'correct_answer': correct_option
                }
                
                # Validate question has all options
                if DocumentParser._is_question_complete(question):
                    questions.append(question)
                else:
                    raise ValidationError(
                        f"Question {question_number} is incomplete. All options (A, B, C, D) must have values."
                    )
            
            if not questions:
                raise ValidationError("No valid questions found in the file.")
            
            return questions
            
        except Exception as e:
            error_msg = f"Error parsing exam file: {str(e)}"
            if "File is not a zip file" in str(e):
                error_msg += "\n\nThe file appears to be corrupted or not a valid Excel file."
            elif "No such file" in str(e):
                error_msg += "\n\nFile not found. Please ensure the file was uploaded correctly."
            raise ValidationError(error_msg)
    
    @staticmethod
    def validate_questions_and_answers(questions, answers, expected_count):
        """Validate that questions and answers match expected format and count"""
        errors = []
        
        # Check if we have the expected number of questions
        if len(questions) != expected_count:
            errors.append(f"Expected {expected_count} questions, but found {len(questions)}")
        
        # Check if we have the expected number of answers
        if len(answers) != expected_count:
            errors.append(f"Expected {expected_count} answers, but found {len(answers)}")
        
        # Check if all questions have corresponding answers
        question_numbers = {q['number'] for q in questions}
        answer_numbers = set(answers.keys())
        
        missing_answers = question_numbers - answer_numbers
        if missing_answers:
            errors.append(f"Missing answers for questions: {sorted(missing_answers)}")
        
        extra_answers = answer_numbers - question_numbers
        if extra_answers:
            errors.append(f"Extra answers for non-existent questions: {sorted(extra_answers)}")
        
        # Check if all questions are complete (have all options A, B, C, D)
        incomplete_questions = []
        for question in questions:
            if not DocumentParser._is_question_complete(question):
                incomplete_questions.append(question['number'])
        
        if incomplete_questions:
            errors.append(f"Incomplete questions (missing options): {sorted(incomplete_questions)}")
        
        # Check if all answers are valid (A, B, C, or D)
        invalid_answers = []
        for q_num, answer in answers.items():
            if answer not in ['A', 'B', 'C', 'D']:
                invalid_answers.append(f"Question {q_num}: '{answer}'")
        
        if invalid_answers:
            errors.append(f"Invalid answers (must be A, B, C, or D): {invalid_answers}")
        
        if errors:
            raise ValidationError("Validation errors found:\n" + "\n".join(errors))
        
        return True
    
    @staticmethod
    def create_question_objects(questions, answers, assessment_type, assessment_obj):
        """Create Question objects from parsed data"""
        from .models import Question
        
        question_objects = []
        
        for question_data in questions:
            q_num = question_data['number']
            correct_answer = answers.get(q_num)
            
            if not correct_answer:
                continue
            
            question_obj = Question(
                assessment_type=assessment_type,
                question_number=q_num,
                question_text=question_data['text'],
                option_a=question_data['options'].get('A', ''),
                option_b=question_data['options'].get('B', ''),
                option_c=question_data['options'].get('C', ''),
                option_d=question_data['options'].get('D', ''),
                correct_answer=correct_answer
            )
            
            # Set the appropriate foreign key based on assessment type
            if assessment_type == 'EXAM':
                question_obj.exam = assessment_obj
            elif assessment_type == 'TEST':
                question_obj.test = assessment_obj
            elif assessment_type == 'QUIZ':
                question_obj.quiz = assessment_obj
            
            question_objects.append(question_obj)
        
        # Bulk create for efficiency
        Question.objects.bulk_create(question_objects)
        
        return question_objects


def get_client_ip(request):
    """Get client IP address from request"""
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        ip = x_forwarded_for.split(',')[0]
    else:
        ip = request.META.get('REMOTE_ADDR')
    return ip


def get_device_name(user_agent):
    """Extract device name from user agent"""
    if not user_agent:
        return "Unknown Device"
    
    # Mobile devices
    if 'iPhone' in user_agent:
        return "iPhone"
    elif 'iPad' in user_agent:
        return "iPad"
    elif 'Android' in user_agent:
        if 'Mobile' in user_agent:
            return "Android Phone"
        else:
            return "Android Tablet"
    elif 'Windows Phone' in user_agent:
        return "Windows Phone"
    
    # Desktop browsers
    elif 'Windows' in user_agent:
        return "Windows PC"
    elif 'Macintosh' in user_agent or 'Mac OS' in user_agent:
        return "Mac"
    elif 'Linux' in user_agent:
        return "Linux PC"
    elif 'Chrome OS' in user_agent:
        return "Chromebook"
    
    return "Unknown Device"


def get_device_info(request):
    """Get comprehensive device information"""
    from django.utils import timezone
    
    user_agent = request.META.get('HTTP_USER_AGENT', '')
    ip_address = get_client_ip(request)
    device_name = get_device_name(user_agent)
    
    # Simple device detection for backward compatibility
    if 'Mobile' in user_agent or 'Android' in user_agent or 'iPhone' in user_agent:
        device_type = 'Mobile'
    elif 'Tablet' in user_agent or 'iPad' in user_agent:
        device_type = 'Tablet'
    else:
        device_type = 'Desktop'
    
    return {
        'ip_address': ip_address,
        'device_name': device_name,
        'user_agent': user_agent,
        'device_type': device_type,
        'timestamp': timezone.now()
    }


def calculate_analytics():
    """Calculate dashboard analytics"""
    from django.db.models import Count, Q
    from .models import (
        Class, Subject, ExamAttempt, TestAttempt, QuizAttempt, 
        SystemConfiguration
    )
    
    # Get grading configuration
    config = SystemConfiguration.objects.first()
    if not config:
        config = SystemConfiguration.objects.create()
    
    # Top 3 Most Active Classes (by total assessments taken)
    active_classes = Class.objects.annotate(
        total_attempts=Count('students__examattempt') + 
                      Count('students__testattempt') + 
                      Count('students__quizattempt')
    ).filter(is_active=True).order_by('-total_attempts')[:3]
    
    # Top 3 Active Subjects (by assessment attempts)
    active_subjects = Subject.objects.annotate(
        total_attempts=Count('exam__examattempt') + 
                      Count('test__testattempt') + 
                      Count('quiz__quizattempt')
    ).filter(is_active=True).order_by('-total_attempts')[:3]
    
    # Calculate pass/fail rates for subjects
    subjects_with_results = []
    for subject in Subject.objects.filter(is_active=True):
        total_attempts = (
            ExamAttempt.objects.filter(exam__subject=subject, is_completed=True).count() +
            TestAttempt.objects.filter(test__subject=subject, is_completed=True).count()
        )
        
        if total_attempts > 0:
            # Count passes (score >= grade_d_min)
            passed_attempts = (
                ExamAttempt.objects.filter(
                    exam__subject=subject, 
                    is_completed=True, 
                    score__gte=config.grade_d_min
                ).count() +
                TestAttempt.objects.filter(
                    test__subject=subject, 
                    is_completed=True, 
                    score__gte=config.grade_d_min
                ).count()
            )
            
            pass_rate = (passed_attempts / total_attempts) * 100
            subjects_with_results.append({
                'subject': subject,
                'total_attempts': total_attempts,
                'pass_rate': pass_rate
            })
    
    # Sort by pass rate
    subjects_with_results.sort(key=lambda x: x['pass_rate'])
    
    # Top 5 Most Failed Subjects (lowest pass rates)
    most_failed_subjects = subjects_with_results[:5]
    
    # Top 5 Most Passed Subjects (highest pass rates)
    most_passed_subjects = sorted(subjects_with_results, key=lambda x: x['pass_rate'], reverse=True)[:5]
    
    # Calculate class performance
    class_performance = []
    for class_obj in Class.objects.filter(is_active=True):
        students = class_obj.students.filter(is_active=True)
        if students.exists():
            total_students = students.count()
            
            # Count students with at least one passing grade
            passing_students = 0
            for student in students:
                student_attempts = (
                    list(ExamAttempt.objects.filter(student=student, is_completed=True)) +
                    list(TestAttempt.objects.filter(student=student, is_completed=True))
                )
                
                if any(attempt.score >= config.grade_d_min for attempt in student_attempts):
                    passing_students += 1
            
            performance_rate = (passing_students / total_students) * 100 if total_students > 0 else 0
            class_performance.append({
                'class': class_obj,
                'performance_rate': performance_rate,
                'total_students': total_students
            })
    
    # Sort by performance rate
    class_performance.sort(key=lambda x: x['performance_rate'], reverse=True)
    
    # Top 3 Most Performing Classes
    top_performing_classes = class_performance[:3]
    
    # Top 3 Least Performing Classes
    least_performing_classes = class_performance[-3:] if len(class_performance) >= 3 else []
    
    return {
        'active_classes': active_classes,
        'active_subjects': active_subjects,
        'most_failed_subjects': most_failed_subjects,
        'most_passed_subjects': most_passed_subjects,
        'top_performing_classes': top_performing_classes,
        'least_performing_classes': least_performing_classes
    }