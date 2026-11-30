# Digital Brolly LMS development status

## Implemented

- Student and staff email and password sign-in. Five failures lock the account for 15 minutes.
- Digital Brolly name and brand colours. Recording history uses an em dash and the batch filter reads “All batches”.
- Admin and Admission Team can create batches and add students. Trainers cannot delete courses or edit organisation settings. Admin can access Topics, Study materials, Reports, and Settings across batches. API tests verify that students are denied access to staff endpoints.
- Students with an active course enrollment can see its outline without a batch. Recordings require batch membership.
- Admission Team accounts, permissions and dashboard.
- Mentor accounts, direct student assignments, multiple mentors per batch, and a dashboard scoped to the mentor’s assignments.
- Student profiles with phone, study mode, preferred language, mentor assignments and private staff-managed documents. Admin and Admission Team can import CSV records and set initial passwords individually. Trainers see masked phone numbers.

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
- Certificates with templates, completion rules, admin approval, QR verification and internship certificates.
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
