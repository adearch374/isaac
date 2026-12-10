import unittest
from datetime import date

from app import (
    AcademicSession,
    Admin,
    Class,
    Notification,
    Result,
    SchoolSettings,
    Student,
    StudentSubjectChoice,
    Subject,
    Teacher,
    TeacherSubjectRequest,
    Term,
    app,
    build_term_result_summary,
    calculate_cumulative_average,
    calculate_grade,
    init_db,
    calculate_total_score,
    db,
)


class ResultCalculationsTests(unittest.TestCase):
    def setUp(self):
        app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
            SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
            SECRET_KEY='test-secret',
        )
        self.client = app.test_client()

        with app.app_context():
            db.drop_all()
            db.create_all()

            admin = Admin(
                username='results_admin',
                password_hash='x',
                role='admin',
                is_active=True,
                full_name='Results Admin',
                email='admin@results.test',
            )
            teacher = Teacher(
                username='results_teacher',
                password_hash='x',
                role='teacher',
                full_name='Results Teacher',
                teacher_id='TCHRESULTS',
                email='teacher@results.test',
            )
            school_class = Class(name='Results Class', is_active=True)
            session = AcademicSession(
                name='2026/2027',
                start_date=date(2026, 9, 1),
                end_date=date(2027, 7, 31),
                is_active=True,
            )
            db.session.add_all([admin, teacher, school_class, session])
            db.session.flush()

            term = Term(
                name='First Term',
                session_id=session.id,
                start_date=date(2026, 9, 1),
                end_date=date(2026, 12, 20),
                is_active=True,
            )
            second_term = Term(
                name='Second Term',
                session_id=session.id,
                start_date=date(2027, 1, 5),
                end_date=date(2027, 4, 10),
            )
            student = Student(
                username='results_student',
                password_hash='x',
                role='student',
                full_name='Results Student',
                student_id='STDRESULTS',
                class_id=school_class.id,
            )
            classmate = Student(
                username='results_classmate',
                password_hash='x',
                role='student',
                full_name='Results Classmate',
                student_id='STDCLASSMATE',
                class_id=school_class.id,
            )
            db.session.add_all([term, second_term, student, classmate])
            db.session.flush()

            subjects = [
                Subject(class_id=school_class.id, name='Math', code='MTH'),
                Subject(class_id=school_class.id, name='English', code='ENG'),
            ]
            db.session.add_all(subjects)
            db.session.flush()
            assignment = TeacherSubjectRequest(
                teacher_id=teacher.id,
                subject_id=subjects[0].id,
                class_id=school_class.id,
                status='approved',
            )
            db.session.add(assignment)
            for subject in subjects:
                db.session.add_all([
                    StudentSubjectChoice(
                        student_id=student.id,
                        subject_id=subject.id,
                        class_id=school_class.id,
                    ),
                    StudentSubjectChoice(
                        student_id=classmate.id,
                        subject_id=subject.id,
                        class_id=school_class.id,
                    ),
                ])

            for target_student, scores, target_term in [
                (student, (80, 60), term),
                (classmate, (70, 70), term),
                (student, (50, 70), second_term),
            ]:
                for subject, total in zip(subjects, scores):
                    db.session.add(Result(
                        student_id=target_student.id,
                        subject_id=subject.id,
                        class_id=school_class.id,
                        teacher_id=teacher.id,
                        term_id=target_term.id,
                        session_id=session.id,
                        ca_score=total * 0.4,
                        exam_score=total * 0.6,
                        ca_max_score=40,
                        exam_max_score=60,
                        total_score=total,
                        grade=calculate_grade(total),
                        remark='',
                        status='approved',
                    ))
            db.session.commit()

            self.admin_id = admin.id
            self.teacher_id = teacher.id
            self.student_id = student.id
            self.classmate_id = classmate.id
            self.class_id = school_class.id
            self.session_id = session.id
            self.term_id = term.id
            self.assignment_id = assignment.id
            self.subject_id = subjects[0].id

    def test_components_normalize_to_configured_weights_and_grade_bands(self):
        self.assertEqual(calculate_total_score(15, 30, 70, 100, 30, 70), 64)
        self.assertEqual(calculate_grade(70), 'A')
        self.assertEqual(calculate_grade(60), 'B')
        self.assertEqual(calculate_grade(50), 'C')
        self.assertEqual(calculate_grade(40), 'D')
        self.assertEqual(calculate_grade(35), 'E')
        self.assertEqual(calculate_grade(30), 'F')

    def test_database_migration_updates_saved_result_remarks(self):
        with app.app_context():
            result = Result.query.filter_by(grade='C').first()
            result.remark = 'Good'
            db.session.commit()

            init_db()

            db.session.refresh(result)
            self.assertEqual(result.remark, 'Credit')

    def test_admin_can_save_weights_that_total_one_hundred(self):
        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.admin_id)
            session['_fresh'] = True

        response = self.client.post(
            '/admin/settings/update',
            data={'ca_weight': '30', 'exam_weight': '70'},
        )

        self.assertEqual(response.status_code, 302)
        with app.app_context():
            settings = db.session.get(SchoolSettings, 1)
            self.assertEqual(settings.ca_weight, 30)
            self.assertEqual(settings.exam_weight, 70)

    def test_admin_can_edit_existing_result_and_recalculates_grade(self):
        with app.app_context():
            result = Result.query.filter_by(
                student_id=self.student_id,
                subject_id=self.subject_id,
                term_id=self.term_id,
            ).one()
            result.status = 'approved'
            result_id = result.id
            db.session.commit()

        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.admin_id)
            session['_fresh'] = True

        page = self.client.get(f'/admin/results/{result_id}/edit')
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'Edit Student Result', page.data)

        response = self.client.post(
            f'/admin/results/{result_id}/edit',
            data={
                'ca_score': '30',
                'ca_max_score': '40',
                'exam_score': '80',
                'exam_max_score': '100',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(f'/admin/students/{self.student_id}/results', response.headers['Location'])
        with app.app_context():
            updated = db.session.get(Result, result_id)
            self.assertEqual(updated.ca_score, 30)
            self.assertEqual(updated.ca_max_score, 40)
            self.assertEqual(updated.exam_score, 80)
            self.assertEqual(updated.exam_max_score, 100)
            self.assertEqual(updated.total_score, 78)
            self.assertEqual(updated.grade, 'A')
            self.assertEqual(updated.remark, 'Excellent')
            self.assertEqual(updated.status, 'approved')

    def test_edit_result_rejects_invalid_scores_without_changing_result(self):
        with app.app_context():
            result = Result.query.filter_by(
                student_id=self.student_id,
                subject_id=self.subject_id,
                term_id=self.term_id,
            ).one()
            result_id = result.id
            original_score = result.total_score
            original_ca_score = result.ca_score

        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.admin_id)
            session['_fresh'] = True

        response = self.client.post(
            f'/admin/results/{result_id}/edit',
            data={
                'ca_score': '41',
                'ca_max_score': '40',
                'exam_score': '50',
                'exam_max_score': '100',
            },
        )

        self.assertEqual(response.status_code, 302)
        with app.app_context():
            result = db.session.get(Result, result_id)
            self.assertEqual(result.total_score, original_score)
            self.assertEqual(result.ca_score, original_ca_score)

    def test_only_admins_can_open_result_edit_page(self):
        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.teacher_id)
            session['_fresh'] = True

        with app.app_context():
            result_id = Result.query.first().id
        response = self.client.get(f'/admin/results/{result_id}/edit')
        self.assertEqual(response.status_code, 302)

    def test_admin_can_delete_one_result_without_deleting_other_subject_results(self):
        with app.app_context():
            result = Result.query.filter_by(
                student_id=self.student_id,
                subject_id=self.subject_id,
                term_id=self.term_id,
            ).one()
            result_id = result.id
            results_before = Result.query.filter_by(student_id=self.student_id).count()
            other_subject_id = Subject.query.filter(
                Subject.id != self.subject_id,
                Subject.class_id == self.class_id,
            ).first().id

        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.admin_id)
            session['_fresh'] = True

        response = self.client.post(f'/admin/results/{result_id}/delete')

        self.assertEqual(response.status_code, 302)
        self.assertIn(f'/admin/students/{self.student_id}/results', response.headers['Location'])
        with app.app_context():
            self.assertIsNone(db.session.get(Result, result_id))
            self.assertEqual(
                Result.query.filter_by(
                    student_id=self.student_id,
                    subject_id=other_subject_id,
                    term_id=self.term_id,
                ).count(),
                1,
            )
            self.assertEqual(Result.query.filter_by(student_id=self.student_id).count(), results_before - 1)

    def test_non_admin_cannot_delete_a_result(self):
        with app.app_context():
            result_id = Result.query.filter_by(student_id=self.student_id).first().id

        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.teacher_id)
            session['_fresh'] = True

        response = self.client.post(f'/admin/results/{result_id}/delete')

        self.assertEqual(response.status_code, 302)
        with app.app_context():
            self.assertIsNotNone(db.session.get(Result, result_id))

    def test_class_filter_shows_all_students_in_selected_class(self):
        with app.app_context():
            other_class = Class(name='Other Class', is_active=True)
            db.session.add(other_class)
            db.session.flush()
            other_student = Student(
                username='other_student',
                password_hash='x',
                role='student',
                full_name='Other Student',
                student_id='STDOTHER',
                class_id=other_class.id,
            )
            db.session.add(other_student)
            db.session.commit()

        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.admin_id)
            session['_fresh'] = True

        response = self.client.get(f'/admin/students?class_id={self.class_id}')

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Students in Results Class', response.data)
        self.assertIn(b'Results Student', response.data)
        self.assertIn(b'Results Classmate', response.data)
        self.assertNotIn(b'Other Student', response.data)

    def test_edit_student_returns_to_selected_class_and_search(self):
        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.admin_id)
            session['_fresh'] = True

        response = self.client.post(
            f'/admin/students/{self.student_id}/edit',
            data={
                'username': 'results_student',
                'student_id': 'STDRESULTS',
                'full_name': 'Results Student',
                'email': '',
                'phone': '',
                'gender': '',
                'date_of_birth': '',
                'class_id': str(self.class_id),
                'address': '',
                'parent_name': '',
                'parent_phone': '',
                'return_class_id': str(self.class_id),
                'return_q': 'Results',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(f'/admin/students?class_id={self.class_id}&q=Results', response.headers['Location'])

    def test_admin_can_approve_selected_submitted_results_only(self):
        with app.app_context():
            pending_results = Result.query.order_by(Result.id).limit(3).all()
            for result in pending_results:
                result.status = 'submitted'
            db.session.commit()
            selected_ids = [result.id for result in pending_results[:2]]
            unselected_id = pending_results[2].id

        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.admin_id)
            session['_fresh'] = True

        response = self.client.post(
            '/admin/approve-results-selected',
            data={'result_ids': [str(result_id) for result_id in selected_ids]},
        )

        self.assertEqual(response.status_code, 302)
        with app.app_context():
            for result_id in selected_ids:
                result = db.session.get(Result, result_id)
                self.assertEqual(result.status, 'approved')
                self.assertEqual(result.approved_by, self.admin_id)
                self.assertIsNotNone(result.approved_at)

            unselected_result = db.session.get(Result, unselected_id)
            self.assertEqual(unselected_result.status, 'submitted')

    def test_teacher_entry_normalizes_scores_and_stores_input_scales(self):
        with app.app_context():
            db.session.add(SchoolSettings(id=1, ca_weight=30, exam_weight=70))
            db.session.commit()

        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.teacher_id)
            session['_fresh'] = True

        response = self.client.post(
            f'/teacher/enter-results/{self.assignment_id}',
            data={
                f'ca_{self.student_id}': '15',
                f'ca_max_{self.student_id}': '30',
                f'exam_{self.student_id}': '70',
                f'exam_max_{self.student_id}': '100',
            },
        )

        self.assertEqual(response.status_code, 302)
        with app.app_context():
            result = Result.query.filter_by(
                student_id=self.student_id,
                subject_id=self.subject_id,
                term_id=self.term_id,
            ).one()
            self.assertEqual(result.ca_max_score, 30)
            self.assertEqual(result.exam_max_score, 100)
            self.assertEqual(result.total_score, 64)
            self.assertEqual(result.grade, 'B')

    def test_teacher_can_reopen_saved_draft_with_scores_prefilled(self):
        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.teacher_id)
            session['_fresh'] = True

        response = self.client.post(
            f'/teacher/enter-results/{self.assignment_id}',
            data={
                'action': 'draft',
                f'ca_{self.student_id}': '17.5',
                f'ca_max_{self.student_id}': '35',
                f'exam_{self.student_id}': '62',
                f'exam_max_{self.student_id}': '80',
                f'ca_{self.classmate_id}': '12',
                f'ca_max_{self.classmate_id}': '30',
                f'exam_{self.classmate_id}': '55',
                f'exam_max_{self.classmate_id}': '70',
            },
        )
        self.assertEqual(response.status_code, 302)

        response = self.client.get(f'/teacher/enter-results/{self.assignment_id}')
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertRegex(page, rf'name="ca_{self.student_id}"[^>]*value="17.5"')
        self.assertRegex(page, rf'name="ca_max_{self.student_id}"[^>]*value="35.0"')
        self.assertRegex(page, rf'name="exam_{self.student_id}"[^>]*value="62.0"')
        self.assertRegex(page, rf'name="exam_max_{self.student_id}"[^>]*value="80.0"')
        self.assertRegex(page, rf'name="ca_{self.classmate_id}"[^>]*value="12.0"')

    def test_teacher_can_submit_entered_results_and_notifies_admin(self):
        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.teacher_id)
            session['_fresh'] = True

        response = self.client.post(
            f'/teacher/enter-results/{self.assignment_id}',
            data={
                'action': 'submit',
                f'ca_{self.student_id}': '20',
                f'ca_max_{self.student_id}': '40',
                f'exam_{self.student_id}': '60',
                f'exam_max_{self.student_id}': '60',
                f'ca_{self.classmate_id}': '0',
                f'ca_max_{self.classmate_id}': '40',
                f'exam_{self.classmate_id}': '0',
                f'exam_max_{self.classmate_id}': '60',
            },
        )

        self.assertEqual(response.status_code, 302)
        with app.app_context():
            submitted_result = Result.query.filter_by(
                student_id=self.student_id,
                subject_id=self.subject_id,
                term_id=self.term_id,
            ).one()
            self.assertEqual(submitted_result.status, 'submitted')
            self.assertEqual(submitted_result.total_score, 80)
            self.assertIsNotNone(submitted_result.submitted_at)

            notification = Notification.query.filter_by(
                user_id=self.admin_id,
                notification_type='result',
            ).one()
            self.assertEqual(notification.title, 'Results submitted for approval')
            self.assertIn('Results Teacher', notification.message)

        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.admin_id)
            session['_fresh'] = True
        notifications_page = self.client.get('/notifications')
        self.assertEqual(notifications_page.status_code, 200)
        self.assertIn(b'Results submitted for approval', notifications_page.data)
        self.assertIn(b'Review Results', notifications_page.data)

    def test_term_average_rank_and_report_card_include_session_average(self):
        with app.app_context():
            results = Result.query.filter_by(
                student_id=self.student_id,
                term_id=self.term_id,
                status='approved',
            ).all()
            summary = build_term_result_summary(
                self.student_id,
                self.class_id,
                self.session_id,
                self.term_id,
                results,
            )
            self.assertEqual(summary['total_score'], 140)
            self.assertEqual(summary['subject_count'], 2)
            self.assertEqual(summary['max_score'], 200)
            self.assertEqual(summary['average'], 70)
            self.assertEqual(summary['class_position'], 1)

            all_session_results = Result.query.filter_by(
                student_id=self.student_id,
                session_id=self.session_id,
                status='approved',
            ).all()
            self.assertEqual(calculate_cumulative_average(self.student_id, all_session_results), 65)

        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.student_id)
            session['_fresh'] = True

        results_page = self.client.get('/student/my-results')
        self.assertEqual(results_page.status_code, 200)
        self.assertIn(b'Overall Average', results_page.data)
        self.assertIn(b'70.00%', results_page.data)
        self.assertIn(b'Subjects with Approved Results', results_page.data)

        report_card = self.client.get(
            f'/student/report-card/{self.session_id}/{self.term_id}'
        )
        self.assertEqual(report_card.status_code, 200)
        self.assertIn(b'Total Score', report_card.data)
        self.assertIn(b'140.0 / 200', report_card.data)
        self.assertIn(b'Cumulative Session Average (2 term(s))', report_card.data)
        self.assertIn(b'65.00%', report_card.data)
        self.assertIn(b'Student Information', report_card.data)
        self.assertIn(b'Subject Performance', report_card.data)
        self.assertIn(b'Grading Scale', report_card.data)
        self.assertIn(b'Excellent', report_card.data)
        self.assertIn(b"Parent / Guardian's Signature", report_card.data)

        student_pdf = self.client.get(
            f'/student/report-card/{self.session_id}/{self.term_id}/download'
        )
        self.assertEqual(student_pdf.status_code, 200)
        self.assertEqual(student_pdf.mimetype, 'application/pdf')
        self.assertTrue(student_pdf.data.startswith(b'%PDF'))
        self.assertIn('attachment;', student_pdf.headers['Content-Disposition'])

        with self.client.session_transaction() as session:
            session['_user_id'] = str(self.admin_id)
            session['_fresh'] = True
        admin_page = self.client.get('/admin/results')
        self.assertEqual(admin_page.status_code, 200)
        self.assertIn(b'Approved Student Report Cards', admin_page.data)
        self.assertIn(b'Download PDF', admin_page.data)

        admin_pdf = self.client.get(
            f'/admin/report-card/{self.student_id}/{self.session_id}/{self.term_id}/download'
        )
        self.assertEqual(admin_pdf.status_code, 200)
        self.assertEqual(admin_pdf.mimetype, 'application/pdf')
        self.assertTrue(admin_pdf.data.startswith(b'%PDF'))

    def test_averages_use_only_approved_results_and_include_approved_zeros(self):
        with app.app_context():
            elective = Subject(
                class_id=self.class_id,
                name='Agriculture',
                code='AGR',
            )
            db.session.add(elective)
            db.session.flush()
            db.session.add(StudentSubjectChoice(
                student_id=self.student_id,
                subject_id=elective.id,
                class_id=self.class_id,
            ))
            db.session.add(Result(
                student_id=self.student_id,
                subject_id=elective.id,
                class_id=self.class_id,
                teacher_id=self.teacher_id,
                term_id=self.term_id,
                session_id=self.session_id,
                total_score=100,
                status='submitted',
            ))
            db.session.commit()

            term_results = Result.query.filter_by(
                student_id=self.student_id,
                session_id=self.session_id,
                term_id=self.term_id,
                status='approved',
            ).all()
            summary = build_term_result_summary(
                self.student_id,
                self.class_id,
                self.session_id,
                self.term_id,
                term_results,
            )
            self.assertEqual(summary['subject_count'], 2)
            self.assertEqual(summary['max_score'], 200)
            self.assertEqual(summary['average'], 70)

            session_results = Result.query.filter_by(
                student_id=self.student_id,
                session_id=self.session_id,
                status='approved',
            ).all()
            self.assertEqual(
                calculate_cumulative_average(self.student_id, session_results),
                65,
            )

            math_result = Result.query.filter_by(
                student_id=self.student_id,
                subject_id=self.subject_id,
                term_id=self.term_id,
                status='approved',
            ).one()
            math_result.total_score = 0
            db.session.commit()
            term_results = Result.query.filter_by(
                student_id=self.student_id,
                session_id=self.session_id,
                term_id=self.term_id,
                status='approved',
            ).all()
            summary = build_term_result_summary(
                self.student_id,
                self.class_id,
                self.session_id,
                self.term_id,
                term_results,
            )
            self.assertEqual(summary['subject_count'], 2)
            self.assertEqual(summary['total_score'], 60)
            self.assertEqual(summary['average'], 30)


if __name__ == '__main__':
    unittest.main()
