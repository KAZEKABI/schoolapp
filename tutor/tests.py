from datetime import date, timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from .admin import ExamAdminForm, StudentAdminForm
from .forms import AcademicTermDatesForm, AcademicYearWizardForm, ClassTeacherAssignmentForm, ExamManagementForm, StaffDetailsForm, StudentCreationForm, StudentForm
from .models import AcademicYear, Classroom, Exam, ExamResult, Staff, Student, Subject, Term


class ClassTeacherTeachingAccessTests(TestCase):
	def setUp(self):
		user = get_user_model().objects.create_user(username='class-teacher', password='test-password')
		self.staff = Staff.objects.create(
			first_name='Class',
			last_name='Teacher',
			user=user,
			role=Staff.Role.CLASS_TEACHER,
		)
		self.classroom = Classroom.objects.create(name='S3')
		self.subjects = [
			Subject.objects.create(name='Biology', level=Subject.Level.O_LEVEL, category=Subject.Category.SCIENCE),
			Subject.objects.create(name='History', level=Subject.Level.O_LEVEL, category=Subject.Category.HUMANITIES),
		]
		self.client.force_login(user)

	def test_class_teacher_can_be_assigned_two_subjects(self):
		form = ClassTeacherAssignmentForm(data={
			'classroom': self.classroom.pk,
			'subjects': [subject.pk for subject in self.subjects],
		})

		self.assertTrue(form.is_valid(), form.errors)

	def test_class_teacher_uses_teacher_portal_with_assigned_subjects(self):
		today = timezone.localdate()
		academic_year = AcademicYear.objects.create(
			name='Class dashboard year',
			start_date=today,
			end_date=today + timedelta(days=365),
		)
		Subject.objects.filter(pk__in=[subject.pk for subject in self.subjects]).update(teacher=self.staff)
		self.classroom.class_teacher = self.staff
		self.classroom.academic_year = academic_year
		self.classroom.save()
		Student.objects.create(
			admission_number='CLASS-TEACHER-001',
			first_name='Class',
			last_name='Student',
			classroom=self.classroom,
		)
		other_classroom = Classroom.objects.create(name='S4')
		Student.objects.create(
			admission_number='OTHER-CLASS-001',
			first_name='Other',
			last_name='Student',
			classroom=other_classroom,
		)

		response = self.client.get(reverse('staff_portal'))

		self.assertEqual(response.status_code, 200)
		self.assertTemplateUsed(response, 'tutor/staff_portal.html')
		self.assertEqual(response.context['assigned_subject_count'], 2)
		self.assertEqual(response.context['assigned_class_count'], 1)
		self.assertContains(response, 'S3')
		self.assertContains(response, 'Class dashboard year')
		term = Term.objects.create(
			name='Term 1 - Class dashboard year',
			opening_date=today,
			closing_date=today + timedelta(days=90),
			academic_year=academic_year,
			is_current=True,
		)
		Exam.objects.create(
			classroom=self.classroom,
			term=term,
			subject=self.subjects[0],
			exam_type=Exam.ExamType.MID_TERM,
		)
		response = self.client.get(reverse('staff_portal'))
		self.assertContains(response, 'Biology')
		self.assertEqual(response.context['led_classrooms'][0].student_count, 1)
		self.assertContains(response, 'Class Student')
		self.assertNotContains(response, 'Other Student')

	def test_class_teacher_can_open_marks_for_assigned_subject(self):
		subject = self.subjects[0]
		Subject.objects.filter(pk=subject.pk).update(teacher=self.staff)
		academic_year = AcademicYear.objects.create(
			name='2025',
			start_date=date(2025, 1, 1),
			end_date=date(2025, 12, 31),
		)
		term = Term.objects.create(
			name='Term 1',
			opening_date=date(2025, 2, 1),
			closing_date=date(2025, 4, 30),
			academic_year=academic_year,
		)
		exam = Exam.objects.create(
			classroom=self.classroom,
			term=term,
			subject=subject,
		)
		student = Student.objects.create(
			admission_number='ADM-1001',
			first_name='Ada',
			last_name='Lovelace',
			classroom=self.classroom,
		)
		student.subjects.add(subject)

		response = self.client.get(reverse('staff_marks', kwargs={
			'exam_id': exam.pk,
			'subject_id': subject.pk,
		}))

		self.assertEqual(response.status_code, 200)


class AcademicYearStatusTests(TestCase):
	def test_status_is_derived_from_start_and_end_dates(self):
		today = timezone.localdate()
		inactive_year = AcademicYear.objects.create(
			name='Past',
			start_date=today - timedelta(days=10),
			end_date=today - timedelta(days=1),
		)
		current_year = AcademicYear.objects.create(
			name='Current',
			start_date=today,
			end_date=today + timedelta(days=10),
		)
		upcoming_year = AcademicYear.objects.create(
			name='Future',
			start_date=today + timedelta(days=1),
			end_date=today + timedelta(days=30),
		)

		self.assertEqual(inactive_year.status, 'Inactive')
		self.assertFalse(inactive_year.is_current)
		self.assertEqual(current_year.status, 'Current')
		self.assertTrue(current_year.is_current)
		self.assertEqual(upcoming_year.status, 'Upcoming')
		self.assertFalse(upcoming_year.is_current)


