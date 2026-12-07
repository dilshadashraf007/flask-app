import csv, io, uuid, os, hmac, hashlib, requests
from datetime import date, datetime, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, abort, make_response, session
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import func, or_
import re
import math
from models import db, User, SchoolClass, Subject, Teacher, Student, Attendance, Exam, Result, Fee, FeePayment, Timetable, Homework, Notice, ActivityLog, ClassSubjectTeacher, PromotionHistory, OnlinePayment, SchoolEvent, LeaveRequest, LibraryBook, LibraryLoan, TransportRoute, StudentTransport, ParentMeeting
from config import Config

app = Flask(__name__)
app.config.from_object(Config)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=45),
    MAX_CONTENT_LENGTH=2 * 1024 * 1024,
)
db.init_app(app)
CSRFProtect(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"

@login_manager.user_loader
def load_user(user_id):
    user = db.session.get(User, int(user_id))
    return user if user and user.active else None

def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin: abort(403)
        return fn(*args, **kwargs)
    return wrapped


def staff_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role not in {"admin", "staff", "teacher"}: abort(403)
        return fn(*args, **kwargs)
    return wrapped


def admin_or_staff_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role not in {"admin", "staff"}: abort(403)
        return fn(*args, **kwargs)
    return wrapped


def teacher_class_ids():
    """Classes a teacher may access, based on explicit link or email match."""
    if current_user.role != "teacher":
        return None
    teacher = current_user.linked_teacher
    if teacher is None:
        teacher = Teacher.query.filter(func.lower(Teacher.email) == current_user.email.lower()).first()
    if teacher is None:
        return []
    ids = {row.class_id for row in ClassSubjectTeacher.query.filter_by(teacher_id=teacher.id).all()}
    ids.update(row.class_id for row in Timetable.query.filter_by(teacher_id=teacher.id).all())
    ids.update(row.id for row in SchoolClass.query.filter_by(class_teacher_id=teacher.id).all())
    return sorted(ids)


def teacher_can_teach(class_id, subject_id=None):
    if current_user.role != "teacher":
        return True
    teacher = current_user.linked_teacher or Teacher.query.filter(func.lower(Teacher.email) == current_user.email.lower()).first()
    if not teacher:
        return False
    q = ClassSubjectTeacher.query.filter_by(class_id=class_id, teacher_id=teacher.id)
    if subject_id:
        q = q.filter_by(subject_id=subject_id)
    return q.first() is not None


@app.before_request
def make_session_permanent():
    if current_user.is_authenticated:
        session.permanent = True


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.endpoint not in {"static"}:
        response.headers.setdefault("Cache-Control", "no-store")
    return response

def log(action):
    db.session.add(ActivityLog(user_id=current_user.id, action=action))

@app.context_processor
def globals_for_templates():
    return {"today": date.today().isoformat()}

@app.route("/")
@login_required
def dashboard():
    if current_user.role in {"parent", "student"}:
        return redirect(url_for("portal"))
    class_ids = teacher_class_ids()
    student_q = Student.query
    class_q = SchoolClass.query
    attendance_q = Attendance.query
    if class_ids is not None:
        student_q = student_q.filter(Student.class_id.in_(class_ids)) if class_ids else student_q.filter(False)
        class_q = class_q.filter(SchoolClass.id.in_(class_ids)) if class_ids else class_q.filter(False)
        attendance_q = attendance_q.join(Student).filter(Student.class_id.in_(class_ids)) if class_ids else attendance_q.filter(False)
    total_students = student_q.count()
    total_classes = class_q.count()
    total_teachers = Teacher.query.count()
    present_today = attendance_q.filter_by(attendance_date=date.today().isoformat(), status="Present").count()
    billed = db.session.query(func.coalesce(func.sum(Fee.amount), 0)).scalar() if current_user.role != "teacher" else 0
    collected = db.session.query(func.coalesce(func.sum(FeePayment.amount), 0)).scalar() if current_user.role != "teacher" else 0
    notice_query=Notice.query
    if current_user.role=="teacher":
        notice_query=notice_query.filter(Notice.audience.in_(["Everyone","Staff"]))
    notices = notice_query.order_by(Notice.published_on.desc()).limit(5).all()
    return render_template("dashboard.html", total_students=total_students, total_classes=total_classes,
        total_teachers=total_teachers, present_today=present_today, billed=billed, collected=collected,
        notices=notices, is_teacher=current_user.role=="teacher")

@app.route("/help")
@login_required
def help_center():
    """Role-aware help centre. It documents only modules available to the signed-in role."""
    return render_template("help.html", role=current_user.role)

@app.route("/register", methods=["GET", "POST"])
def register():
    # Account creation is restricted to administrators via the Users screen.
    abort(404)


@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        u=User.query.filter_by(email=request.form.get("email","").strip().lower()).first()
        attempts = session.get("login_failures", 0)
        if attempts >= 8:
            flash("Too many failed attempts. Close this browser session and contact the administrator if needed.", "danger")
            return render_template("auth.html", mode="login"), 429
        if u and u.active and u.check_password(request.form.get("password","")):
            session.pop("login_failures", None)
            login_user(u)
            return redirect(url_for("portal" if u.role in {"parent", "student"} else "dashboard"))
        session["login_failures"] = attempts + 1
        flash("Invalid login or disabled account.","danger")
    return render_template("auth.html", mode="login")

@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    session.clear()
    return redirect(url_for("login"))

@app.route("/classes", methods=["GET","POST"])
@login_required
@staff_required
def classes():
    if request.method=="POST":
        if not current_user.is_admin: abort(403)
        c=SchoolClass(name=request.form["name"].strip(), section=request.form.get("section","A").strip(),
                      academic_year=request.form.get("academic_year","2026-27").strip())
        db.session.add(c); log(f"Created class {c.name}-{c.section}"); db.session.commit()
        flash("Class/section added.","success"); return redirect(url_for("classes"))
    class_query = SchoolClass.query
    allowed = teacher_class_ids()
    if allowed is not None:
        class_query = class_query.filter(SchoolClass.id.in_(allowed)) if allowed else class_query.filter(False)
    return render_template("classes.html", classes=class_query.order_by(SchoolClass.name,SchoolClass.section).all())

@app.route("/subjects", methods=["GET","POST"])
@login_required
@staff_required
def subjects():
    if request.method=="POST":
        if not current_user.is_admin: abort(403)
        s=Subject(name=request.form["name"].strip(),code=request.form.get("code","").strip(),description=request.form.get("description","").strip())
        db.session.add(s); log(f"Added subject {s.name}"); db.session.commit(); return redirect(url_for("subjects"))
    subject_query = Subject.query
    if current_user.role == "teacher":
        teacher = current_user.linked_teacher or Teacher.query.filter(func.lower(Teacher.email) == current_user.email.lower()).first()
        subject_ids = [m.subject_id for m in ClassSubjectTeacher.query.filter_by(teacher_id=teacher.id).all()] if teacher else []
        subject_query = subject_query.filter(Subject.id.in_(subject_ids)) if subject_ids else subject_query.filter(False)
    return render_template("subjects.html", subjects=subject_query.order_by(Subject.name).all())

@app.route("/teachers", methods=["GET","POST"])
@login_required
@admin_or_staff_required
def teachers():
    if request.method=="POST":
        if not current_user.is_admin: abort(403)
        t=Teacher(name=request.form["name"].strip(),email=request.form.get("email","").strip(),phone=request.form.get("phone","").strip(),
                  qualification=request.form.get("qualification","").strip(),joining_date=request.form.get("joining_date",""))
        db.session.add(t); log(f"Added teacher {t.name}"); db.session.commit(); return redirect(url_for("teachers"))
    return render_template("teachers.html", teachers=Teacher.query.order_by(Teacher.name).all())

@app.route("/students", methods=["GET","POST"])
@login_required
@staff_required
def students():
    if request.method=="POST":
        if not current_user.is_admin: abort(403)
        admission=request.form.get("admission_no","").strip()
        student_name=request.form.get("name","").strip()
        email_value=request.form.get("email","").strip().lower()
        phone_value=request.form.get("phone","").strip()
        guardian_phone=request.form.get("guardian_phone","").strip()
        class_value=request.form.get("class_id",type=int)
        if not admission or not student_name or len(admission)>40 or len(student_name)>120:
            flash("Admission number and student name are required (maximum 40 and 120 characters).","danger")
        elif email_value and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email_value):
            flash("Enter a valid student email address.","danger")
        elif any(v and len(re.sub(r"[^0-9+]","",v))>16 for v in [phone_value,guardian_phone]):
            flash("Phone numbers are too long. Use a valid mobile number.","danger")
        elif class_value and not db.session.get(SchoolClass,class_value):
            flash("Choose a valid class.","danger")
        elif Student.query.filter_by(admission_no=admission).first():
            flash("Admission number already exists.","danger")
        else:
            s=Student(admission_no=admission,name=student_name,gender=request.form.get("gender",""),
                date_of_birth=request.form.get("date_of_birth",""),email=email_value,
                phone=phone_value,address=request.form.get("address","").strip(),
                guardian_name=request.form.get("guardian_name","").strip(),guardian_phone=guardian_phone,
                class_id=class_value or None,admission_date=request.form.get("admission_date",""))
            db.session.add(s); log(f"Admitted student {s.name}"); db.session.commit(); flash("Student admitted.","success")
        return redirect(url_for("students"))
    q=request.args.get("q","").strip()
    query=Student.query
    allowed = teacher_class_ids()
    if allowed is not None:
        query = query.filter(Student.class_id.in_(allowed)) if allowed else query.filter(False)
    if q: query=query.filter(or_(Student.name.ilike(f"%{q}%"), Student.admission_no.ilike(f"%{q}%")))
    class_query = SchoolClass.query
    if allowed is not None:
        class_query = class_query.filter(SchoolClass.id.in_(allowed)) if allowed else class_query.filter(False)
    return render_template("students.html", students=query.order_by(Student.name).all(), classes=class_query.all(), q=q)

