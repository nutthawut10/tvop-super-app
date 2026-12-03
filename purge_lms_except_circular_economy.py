"""
ลบหลักสูตร LMS และคำถามทั้งหมด ยกเว้น CIRCULAR ECONOMY
รัน: python purge_lms_except_circular_economy.py
"""
import sys
import os
import io

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

from dotenv import load_dotenv

load_dotenv()

from sqlalchemy import or_

from app import create_app, db
from app.models import (
    LMSCourse, LMSQuiz, LMSQuizQuestion, LMSQuestionBankItem, LMSQuestionTopic,
    LMSLearningPath, LMSPathCourse,
)
from app.lms_routes import _delete_course_dependencies
from seed_circular_economy import COURSE_TITLE, seed as seed_circular_economy


def _find_keep_course():
    course = LMSCourse.query.filter_by(title=COURSE_TITLE).first()
    if not course:
        course = LMSCourse.query.filter(LMSCourse.title.ilike('%CIRCULAR ECONOMY%')).first()
    return course


def purge():
    app = create_app()
    with app.app_context():
        keep = _find_keep_course()
        if not keep:
            print('CIRCULAR ECONOMY not found — seeding first...')
            seed_circular_economy()
            keep = _find_keep_course()
        if not keep:
            raise RuntimeError('Failed to create/find CIRCULAR ECONOMY course')

        keep_id = keep.id
        print(f'Keeping course id={keep_id}: {keep.title}')

        others = LMSCourse.query.filter(LMSCourse.id != keep_id).order_by(LMSCourse.id).all()
        print(f'Deleting {len(others)} other course(s)...')

        for course in others:
            title = course.title
            cid = course.id
            _delete_course_dependencies(course)
            db.session.delete(course)
            print(f'  - deleted course id={cid}: {title}')

        bank_deleted = LMSQuestionBankItem.query.filter(
            or_(
                LMSQuestionBankItem.course_id.is_(None),
                LMSQuestionBankItem.course_id != keep_id,
            )
        ).delete(synchronize_session=False)

        topic_deleted = LMSQuestionTopic.query.filter(
            or_(
                LMSQuestionTopic.course_id.is_(None),
                LMSQuestionTopic.course_id != keep_id,
            )
        ).delete(synchronize_session=False)

        orphan_path_ids = []
        for path in LMSLearningPath.query.all():
            if not LMSPathCourse.query.filter_by(path_id=path.id).count():
                orphan_path_ids.append(path.id)
        if orphan_path_ids:
            LMSLearningPath.query.filter(LMSLearningPath.id.in_(orphan_path_ids)).delete(
                synchronize_session=False
            )

        db.session.commit()

        remaining_courses = LMSCourse.query.count()
        remaining_quizzes = LMSQuiz.query.count()
        remaining_questions = LMSQuizQuestion.query.count()
        remaining_bank = LMSQuestionBankItem.query.count()

        print('\nDone.')
        print(f'  Courses left: {remaining_courses}')
        print(f'  Quizzes left: {remaining_quizzes}')
        print(f'  Quiz questions left: {remaining_questions}')
        print(f'  Question bank items removed: {bank_deleted}')
        print(f'  Question topics removed: {topic_deleted}')
        print(f'  Question bank left: {remaining_bank}')
        if orphan_path_ids:
            print(f'  Empty learning paths removed: {len(orphan_path_ids)}')


if __name__ == '__main__':
    purge()