class TermStatusTests(TestCase):
	def test_term_status_changes_at_opening_and_closing_dates(self):
		today = timezone.localdate()
		academic_year = AcademicYear.objects.create(
			name='Term status year',
			start_date=today,
			end_date=today + timedelta(days=365),
		)
		term = Term.objects.create(
			name='Future term',
			opening_date=today + timedelta(days=1),
			closing_date=today + timedelta(days=10),
			academic_year=academic_year,
		)

		with patch('tutor.models.timezone.localdate', return_value=today):
			self.assertEqual(term.status, 'Upcoming')
		with patch('tutor.models.timezone.localdate', return_value=today + timedelta(days=1)):
			self.assertEqual(term.status, 'Current')
			self.assertTrue(term.is_current)
		with patch('tutor.models.timezone.localdate', return_value=today + timedelta(days=11)):
			self.assertEqual(term.status, 'Inactive')
			self.assertFalse(term.is_current)


class AcademicYearTermCreationTests(TestCase):
	def test_academic_year_dates_must_be_future_and_unique(self):
		today = timezone.localdate()
		existing_year = AcademicYear.objects.create(
			name='Existing',
			start_date=today + timedelta(days=10),
			end_date=today + timedelta(days=100),
		)
		base_data = {
			'name': 'New year',
			'start_date': (today + timedelta(days=20)).isoformat(),
			'end_date': (today + timedelta(days=200)).isoformat(),
		}

		duplicate_start_form = AcademicYearWizardForm(data={
			**base_data,
			'start_date': existing_year.start_date.isoformat(),
		})
		duplicate_end_form = AcademicYearWizardForm(data={
			**base_data,
			'end_date': existing_year.end_date.isoformat(),
		})
		past_date_form = AcademicYearWizardForm(data={
			**base_data,
			'start_date': (today - timedelta(days=1)).isoformat(),
		})

		self.assertFalse(duplicate_start_form.is_valid())
		self.assertIn('start_date', duplicate_start_form.errors)
		self.assertFalse(duplicate_end_form.is_valid())
		self.assertIn('end_date', duplicate_end_form.errors)
		self.assertFalse(past_date_form.is_valid())
		self.assertIn('start_date', past_date_form.errors)

	def test_term_dates_cannot_be_in_the_past(self):
		today = timezone.localdate()
		form = AcademicTermDatesForm(
			data={
				'opening_date': (today - timedelta(days=1)).isoformat(),
				'closing_date': (today + timedelta(days=10)).isoformat(),
			},
			term_number=1,
			year_start=today - timedelta(days=2),
			year_end=today + timedelta(days=100),
		)

		self.assertFalse(form.is_valid())
		self.assertIn('opening_date', form.errors)

	def test_adding_academic_year_creates_three_terms_in_order(self):
		user = get_user_model().objects.create_superuser(
			username='year-admin',
			password='test-password',
			email='year-admin@example.com',
		)
		self.client.force_login(user)
		url = reverse('staff_manage_new', kwargs={'section': 'academic-years'})
		response = self.client.get(url)
		self.assertEqual(response.status_code, 200)
		self.assertTemplateUsed(response, 'tutor/academic_year_wizard.html')
		response = self.client.post(url, {
			'step': '1',
			'name': '2027',
			'start_date': '2027-01-01',
			'end_date': '2027-12-31',
		})
		self.assertEqual(response.status_code, 302)
		self.assertEqual(AcademicYear.objects.count(), 0)
		response = self.client.get(f'{url}?step=2')
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'Term 1 - 2027 dates')
		self.assertTrue(response.context['form'].fields['opening_date'].disabled)
		self.assertEqual(response.context['form'].fields['opening_date'].widget.attrs['min'], '2027-01-01')
		self.assertEqual(response.context['form'].fields['opening_date'].widget.attrs['max'], '2027-12-31')
		term_dates = [
			(None, '2027-04-15'),
			('2027-04-20', '2027-08-15'),
			('2027-08-20', None),
		]
		for term_number, (opening_date, closing_date) in enumerate(term_dates, start=1):
			term_post_data = {
				'step': str(term_number + 1),
			}
			if opening_date is not None:
				term_post_data['opening_date'] = opening_date
			if closing_date is not None:
				term_post_data['closing_date'] = closing_date
			response = self.client.post(url, term_post_data)
			self.assertEqual(response.status_code, 302)
			if term_number < 3:
				self.assertEqual(AcademicYear.objects.count(), 0)
				response = self.client.get(f'{url}?step={term_number + 2}')
				self.assertEqual(response.status_code, 200)
				self.assertEqual(
					response.context['form'].fields['opening_date'].widget.attrs['min'],
					'2027-04-16' if term_number == 1 else '2027-08-16',
				)

		self.assertEqual(response.status_code, 302)
		self.assertEqual(AcademicYear.objects.count(), 1)
		terms = list(Term.objects.order_by('opening_date').values_list('name', 'opening_date', 'closing_date'))
		self.assertEqual(
			[term[0] for term in terms],
			['Term 1 - 2027', 'Term 2 - 2027', 'Term 3 - 2027'],
		)
		self.assertEqual(terms[0][1].isoformat(), '2027-01-01')
		self.assertEqual(terms[2][2].isoformat(), '2027-12-31')


class SuperuserDashboardActionTests(TestCase):
	def test_superuser_does_not_see_student_or_exam_actions(self):
		user = get_user_model().objects.create_superuser(
			username='dashboard-admin',
			password='test-password',
			email='admin@example.com',
		)
		self.client.force_login(user)

		response = self.client.get(reverse('staff_portal'))

		self.assertEqual(response.status_code, 200)
		self.assertNotContains(response, 'Add upcoming exam')
		self.assertNotContains(response, 'Add student')
		self.assertNotContains(response, 'Student reports')
		self.assertNotContains(response, 'Termly student reports')


