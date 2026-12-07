# SchoolDesk — School Management System

This is the enhanced version of the supplied Flask + SQLite project. It retains the existing school modules and adds role-based access controls, a refreshed responsive interface, and Android SIM-based SMS composition.

## 1. Requirements

- Windows 10/11
- Python 3.10 or newer
- Chrome or Edge on the computer
- Android phone with an active SIM and an SMS application for SIM-based SMS
- Both devices on the same Wi-Fi network when accessing the Flask server from the phone

## 2. Install on Windows

Open PowerShell in the `SchoolManagementSystem` folder:

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation, run this once in the current terminal:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

## 3. Preserve and migrate your existing database

**Back up your existing database before running a migration.** The original SQLite file is intentionally not included in this code archive.

If your existing database is in `instance\school.db`, copy it to a safe backup location first:

```powershell
Copy-Item .\instance\school.db .\instance\school-backup-before-role-update.db
```

Run the additive migration:

```powershell
python migrate_database.py
```

This creates any missing tables and adds `user.student_id` / `user.teacher_id` columns when needed. It does not intentionally delete existing records.

## 4. Start the application

```powershell
python app.py
```

On the Windows computer, open:

```text
http://127.0.0.1:5000
```

For local testing, keep `COOKIE_SECURE` unset or set it to `0` because the local site uses HTTP. Before deployment behind HTTPS, configure a strong secret and secure cookies:

```powershell
$env:SECRET_KEY = "replace-with-a-long-random-secret"
$env:COOKIE_SECURE = "1"
```

Only set `COOKIE_SECURE=1` when the site is served over HTTPS. The first admin can be created or reset using:

```powershell
python create_admin.py
```

The admin utility now requires a password of at least 12 characters. Public staff registration has been disabled; accounts are created by the administrator.

## 5. Role and permission model

| Role | Allowed access |
|---|---|
| Admin | All modules, all student records, user creation/disablement, role assignment, portal accounts, fees, reports, promotions, class/subject assignments and audit logs |
| Teacher | Only assigned classes; students in those classes; assigned subjects; attendance for assigned classes; results and homework only for mapped class/subject combinations; own timetable; prepare parent SMS |
| Staff | Read operational school records and access fees/payments, timetable and reports; cannot administer users or make admin-only changes |
| Parent | Only the single student linked to the account; portal, report card, results, attendance, homework, relevant notices and fee balance/payment |
| Student | Only the single student linked to the account; portal and their own school information |

### Set up a teacher account

1. Admin creates the teacher's profile under **Teachers**.
2. Admin creates a user account under **Users** and chooses role **Teacher**.
3. Admin links the account to that teacher profile.
4. Admin assigns that teacher to class/subject combinations under **Assignments**.
5. Teacher can then access only those assigned classes/subjects.

A teacher with no linked profile or no assignments will not see student/class data.

### Parent and student accounts

Use **Portal Accounts**. Each portal account is linked to one student. The portal checks this link on the server; changing a URL or student ID does not grant access to another student.

## 6. SIM-based SMS — no Twilio, no SMS gateway, no HTTP SMS API

The application does not send SMS from the Flask server. Instead, it opens Android's messaging application with a prefilled recipient and message.

1. Start Flask on the Windows computer.
2. On Windows, run:

   ```powershell
   ipconfig
   ```

3. Find the IPv4 address of your Wi-Fi adapter, for example `192.168.1.5`.
4. Connect your Android phone to the same Wi-Fi network.
5. On the Android phone, open Chrome and visit:

   ```text
   http://192.168.1.5:5000
   ```

   Replace the example address with the computer's actual IPv4 address.
6. Sign in to SchoolDesk.
7. Open **Students** or **Attendance**, then tap **Prepare SMS** for a student.
8. Edit the message if required and tap **Open Android SMS app**.
9. Choose the SIM if asked, verify the number/message, and tap **Send**.

### SMS limitations

- The SMS link must be opened on the Android phone that contains the SIM. Opening it on the Windows computer will usually not send anything.
- The user must manually tap Send. A normal website cannot silently send SMS through a SIM.
- The SIM needs SMS service, network coverage and sufficient balance/plan allowance.
- Delivery reports, bulk sending, automatic background sending and guaranteed delivery are not available through this method.
- The app cannot tell whether the SMS was sent or delivered.
- Phone numbers are normalized for common Indian 10-digit and `91`-prefixed formats; verify every recipient before sending.
- Avoid putting sensitive student details in SMS. Use neutral wording and direct parents to the authenticated portal.

