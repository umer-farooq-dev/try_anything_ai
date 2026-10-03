from django.urls import path

from . import views

urlpatterns = [
    path("products/<str:public_id>/tryon-config", views.TryOnConfigView.as_view(), name="tryon-config"),
    path("tryon/sessions", views.SessionsView.as_view(), name="tryon-sessions"),
    path("tryon/sessions/<str:public_id>/rendered", views.SessionRenderedView.as_view(), name="tryon-session-rendered"),
    path("tryon/sessions/<str:public_id>/end", views.SessionEndView.as_view(), name="tryon-session-end"),
    path("tryon/alignment-reports", views.AlignmentReportView.as_view(), name="tryon-alignment-reports"),
    path("tryon/uploads", views.UploadsView.as_view(), name="tryon-uploads"),
    path("tryon/uploads/<str:public_id>", views.UploadView.as_view(), name="tryon-upload"),
    path("tryon/uploads/<str:public_id>/complete", views.UploadCompleteView.as_view(), name="tryon-upload-complete"),
    path("tryon/jobs", views.JobsView.as_view(), name="tryon-jobs"),
    path("tryon/jobs/<str:public_id>", views.JobView.as_view(), name="tryon-job"),
    path("tryon/jobs/<str:public_id>/variant", views.JobVariantView.as_view(), name="tryon-job-variant"),
    path("tryon/jobs/<str:public_id>/cancel", views.JobCancelView.as_view(), name="tryon-job-cancel"),
    path("tryon/results/<str:public_id>", views.ResultView.as_view(), name="tryon-result"),
    path("me/tryon-history", views.HistoryView.as_view(), name="tryon-history"),
]