class SuperuserStaffRoleTests(TestCase):
	def test_superuser_can_choose_only_headteacher_or_director(self):
		user = get_user_model().objects.create_superuser(
			username='role-admin',
			password='test-password',
			email='role-admin@example.com',
		)
		self.client.force_login(user)

		response = self.client.get(reverse('staff_add_role'))

		self.assertEqual(response.status_code, 200)
		role_values = [value for value, label in response.context['form'].fields['role'].choices]
		self.assertEqual(role_values, [Staff.Role.HEADTEACHER, Staff.Role.DIRECTOR])


class DirectorOfStudiesDeleteTests(TestCase):
	def setUp(self):
		self.user = get_user_model().objects.create_user(
			username='director-of-studies',
			password='test-password',
		)
		Staff.objects.create(
			first_name='Director',
			last_name='Studies',
			user=self.user,
			role=Staff.Role.DIRECTOR_OF_STUDIES,
		)
		self.record = Staff.objects.create(first_name='Delete', last_name='Me')
		self.client.force_login(self.user)

	def test_director_sees_delete_action_without_staff_edit_access(self):
		response = self.client.get(reverse('staff_manage', kwargs={'section': 'staff'}))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, 'Delete')
		self.assertFalse(response.context['rows'][0]['can_edit'])
		self.assertTrue(next(row for row in response.context['rows'] if row['record'] == self.record)['can_delete'])

	def test_director_can_delete_a_staff_row(self):
		response = self.client.post(reverse('staff_manage_delete', kwargs={
			'section': 'staff',
			'object_id': self.record.pk,
		}))

		self.assertEqual(response.status_code, 302)
		self.assertFalse(Staff.objects.filter(pk=self.record.pk).exists())

	def test_delete_endpoint_rejects_get_requests(self):
		response = self.client.get(reverse('staff_manage_delete', kwargs={
			'section': 'staff',
			'object_id': self.record.pk,
		}))

		self.assertEqual(response.status_code, 405)


class DirectorRoleAccessTests(TestCase):
	def test_director_can_open_dashboard_and_delete_management_rows(self):
		user = get_user_model().objects.create_user(
			username='director',
			password='test-password',
		)
		director_staff = Staff.objects.create(
			first_name='School',
			last_name='Director',
			user=user,
			role=Staff.Role.DIRECTOR,
		)
		self.assertEqual(director_staff.staff_category, 'Teaching Staff')
		record = Staff.objects.create(first_name='Delete', last_name='Me')
		self.client.force_login(user)

		portal_response = self.client.get(reverse('staff_portal'))
		self.assertEqual(portal_response.status_code, 302)
		dashboard_response = self.client.get(reverse('director'))
		self.assertEqual(dashboard_response.status_code, 200)
		self.assertContains(dashboard_response, 'School records')
		self.assertContains(dashboard_response, 'Add staff')

		staff_add_response = self.client.get(reverse('staff_add'))
		self.assertEqual(staff_add_response.status_code, 200)

		students_response = self.client.get(reverse('staff_manage', kwargs={'section': 'students'}))
		self.assertEqual(students_response.status_code, 200)
		self.assertContains(students_response, 'Add student')
		self.assertEqual(students_response.context['new_url'], reverse('student_add'))
		student_add_response = self.client.get(reverse('student_add'))
		self.assertEqual(student_add_response.status_code, 200)

		table_response = self.client.get(reverse('staff_manage', kwargs={'section': 'staff'}))
		self.assertEqual(table_response.status_code, 200)
		self.assertTrue(next(row for row in table_response.context['rows'] if row['record'] == record)['can_delete'])

		delete_response = self.client.post(reverse('staff_manage_delete', kwargs={
			'section': 'staff',
			'object_id': record.pk,
		}))
		self.assertEqual(delete_response.status_code, 302)
		self.assertFalse(Staff.objects.filter(pk=record.pk).exists())


class AcademicYearCascadeDeleteTests(TestCase):
	def test_director_deleting_year_removes_all_related_school_records(self):
		today = timezone.localdate()
		academic_year = AcademicYear.objects.create(
			name='Cascade year',
			start_date=today,
			end_date=today + timedelta(days=365),
		)
		classroom = Classroom.objects.create(name='S3', academic_year=academic_year)
		term = Term.objects.create(
			name=f'Term 1 - {academic_year.name}',
			opening_date=today + timedelta(days=1),
			closing_date=today + timedelta(days=100),
			academic_year=academic_year,
		)
		subject = Subject.objects.create(
			name='Cascade Biology',
			level=Subject.Level.O_LEVEL,
			category=Subject.Category.SCIENCE,
		)
		exam = Exam.objects.create(
			classroom=classroom,
			term=term,
			subject=subject,
		)
		student = Student.objects.create(
			admission_number='CASCADE-001',
			first_name='Test',
			last_name='Student',
			classroom=classroom,
		)
		ExamResult.objects.create(
			exam=exam,
			student=student,
			subject=subject,
			marks_obtained=75,
		)
		user = get_user_model().objects.create_user(
			username='cascade-director',
			password='test-password',
		)
		Staff.objects.create(
			first_name='School',
			last_name='Director',
			user=user,
			role=Staff.Role.DIRECTOR,
		)
		self.client.force_login(user)

		response = self.client.post(reverse('staff_manage_delete', kwargs={
			'section': 'academic-years',
			'object_id': academic_year.pk,
		}))

		self.assertEqual(response.status_code, 302)
		self.assertFalse(AcademicYear.objects.filter(pk=academic_year.pk).exists())
		self.assertFalse(Classroom.objects.filter(pk=classroom.pk).exists())
		self.assertFalse(Term.objects.filter(pk=term.pk).exists())
		self.assertFalse(Student.objects.filter(pk=student.pk).exists())
		self.assertFalse(Exam.objects.filter(pk=exam.pk).exists())
		self.assertFalse(ExamResult.objects.filter(exam_id=exam.pk).exists())
		self.assertTrue(Subject.objects.filter(pk=subject.pk).exists())