@app.route("/students/<int:sid>")
@staff_required
def student_profile(sid):
    student=Student.query.get_or_404(sid)
    allowed = teacher_class_ids()
    if allowed is not None and student.class_id not in allowed: abort(403)
    assignments=ClassSubjectTeacher.query.filter_by(class_id=student.class_id).all() if student.class_id else []
    return render_template("student_profile.html", student=student, assignments=assignments)

@app.route("/students/<int:sid>/delete", methods=["POST"])
@admin_required
def delete_student(sid):
    s=Student.query.get_or_404(sid)
    Attendance.query.filter_by(student_id=s.id).delete()
    Result.query.filter_by(student_id=s.id).delete()
    for fee in Fee.query.filter_by(student_id=s.id).all():
        FeePayment.query.filter_by(fee_id=fee.id).delete()
        OnlinePayment.query.filter_by(fee_id=fee.id).delete()
        db.session.delete(fee)
    User.query.filter_by(student_id=s.id).delete()
    PromotionHistory.query.filter_by(student_id=s.id).delete()
    log(f"Deleted student {s.name}"); db.session.delete(s); db.session.commit()
    return redirect(url_for("students"))

@app.route("/attendance", methods=["GET","POST"])
@login_required
@staff_required
def attendance():
    day=request.values.get("day",date.today().isoformat())
    try:
        date.fromisoformat(day)
    except (TypeError, ValueError):
        abort(400)
    class_id=request.values.get("class_id",type=int)
    query=Student.query
    allowed = teacher_class_ids()
    if allowed is not None:
        if class_id and class_id not in allowed: abort(403)
        query = query.filter(Student.class_id.in_(allowed)) if allowed else query.filter(False)
    if class_id: query=query.filter_by(class_id=class_id)
    roster=query.order_by(Student.name).all()
    if request.method=="POST":
        if not current_user.is_admin and not current_user.role == "teacher":
            abort(403)
        for s in roster:
            val=request.form.get(f"st_{s.id}")
            if val not in {"Present","Absent","Late","Leave"}: continue
            rec=Attendance.query.filter_by(student_id=s.id,attendance_date=day).first()
            if rec and current_user.role not in {"admin","teacher"}: continue
            if rec: rec.status=val; rec.marked_by=current_user.id
            else: db.session.add(Attendance(student_id=s.id,attendance_date=day,status=val,marked_by=current_user.id))

        log(f"Saved attendance for {day}"); db.session.commit(); flash("Attendance saved.","success")
        return redirect(url_for("attendance",day=day,class_id=class_id or ""))
    records={a.student_id:a for a in Attendance.query.filter_by(attendance_date=day).all()}
    class_query = SchoolClass.query
    if allowed is not None:
        class_query = class_query.filter(SchoolClass.id.in_(allowed)) if allowed else class_query.filter(False)
    return render_template("attendance.html", roster=roster, records=records, day=day, classes=class_query.all(), class_id=class_id)

