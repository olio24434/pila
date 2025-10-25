from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import datetime, timedelta
import random
from core.models import (
    SystemConfiguration, Class, Subject, Student, AcademicSession, Term,
    PaymentConfiguration, Fee, Exam, Test, Question, Result
)


class Command(BaseCommand):
    help = 'Populate database with test data for development and testing'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Clear existing data before populating',
        )

    def handle(self, *args, **options):
        if options['clear']:
            self.stdout.write(self.style.WARNING('Clearing existing data...'))
            self.clear_data()

        self.stdout.write(self.style.SUCCESS('Starting data population...'))
        
        # Create system configuration
        self.create_system_config()
        
        # Create academic sessions and terms
        self.create_sessions_and_terms()
        
        # Create classes
        self.create_classes()
        
        # Create subjects
        self.create_subjects()
        
        # Create students
        self.create_students()
        
        # Create payment configurations
        self.create_payment_configurations()
        
        # Create exams and tests
        self.create_exams_and_tests()
        
        # Create sample results
        self.create_results()
        
        self.stdout.write(self.style.SUCCESS('Data population completed successfully!'))

    def clear_data(self):
        """Clear existing data"""
        models_to_clear = [
            Result, Question, Test, Exam, PaymentConfiguration, Fee,
            Student, Subject, Class, Term, AcademicSession
        ]
        
        for model in models_to_clear:
            count = model.objects.count()
            model.objects.all().delete()
            self.stdout.write(f'Cleared {count} {model.__name__} records')

    def create_system_config(self):
        """Create or update system configuration"""
        config, created = SystemConfiguration.objects.get_or_create(
            id=1,
            defaults={
                'school_name': 'EduManageNG Test School',
                'school_code': '12345',
                'auto_promote': False,
                'session_timeout': 30,
                'currency_symbol': '₦',
                'show_fee_status': True,
                'id_count_start': 2000,
                'current_session_date': timezone.now().date(),
                'grade_a_min': 75,
                'grade_a_max': 100,
                'grade_b_min': 60,
                'grade_b_max': 74,
                'grade_c_min': 50,
                'grade_c_max': 59,
                'grade_d_min': 40,
                'grade_d_max': 49,
            }
        )
        
        if created:
            self.stdout.write(self.style.SUCCESS('Created system configuration'))
        else:
            self.stdout.write('System configuration already exists')

    def create_sessions_and_terms(self):
        """Create academic sessions and terms"""
        current_year = timezone.now().year
        
        # Create 3 academic sessions
        sessions_data = [
            {
                'name': f'{current_year-1}/{current_year}',
                'start_date': datetime(current_year-1, 9, 1).date(),
                'end_date': datetime(current_year, 7, 31).date(),
                'is_active': False
            },
            {
                'name': f'{current_year}/{current_year+1}',
                'start_date': datetime(current_year, 9, 1).date(),
                'end_date': datetime(current_year+1, 7, 31).date(),
                'is_active': True
            },
            {
                'name': f'{current_year+1}/{current_year+2}',
                'start_date': datetime(current_year+1, 9, 1).date(),
                'end_date': datetime(current_year+2, 7, 31).date(),
                'is_active': False
            }
        ]
        
        sessions = []
        for session_data in sessions_data:
            session, created = AcademicSession.objects.get_or_create(
                name=session_data['name'],
                defaults=session_data
            )
            sessions.append(session)
            if created:
                self.stdout.write(f'Created session: {session.name}')
        
        # Create terms for each session
        terms_data = [
            {'name': '1st', 'start_date': datetime(current_year, 9, 1).date(), 'end_date': datetime(current_year, 12, 15).date()},
            {'name': '2nd', 'start_date': datetime(current_year+1, 1, 8).date(), 'end_date': datetime(current_year+1, 4, 15).date()},
            {'name': '3rd', 'start_date': datetime(current_year+1, 4, 25).date(), 'end_date': datetime(current_year+1, 7, 31).date()}
        ]
        
        for session in sessions:
            for term_data in terms_data:
                term, created = Term.objects.get_or_create(
                    session=session,
                    name=term_data['name'],
                    defaults={
                        'start_date': term_data['start_date'],
                        'end_date': term_data['end_date'],
                        'is_active': session.is_active
                    }
                )
                if created:
                    self.stdout.write(f'Created term: {term.name} for {session.name}')

    def create_classes(self):
        """Create classes"""
        classes_data = ['JS1', 'JS2', 'JS3', 'SS1', 'SS2', 'SS3']
        
        for class_name in classes_data:
            class_obj, created = Class.objects.get_or_create(
                name=class_name,
                defaults={
                    'is_active': True
                }
            )
            if created:
                self.stdout.write(f'Created class: {class_obj.name}')

    def create_subjects(self):
        """Create subjects"""
        classes = list(Class.objects.all())
        if not classes:
            self.stdout.write(self.style.ERROR('No classes found. Create classes first.'))
            return
            
        subjects_data = [
            {'name': 'Mathematics', 'code': 'MATH'},
            {'name': 'English Language', 'code': 'ENG'},
            {'name': 'Physics', 'code': 'PHY'},
            {'name': 'Chemistry', 'code': 'CHEM'},
            {'name': 'Biology', 'code': 'BIO'},
            {'name': 'Government', 'code': 'GOV'},
            {'name': 'Economics', 'code': 'ECON'},
            {'name': 'Geography', 'code': 'GEO'},
            {'name': 'History', 'code': 'HIST'},
            {'name': 'Computer Science', 'code': 'CS'},
            {'name': 'Agricultural Science', 'code': 'AGRIC'},
            {'name': 'Civic Education', 'code': 'CIVIC'},
            {'name': 'French', 'code': 'FRENCH'},
            {'name': 'Fine Arts', 'code': 'ART'},
            {'name': 'Music', 'code': 'MUSIC'},
        ]
        
        for subject_data in subjects_data:
            # Assign subjects to random classes
            class_offering = random.choice(classes)
            
            subject, created = Subject.objects.get_or_create(
                code=subject_data['code'],
                defaults={
                    'name': subject_data['name'],
                    'class_offering': class_offering,
                    'is_active': True
                }
            )
            if created:
                self.stdout.write(f'Created subject: {subject.code} - {subject.name}')

    def create_students(self):
        """Create 20 students"""
        classes = list(Class.objects.all())
        if not classes:
            self.stdout.write(self.style.ERROR('No classes found. Create classes first.'))
            return
        
        # Nigerian names for realistic test data
        first_names = [
            'Adebayo', 'Chioma', 'Emeka', 'Fatima', 'Ibrahim', 'Kemi', 'Olumide', 'Ngozi',
            'Tunde', 'Aisha', 'Chinedu', 'Folake', 'Hassan', 'Ifeoma', 'Jide', 'Khadija',
            'Lanre', 'Maryam', 'Nkem', 'Ola', 'Precious', 'Rasheed', 'Sade', 'Taiwo'
        ]
        
        last_names = [
            'Adebayo', 'Okafor', 'Ibrahim', 'Bello', 'Okonkwo', 'Yusuf', 'Eze', 'Mohammed',
            'Okoro', 'Aliyu', 'Nwankwo', 'Garba', 'Okoye', 'Suleiman', 'Chukwu', 'Musa',
            'Onyeka', 'Abdullahi', 'Emeka', 'Lawal', 'Chidi', 'Usman', 'Kalu', 'Danjuma'
        ]
        
        for i in range(20):
            first_name = random.choice(first_names)
            last_name = random.choice(last_names)
            full_name = f"{first_name} {last_name}"
            
            # Generate student ID
            student_id = f"STU{2000 + i + 1:04d}"
            
            # Random class assignment
            current_class = random.choice(classes)
            
            # Generate admission date (within last 2 years)
            admission_date = timezone.now().date() - timedelta(days=random.randint(30, 730))
            
            # Generate password
            password = f"student{i+1:03d}"
            
            student, created = Student.objects.get_or_create(
                student_id=student_id,
                defaults={
                    'name': full_name,
                    'date_admitted': admission_date,
                    'class_admitted_to': current_class,
                    'current_class': current_class,
                    'password': password,
                    'email': f"{first_name.lower()}.{last_name.lower()}@student.edu",
                    'phone': f"080{random.randint(10000000, 99999999)}",
                    'address': f"{random.randint(1, 100)} {random.choice(['Lagos', 'Abuja', 'Kano', 'Port Harcourt', 'Ibadan'])} Street",
                    'is_active': True
                }
            )
            
            if created:
                self.stdout.write(f'Created student: {student.student_id} - {student.name}')

    def create_payment_configurations(self):
        """Create payment configurations"""
        sessions = AcademicSession.objects.all()
        terms = Term.objects.all()
        
        # First create Fee objects
        fee_types = [
            {'name': 'School Fees', 'amount': 50000},
            {'name': 'Exam Fees', 'amount': 5000},
            {'name': 'Library Fees', 'amount': 2000},
            {'name': 'Sports Fees', 'amount': 3000},
            {'name': 'Lab Fees', 'amount': 8000},
        ]
        
        fees = []
        for fee_data in fee_types:
            fee, created = Fee.objects.get_or_create(
                name=fee_data['name'],
                defaults={
                    'amount': fee_data['amount'],
                    'is_active': True
                }
            )
            fees.append(fee)
            if created:
                self.stdout.write(f'Created fee: {fee.name} - ₦{fee.amount}')
        
        # Then create PaymentConfiguration objects
        for session in sessions:
            for term in terms.filter(session=session):
                config, created = PaymentConfiguration.objects.get_or_create(
                    session=session,
                    term=term,
                    defaults={
                        'is_active': True
                    }
                )
                if created:
                    # Associate random fees with this configuration
                    config.fees.set(random.sample(fees, random.randint(2, len(fees))))
                    self.stdout.write(f'Created payment config for {session.name} {term.name}')

    def create_exams_and_tests(self):
        """Create sample exams and tests"""
        subjects = list(Subject.objects.all()[:10])  # Use first 10 subjects
        classes = list(Class.objects.all())
        current_session = AcademicSession.objects.filter(is_active=True).first()
        current_terms = Term.objects.filter(session=current_session, is_active=True)
        
        if not subjects or not classes or not current_session:
            self.stdout.write(self.style.ERROR('Missing required data for creating exams/tests'))
            return
        
        # Create 10 exams
        for i in range(10):
            subject = random.choice(subjects)
            class_obj = random.choice(classes)
            term = random.choice(current_terms)
            
            exam, created = Exam.objects.get_or_create(
                name=f"{subject.name} {term.name} Examination",
                subject=subject,
                defaults={
                    'class_level': class_obj,
                    'term': term.name,
                    'exam_type': random.choice(['SCHOOL_EXAM', 'MOCK_EXAM']),
                    'duration_minutes': random.choice([60, 90, 120]),
                    'total_questions_in_bank': random.randint(50, 100),
                    'total_questions_needed': random.randint(20, 50),
                    'grading_base': 100,
                    'is_available': random.choice([True, False]),
                    'year': current_session.name.split('/')[0]
                }
            )
            
            if created:
                self.stdout.write(f'Created exam: {exam.name}')
                
                # Create sample questions for the exam
                self.create_sample_questions(exam, 'exam')
        
        # Create 10 tests
        for i in range(10):
            subject = random.choice(subjects)
            class_obj = random.choice(classes)
            term = random.choice(current_terms)
            
            test, created = Test.objects.get_or_create(
                name=f"{subject.name} {term.name} Test",
                subject=subject,
                defaults={
                    'class_level': class_obj,
                    'term': term.name,
                    'duration_minutes': random.choice([30, 45, 60]),
                    'total_questions_in_bank': random.randint(30, 60),
                    'total_questions_needed': random.randint(10, 30),
                    'grading_base': 100,
                    'is_available': random.choice([True, False]),
                    'year': current_session.name.split('/')[0]
                }
            )
            
            if created:
                self.stdout.write(f'Created test: {test.name}')
                
                # Create sample questions for the test
                self.create_sample_questions(test, 'test')

    def create_sample_questions(self, assessment, assessment_type):
        """Create sample questions for an assessment"""
        question_templates = [
            {
                'text': 'What is the capital of Nigeria?',
                'options': ['Lagos', 'Abuja', 'Kano', 'Port Harcourt'],
                'correct': 1
            },
            {
                'text': 'Which of the following is a prime number?',
                'options': ['4', '6', '7', '8'],
                'correct': 2
            },
            {
                'text': 'The process by which plants make their own food is called?',
                'options': ['Respiration', 'Photosynthesis', 'Transpiration', 'Germination'],
                'correct': 1
            },
            {
                'text': 'Who was the first President of Nigeria?',
                'options': ['Nnamdi Azikiwe', 'Tafawa Balewa', 'Obafemi Awolowo', 'Ahmadu Bello'],
                'correct': 0
            },
            {
                'text': 'What is 15 + 25?',
                'options': ['30', '35', '40', '45'],
                'correct': 2
            }
        ]
        
        # Create 5-10 questions per assessment
        num_questions = random.randint(5, 10)
        
        for i in range(num_questions):
            template = random.choice(question_templates)
            
            question_data = {
                'question_text': f"{template['text']} (Question {i+1})",
                'question_number': i + 1,
                'option_a': template['options'][0],
                'option_b': template['options'][1],
                'option_c': template['options'][2],
                'option_d': template['options'][3],
                'correct_answer': ['A', 'B', 'C', 'D'][template['correct']],
                'assessment_type': assessment_type.upper()
            }
            
            if assessment_type == 'exam':
                question_data['exam'] = assessment
            else:
                question_data['test'] = assessment
            
            question, created = Question.objects.get_or_create(
                question_text=question_data['question_text'],
                defaults=question_data
            )
            
            if created:
                self.stdout.write(f'Created question for {assessment.name}')

    def create_results(self):
        """Create sample results"""
        students = list(Student.objects.all())
        subjects = list(Subject.objects.all())
        current_session = AcademicSession.objects.filter(is_active=True).first()
        current_terms = list(Term.objects.filter(session=current_session, is_active=True))
        
        if not students or not subjects or not current_session:
            self.stdout.write(self.style.ERROR('Missing required data for creating results'))
            return
        
        config = SystemConfiguration.objects.first()
        
        # Create results for each student
        for student in students:
            # Random subjects for each student (5-8 subjects)
            student_subjects = random.sample(subjects, random.randint(5, 8))
            
            for subject in student_subjects:
                for term in current_terms:
                    # Create exam result
                    exam_score = random.randint(30, 100)
                    exam_grade = self.calculate_grade(exam_score, config)
                    
                    Result.objects.get_or_create(
                        student=student,
                        subject=subject,
                        assessment_type='exam',
                        session=current_session,
                        term=term,
                        defaults={
                            'score': exam_score,
                            'grade': exam_grade
                        }
                    )
                    
                    # Create test result
                    test_score = random.randint(40, 100)
                    test_grade = self.calculate_grade(test_score, config)
                    
                    Result.objects.get_or_create(
                        student=student,
                        subject=subject,
                        assessment_type='test',
                        session=current_session,
                        term=term,
                        defaults={
                            'score': test_score,
                            'grade': test_grade
                        }
                    )
        
        self.stdout.write(f'Created results for {len(students)} students')

    def calculate_grade(self, score, config):
        """Calculate grade based on score and system configuration"""
        if not config:
            # Default grading
            if score >= 75:
                return 'A'
            elif score >= 60:
                return 'B'
            elif score >= 50:
                return 'C'
            elif score >= 40:
                return 'D'
            else:
                return 'F'
        
        if score >= config.grade_a_min:
            return 'A'
        elif score >= config.grade_b_min:
            return 'B'
        elif score >= config.grade_c_min:
            return 'C'
        elif score >= config.grade_d_min:
            return 'D'
        else:
            return 'F'