class TermTableActionsTests(TestCase):
	def test_term_table_hides_add_record_but_keeps_row_actions(self):
		user = get_user_model().objects.create_superuser(
			username='terms-admin',
			password='test-password',
			email='terms-admin@example.com',
		)
		today = timezone.localdate()
		academic_year = AcademicYear.objects.create(
			name='Term table year',
			start_date=today,
			end_date=today + timedelta(days=365),
		)
		Term.objects.create(
			name='Term 1 - Term table year',
			opening_date=today,
			closing_date=today + timedelta(days=100),
			academic_year=academic_year,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('staff_manage', kwargs={'section': 'terms'}))

		self.assertEqual(response.status_code, 200)
		self.assertIsNone(response.context['new_url'])
		self.assertNotContains(response, '>Add record<')
		self.assertContains(response, 'Edit')
		self.assertContains(response, 'Delete')


class SubjectTableTests(TestCase):
	def test_subject_table_does_not_show_paper_count(self):
		user = get_user_model().objects.create_user(username='subject-manager', password='test-password')
		Staff.objects.create(
			first_name='Head',
			last_name='Teacher',
			user=user,
			role=Staff.Role.HEADTEACHER,
		)
		Subject.objects.create(
			name='Mathematics',
			level=Subject.Level.O_LEVEL,
			category=Subject.Category.SCIENCE,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('staff_manage', kwargs={'section': 'subjects'}))

		self.assertEqual(response.status_code, 200)
		self.assertNotIn('Paper count', response.context['columns'])
		self.assertNotContains(response, 'Paper count')


class ClassroomTableTests(TestCase):
	def test_classroom_table_omits_subjects_column_without_changing_assignments(self):
		user = get_user_model().objects.create_superuser(
			username='classroom-admin',
			password='test-password',
			email='classroom-admin@example.com',
		)
		classroom = Classroom.objects.create(name='S3')
		subject = Subject.objects.create(
			name='Classroom Biology',
			level=Subject.Level.O_LEVEL,
			category=Subject.Category.SCIENCE,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('staff_manage', kwargs={'section': 'classrooms'}))

		self.assertEqual(response.status_code, 200)
		self.assertNotIn('subjects', response.context['columns'])


class StudentGenderFieldTests(TestCase):
	def test_student_gender_is_limited_to_female_and_male_choices(self):
		form = StudentForm()
		gender_choices = [value for value, label in form.fields['gender'].choices if value]

		self.assertEqual(gender_choices, ['female', 'male'])
		self.assertEqual(form.fields['gender'].widget.input_type, 'select')


class StudentCreationFormTests(TestCase):
	def test_student_creation_has_no_subject_field_or_assignments(self):
		today = timezone.localdate()
		academic_year = AcademicYear.objects.create(
			name='Student creation year',
			start_date=today,
			end_date=today + timedelta(days=365),
		)
		Subject.objects.create(
			name='A-Level Physics',
			level=Subject.Level.A_LEVEL,
			category=Subject.Category.SCIENCE,
		)
		classroom = Classroom.objects.create(name='S5', academic_year=academic_year)
		form = StudentCreationForm(data={
			'admission_number': 'NO-SUBJECTS-001',
			'first_name': 'New',
			'last_name': 'Student',
			'classroom': classroom.pk,
			'academic_year': academic_year.pk,
			'enrollment_date': today.isoformat(),
		})

		self.assertNotIn('subjects', form.fields)
		self.assertTrue(form.is_valid(), form.errors)
		student = form.save()
		self.assertFalse(student.subjects.exists())


class StaffEmailUniquenessTests(TestCase):
	def test_duplicate_email_is_rejected_across_staff_categories(self):
		for role in (Staff.Role.TEACHER, Staff.Role.NURSE):
			with self.subTest(role=role):
				email = f'{role}@example.com'
				Staff.objects.create(
					first_name='Existing',
					last_name='Staff',
					email=email,
					role=role,
				)
				form = StaffDetailsForm(data={
					'first_name': 'New',
					'last_name': 'Staff',
					'email': email.upper(),
					'phone_number': '0700000000',
				})

				self.assertFalse(form.is_valid())
				self.assertIn('email', form.errors)