@app.route("/exams", methods=["GET","POST"])
@login_required
@staff_required
def exams():
    if request.method=="POST":
        if not current_user.is_admin: abort(403)
        e=Exam(title=request.form["title"].strip(),exam_type=request.form.get("exam_type","Unit Test"),
            subject_id=request.form.get("subject_id",type=int),class_id=request.form.get("class_id",type=int),
            exam_date=request.form["exam_date"],max_marks=request.form.get("max_marks",type=float))
        if not e.title or len(e.title)>120 or not e.max_marks or not math.isfinite(e.max_marks) or e.max_marks<=0 or not db.session.get(Subject,e.subject_id) or not db.session.get(SchoolClass,e.class_id):
            flash("Enter a title, valid subject and class, and a positive maximum mark value.","danger")
        else: db.session.add(e); log(f"Created exam {e.title}"); db.session.commit()
        return redirect(url_for("exams"))
    exam_query=Exam.query
    class_query=SchoolClass.query
    subject_query=Subject.query
    allowed=teacher_class_ids()
    if allowed is not None:
        class_query=class_query.filter(SchoolClass.id.in_(allowed)) if allowed else class_query.filter(False)
        teacher=current_user.linked_teacher or Teacher.query.filter(func.lower(Teacher.email)==current_user.email.lower()).first()
        mappings=ClassSubjectTeacher.query.filter_by(teacher_id=teacher.id).all() if teacher else []
        pairs=[(Exam.class_id==m.class_id) & (Exam.subject_id==m.subject_id) for m in mappings]
        exam_query=exam_query.filter(or_(*pairs)) if pairs else exam_query.filter(False)
        subids=sorted({m.subject_id for m in mappings})
        subject_query=subject_query.filter(Subject.id.in_(subids)) if subids else subject_query.filter(False)
    return render_template("exams.html", exams=exam_query.order_by(Exam.exam_date.desc()).all(),
                           subjects=subject_query.all(), classes=class_query.all())

@app.route("/exams/<int:eid>/results", methods=["GET","POST"])
@login_required
@staff_required
def results(eid):
    exam=Exam.query.get_or_404(eid)
    if current_user.role == "teacher" and not teacher_can_teach(exam.class_id, exam.subject_id): abort(403)
    roster=Student.query.filter_by(class_id=exam.class_id).order_by(Student.name).all()
    if request.method=="POST":
        if not current_user.is_admin and not (current_user.role=="teacher" and teacher_can_teach(exam.class_id, exam.subject_id)): abort(403)
        for s in roster:
            raw=request.form.get(f"m_{s.id}","").strip()
            if not raw: continue
            try: mark=float(raw)
            except ValueError: continue
            if not math.isfinite(mark) or mark<0 or mark>exam.max_marks: continue
            r=Result.query.filter_by(exam_id=exam.id,student_id=s.id).first()
            if r: r.marks=mark
            else: db.session.add(Result(exam_id=exam.id,student_id=s.id,marks=mark))
        log(f"Entered results for {exam.title}"); db.session.commit(); flash("Results saved.","success")
        return redirect(url_for("results",eid=eid))
    result_map={r.student_id:r for r in Result.query.filter_by(exam_id=eid).all()}
    return render_template("results.html",exam=exam,roster=roster,result_map=result_map)

@app.route("/fees", methods=["GET","POST"])
@login_required
@admin_or_staff_required
def fees():
    if request.method=="POST":
        if not current_user.is_admin: abort(403)
        student_id=request.form.get("student_id",type=int)
        fee_name=request.form.get("fee_name","").strip()
        amount=request.form.get("amount",type=float)
        if not student_id or not db.session.get(Student,student_id) or not fee_name or len(fee_name)>100 or amount is None or not math.isfinite(amount) or amount<=0:
            flash("Choose a student, enter a fee name and provide a valid positive amount.","danger")
        else:
            f=Fee(student_id=student_id,fee_name=fee_name,amount=amount,due_date=request.form.get("due_date",""))
            db.session.add(f); log(f"Added fee {f.fee_name}"); db.session.commit()
        return redirect(url_for("fees"))
    items=Fee.query.order_by(Fee.id.desc()).all()
    balances={f.id:max(0,f.amount-sum(p.amount for p in f.payments)) for f in items}
    return render_template("fees.html",fees=items,balances=balances,students=Student.query.order_by(Student.name).all())

@app.route("/fees/<int:fid>/pay", methods=["POST"])
@login_required
@admin_or_staff_required
def pay_fee(fid):
    f=Fee.query.get_or_404(fid); paid=sum(p.amount for p in f.payments); balance=max(0,f.amount-paid)
    amount=request.form.get("amount",type=float)
    if amount is None or not math.isfinite(amount) or amount<=0 or amount>balance: flash("Payment amount is invalid.","danger")
    else:
        db.session.add(FeePayment(fee_id=f.id,amount=amount,paid_date=date.today().isoformat(),receipt_no="RCPT-"+uuid.uuid4().hex[:10].upper()))
        log(f"Recorded payment for {f.student.name}"); db.session.commit(); flash("Payment recorded.","success")
    return redirect(url_for("fees"))

@app.route("/timetable", methods=["GET","POST"])
@login_required
@staff_required
def timetable():
    if request.method=="POST":
        if not current_user.is_admin: abort(403)
        item=Timetable(class_id=request.form.get("class_id",type=int),subject_id=request.form.get("subject_id",type=int),
            teacher_id=request.form.get("teacher_id",type=int) or None,day=request.form["day"],
            start_time=request.form["start_time"],end_time=request.form["end_time"],room=request.form.get("room",""))
        db.session.add(item); log("Added timetable period"); db.session.commit(); return redirect(url_for("timetable"))
    entry_query=Timetable.query
    class_query=SchoolClass.query
    allowed=teacher_class_ids()
    if allowed is not None:
        entry_query=entry_query.filter(Timetable.class_id.in_(allowed)) if allowed else entry_query.filter(False)
        class_query=class_query.filter(SchoolClass.id.in_(allowed)) if allowed else class_query.filter(False)
        teacher=current_user.linked_teacher or Teacher.query.filter(func.lower(Teacher.email)==current_user.email.lower()).first()
        entry_query=entry_query.filter_by(teacher_id=teacher.id) if teacher else entry_query.filter(False)
    return render_template("timetable.html", entries=entry_query.order_by(Timetable.day,Timetable.start_time).all(),
        classes=class_query.all(),subjects=Subject.query.all(),teachers=Teacher.query.all())