## 7. Security and validation included

- Flask-WTF CSRF protection on forms.
- Password hashing through Werkzeug; no plain-text password storage.
- New admin/staff/teacher and parent/student account creation requires 12+ character passwords.
- Public registration disabled.
- Inactive accounts cannot log in.
- Session cookies are HTTP-only and SameSite=Lax; session lifetime is 45 minutes.
- A basic per-browser-session failed-login counter blocks further attempts after eight failures. This is not a substitute for server-side rate limiting on an internet-facing deployment.
- Server-side role checks are applied to routes, not just navigation links.
- Teacher queries are scoped to assigned classes/subjects.
- Parent/student access is checked against the linked student ID.
- Fee values, payment amounts, exam marks, homework dates, notice audience and selected records receive server-side validation.
- Student deletion, user administration, fee creation, exam creation, class setup and other sensitive operations are restricted to administrators as applicable.
- Student changes and operational actions continue to use the activity log where implemented.

## 8. Important production limitations

This project is intended as a learning/local school ERP base, not a completed security-certified production system.

Before putting real student data on the public internet:

1. Set a long random `SECRET_KEY` in the Windows environment. Do not use the development fallback.
2. Enable HTTPS and set `COOKIE_SECURE=1`.
3. Use a production WSGI server rather than Flask's development server.
4. Add server-side login rate limiting, password reset, MFA for administrators, backups and tested restore procedures.
5. Review privacy, parent consent, access retention, audit logs and local data-protection requirements.
6. Review Razorpay payment/webhook reconciliation separately before accepting live payments.
7. Test every role with separate accounts and confirm that one student's portal cannot access another student's records.
8. Do not expose the local Flask development server directly to the public internet.

## 9. Run and troubleshoot

- If the app reports a missing database column, stop the app, back up the database and rerun `python migrate_database.py`.
- If the Android SMS application does not open, ensure the link is opened on Android Chrome and that an SMS application is installed and set as the default.
- If the phone cannot load the site, confirm both devices are on the same Wi-Fi, allow Python through Windows Firewall on a private network, and confirm the IPv4 address has not changed.
- If a teacher sees no classes, check that the teacher account is linked to the correct Teacher profile and that class/subject assignments exist.

## 10. Existing modules retained

Dashboard, classes, subjects, teachers, students, attendance, exams/results, fees/payments, timetable, homework, notices, reports, user administration, activity log, parent/student portal, class-subject-teacher assignments, promotions, PDF report cards and Razorpay integration.


## 11. Global right-side menu and Help Centre

Every signed-in page now has a right-aligned header navigation area with a **How to Use** dropdown. Choose **Help Centre & user guide** to open `/help`. The guide changes its instructions and quick links according to the signed-in role (admin, teacher, staff, parent or student). The navigation collapses on smaller screens; tap the menu icon to expand it. The Help Centre documents the existing workflows and does not grant additional permissions.

## 12. Suggested daily workflows

- **Admin:** set up classes/subjects/teacher profiles → create staff and teacher accounts → assign teachers → add students and portal accounts → review reports and audit activity.
- **Teacher:** confirm assignments → record attendance → enter exam results → publish homework → read notices.
- **Staff:** use only the operational modules authorised for your duties and refer account/role changes to an administrator.
- **Parent/student:** use the linked portal to review attendance, results, homework, notices and available fee information.


## Additional modules in this update

- **School Calendar:** administrators publish events for Everyone, Students, Parents or Staff; signed-in users see events for their audience.
- **Leave Requests:** staff and teachers submit date-based requests; administrators approve or reject pending requests.
- **Library:** administrators/staff maintain a book catalogue and issue/return copies; teachers see loans for students in assigned classes; parent/student accounts see only their linked student's loans.

Run `python migrate_database.py` after updating the files. The migration uses `db.create_all()` to add new tables without intentionally deleting existing records. Back up `instance/school.db` first.


## Additional modules in this update
- **Transport:** Admin/staff create routes and assign students; parent/student accounts see only their linked student's transport details; teachers see only assignments for their assigned classes.
- **Parent-teacher meetings:** Parent/student accounts request meetings for their linked student; assigned teachers can review requests addressed to them; admin/staff can review all requests.
- **Professional UI refinement:** Consistent page headings, cards, forms, tables, monochrome accents, spacing and mobile refinements across the application.

Run `python migrate_database.py` after updating to create the two new tables. Back up `instance/school.db` first.