class TermReportIndexViewTests(TestCase):
	def setUp(self):
		self.academic_year = AcademicYear.objects.create(
			name='2025',
			start_date=date(2025, 1, 1),
			end_date=date(2025, 12, 31),
		)
		self.current_term = Term.objects.create(
			name='Term 1',
			opening_date=date(2025, 2, 1),
			closing_date=date(2025, 4, 30),
			academic_year=self.academic_year,
		)
		self.other_term = Term.objects.create(
			name='Term 2',
			opening_date=date(2025, 5, 1),
			closing_date=date(2025, 8, 31),
			academic_year=self.academic_year,
		)
		self.s1 = Classroom.objects.create(name='S1')
		self.s2 = Classroom.objects.create(name='S2')
		self.ada = Student.objects.create(
			admission_number='ADM-1001',
			first_name='Ada',
			last_name='Lovelace',
			classroom=self.s1,
		)
		self.adam = Student.objects.create(
			admission_number='ADM-2100',
			first_name='Adam',
			last_name='Turing',
			classroom=self.s1,
		)
		self.grace = Student.objects.create(
			admission_number='ADM-3001',
			first_name='Grace',
			last_name='Hopper',
			classroom=self.s2,
		)
		Student.objects.create(
			admission_number='ADM-4001',
			first_name='Isaac',
			last_name='Newton',
			classroom=self.s1,
			is_active=False,
		)
		self.subject = Subject.objects.create(
			name='Mathematics',
			level=Subject.Level.O_LEVEL,
			category=Subject.Category.SCIENCE,
		)
		self.ada.subjects.add(self.subject)
		current_exam = Exam.objects.create(
			classroom=self.s1,
			term=self.current_term,
			subject=self.subject,
		)
		ExamResult.objects.create(
			exam=current_exam,
			student=self.ada,
			subject=self.subject,
			marks_obtained=60,
		)
		other_exam = Exam.objects.create(
			classroom=self.s1,
			term=self.other_term,
			subject=self.subject,
		)
		ExamResult.objects.create(
			exam=other_exam,
			student=self.ada,
			subject=self.subject,
			marks_obtained=80,
		)

	def get_report_admission_numbers(self, response):
		return {report['student'].admission_number for report in response.context['student_reports']}

	def test_defaults_to_current_term_and_includes_students_without_marks(self):
		response = self.client.get(reverse('reports'))

		self.assertEqual(response.context['selected_term'], self.current_term)
		self.assertEqual(
			self.get_report_admission_numbers(response),
			{'ADM-1001', 'ADM-2100', 'ADM-3001'},
		)

		ada_report = next(
			report for report in response.context['student_reports']
			if report['student'] == self.ada
		)
		self.assertEqual(ada_report['average_percentage'], 60)
		self.assertEqual(ada_report['points'], 60)
		self.assertEqual(ada_report['grade'], 3)
		adam_report = next(
			report for report in response.context['student_reports']
			if report['student'] == self.adam
		)
		self.assertIsNone(adam_report['average_percentage'])

	def test_selected_term_controls_results(self):
		response = self.client.get(reverse('reports'), {'term': self.other_term.pk})

		self.assertEqual(response.context['selected_term'], self.other_term)
		ada_report = next(
			report for report in response.context['student_reports']
			if report['student'] == self.ada
		)
		self.assertEqual(ada_report['average_percentage'], 80)

	def test_filters_by_current_class(self):
		response = self.client.get(reverse('reports'), {'classroom': self.s1.pk})

		self.assertEqual(self.get_report_admission_numbers(response), {'ADM-1001', 'ADM-2100'})

	def test_filters_by_case_insensitive_partial_full_name(self):
		response = self.client.get(reverse('reports'), {'student_name': 'ada lov'})

		self.assertEqual(self.get_report_admission_numbers(response), {'ADM-1001'})

	def test_filters_by_case_insensitive_partial_admission_number(self):
		response = self.client.get(reverse('reports'), {'admission_number': 'adm-100'})

		self.assertEqual(self.get_report_admission_numbers(response), {'ADM-1001'})

	def test_combines_filters_and_preserves_them_in_report_navigation(self):
		filters = {
			'term': str(self.current_term.pk),
			'classroom': str(self.s1.pk),
			'student_name': 'ADA lov',
			'admission_number': '1001',
		}
		response = self.client.get(reverse('reports'), filters)

		self.assertEqual(self.get_report_admission_numbers(response), {'ADM-1001'})
		self.assertContains(
			response,
			f'?classroom={self.s1.pk}&amp;student_name=ADA+lov&amp;admission_number=1001',
		)
		detail_response = self.client.get(
			reverse('student_term_report', args=[self.ada.pk, self.current_term.pk]),
			{key: value for key, value in filters.items() if key != 'term'},
		)
		self.assertContains(
			detail_response,
			f'?term={self.current_term.pk}&amp;classroom={self.s1.pk}&amp;student_name=ADA+lov&amp;admission_number=1001',
		)

	def test_invalid_or_empty_filters_do_not_break_report_list(self):
		response = self.client.get(reverse('reports'), {
			'classroom': 'not-a-class-id',
			'student_name': '  ',
			'admission_number': '',
		})

		self.assertEqual(
			self.get_report_admission_numbers(response),
			{'ADM-1001', 'ADM-2100', 'ADM-3001'},
		)