@app.route("/homework", methods=["GET","POST"])
@login_required
@staff_required
def homework():
    if request.method=="POST":
        h_class=request.form.get("class_id",type=int)
        h_subject=request.form.get("subject_id",type=int)
        if not current_user.is_admin and not (current_user.role=="teacher" and h_class and h_subject and teacher_can_teach(h_class,h_subject)): abort(403)
        h_title=request.form.get("title","").strip()
        due=request.form.get("due_date","")
        if not h_title or len(h_title)>150 or not db.session.get(SchoolClass,h_class) or not db.session.get(Subject,h_subject):
            flash("Enter a homework title and choose a valid class and subject.","danger")
            return redirect(url_for("homework"))
        try: date.fromisoformat(due)
        except (TypeError,ValueError):
            flash("Enter a valid homework due date.","danger")
            return redirect(url_for("homework"))
        h=Homework(title=h_title,description=request.form.get("description","")[:5000],
            class_id=h_class,subject_id=h_subject,
            assigned_date=request.form.get("assigned_date") or date.today().isoformat(),due_date=due)
        db.session.add(h); log(f"Assigned homework {h.title}"); db.session.commit(); return redirect(url_for("homework"))
    hq=Homework.query
    cq=SchoolClass.query
    allowed=teacher_class_ids()
    if allowed is not None:
        hq=hq.filter(Homework.class_id.in_(allowed)) if allowed else hq.filter(False)
        cq=cq.filter(SchoolClass.id.in_(allowed)) if allowed else cq.filter(False)
        teacher=current_user.linked_teacher or Teacher.query.filter(func.lower(Teacher.email)==current_user.email.lower()).first()
        mappings=ClassSubjectTeacher.query.filter_by(teacher_id=teacher.id).all() if teacher else []
        pairs=[(Homework.class_id==m.class_id) & (Homework.subject_id==m.subject_id) for m in mappings]
        hq=hq.filter(or_(*pairs)) if pairs else hq.filter(False)
    return render_template("homework.html",items=hq.order_by(Homework.due_date).all(),
                           classes=cq.all(),subjects=Subject.query.all())

@app.route("/notices", methods=["GET","POST"])
@login_required
@staff_required
def notices():
    if request.method=="POST":
        if not current_user.is_admin: abort(403)
        title=request.form.get("title","").strip()
        body=request.form.get("body","").strip()
        audience=request.form.get("audience","Everyone")
        if not title or len(title)>150 or not body or audience not in {"Everyone","Students","Parents","Staff"}:
            flash("Enter a notice title and body, and choose a valid audience.","danger")
            return redirect(url_for("notices"))
        n=Notice(title=title,body=body,audience=audience,author_id=current_user.id)
        db.session.add(n); log(f"Published notice {n.title}"); db.session.commit()
        return redirect(url_for("notices"))
    notices_query=Notice.query
    if current_user.role=="teacher":
        notices_query=notices_query.filter(Notice.audience.in_(["Everyone","Staff"]))
    return render_template("notices.html",notices=notices_query.order_by(Notice.published_on.desc()).all())

@app.route("/reports")
@login_required
@admin_or_staff_required
def reports():
    course_counts=db.session.query(SchoolClass.name,SchoolClass.section,func.count(Student.id)).outerjoin(Student).group_by(SchoolClass.id).all()
    attendance_counts=db.session.query(Attendance.status,func.count(Attendance.id)).group_by(Attendance.status).all()
    billed=db.session.query(func.coalesce(func.sum(Fee.amount),0)).scalar()
    paid=db.session.query(func.coalesce(func.sum(FeePayment.amount),0)).scalar()
    return render_template("reports.html",course_counts=course_counts,attendance_counts=attendance_counts,billed=billed,paid=paid)

@app.route("/users",methods=["GET","POST"])
@admin_required
def users():
    if request.method=="POST":
        if request.form.get("action") == "create":
            name=request.form.get("name","").strip()
            email=request.form.get("email","").strip().lower()
            password=request.form.get("password","")
            role=request.form.get("role","staff")
            teacher_id=request.form.get("teacher_id",type=int)
            if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email) or len(password)<12:
                flash("Enter a name, valid email and password with at least 12 characters.", "danger")
            elif role not in {"admin","staff","teacher"}:
                abort(400)
            elif User.query.filter_by(email=email).first():
                flash("An account with this email already exists.", "danger")
            elif role=="teacher" and not db.session.get(Teacher,teacher_id):
                flash("Select a valid teacher profile for this teacher account.", "danger")
            elif role=="teacher" and User.query.filter_by(teacher_id=teacher_id).first():
                flash("That teacher profile is already linked to a user account.", "danger")
            else:
                new_user=User(name=name,email=email,role=role,teacher_id=teacher_id if role=="teacher" else None,active=True)
                new_user.set_password(password)
                db.session.add(new_user)
                log(f"Created {role} account {email}")
                db.session.commit()
                flash("User account created successfully.", "success")
            return redirect(url_for("users"))
        u=User.query.get_or_404(request.form.get("user_id",type=int))
        if u.id!=current_user.id:
            new_role=request.form.get("role","staff")
            if new_role not in {"admin","staff","teacher"}:
                abort(400)
            u.role=new_role
            u.teacher_id=request.form.get("teacher_id",type=int) if new_role=="teacher" else None
            if new_role=="teacher" and not db.session.get(Teacher,u.teacher_id):
                flash("Select a valid teacher profile linked to this account.", "danger")
                return redirect(url_for("users"))
            if new_role=="teacher" and User.query.filter(User.teacher_id==u.teacher_id, User.id!=u.id).first():
                flash("That teacher profile is already linked to another user.", "danger")
                return redirect(url_for("users"))
            u.active=request.form.get("active")=="yes"
            log(f"Updated user {u.email}"); db.session.commit()
        return redirect(url_for("users"))
    return render_template("users.html",users=User.query.filter(User.role.in_(["admin","staff","teacher"])).order_by(User.id).all(), teachers=Teacher.query.order_by(Teacher.name).all())

@app.route("/activity")
@admin_required
def activity():
    return render_template("activity.html",logs=ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(250).all())

@app.route("/students/export")
@login_required
@admin_or_staff_required
def export_students():
    out=io.StringIO(); w=csv.writer(out)
    w.writerow(["Admission No","Student","Class","Section","Gender","DOB","Guardian","Guardian Phone"])
    for s in Student.query.order_by(Student.name).all():
        c=s.school_class
        w.writerow([s.admission_no,s.name,c.name if c else "",c.section if c else "",s.gender,s.date_of_birth,s.guardian_name,s.guardian_phone])
    response=make_response(out.getvalue()); response.headers["Content-Disposition"]="attachment; filename=school_students.csv"
    response.headers["Content-Type"]="text/csv; charset=utf-8"; return response

# ---------------- New modules: calendar, leave and library ----------------
def _audience_for_user():
    if current_user.role == "teacher" or current_user.role == "staff" or current_user.role == "admin":
        return ["Everyone", "Staff"]
    if current_user.role == "parent":
        return ["Everyone", "Parents"]
    return ["Everyone", "Students"]

