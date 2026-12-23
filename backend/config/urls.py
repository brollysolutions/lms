from django.contrib import admin
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from accounts.views import (
    AccessRefreshView, ChangePasswordView, LoginView, LogoutView, MentorDashboardView,
    MentorDirectoryView, ProfileView, StaffViewSet, StudentViewSet,
)
from courses.views import BatchViewSet, BranchViewSet, CourseViewSet, TopicViewSet
from materials.views import MaterialViewSet
from assignments.views import AssignmentViewSet
from submissions.views import SubmissionViewSet
from ai_services.views import GenerateAssignmentView, RegenerateQuestionView
from code_execution.views import RunCodeView
from reports.views import ReportViewSet, GenerateReportView, LearningPathView, BatchReportView, BatchReportDownloadView
from analytics.views import DashboardView, AdminDashboardView, ScopedAnalyticsView, ExportAnalyticsView, LeaderboardView
from core.views import HealthView, NotificationViewSet, SettingsView
from lms.views import ClassroomCoursesView, ClassroomView, SourceView, CompletionView, ManualRecordingView, ManualRecordingDeleteView
from lms.chat import ChatAttachment, ChatDirectory, ChatMessages
from certificates.views import (CertificateBulkIssueView, CertificateCandidatesView, CertificateClaimView, CertificateEligibilityView, CertificateListView,
                                CertificateRevokeView, CertificateTemplatePreviewView, CertificateTemplateView,
                                PublicCertificateImageView, PublicCertificatePdfView, PublicCertificateView)
from finance.views import (AdmissionsUploadView, BatchLedgerView, FinanceDashboardView, FinanceReportView, PaymentDetailView,
                           PaymentListView, PaymentUploadView, StudentFeeView)

router = DefaultRouter()
router.register('admin/students', StudentViewSet, basename='students')
router.register('staff', StaffViewSet, basename='staff')
router.register('batches', BatchViewSet, basename='batches')
router.register('branches', BranchViewSet, basename='branches')
router.register('courses', CourseViewSet, basename='courses')
router.register('topics', TopicViewSet, basename='topics')
router.register('materials', MaterialViewSet, basename='materials')
router.register('assignments', AssignmentViewSet, basename='assignments')
router.register('submissions', SubmissionViewSet, basename='submissions')
router.register('reports', ReportViewSet, basename='reports')
router.register('notifications', NotificationViewSet, basename='notifications')

urlpatterns = [
    path('api/certificates/', CertificateListView.as_view()),
    path('api/certificates/eligibility/', CertificateEligibilityView.as_view()),
    path('api/certificates/candidates/', CertificateCandidatesView.as_view()),
    path('api/certificates/bulk/', CertificateBulkIssueView.as_view()),
    path('api/certificates/claim/', CertificateClaimView.as_view()),
    path('api/certificates/<int:pk>/revoke/', CertificateRevokeView.as_view()),
    path('api/public/certificates/<str:number>/', PublicCertificateView.as_view()),
    path('api/public/certificates/<str:number>/pdf/', PublicCertificatePdfView.as_view()),
    path('api/public/certificates/<str:number>/image/', PublicCertificateImageView.as_view()),
    path('api/certificates/templates/<str:key>/', CertificateTemplateView.as_view()),
    path('api/certificates/templates/<str:key>/preview/', CertificateTemplatePreviewView.as_view()),
    path('api/finance/dashboard/', FinanceDashboardView.as_view()),
    path('api/finance/batches/<int:pk>/', BatchLedgerView.as_view()),
    path('api/finance/batches/<int:pk>/student-fee/', StudentFeeView.as_view()),
    path('api/finance/payments/', PaymentListView.as_view()),
    path('api/finance/payments/upload/', PaymentUploadView.as_view()),
    path('api/finance/admissions/upload/', AdmissionsUploadView.as_view()),
    path('api/finance/payments/<int:pk>/', PaymentDetailView.as_view()),
    path('api/finance/reports/<str:kind>/', FinanceReportView.as_view()),
    path('api/chat/', ChatDirectory.as_view()),
    path('api/chat/<str:kind>/<int:target>/', ChatMessages.as_view()),
    path('api/chat/<str:kind>/<int:target>/attachments/<int:message>/', ChatAttachment.as_view()),
    path('api/lms/batches/<int:pk>/recordings/', ManualRecordingView.as_view()),
    path('api/lms/manual-recordings/<int:pk>/', ManualRecordingDeleteView.as_view()),
    path('api/lms/classroom/', ClassroomView.as_view()),
    path('api/lms/classroom/courses/', ClassroomCoursesView.as_view()),
    path('api/lms/sources/<int:pk>/', SourceView.as_view()),
    path('api/lms/recordings/<int:pk>/completion/', CompletionView.as_view()),
    path('django-admin/', admin.site.urls),
    path('api/health/', HealthView.as_view()),
    path('api/auth/login/', LoginView.as_view()),
    path('api/auth/token/refresh/', AccessRefreshView.as_view()),
    path('api/auth/logout/', LogoutView.as_view()),
    path('api/auth/profile/', ProfileView.as_view()),
    path('api/auth/change-password/', ChangePasswordView.as_view()),
    path('api/admin/dashboard/', AdminDashboardView.as_view()),
    path('api/mentors/', MentorDirectoryView.as_view()),
    path('api/mentor/dashboard/', MentorDashboardView.as_view()),
    path('api/student/dashboard/', DashboardView.as_view()),
    path('api/student/performance/', DashboardView.as_view()),
    path('api/student/assignments/', AssignmentViewSet.as_view({'get':'list'})),
    path('api/student/submissions/', SubmissionViewSet.as_view({'get':'list'})),
    path('api/student/reports/', ReportViewSet.as_view({'get':'list'})),
    path('api/student/learning-path/', LearningPathView.as_view()),
    path('api/ai/generate-assignment/', GenerateAssignmentView.as_view()),
    path('api/ai/assignments/<int:pk>/regenerate-question/', RegenerateQuestionView.as_view()),
    path('api/code/run/', RunCodeView.as_view()),
    path('api/reports/generate/<int:student_id>/', GenerateReportView.as_view()),
    path('api/reports/batch/', BatchReportView.as_view()),
    path('api/reports/batch/<int:pk>/download/', BatchReportDownloadView.as_view()),
    path('api/analytics/overview/', DashboardView.as_view()),
    path('api/analytics/export/', ExportAnalyticsView.as_view()),
    path('api/analytics/<str:kind>/<int:pk>/', ScopedAnalyticsView.as_view()),
    path('api/leaderboard/', LeaderboardView.as_view()),
    path('api/settings/', SettingsView.as_view()),
    path('api/', include(router.urls)),
]