class ExamResultPaperCountTests(TestCase):
	def setUp(self):
		academic_year = AcademicYear.objects.create(
			name='2025',
			start_date=date(2025, 1, 1),
			end_date=date(2025, 12, 31),
		)
		self.term = Term.objects.create(
			name='Term 1',
			opening_date=date(2025, 2, 1),
			closing_date=date(2025, 4, 30),
			academic_year=academic_year,
		)
		self.subject = Subject.objects.create(
			name='Mathematics',
			level=Subject.Level.O_LEVEL,
			category=Subject.Category.SCIENCE,
			paper_count=3,
		)
		self.results = {}
		self.students = {}
		for class_name in ('S1', 'S2', 'S3'):
			classroom = Classroom.objects.create(name=class_name)
			student = Student.objects.create(
				admission_number=f'ADM-{class_name}',
				first_name='Test',
				last_name=class_name,
				classroom=classroom,
			)
			student.subjects.add(self.subject)
			self.students[class_name] = student
			exam = Exam.objects.create(
				classroom=classroom,
				term=self.term,
				subject=self.subject,
			)
			ExamResult.objects.create(
				exam=exam,
				student=student,
				subject=self.subject,
				paper_number=1,
				marks_obtained=60,
			)
			if class_name == 'S3':
				ExamResult.objects.create(
					exam=exam,
					student=student,
					subject=self.subject,
					paper_number=2,
					marks_obtained=60,
				)
			self.results[class_name] = ExamResult(
				exam=exam,
				student=student,
				subject=self.subject,
				paper_number=2,
				marks_obtained=60,
			)

	def test_s1_and_s2_exam_results_reject_paper_two(self):
		for class_name in ('S1', 'S2'):
			with self.subTest(class_name=class_name):
				with self.assertRaises(ValidationError) as error:
					self.results[class_name].full_clean()

				self.assertIn('S1 and S2 subjects have only one paper.', error.exception.message_dict['paper_number'])

	def test_higher_class_exam_results_keep_configured_paper_count(self):
		self.results['S3'].paper_number = 3
		self.results['S3'].full_clean()

	def test_report_displays_one_paper_for_s1_and_configured_count_for_s3(self):
		s1_response = self.client.get(reverse(
			'student_term_report',
			args=[self.students['S1'].pk, self.term.pk],
		))
		s3_response = self.client.get(reverse(
			'student_term_report',
			args=[self.students['S3'].pk, self.term.pk],
		))

		self.assertContains(s1_response, '1 of 1')
		self.assertContains(s3_response, '2 of 3')


class JuniorSubjectSelectionTests(TestCase):
	def setUp(self):
		self.s1 = Classroom.objects.create(name='S1')
		self.required_subject = Subject.objects.create(
			name='Mathematics',
			level=Subject.Level.O_LEVEL,
			category=Subject.Category.SCIENCE,
			compulsory_for_s1_s2=True,
		)
		self.other_subject = Subject.objects.create(
			name='Art',
			level=Subject.Level.O_LEVEL,
			category=Subject.Category.HUMANITIES,
		)
	def test_student_admin_includes_all_o_level_subjects(self):
		form = StudentAdminForm(instance=Student(classroom=self.s1))

		self.assertSetEqual(
			set(form.fields['subjects'].queryset.values_list('pk', flat=True)),
			{self.required_subject.pk, self.other_subject.pk},
		)

	def test_exam_admin_includes_all_o_level_subjects(self):
		form = ExamAdminForm(instance=Exam(classroom=self.s1))

		self.assertSetEqual(
			set(form.fields['subject'].queryset.values_list('pk', flat=True)),
			{self.required_subject.pk, self.other_subject.pk},
		)


class OLevelSubjectSelectionTests(TestCase):
	def setUp(self):
		today = timezone.localdate()
		self.academic_year = AcademicYear.objects.create(
			name='O-Level subject year',
			start_date=today,
			end_date=today + timedelta(days=365),
		)
		self.subjects = [
			Subject.objects.create(
				name=f'O-Level Subject {index}',
				level=Subject.Level.O_LEVEL,
				category=Subject.Category.SCIENCE,
			)
			for index in range(1, 5)
		]

	def test_three_or_more_o_level_subjects_are_valid(self):
		for subject_count in (3, 4):
			with self.subTest(subject_count=subject_count):
				form = StudentForm(data={
					'admission_number': f'OLEVEL-{subject_count}',
					'first_name': 'O-Level',
					'last_name': 'Student',
					'level': Subject.Level.O_LEVEL,
					'academic_year': self.academic_year.pk,
					'subjects': [subject.pk for subject in self.subjects[:subject_count]],
					'enrollment_date': timezone.localdate().isoformat(),
					'is_active': 'on',
				})

				self.assertTrue(form.is_valid(), form.errors)


class ActiveStudentTableTests(TestCase):
	def test_active_students_show_collapsible_subjects_and_inactive_students_are_hidden(self):
		user = get_user_model().objects.create_superuser(
			username='students-admin',
			password='test-password',
			email='students-admin@example.com',
		)
		subject = Subject.objects.create(
			name='History',
			level=Subject.Level.O_LEVEL,
			category=Subject.Category.HUMANITIES,
		)
		active_student = Student.objects.create(
			admission_number='ACTIVE-001',
			first_name='Active',
			last_name='Student',
			is_active=True,
		)
		active_student.subjects.add(subject)
		Student.objects.create(
			admission_number='INACTIVE-001',
			first_name='Inactive',
			last_name='Student',
			is_active=False,
		)
		self.client.force_login(user)

		response = self.client.get(reverse('staff_manage', kwargs={'section': 'students'}))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, '1 subject')
		self.assertContains(response, 'History')
		self.assertContains(response, 'ACTIVE-001')
		self.assertContains(response, 'Active')
		self.assertContains(response, 'Student')
		self.assertNotContains(response, 'INACTIVE-001')