@app.route("/calendar", methods=["GET", "POST"])
@login_required
def school_calendar():
    if request.method == "POST":
        if current_user.role != "admin": abort(403)
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        event_date = request.form.get("event_date", "").strip()
        start_time = request.form.get("start_time", "").strip()
        end_time = request.form.get("end_time", "").strip()
        location = request.form.get("location", "").strip()
        audience = request.form.get("audience", "Everyone")
        try:
            parsed_date = date.fromisoformat(event_date)
        except ValueError:
            parsed_date = None
        if not title or len(title) > 150 or not parsed_date or audience not in {"Everyone", "Students", "Parents", "Staff"}:
            flash("Enter a valid event title, date and audience.", "danger")
        elif start_time and end_time and end_time <= start_time:
            flash("Event end time must be later than start time.", "danger")
        else:
            event = SchoolEvent(title=title, description=description, event_date=event_date, start_time=start_time, end_time=end_time, location=location, audience=audience, created_by=current_user.id)
            db.session.add(event); log(f"Created calendar event: {title}"); db.session.commit()
            flash("Event added to the school calendar.", "success")
        return redirect(url_for("school_calendar"))
    events = SchoolEvent.query.filter(SchoolEvent.audience.in_(_audience_for_user())).order_by(SchoolEvent.event_date.asc(), SchoolEvent.start_time.asc()).all()
    return render_template("calendar.html", events=events)

@app.route("/calendar/<int:event_id>/delete", methods=["POST"])
@admin_required
def delete_calendar_event(event_id):
    event = SchoolEvent.query.get_or_404(event_id)
    log(f"Deleted calendar event: {event.title}"); db.session.delete(event); db.session.commit()
    flash("Calendar event deleted.", "success")
    return redirect(url_for("school_calendar"))

@app.route("/leave", methods=["GET", "POST"])
@login_required
def leave_requests():
    if current_user.role in {"parent", "student"}: abort(403)
    if request.method == "POST":
        start = request.form.get("start_date", "").strip(); end = request.form.get("end_date", "").strip(); reason = request.form.get("reason", "").strip()
        try:
            start_d = date.fromisoformat(start); end_d = date.fromisoformat(end)
        except ValueError:
            start_d = end_d = None
        if not start_d or not end_d or end_d < start_d or not reason or len(reason) > 500:
            flash("Enter valid leave dates and a reason (maximum 500 characters).", "danger")
        else:
            leave = LeaveRequest(user_id=current_user.id, start_date=start, end_date=end, reason=reason)
            db.session.add(leave); log(f"Submitted leave request {start} to {end}"); db.session.commit()
            flash("Leave request submitted for review.", "success")
        return redirect(url_for("leave_requests"))
    if current_user.is_admin:
        requests = LeaveRequest.query.order_by(LeaveRequest.created_at.desc()).all()
    else:
        requests = LeaveRequest.query.filter_by(user_id=current_user.id).order_by(LeaveRequest.created_at.desc()).all()
    return render_template("leave.html", requests=requests)

@app.route("/leave/<int:leave_id>/review", methods=["POST"])
@admin_required
def review_leave(leave_id):
    leave = LeaveRequest.query.get_or_404(leave_id)
    status = request.form.get("status", "")
    note = request.form.get("admin_note", "").strip()
    if status not in {"Approved", "Rejected"} or len(note) > 500:
        abort(400)
    if leave.status != "Pending":
        flash("This request has already been reviewed.", "warning")
    else:
        leave.status = status; leave.admin_note = note; leave.reviewed_by = current_user.id
        log(f"{status} leave request #{leave.id} for {leave.applicant.name}"); db.session.commit()
        flash(f"Leave request {status.lower()}.", "success")
    return redirect(url_for("leave_requests"))

@app.route("/library", methods=["GET", "POST"])
@login_required
def library():
    if request.method == "POST":
        if current_user.role not in {"admin", "staff"}: abort(403)
        accession = request.form.get("accession_no", "").strip()
        title = request.form.get("title", "").strip(); author = request.form.get("author", "").strip()
        category = request.form.get("category", "General").strip() or "General"
        copies = request.form.get("total_copies", type=int)
        if not accession or len(accession) > 40 or not title or len(title) > 180 or copies is None or not 1 <= copies <= 500:
            flash("Enter a unique accession number, book title and 1–500 copies.", "danger")
        elif LibraryBook.query.filter_by(accession_no=accession).first():
            flash("That accession number already exists.", "danger")
        else:
            book = LibraryBook(accession_no=accession, title=title, author=author, category=category, total_copies=copies, available_copies=copies)
            db.session.add(book); log(f"Added library book {title}"); db.session.commit()
            flash("Book added to library catalogue.", "success")
        return redirect(url_for("library"))
    books = LibraryBook.query.order_by(LibraryBook.title.asc()).all()
    if current_user.role in {"parent", "student"} and current_user.student_id:
        loans = LibraryLoan.query.filter_by(student_id=current_user.student_id).order_by(LibraryLoan.issued_on.desc()).all()
    elif current_user.role in {"parent", "student"}:
        loans = []
    elif current_user.role == "teacher":
        teacher = current_user.linked_teacher or Teacher.query.filter(func.lower(Teacher.email) == current_user.email.lower()).first()
        class_ids = teacher_class_ids() or []
        loans = LibraryLoan.query.join(Student).filter(Student.class_id.in_(class_ids)).order_by(LibraryLoan.issued_on.desc()).all() if class_ids else []
    else:
        loans = LibraryLoan.query.order_by(LibraryLoan.issued_on.desc()).all()
    students = Student.query.order_by(Student.name.asc()).all() if current_user.role in {"admin", "staff"} else []
    return render_template("library.html", books=books, loans=loans, students=students)

@app.route("/library/issue", methods=["POST"])
@admin_or_staff_required
def issue_library_book():
    book = LibraryBook.query.get_or_404(request.form.get("book_id", type=int))
    student = Student.query.get_or_404(request.form.get("student_id", type=int))
    due = request.form.get("due_date", "").strip()
    try: due_date = date.fromisoformat(due)
    except ValueError: due_date = None
    if not due_date or due_date < date.today():
        flash("Choose a valid due date (today or later).", "danger")
    elif book.available_copies < 1:
        flash("No copies of this book are currently available.", "danger")
    elif LibraryLoan.query.filter_by(book_id=book.id, student_id=student.id, returned_on=None).first():
        flash("This student already has an active loan for this book.", "warning")
    else:
        loan = LibraryLoan(book_id=book.id, student_id=student.id, issued_by=current_user.id, issued_on=date.today().isoformat(), due_date=due)
        book.available_copies -= 1; db.session.add(loan); log(f"Issued {book.title} to {student.name}"); db.session.commit()
        flash("Book issued successfully.", "success")
    return redirect(url_for("library"))

