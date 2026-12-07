from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="staff")
    active = db.Column(db.Boolean, nullable=False, default=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey("teacher.id"), nullable=True)
    linked_student = db.relationship("Student", foreign_keys=[student_id])
    linked_teacher = db.relationship("Teacher", foreign_keys=[teacher_id])
    def set_password(self, password): self.password_hash = generate_password_hash(password)
    def check_password(self, password): return check_password_hash(self.password_hash, password)
    @property
    def is_admin(self): return self.role == "admin"

class SchoolClass(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    section = db.Column(db.String(20), nullable=False, default="A")
    academic_year = db.Column(db.String(20), nullable=False, default="2026-27")
    class_teacher_id = db.Column(db.Integer, db.ForeignKey("teacher.id"))
    students = db.relationship("Student", backref="school_class", lazy=True)
    __table_args__ = (db.UniqueConstraint("name", "section", "academic_year", name="uq_class_section_year"),)

class Subject(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    code = db.Column(db.String(20), default="")
    description = db.Column(db.Text, default="")

class Teacher(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), default="")
    phone = db.Column(db.String(30), default="")
    qualification = db.Column(db.String(120), default="")
    joining_date = db.Column(db.String(20), default="")

class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    admission_no = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    gender = db.Column(db.String(20), default="")
    date_of_birth = db.Column(db.String(20), default="")
    email = db.Column(db.String(120), default="")
    phone = db.Column(db.String(30), default="")
    address = db.Column(db.Text, default="")
    guardian_name = db.Column(db.String(120), default="")
    guardian_phone = db.Column(db.String(30), default="")
    class_id = db.Column(db.Integer, db.ForeignKey("school_class.id"))
    admission_date = db.Column(db.String(20), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Attendance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    attendance_date = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(20), nullable=False)
    marked_by = db.Column(db.Integer, db.ForeignKey("user.id"))
    student = db.relationship("Student", backref="attendance")
    __table_args__ = (db.UniqueConstraint("student_id", "attendance_date", name="uq_attendance_student_day"),)

class Exam(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    exam_type = db.Column(db.String(50), default="Unit Test")
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"), nullable=False)
    class_id = db.Column(db.Integer, db.ForeignKey("school_class.id"), nullable=False)
    exam_date = db.Column(db.String(10), nullable=False)
    max_marks = db.Column(db.Float, nullable=False, default=100)
    subject = db.relationship("Subject")
    school_class = db.relationship("SchoolClass")

class Result(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey("exam.id"), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    marks = db.Column(db.Float, nullable=False)
    exam = db.relationship("Exam", backref="results")
    student = db.relationship("Student")
    __table_args__ = (db.UniqueConstraint("exam_id", "student_id", name="uq_result_exam_student"),)

class Fee(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    fee_name = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    due_date = db.Column(db.String(10), default="")
    student = db.relationship("Student", backref="fee_items")

class FeePayment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    fee_id = db.Column(db.Integer, db.ForeignKey("fee.id"), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    paid_date = db.Column(db.String(10), nullable=False)
    receipt_no = db.Column(db.String(40), unique=True, nullable=False)
    fee = db.relationship("Fee", backref="payments")

class Timetable(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    class_id = db.Column(db.Integer, db.ForeignKey("school_class.id"), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey("teacher.id"))
    day = db.Column(db.String(15), nullable=False)
    start_time = db.Column(db.String(10), nullable=False)
    end_time = db.Column(db.String(10), nullable=False)
    room = db.Column(db.String(30), default="")
    school_class = db.relationship("SchoolClass")
    subject = db.relationship("Subject")
    teacher = db.relationship("Teacher")

class Homework(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, default="")
    class_id = db.Column(db.Integer, db.ForeignKey("school_class.id"), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey("subject.id"), nullable=False)
    assigned_date = db.Column(db.String(10), nullable=False)
    due_date = db.Column(db.String(10), nullable=False)
    school_class = db.relationship("SchoolClass")
    subject = db.relationship("Subject")

class Notice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    body = db.Column(db.Text, nullable=False)
    audience = db.Column(db.String(30), default="Everyone")
    published_on = db.Column(db.DateTime, default=datetime.utcnow)
    author_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    author = db.relationship("User")

class ActivityLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    action = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User")

# Additive extensions for parent/student access, class-subject assignments and payments.
class ClassSubjectTeacher(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    class_id = db.Column(db.Integer, db.ForeignKey('school_class.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subject.id'), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey('teacher.id'), nullable=False)
    school_class = db.relationship('SchoolClass')
    subject = db.relationship('Subject')
    teacher = db.relationship('Teacher')
    __table_args__ = (db.UniqueConstraint('class_id', 'subject_id', name='uq_class_subject_teacher'),)

class PromotionHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('student.id'), nullable=False)
    from_class_id = db.Column(db.Integer, db.ForeignKey('school_class.id'))
    to_class_id = db.Column(db.Integer, db.ForeignKey('school_class.id'), nullable=False)
    promoted_on = db.Column(db.DateTime, default=datetime.utcnow)
    promoted_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    student = db.relationship('Student')
    from_class = db.relationship('SchoolClass', foreign_keys=[from_class_id])
    to_class = db.relationship('SchoolClass', foreign_keys=[to_class_id])

class OnlinePayment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    fee_id = db.Column(db.Integer, db.ForeignKey('fee.id'), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey('student.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    gateway_order_id = db.Column(db.String(100), unique=True, nullable=False)
    gateway_payment_id = db.Column(db.String(100), unique=True)
    status = db.Column(db.String(20), nullable=False, default='created')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    fee = db.relationship('Fee')
    student = db.relationship('Student')

# User.student_id is declared on the User model above for portal account ownership.


class SchoolEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, default="")
    event_date = db.Column(db.String(10), nullable=False)
    start_time = db.Column(db.String(5), default="")
    end_time = db.Column(db.String(5), default="")
    location = db.Column(db.String(120), default="")
    audience = db.Column(db.String(20), nullable=False, default="Everyone")
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    creator = db.relationship("User")

class LeaveRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    start_date = db.Column(db.String(10), nullable=False)
    end_date = db.Column(db.String(10), nullable=False)
    reason = db.Column(db.String(500), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="Pending")
    admin_note = db.Column(db.String(500), default="")
    reviewed_by = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    applicant = db.relationship("User", foreign_keys=[user_id])
    reviewer = db.relationship("User", foreign_keys=[reviewed_by])

class LibraryBook(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    accession_no = db.Column(db.String(40), unique=True, nullable=False)
    title = db.Column(db.String(180), nullable=False)
    author = db.Column(db.String(120), default="")
    category = db.Column(db.String(80), default="General")
    total_copies = db.Column(db.Integer, nullable=False, default=1)
    available_copies = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class LibraryLoan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(db.Integer, db.ForeignKey("library_book.id"), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    issued_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    issued_on = db.Column(db.String(10), nullable=False)
    due_date = db.Column(db.String(10), nullable=False)
    returned_on = db.Column(db.String(10))
    book = db.relationship("LibraryBook", backref="loans")
    student = db.relationship("Student", backref="library_loans")
    issuer = db.relationship("User")


class TransportRoute(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    route_name = db.Column(db.String(100), nullable=False)
    vehicle_number = db.Column(db.String(30), nullable=False, unique=True)
    driver_name = db.Column(db.String(120), nullable=False)
    driver_phone = db.Column(db.String(30), default="")
    pickup_point = db.Column(db.String(180), default="")
    monthly_fee = db.Column(db.Float, nullable=False, default=0)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class StudentTransport(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, unique=True)
    route_id = db.Column(db.Integer, db.ForeignKey("transport_route.id"), nullable=False)
    pickup_point = db.Column(db.String(180), default="")
    assigned_on = db.Column(db.String(10), nullable=False)
    student = db.relationship("Student", backref=db.backref("transport", uselist=False))
    route = db.relationship("TransportRoute", backref="assignments")

class ParentMeeting(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    requested_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey("teacher.id"))
    meeting_date = db.Column(db.String(10), nullable=False)
    meeting_time = db.Column(db.String(5), nullable=False)
    topic = db.Column(db.String(300), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="Pending")
    staff_note = db.Column(db.String(500), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    student = db.relationship("Student", backref="parent_meetings")
    requester = db.relationship("User", foreign_keys=[requested_by])
    teacher = db.relationship("Teacher")