class ExamTypeTests(TestCase):
	def test_exam_form_has_mid_and_end_of_term_types(self):
		form = ExamManagementForm()
		type_choices = [value for value, label in form.fields['exam_type'].choices]

		self.assertEqual(type_choices, [
			Exam.ExamType.MID_TERM,
			Exam.ExamType.END_OF_TERM,
		])


class ExamTableSchemaTests(TestCase):
	def test_exams_table_has_only_report_identity_columns(self):
		user = get_user_model().objects.create_superuser(
			username='exam-admin',
			password='test-password',
			email='exam-admin@example.com',
		)
		academic_year = AcademicYear.objects.create(
			name='Exam table 2027',
			start_date=timezone.localdate(),
			end_date=timezone.localdate() + timedelta(days=365),
		)
		term = Term.objects.create(
			name='Term 1 - Exam table 2027',
			opening_date=timezone.localdate(),
			closing_date=timezone.localdate() + timedelta(days=100),
			academic_year=academic_year,
		)
		classroom = Classroom.objects.create(name='S1', academic_year=academic_year)
		subject = Subject.objects.create(
			name='Agriculture Assessment', level=Subject.Level.O_LEVEL,
			category=Subject.Category.SCIENCE,
		)
		exam = Exam.objects.create(
			classroom=classroom,
			term=term,
			subject=subject,
			exam_type=Exam.ExamType.MID_TERM,
		)
		student = Student.objects.create(
			admission_number='EXAM-STUDENT-001', first_name='Ada', last_name='Lovelace', classroom=classroom,
		)
		student.subjects.add(subject)
		self.client.force_login(user)

		response = self.client.get(reverse('staff_manage', kwargs={'section': 'exams'}))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.context['columns'], ['ID', 'Student class', 'Students', 'Academic year', 'Term', 'Subject', 'Exam type'])
		self.assertEqual(len(response.context['rows'][0]['cells']), 7)
		self.assertEqual(response.context['rows'][0]['cells'][0], str(exam.pk))
		self.assertEqual(response.context['rows'][0]['cells'][1], 'S1 · Main')
		self.assertEqual(response.context['rows'][0]['student_names'], ['Ada Lovelace'])
		self.assertContains(response, 'Ada Lovelace')
		self.assertEqual(response.context['rows'][0]['cells'][5], 'Agriculture Assessment')


class ClassTeacherReportFilterTests(TestCase):
	def test_report_wizard_creates_exam_then_saves_marks(self):
		today = timezone.localdate()
		user = get_user_model().objects.create_user(username='report-wizard-teacher', password='test-password')
		teacher = Staff.objects.create(first_name='Report', last_name='Teacher', user=user, role=Staff.Role.CLASS_TEACHER)
		academic_year = AcademicYear.objects.create(name='Report Wizard Year', start_date=today, end_date=today + timedelta(days=120))
		term = Term.objects.create(
			name='Term 1 - Report Wizard Year',
			opening_date=today,
			closing_date=today + timedelta(days=60),
			academic_year=academic_year,
			is_current=True,
		)
		classroom = Classroom.objects.create(name='S1', stream='A', class_teacher=teacher)
		taught_subject = Subject.objects.create(
			name='Agriculture', level=Subject.Level.O_LEVEL, category=Subject.Category.SCIENCE, teacher=teacher,
		)
		other_subject = Subject.objects.create(
			name='History', level=Subject.Level.O_LEVEL, category=Subject.Category.HUMANITIES,
		)
		student = Student.objects.create(
			admission_number='WIZARD-001', first_name='Wizard', last_name='Student', classroom=classroom,
		)
		student.subjects.add(taught_subject)
		self.client.force_login(user)

		exam_details = self.client.get(reverse('student_report_wizard'))
		self.assertEqual(exam_details.status_code, 200)
		self.assertSetEqual(
			set(exam_details.context['form'].fields['subject'].queryset),
			{taught_subject},
		)

		exam_data = {
			'classroom': classroom.pk,
			'term': term.pk,
			'subject': taught_subject.pk,
			'exam_type': Exam.ExamType.MID_TERM,
		}
		created_exam_response = self.client.post(reverse('student_report_wizard'), exam_data)
		exam = Exam.objects.get(classroom=classroom, term=term, subject=taught_subject)
		marks_url = f'{reverse("staff_marks", kwargs={"exam_id": exam.pk, "subject_id": taught_subject.pk})}?report_wizard=1'
		self.assertRedirects(created_exam_response, marks_url)
		duplicate_response = self.client.post(reverse('student_report_wizard'), exam_data)
		self.assertRedirects(duplicate_response, marks_url)
		self.assertEqual(Exam.objects.filter(classroom=classroom, term=term, subject=taught_subject).count(), 1)
		marks_form = self.client.get(marks_url)
		self.assertContains(marks_form, 'STEP 2')
		self.assertContains(marks_form, 'OF 2')
		self.assertContains(marks_form, 'Save marks')

		mark_data = {
			'paper_number': '1',
			'max_marks': '100',
			f'marks_{student.pk}': '73',
			f'remarks_{student.pk}': '',
		}
		save_response = self.client.post(marks_url, mark_data)
		self.assertRedirects(
			save_response,
			f'{reverse("reports")}?term={term.pk}&classroom={classroom.pk}&exam_type={exam.exam_type}',
		)
		existing_result = ExamResult.objects.get(exam=exam, student=student, subject=taught_subject)
		result_id = existing_result.pk
		self.assertEqual(existing_result.marks_obtained, 73)

		mark_data[f'marks_{student.pk}'] = '75'
		self.client.post(marks_url, mark_data)
		self.assertEqual(ExamResult.objects.filter(exam=exam, student=student, subject=taught_subject).count(), 1)
		self.assertEqual(ExamResult.objects.get(pk=result_id).marks_obtained, 75)

		delete_data = {
			'paper_number': '1',
			'max_marks': '100',
			f'delete_{student.pk}': 'on',
		}
		self.client.post(marks_url, delete_data)
		self.assertFalse(ExamResult.objects.filter(pk=result_id).exists())

	def test_class_teacher_sees_only_led_class_and_stream(self):
		user = get_user_model().objects.create_user(username='report-class-teacher', password='test-password')
		teacher = Staff.objects.create(first_name='Class', last_name='Teacher', user=user, role=Staff.Role.CLASS_TEACHER)
		led_class = Classroom.objects.create(name='S1', stream='A', class_teacher=teacher)
		other_class = Classroom.objects.create(name='S1', stream='B')
		Student.objects.create(admission_number='LED-001', first_name='Led', last_name='Student', classroom=led_class)
		Student.objects.create(admission_number='OTHER-001', first_name='Other', last_name='Student', classroom=other_class)
		self.client.force_login(user)

		response = self.client.get(reverse('reports'))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(list(response.context['classrooms']), [led_class])
		self.assertContains(response, 'S1 · A')
		self.assertNotContains(response, 'S1 · B')

	def test_class_teacher_sees_only_subjects_they_teach(self):
		user = get_user_model().objects.create_user(username='subject-class-teacher', password='test-password')
		teacher = Staff.objects.create(first_name='Subject', last_name='Teacher', user=user, role=Staff.Role.CLASS_TEACHER)
		led_class = Classroom.objects.create(name='S2', stream='A', class_teacher=teacher)
		Student.objects.create(admission_number='NO-SUB-001', first_name='No', last_name='Subject', classroom=led_class)
		self.client.force_login(user)
		response = self.client.get(reverse('reports'))
		self.assertEqual(response.status_code, 200)
		self.assertNotContains(response, 'name="subject"')
		self.assertNotContains(response, 'All taught subjects')