@app.route("/library/return/<int:loan_id>", methods=["POST"])
@admin_or_staff_required
def return_library_book(loan_id):
    loan = LibraryLoan.query.get_or_404(loan_id)
    if loan.returned_on:
        flash("This book has already been returned.", "warning")
    else:
        loan.returned_on = date.today().isoformat(); loan.book.available_copies = min(loan.book.total_copies, loan.book.available_copies + 1)
        log(f"Returned {loan.book.title} from {loan.student.name}"); db.session.commit()
        flash("Book return recorded.", "success")
    return redirect(url_for("library"))

@app.errorhandler(403)
def forbidden(e): return render_template("error.html",code=403,message="You do not have permission to access this page."),403
@app.errorhandler(404)
def missing(e): return render_template("error.html",code=404,message="The requested page was not found."),404

# ---------------- Parent/student portals ----------------
@app.route("/portal")
@login_required
def portal():
    if current_user.role not in {"parent", "student"} or not current_user.student_id:
        return redirect(url_for("dashboard"))
    student = db.session.get(Student, current_user.student_id)
    if not student: abort(404)
    fees = Fee.query.filter_by(student_id=student.id).all()
    balances = {f.id: max(0, f.amount - sum(p.amount for p in f.payments)) for f in fees}
    return render_template("portal.html", student=student, fees=fees, balances=balances,
        results=Result.query.join(Exam).filter(Result.student_id==student.id).order_by(Exam.exam_date.desc()).all(),
        attendance=Attendance.query.filter_by(student_id=student.id).order_by(Attendance.attendance_date.desc()).limit(30).all(),
        homework=Homework.query.filter_by(class_id=student.class_id).order_by(Homework.due_date).all(),
        notices=Notice.query.filter(Notice.audience.in_(["Everyone","Parents","Students"])).order_by(Notice.published_on.desc()).limit(10).all(),
        subject_assignments=ClassSubjectTeacher.query.filter_by(class_id=student.class_id).all(), balances_map=balances)

@app.route("/admin/portal-accounts", methods=["GET", "POST"])
@admin_required
def portal_accounts():
    if request.method == "POST":
        student = Student.query.get_or_404(request.form.get("student_id", type=int))
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "parent")
        if role not in {"parent", "student"} or len(password) < 12 or not email or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            flash("Choose a portal type and provide a valid email and password of at least 12 characters.", "danger")
        elif User.query.filter_by(email=email).first():
            flash("That email is already in use.", "danger")
        else:
            u = User(name=request.form.get("name", "").strip() or (student.guardian_name if role=="parent" else student.name),
                     email=email, role=role, student_id=student.id, active=True)
            u.set_password(password); db.session.add(u); log(f"Created {role} portal for {student.admission_no}"); db.session.commit()
            flash("Portal account created.", "success")
            return redirect(url_for("portal_accounts"))
    return render_template("portal_accounts.html", students=Student.query.order_by(Student.name).all(), accounts=User.query.filter(User.role.in_(["parent", "student"])).all())

# ---------------- Subject + teacher mapping per class ----------------
@app.route("/class-subjects", methods=["GET", "POST"])
@admin_required
def class_subjects():
    if request.method == "POST":
        cid=request.form.get("class_id",type=int); sid=request.form.get("subject_id",type=int); tid=request.form.get("teacher_id",type=int)
        if not all([cid,sid,tid]): flash("Select a class, subject and teacher.", "danger")
        else:
            mapping=ClassSubjectTeacher.query.filter_by(class_id=cid,subject_id=sid).first()
            if mapping: mapping.teacher_id=tid
            else: db.session.add(ClassSubjectTeacher(class_id=cid,subject_id=sid,teacher_id=tid))
            log("Assigned subject teacher to class"); db.session.commit(); flash("Subject and teacher assignment saved.", "success")
        return redirect(url_for("class_subjects"))
    return render_template("class_subjects.html", classes=SchoolClass.query.all(), subjects=Subject.query.all(), teachers=Teacher.query.all(), mappings=ClassSubjectTeacher.query.all())

# ---------------- Automatic promotion with history ----------------
@app.route("/promotions", methods=["GET", "POST"])
@admin_required
def promotions():
    if request.method == "POST":
        source_id=request.form.get("from_class_id",type=int); target_id=request.form.get("to_class_id",type=int)
        selected=request.form.getlist("student_ids")
        if not source_id or not target_id or source_id==target_id or not selected:
            flash("Choose different source and destination classes and at least one student.", "danger")
        else:
            moved=0
            for sid in selected:
                student=Student.query.filter_by(id=int(sid),class_id=source_id).first()
                if student:
                    db.session.add(PromotionHistory(student_id=student.id,from_class_id=source_id,to_class_id=target_id,promoted_by=current_user.id))
                    student.class_id=target_id; moved+=1
            log(f"Promoted {moved} students from class {source_id} to {target_id}"); db.session.commit()
            flash(f"Successfully promoted {moved} student(s). Previous results and attendance were retained.", "success")
        return redirect(url_for("promotions"))
    return render_template("promotions.html", classes=SchoolClass.query.order_by(SchoolClass.name).all(), students=Student.query.order_by(Student.name).all(), history=PromotionHistory.query.order_by(PromotionHistory.promoted_on.desc()).limit(50).all())

