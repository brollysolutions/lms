# Digital Brolly LMS development status

## Implemented

- Student and staff email and password sign-in. Five failures lock the account for 15 minutes.
- Digital Brolly name and brand colours. Recording history uses an em dash and the batch filter reads “All batches”.
- Admin and Admission Team can create batches and add students. Trainers cannot delete courses or edit organisation settings. Admin can access Topics, Study materials, Reports, and Settings across batches. API tests verify that students are denied access to staff endpoints.
- Students with an active course enrollment can see its outline without a batch. Recordings require batch membership.
- Admission Team accounts, permissions and dashboard. There can be several Admission Team members; the admin assigns each one the courses they handle (in Team access or on the course), and a course can have several members. A member sees only their courses and those courses' batches, students, payments, reports, certificates and dashboard figures, plus students not yet enrolled in any course. Courses they create are assigned to them. On upgrade, existing Admission Team accounts keep access to all existing courses.
- Mentor accounts, direct student assignments, multiple mentors per batch, and a dashboard scoped to the mentor’s assignments.
- Student profiles with phone, study mode, preferred language, mentor assignments and private staff-managed documents. Admin and Admission Team can import CSV records and set initial passwords individually. Trainers see masked phone numbers.
- Bulk course enrollment from CSV or Excel (.xlsx): admin and Admission Team upload name and email (optional phone, mode, language, password). Missing student accounts are created and everyone is enrolled in the course and, optionally, one of its batches.
- Certificates: a student claims a course certificate after passing an exam (an evaluated, released assessment of the course at or above its pass mark). Admin and Admission Team can issue one without the exam; the admin can revoke. Each certificate has a public verification page at `/certificates/<number>` (for example `https://student.digitalbrolly.com/certificates/DB2026-XXXXXXXX`) with a PDF download and QR code. The link host comes from `FRONTEND_URL`.
- Certificate design follows the Digital Brolly sample (yellow and black chevrons, Brolly logo, gold seal, signature, stamp, issued date, batch dates). Admin can keep one default design and give any course its own template: wording with {course}, {start}, {end} and {organization} placeholders, colours, seal, and uploaded logo, signature, stamp or a full background design, with a live preview. The public certificate page shows the same image as the PDF.
- Each batch member has a join date (set when enrolling, in the bulk upload `joined_on` column, or edited in the batch roster). The course duration on a certificate runs from that join date to the batch end date (or the issue date when the batch has no end date or the student joined after it ended), and is saved on the certificate when issued. Staff can override the dates when issuing manually.
- Issuing certificates: choose a course and a batch (or all students of the course), see each student's exam result, course dates and existing certificate, filter by passed / not passed / issued, select all, and issue in one action. Students with a certificate are skipped; students without a pass are recorded as issued by staff.
- Finance: batch fees, per-student custom fees, manual payments and receipts, CSV/Excel payment uploads (rows with an already-recorded reference are skipped; any invalid row rejects the whole file), and reports (batch-wise collections and performance, student dues, payment register, monthly collections, payment methods, GST summary) as Excel, CSV or PDF. The student course store remains a browser-only demo.
- Admissions sheet upload (Finance → Upload sheet) with the columns Name, Email, Phone, Month, Batch, Reg Fee, Total Amount, Paid, Pending, Payment Date, Payment Mode, Paid to, Payment Screenshots and Admission Number. It creates missing students and adds them to the batch and course, saves the admission number and phone, sets the fee to Total Amount + Reg Fee, and treats Paid as the running total: each upload records only the increase, dated by Payment Date or the 1st of Month, so the sheet can be re-uploaded monthly. Paid to and the screenshot link are stored on the payment. Every problem row is listed and nothing is imported until all rows are valid; Pending mismatches and decreases in Paid are reported as warnings.
- Branches (centres): the admin adds branches (Branches page), sets the branch on each batch and assigns staff (Admission Team and trainers) to a branch in Team access. The dashboard has a Branch filter, branch-wise collections chart and a branch matrix (Admission Team size, batches, students, new admissions this month, billed, received, pending, collection, average score, pass rate); Reports add a Branch summary and a branch filter. Batches without a branch are grouped as "No branch".
- Branch heads: on the Branches page the admin picks an existing Admission Team member as the branch head, or creates a new login (name, email, initial password) for them. The head signs in with that email and password and sees only their branch: its batches, students, payments, dashboard and reports, plus the courses they are assigned. Batches a head creates run at their branch; students a head adds belong to it. Students get a branch from the first branch batch they join; the admin (or the head, for their own branch) can change it in the student profile.
- Branch students: each branch card has a Students button (admin and that branch's head). It lists the branch's students column by column (Admission Number, Name, Email, Phone, Course, Batch, Joined On, Fee, Paid, Pending, Status) with Excel/CSV download; bulk adds students from a sheet (Name, Email required; Phone, Admission Number, Course, Batch, Joined On, Mode, Language, Password optional; Batch must be a batch of the branch); and takes the admissions sheet limited to the branch's batches. The admissions sheet has an optional Branch column that picks the right batch when the same batch name runs at several branches. A branch head cannot move a student who belongs to another branch; the admin can.
- Admin and Admission Team dashboard with a business overview: received and pending fees per batch, collection rate, monthly collections, payment methods, batch performance (average score, pass rate, certificates) and a batch matrix, filterable by course and batch.

## Partially implemented

| Area | Available | Remaining |
| --- | --- | --- |
| Batches | Title, dates, active or archived status, one trainer, mentors and rosters | Batch number, mode, language, class timings, multiple trainers and transfer history |
| Content | Courses, topics, study materials, batch recordings, self-reported recording progress | Ordered modules and typed lessons, resources and recordings per lesson, drip and expiry, course player with resume and speed, lesson progress |
| Assessments | Assignment-specific questions, student attempts, trainer rubrics, grades and reports | Reusable question bank with required types, tags and CSV import. Mock-test builder, player, review, rankings and staff analytics. Assignment file and link submissions, resubmission and mentor grading |
| Dashboards and exports | Admin, Admission, Trainer, Mentor and Student dashboards, existing performance exports | Store learner dashboard, lesson and attendance percentages, requested attendance, test, completion, fees and GST exports |
| Notifications | Existing in-app notifications | Scheduled and targeted announcements, email, WhatsApp, SMS and push, notification preferences |
| Audit and privacy | Selected audit events and deployment backup workflows | Full audit event coverage, consent, privacy notice, personal data export and deletion, phone masking, daily backups with restoration tests |
| Live classes | Zoom recordings can be added manually or synced from Google Drive | Scheduling from a batch, direct Zoom and Meet imports, attendance from join logs |
| AI and engagement | AI assignment support, trainer-published learning paths, leaderboard with points and badges | Course-grounded AI tutor with mentor handoff, automatic learning paths, spaced repetition and streaks |
| Platform | Responsive layouts, React frontend, Django REST Framework and API documentation | Mobile check of every screen, PWA, versioned OpenAPI contract and mobile app |

Django REST Framework fits the API-first Python plan. A versioned API contract and mobile-client authentication and permission testing remain necessary for the mobile app.

## Missing

- Admissions pipeline with lead stages, sources, follow-ups and automatic account and course access on conversion.
- Attendance with manual input, classroom QR and join logs, plus absence alerts.
- Certificate templates and internship certificates.
- One-to-one chat between two people who share an active batch, with attachments. Chat participants can see their own conversations. LMS admins can view these conversations for moderation, and participants see a notice about admin visibility. People outside the conversation have no access unless they are LMS admins. The API checks active shared batch membership before starting a conversation or sending a message.
- Batch group chat with attachments. Lesson and question doubt threads with mentor routing, trainer escalation and response targets.
- Telugu and English interface toggle and captions, plus automatic recording transcripts and chapters.
- Placement readiness, shareable student portfolios, mock-interview booking and rubrics, alumni network, job and internship board, CRM sync, two-way WhatsApp inbox, internship tasks and hours, and placement tracking for interviews and offers.

## Financial features to build

1. **Course fees and student ledger.** Set a fee per course and track each student's charges, payments, referral credits, and outstanding balance.
2. **Payments and receipts.** Record offline payments and installments, issue receipts, and retain a history of adjustments and refunds.
3. **Store and checkout.** Create a course catalogue and product pages, apply coupons and referral codes, and show order history under **My orders**. Grant course access only after the backend verifies a successful Razorpay payment webhook. Repeated webhook deliveries must leave a single payment and enrollment.
4. **Financial dashboards and exports.** Show collections and outstanding dues to authorized staff. Export payments, refunds, dues, and a store GST summary. Audit fee changes, payments, credits, and refunds.
5. **Store extras.** Add bundles, upgrade credits toward the full course, EMI or Pay Later, and abandoned-cart reminders.

## Implementation order

1. Add batch metadata, co-trainers and transfer history.
2. Build admissions, the fee ledger, offline payments, and receipts.
3. Add modules, lessons, lesson resources and recording rules. Build the course player and lesson progress.
4. Add the question bank, mock tests and assignment submission enhancements.
5. Add attendance, live-class integrations, certificates and progress reporting.
6. Add same-batch one-to-one chat with admin moderation, batch group chat, doubt routing, announcements and notification channels.
7. Build the store, Razorpay checkout, order workflows, and financial reports. Add store extras after checkout and payment reconciliation are working.
8. Complete remaining dashboard metrics, exports, audit, privacy and backup verification. Check mobile screens, then add the PWA, API contract and mobile app.
9. Add language support, transcripts, AI tutoring, learning paths, quizzes and gamification.
10. Add portfolio, internship, placement, alumni and CRM workflows.