class ExamSubjectSchemaMigrationTests(TransactionTestCase):
	reset_sequences = True
	migrate_from = [('tutor', '0011_set_initial_current_records')]
	migrate_to = [('tutor', '0014_exam_unique_exam_class_term_subject_type')]

	def setUp(self):
		super().setUp()
		executor = MigrationExecutor(connection)
		executor.migrate(self.migrate_from)
		old_apps = executor.loader.project_state(self.migrate_from).apps

		academic_year = old_apps.get_model('tutor', 'AcademicYear').objects.create(
			name='Legacy exam year', start_date=date(2025, 1, 1), end_date=date(2025, 12, 31),
		)
		term = old_apps.get_model('tutor', 'Term').objects.create(
			name='Legacy term', opening_date=date(2025, 2, 1), closing_date=date(2025, 4, 30),
			academic_year=academic_year,
		)
		classroom = old_apps.get_model('tutor', 'Classroom').objects.create(name='S1', stream='A')
		Subject = old_apps.get_model('tutor', 'Subject')
		first_subject = Subject.objects.create(name='Legacy Biology', level='O', category='science')
		second_subject = Subject.objects.create(name='Legacy History', level='O', category='humanities')
		self.subject_ids = {first_subject.pk, second_subject.pk}
		student = old_apps.get_model('tutor', 'Student').objects.create(
			admission_number='LEGACY-001', first_name='Legacy', last_name='Student', classroom=classroom,
		)
		student.subjects.add(first_subject, second_subject)
		Exam = old_apps.get_model('tutor', 'Exam')
		exam = Exam.objects.create(
			classroom=classroom, term=term, title='Legacy exam', exam_date=date(2025, 3, 1),
		)
		exam.subjects.add(first_subject, second_subject)
		ExamResult = old_apps.get_model('tutor', 'ExamResult')
		ExamResult.objects.create(exam=exam, student=student, subject=first_subject, marks_obtained=71)
		ExamResult.objects.create(exam=exam, student=student, subject=second_subject, marks_obtained=82)
		duplicate_exam = Exam.objects.create(
			classroom=classroom, term=term, title='Later duplicate legacy exam', exam_date=date(2025, 3, 10),
		)
		duplicate_exam.subjects.add(first_subject)
		ExamResult.objects.create(exam=duplicate_exam, student=student, subject=first_subject, marks_obtained=94)

		executor = MigrationExecutor(connection)
		executor.migrate(self.migrate_to)
		self.new_apps = executor.loader.project_state(self.migrate_to).apps

	def test_legacy_exam_is_split_by_subject_and_marks_are_kept(self):
		Exam = self.new_apps.get_model('tutor', 'Exam')
		ExamResult = self.new_apps.get_model('tutor', 'ExamResult')
		exams = list(Exam.objects.order_by('subject_id'))

		self.assertEqual(len(exams), 2)
		self.assertEqual({exam.subject_id for exam in exams}, self.subject_ids)
		self.assertEqual(
			{result.subject_id: result.marks_obtained for result in ExamResult.objects.all()},
			dict(zip(sorted(self.subject_ids), (94, 82))),
		)
		self.assertEqual(
			{result.subject_id: result.exam_id for result in ExamResult.objects.all()},
			{exam.subject_id: exam.pk for exam in exams},
		)