# ---------------- Report-card PDF ----------------
@app.route("/students/<int:sid>/report-card.pdf")
@login_required
def report_card_pdf(sid):
    if current_user.role in {"parent", "student"} and current_user.student_id != sid: abort(403)
    student=Student.query.get_or_404(sid)
    allowed=teacher_class_ids()
    if allowed is not None and student.class_id not in allowed: abort(403)
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle
    output=io.BytesIO(); pdf=canvas.Canvas(output,pagesize=A4); width,height=A4
    pdf.setTitle(f"Report Card - {student.name}")
    pdf.setFont("Helvetica-Bold",18); pdf.drawCentredString(width/2,height-48,"SCHOOL REPORT CARD")
    pdf.setFont("Helvetica",10)
    klass=student.school_class
    pdf.drawString(45,height-85,f"Student: {student.name}")
    pdf.drawString(330,height-85,f"Admission No: {student.admission_no}")
    pdf.drawString(45,height-103,f"Class: {klass.name + ' - ' + klass.section if klass else 'Not assigned'}")
    pdf.drawString(330,height-103,f"Generated: {date.today().isoformat()}")
    rows=[["Exam","Subject","Date","Marks","Maximum","Grade"]]
    results=Result.query.join(Exam).filter(Result.student_id==sid).order_by(Exam.exam_date).all()
    for r in results:
        pct=(r.marks/r.exam.max_marks*100) if r.exam.max_marks else 0
        grade="A+" if pct>=90 else "A" if pct>=80 else "B" if pct>=70 else "C" if pct>=60 else "D" if pct>=40 else "F"
        rows.append([r.exam.title,r.exam.subject.name,r.exam.exam_date,f"{r.marks:g}",f"{r.exam.max_marks:g}",grade])
    if len(rows)==1: rows.append(["No results recorded","","","","",""])
    table=Table(rows,repeatRows=1,colWidths=[115,100,75,55,60,45])
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#0d6efd")),("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),0.5,colors.grey),("FONTSIZE",(0,0),(-1,-1),8),("PADDING",(0,0),(-1,-1),6)]))
    tw,th=table.wrapOn(pdf,width-90,height); table.drawOn(pdf,45,height-145-th)
    y=height-170-th
    pdf.setFont("Helvetica-Bold",11); pdf.drawString(45,y,"Attendance summary")
    pdf.setFont("Helvetica",9)
    for i,status in enumerate(["Present","Absent","Late","Leave"]):
        count=Attendance.query.filter_by(student_id=sid,status=status).count(); pdf.drawString(45+i*125,y-18,f"{status}: {count}")
    pdf.setFont("Helvetica-Oblique",8); pdf.drawString(45,35,"This report is generated by the School Management System.")
    pdf.save(); output.seek(0)
    response=make_response(output.getvalue()); response.headers["Content-Type"]="application/pdf"; response.headers["Content-Disposition"]=f"attachment; filename=report_card_{student.admission_no}.pdf"
    return response

# ---------------- Razorpay online fee payments ----------------
def remaining_fee(fee):
    paid=sum(p.amount for p in fee.payments)
    return max(0, fee.amount-paid)

@app.route("/fees/<int:fid>/online-order", methods=["POST"])
@login_required
def online_fee_order(fid):
    if current_user.role not in {"parent","student"}: abort(403)
    fee=Fee.query.get_or_404(fid)
    if current_user.role in {"parent","student"} and current_user.student_id != fee.student_id: abort(403)
    balance=remaining_fee(fee); amount=request.form.get("amount",type=float)
    key=os.environ.get("RAZORPAY_KEY_ID"); secret=os.environ.get("RAZORPAY_KEY_SECRET")
    if not key or not secret:
        flash("Online payment is not configured. Admin must set Razorpay test/live keys.", "warning"); return redirect(request.referrer or url_for("fees"))
    if amount is None or not math.isfinite(amount) or amount<=0 or amount>balance:
        flash("Enter a valid amount not exceeding the outstanding balance.", "danger"); return redirect(request.referrer or url_for("fees"))
    try:
        resp=requests.post("https://api.razorpay.com/v1/orders",auth=(key,secret),json={"amount":int(round(amount*100)),"currency":"INR","receipt":f"fee-{fee.id}-{uuid.uuid4().hex[:8]}"},timeout=20)
        resp.raise_for_status(); order=resp.json()
        pending=OnlinePayment(fee_id=fee.id,student_id=fee.student_id,amount=amount,gateway_order_id=order["id"],status="created")
        db.session.add(pending); db.session.commit()
        return render_template("razorpay_checkout.html",order=order,key_id=key,payment=pending,fee=fee)
    except requests.RequestException:
        flash("Could not create payment order. Please try again.", "danger"); return redirect(request.referrer or url_for("fees"))

@app.route("/payments/razorpay/verify", methods=["POST"])
@login_required
def verify_razorpay_payment():
    if current_user.role not in {"parent","student"}: abort(403)
    order_id=request.form.get("razorpay_order_id",""); payment_id=request.form.get("razorpay_payment_id",""); signature=request.form.get("razorpay_signature","")
    pending=OnlinePayment.query.filter_by(gateway_order_id=order_id).first_or_404()
    if current_user.role in {"parent","student"} and current_user.student_id != pending.student_id: abort(403)
    secret=os.environ.get("RAZORPAY_KEY_SECRET","")
    expected=hmac.new(secret.encode(),f"{order_id}|{payment_id}".encode(),hashlib.sha256).hexdigest()
    if not secret or not hmac.compare_digest(expected,signature):
        pending.status="verification_failed"; db.session.commit(); abort(400)
    if pending.status != "paid":
        pending.status="paid"; pending.gateway_payment_id=payment_id
        db.session.add(FeePayment(fee_id=pending.fee_id,amount=pending.amount,paid_date=date.today().isoformat(),receipt_no="ONL-"+uuid.uuid4().hex[:10].upper()))
        log(f"Verified online fee payment for {pending.student.name}"); db.session.commit()

    flash("Online payment verified successfully.", "success")
    return redirect(url_for("portal" if current_user.role in {"parent","student"} else "fees"))

# ---------------- SIM-based SMS composer (Android only; no gateway/API) ----------------
@app.route("/sms/compose/<int:sid>", methods=["GET"])
@login_required
@staff_required
def sms_compose(sid):
    student=Student.query.get_or_404(sid)
    allowed=teacher_class_ids()
    if allowed is not None and student.class_id not in allowed:
        abort(403)
    raw=(student.guardian_phone or "").strip()
    digits=re.sub(r"[^0-9]", "", raw)
    if len(digits)==10:
        phone="+91"+digits
    elif len(digits)==12 and digits.startswith("91"):
        phone="+"+digits
    elif raw.startswith("+") and 8 <= len(digits) <= 15:
        phone="+"+digits
    else:
        phone=""
    message=request.args.get("message", "").strip()[:1000]
    if not message:
        message=f"Dear Parent, this is a message from the school regarding {student.name}. Please contact the school office for details."
    return render_template("sms_compose.html", student=student, phone=phone, message=message)


@app.route("/admin/sms-test", methods=["GET"])
@admin_required
def sms_test():
    return render_template("sms_test.html")


# ---------------- Transport management ----------------
@app.route("/transport", methods=["GET", "POST"])
@login_required
def transport():
    can_manage = current_user.role in {"admin", "staff"}
    if request.method == "POST":
        if not can_manage: abort(403)
        route_name = request.form.get("route_name", "").strip()[:100]
        vehicle = request.form.get("vehicle_number", "").strip().upper()[:30]
        driver = request.form.get("driver_name", "").strip()[:120]
        fee = request.form.get("monthly_fee", type=float)
        if not route_name or not vehicle or not driver or fee is None or not math.isfinite(fee) or fee < 0:
            flash("Enter a route, unique vehicle number, driver and a valid non-negative monthly fee.", "danger")
        elif TransportRoute.query.filter_by(vehicle_number=vehicle).first():
            flash("That vehicle number is already registered.", "danger")
        else:
            route = TransportRoute(route_name=route_name, vehicle_number=vehicle, driver_name=driver,
                driver_phone=request.form.get("driver_phone", "").strip()[:30],
                pickup_point=request.form.get("pickup_point", "").strip()[:180], monthly_fee=fee)
            db.session.add(route); log(f"Created transport route {route_name}"); db.session.commit()
            flash("Transport route created.", "success"); return redirect(url_for("transport"))
    if current_user.role in {"parent", "student"}:
        if not current_user.student_id: abort(403)
        assignment = StudentTransport.query.filter_by(student_id=current_user.student_id).first()
        return render_template("transport.html", can_manage=False, routes=[], assignments=[assignment] if assignment else [], own_view=True)
    routes = TransportRoute.query.order_by(TransportRoute.route_name).all()
    assignments = StudentTransport.query.join(Student).order_by(Student.name).all()
    if current_user.role == "teacher":
        allowed = teacher_class_ids() or []
        assignments = [x for x in assignments if x.student.class_id in allowed]
    return render_template("transport.html", can_manage=can_manage, routes=routes if can_manage else [], assignments=assignments, own_view=False, students=Student.query.order_by(Student.name).all() if can_manage else [], today=date.today().isoformat())

@app.route("/transport/assign", methods=["POST"])
@login_required
@admin_or_staff_required
def assign_transport():
    sid=request.form.get("student_id", type=int); rid=request.form.get("route_id", type=int)
    student=Student.query.get_or_404(sid) if sid else None
    route=TransportRoute.query.filter_by(id=rid, active=True).first() if rid else None
    if not student or not route:
        flash("Select a valid student and active route.", "danger")
    else:
        assignment=StudentTransport.query.filter_by(student_id=student.id).first()
        if assignment: assignment.route_id=route.id; assignment.pickup_point=request.form.get("pickup_point", "").strip()[:180]; assignment.assigned_on=date.today().isoformat()
        else: db.session.add(StudentTransport(student_id=student.id, route_id=route.id, pickup_point=request.form.get("pickup_point", "").strip()[:180], assigned_on=date.today().isoformat()))
        log(f"Assigned transport for student {student.admission_no}"); db.session.commit(); flash("Student transport assignment saved.", "success")
    return redirect(url_for("transport"))

@app.route("/transport/<int:route_id>/toggle", methods=["POST"])
@login_required
@admin_required
def toggle_transport_route(route_id):
    route=TransportRoute.query.get_or_404(route_id); route.active=not route.active
    log(f"Changed transport route {route.route_name} active={route.active}"); db.session.commit()
    flash("Route status updated.", "success"); return redirect(url_for("transport"))

# ---------------- Parent-teacher meeting requests ----------------
@app.route("/meetings", methods=["GET", "POST"])
@login_required
def parent_meetings():
    if request.method == "POST":
        if current_user.role not in {"parent", "student"} or not current_user.student_id: abort(403)
        meeting_date=request.form.get("meeting_date", "").strip(); meeting_time=request.form.get("meeting_time", "").strip()
        topic=request.form.get("topic", "").strip()[:300]; teacher_id=request.form.get("teacher_id", type=int)
        try: parsed=date.fromisoformat(meeting_date)
        except ValueError: parsed=None
        teacher=Teacher.query.get(teacher_id) if teacher_id else None
        if not parsed or parsed < date.today() or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", meeting_time) or len(topic)<5 or (teacher_id and not teacher):
            flash("Choose a future date, valid time, optional valid teacher and a topic of at least 5 characters.", "danger")
        else:
            db.session.add(ParentMeeting(student_id=current_user.student_id, requested_by=current_user.id, teacher_id=teacher.id if teacher else None, meeting_date=meeting_date, meeting_time=meeting_time, topic=topic))
            log("Requested parent-teacher meeting"); db.session.commit(); flash("Meeting request submitted. The school will confirm it.", "success")
            return redirect(url_for("parent_meetings"))
    q=ParentMeeting.query
    if current_user.role in {"parent", "student"}:
        if not current_user.student_id: abort(403)
        q=q.filter_by(student_id=current_user.student_id)
    elif current_user.role == "teacher":
        teacher=current_user.linked_teacher or Teacher.query.filter(func.lower(Teacher.email)==current_user.email.lower()).first()
        if not teacher: abort(403)
        q=q.filter(ParentMeeting.teacher_id==teacher.id)
    elif current_user.role not in {"admin", "staff"}: abort(403)
    meetings=q.order_by(ParentMeeting.meeting_date.desc(), ParentMeeting.meeting_time.desc()).all()
    teachers=Teacher.query.order_by(Teacher.name).all() if current_user.role in {"parent", "student"} else []
    return render_template("meetings.html", meetings=meetings, teachers=teachers, can_request=current_user.role in {"parent", "student"}, can_review=current_user.role in {"admin", "staff", "teacher"}, today=date.today().isoformat())

@app.route("/meetings/<int:meeting_id>/review", methods=["POST"])
@login_required
def review_parent_meeting(meeting_id):
    meeting=ParentMeeting.query.get_or_404(meeting_id)
    if current_user.role == "teacher":
        teacher=current_user.linked_teacher or Teacher.query.filter(func.lower(Teacher.email)==current_user.email.lower()).first()
        if not teacher or meeting.teacher_id != teacher.id: abort(403)
    elif current_user.role not in {"admin", "staff"}: abort(403)
    status=request.form.get("status", "")
    if status not in {"Approved", "Declined", "Completed"}: abort(400)
    meeting.status=status; meeting.staff_note=request.form.get("staff_note", "").strip()[:500]
    log(f"Updated parent meeting {meeting.id} to {status}"); db.session.commit(); flash("Meeting status updated.", "success")
    return redirect(url_for("parent_meetings"))


if __name__=="__main__":
    with app.app_context():
        db.create_all()
        from sqlalchemy import text
        user_cols={row[1] for row in db.session.execute(text("PRAGMA table_info(user)")).fetchall()}
        if user_cols and "student_id" not in user_cols:
            db.session.execute(text("ALTER TABLE user ADD COLUMN student_id INTEGER REFERENCES student(id)"))
            user_cols.add("student_id")
        if user_cols and "teacher_id" not in user_cols:
            db.session.execute(text("ALTER TABLE user ADD COLUMN teacher_id INTEGER REFERENCES teacher(id)"))
        db.session.commit()
    app.run(host="0.0.0.0", port=5000, debug=False)
